"""
matcher.py — v2 with LOOSER Claude judge.

Changes from v1:
- Judge prompt is more inclusive about what counts as "yes" or "partial".
- Judge gets more context: it sees the lecture concept AND multiple paraphrasings,
  not just the literal lecture fact, so it doesn't reject cards that test the
  same concept in different words.
- Borderline tier promoted to medium when judge says "yes".
- Top_k_per_query bumped from 15 to 20 (catch more candidates from BM25).
"""

import re
import json
from dataclasses import dataclass
from typing import List, Dict, Optional


@dataclass
class CardMatch:
    fact_idx: int
    card_idx: int
    score: float
    bm25_score: float = 0.0
    judge_verdict: Optional[str] = None
    tier: str = "medium"


JUDGE_PROMPT = """You are validating whether AnKing flashcards match a lecture fact a med student needs to know.

Lecture fact: {fact}
Concept: {concept}
Alternative phrasings: {phrasings}

For each candidate card below, decide if studying it would help the student master this concept (or a closely-related sub-concept they should know if they're studying this topic).

Verdict options:
- "yes" — card directly tests this exact fact, OR a directly equivalent sub-fact (e.g., card asks "what's the universal recipient" when fact is "AB is universal recipient" — that's YES)
- "partial" — card is about the SAME topic and tests an angle the student studying this topic should know. Be inclusive — if the card and fact share the same disease/mechanism/drug/concept, mark partial.
- "no" — card is about a clearly different topic (different disease, different organ, unrelated mechanism)

INCLUSION GUIDANCE:
- Cards testing classification (Type II HSR, IgG vs IgM mediated) of a disease named in the fact = YES
- Cards testing treatment of the same disease = PARTIAL minimum, often YES
- Cards testing a paraphrased version of the same fact = YES even if wording differs
- Cards testing a closely-related complication or association = PARTIAL
- A medical student studying this lecture who saw the candidate card while studying would say "yes I should know this for the exam" = at least PARTIAL

Missing a relevant card costs the student exam points. False positives cost 5 seconds. Be inclusive.

Cards:
{candidates}

Output ONLY a JSON array of verdicts in the same order, like ["yes", "no", "partial", "no"]:"""


def claude_judge_batch(fact_text: str, fact_concept: str, fact_phrasings: list,
                       candidate_cards: List, anthropic_client,
                       model: str = "claude-haiku-4-5-20251001") -> List[str]:
    if not candidate_cards:
        return []
    formatted = "\n".join(
        f"[{i}] {c.front_clean[:280]}"
        for i, c in enumerate(candidate_cards)
    )
    phrasings_str = "; ".join(fact_phrasings[:5]) if fact_phrasings else fact_concept
    prompt = JUDGE_PROMPT.format(
        fact=fact_text, concept=fact_concept, phrasings=phrasings_str, candidates=formatted
    )
    response = anthropic_client.messages.create(
        model=model, max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = response.content[0].text

    m = re.search(r'\[\s*"[^"]*"(?:\s*,\s*"[^"]*")*\s*\]', raw)
    if not m:
        m = re.search(r'\[[\s\S]*?\]', raw)
        if not m:
            return ["no"] * len(candidate_cards)

    try:
        verdicts = json.loads(m.group(0))
        verdicts = [str(v).lower().strip() for v in verdicts]
        if len(verdicts) < len(candidate_cards):
            verdicts.extend(["no"] * (len(candidate_cards) - len(verdicts)))
        return verdicts[:len(candidate_cards)]
    except (json.JSONDecodeError, TypeError):
        return ["no"] * len(candidate_cards)


def match_facts_to_cards(facts, cards, retriever, anthropic_client,
                         top_k_per_query: int = 20,
                         max_judge_per_fact: int = 30,
                         judge_model: str = "claude-haiku-4-5-20251001",
                         use_judge: bool = True,
                         verbose: bool = True):
    results: Dict[int, Dict[int, CardMatch]] = {}

    for fi, fact in enumerate(facts):
        candidates: Dict[int, float] = {}
        for q in fact.all_search_strings():
            hits = retriever.search(q, top_k=top_k_per_query)
            for card_idx, score in hits:
                if score < 1.0:
                    continue
                if card_idx not in candidates or score > candidates[card_idx]:
                    candidates[card_idx] = score

        if not candidates:
            results[fi] = {}
            if verbose:
                print(f"  [{fi+1:3}/{len(facts)}] {fact.concept[:50]:50} -> no candidates")
            continue

        sorted_cands = sorted(candidates.items(), key=lambda x: -x[1])[:max_judge_per_fact]
        cand_indices = [ci for ci, _ in sorted_cands]
        cand_scores = [s for _, s in sorted_cands]
        cand_cards = [cards[i] for i in cand_indices]

        if use_judge and cand_cards:
            verdicts = claude_judge_batch(
                fact.fact, fact.concept, fact.queries, cand_cards,
                anthropic_client, model=judge_model,
            )
        else:
            verdicts = ["partial"] * len(cand_cards)

        kept = {}
        max_bm25 = max(cand_scores) if cand_scores else 1.0
        for card_idx, bm25_score, verdict in zip(cand_indices, cand_scores, verdicts):
            if verdict not in ("yes", "partial"):
                continue
            norm_bm25 = bm25_score / max_bm25 if max_bm25 > 0 else 0
            score = 0.6 * (1.0 if verdict == "yes" else 0.65) + 0.4 * norm_bm25

            if verdict == "yes" and norm_bm25 > 0.4:
                tier = "high"
            elif verdict == "yes":
                tier = "medium"
            else:
                tier = "borderline"

            kept[card_idx] = CardMatch(
                fact_idx=fi, card_idx=card_idx, score=score,
                bm25_score=bm25_score, judge_verdict=verdict, tier=tier,
            )

        results[fi] = kept

        if verbose:
            tc = {"high": 0, "medium": 0, "borderline": 0}
            for m in kept.values():
                tc[m.tier] += 1
            print(f"  [{fi+1:3}/{len(facts)}] {fact.concept[:50]:50} -> "
                  f"H:{tc['high']:2} M:{tc['medium']:2} B:{tc['borderline']:2}")

    return results


def coverage_audit(facts, match_results) -> Dict:
    audit = {
        "total_facts": len(facts),
        "covered_facts": 0,
        "uncovered_high_priority": [],
        "uncovered_medium_priority": [],
        "uncovered_low_priority": [],
        "by_objective": {},
    }
    for fi, fact in enumerate(facts):
        matches = match_results.get(fi, {})
        has_strong = any(m.tier in ("high", "medium") for m in matches.values())

        obj = fact.objective if fact.objective else 0
        audit["by_objective"].setdefault(obj, {"covered": 0, "uncovered": 0})

        if has_strong:
            audit["covered_facts"] += 1
            audit["by_objective"][obj]["covered"] += 1
        else:
            audit["by_objective"][obj]["uncovered"] += 1
            if fact.priority == "high":
                audit["uncovered_high_priority"].append(fi)
            elif fact.priority == "medium":
                audit["uncovered_medium_priority"].append(fi)
            else:
                audit["uncovered_low_priority"].append(fi)

    audit["coverage_pct"] = (audit["covered_facts"] / audit["total_facts"] * 100
                             if audit["total_facts"] else 0)
    return audit
