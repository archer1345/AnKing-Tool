"""
gap_filler.py — v2 with priority-split apkg output.

Generates Anki cloze cards from uncovered facts, splits into:
  - <lecture>_gaps_OBJECTIVES.apkg : ONLY priority="high" facts (must-study)
  - <lecture>_gaps_BONUS.apkg      : ONLY priority="medium" facts (optional)
  - priority="low" facts are SKIPPED ENTIRELY (not cards)

Each card is tagged with priority::high or priority::medium for in-Anki filtering.
"""

import re
import json
import time
from dataclasses import dataclass
from typing import List, Optional

import genanki


GAP_FILL_PROMPT = """You are creating Anki cloze cards for a med student studying for an exam.

For each fact below, write exactly ONE clean cloze deletion card. Rules:

- Use cloze syntax: {{c1::answer}}. Use multiple clozes per card sparingly.
- Keep the card focused — ONE testable point per card. If a fact has multiple parts, pick the most exam-relevant one.
- Cloze the SPECIFIC testable answer, not the whole sentence.
- Don't quiz on trivial words like "and", "the", "is" — cloze the medical term/value/concept.
- Each card should test recall, not recognition. The non-cloze part should give enough context to answer.

GOOD: "The most immunogenic Rh antigen is {{c1::D}}."
GOOD: "Bombay phenotype patients can only receive blood from {{c1::other Bombay phenotype donors}}."
GOOD: "Transfuse platelets at <{{c1::10,000}}/uL to prevent spontaneous hemorrhage."

BAD: "{{c1::The most immunogenic Rh antigen is D}}." (whole sentence cloze — useless)
BAD: "Bombay phenotype is {{c1::rare}} and {{c1::dangerous}}." (vague, multi-cloze without precision)

Output ONLY a JSON array, one object per fact, in the same order:

```json
[
  {{
    "front": "The most immunogenic Rh antigen is {{c1::D}}.",
    "tags": ["zaloga", "rh_system"]
  }}
]
```

Facts to convert:
{facts_block}

Output the JSON now."""


@dataclass
class GapCard:
    front: str
    tags: List[str]
    priority: str = "medium"
    objective: Optional[int] = None


def _build_facts_block(facts) -> str:
    lines = []
    for i, f in enumerate(facts, 1):
        lines.append(f"[{i}] {f.fact}  (concept: {f.concept})")
    return "\n".join(lines)


def _generate_batch(facts_batch, anthropic_client, model: str, max_retries: int = 2):
    """Generate gap cards for one batch. Returns list of dicts with 'front' and 'tags'."""
    prompt = GAP_FILL_PROMPT.format(facts_block=_build_facts_block(facts_batch))

    for attempt in range(max_retries + 1):
        try:
            raw_chunks = []
            with anthropic_client.messages.stream(
                model=model,
                max_tokens=8000,
                messages=[{"role": "user", "content": prompt}],
            ) as stream:
                for event in stream:
                    if hasattr(event, "type") and event.type == "content_block_delta":
                        if hasattr(event.delta, "text"):
                            raw_chunks.append(event.delta.text)
            raw = "".join(raw_chunks)

            m = re.search(r'```json\s*([\s\S]*?)\s*```', raw)
            if m:
                json_text = m.group(1)
            else:
                first = raw.find('[')
                if first == -1:
                    return []
                json_text = raw[first:]

            try:
                data = json.loads(json_text)
            except json.JSONDecodeError:
                # Salvage individual objects
                data = []
                depth = 0
                start = None
                for i, ch in enumerate(json_text):
                    if ch == '{':
                        if depth == 0:
                            start = i
                        depth += 1
                    elif ch == '}':
                        depth -= 1
                        if depth == 0 and start is not None:
                            try:
                                obj = json.loads(json_text[start:i+1])
                                if isinstance(obj, dict) and 'front' in obj:
                                    data.append(obj)
                            except json.JSONDecodeError:
                                pass
                            start = None

            return data if isinstance(data, list) else []

        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)[:150]
            if 'content filtering' in error_msg.lower() or 'invalid_request' in error_msg.lower():
                print(f"      [gap-fill SKIP batch: {error_type}]")
                return []
            if attempt < max_retries:
                wait = 2 ** attempt
                print(f"      [gap-fill RETRY {attempt+1}/{max_retries} after {wait}s: {error_type}]")
                time.sleep(wait)
                continue
            print(f"      [gap-fill FAIL: {error_type} — {error_msg}]")
            return []

    return []


def generate_gap_cards(uncovered_facts, anthropic_client,
                       model: str = "claude-sonnet-4-5",
                       batch_size: int = 15) -> List[GapCard]:
    """Generate gap cards for ALL uncovered facts (high + medium).
    Each returned GapCard carries its priority and objective for later splitting."""
    if not uncovered_facts:
        return []

    print(f"[gap_fill] Generating cards for {len(uncovered_facts)} uncovered facts")
    all_cards: List[GapCard] = []

    n_batches = (len(uncovered_facts) + batch_size - 1) // batch_size
    for batch_idx in range(n_batches):
        batch = uncovered_facts[batch_idx * batch_size:(batch_idx + 1) * batch_size]
        print(f"[gap_fill] Batch {batch_idx + 1}/{n_batches}: streaming response...")
        results = _generate_batch(batch, anthropic_client, model)

        for fact, card_data in zip(batch, results):
            if not isinstance(card_data, dict):
                continue
            front = str(card_data.get('front', '')).strip()
            if not front or '{{c' not in front:
                continue
            tags = card_data.get('tags', [])
            if not isinstance(tags, list):
                tags = []
            tags = [str(t).strip().replace(' ', '_') for t in tags if t]
            tags.append(f"priority::{fact.priority}")
            if fact.objective is not None:
                tags.append(f"objective::{fact.objective}")
            all_cards.append(GapCard(
                front=front,
                tags=tags,
                priority=fact.priority,
                objective=fact.objective,
            ))

    print(f"[gap_fill] Generated {len(all_cards)} cards")
    return all_cards


# ── Apkg building ─────────────────────────────────────────────────────────────

CLOZE_MODEL = genanki.Model(
    1607392319,  # arbitrary fixed ID
    'AnKing Matcher Cloze',
    fields=[
        {'name': 'Text'},
        {'name': 'Extra'},
    ],
    templates=[{
        'name': 'Cloze',
        'qfmt': '{{cloze:Text}}',
        'afmt': '{{cloze:Text}}<br><br><div style="font-size:0.85em;color:#9ba8c8;">{{Extra}}</div>',
    }],
    css="""
    .card {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        font-size: 18px;
        text-align: center;
        color: #e8eaf0;
        background: #0f1117;
        padding: 24px;
    }
    .cloze {
        font-weight: 600;
        color: #6eb5ff;
    }
    """,
    model_type=genanki.Model.CLOZE,
)


def build_apkg(cards: List[GapCard], deck_name: str, output_path: str):
    """Single-deck apkg builder for backward compat."""
    if not cards:
        return
    deck_id = abs(hash(deck_name)) % (10 ** 10)
    deck = genanki.Deck(deck_id, deck_name)
    for c in cards:
        extra = ""
        if c.objective is not None:
            extra = f"Objective {c.objective}"
        note = genanki.Note(
            model=CLOZE_MODEL,
            fields=[c.front, extra],
            tags=c.tags,
        )
        deck.add_note(note)
    genanki.Package(deck).write_to_file(output_path)


def build_priority_split_apkgs(cards: List[GapCard], lecture_title: str, output_dir):
    """Split cards by priority and write two apkgs.

    Returns a dict: {'high': (path, count), 'medium': (path, count)}
    """
    from pathlib import Path
    output_dir = Path(output_dir)
    safe = re.sub(r'[^\w\-]', '_', lecture_title)[:80]

    high_cards = [c for c in cards if c.priority == 'high']
    medium_cards = [c for c in cards if c.priority == 'medium']

    result = {}

    if high_cards:
        path = output_dir / f"{safe}_gaps_OBJECTIVES.apkg"
        build_apkg(high_cards, f"{lecture_title} :: Gap (Objectives)", str(path))
        result['high'] = (str(path), len(high_cards))
    else:
        result['high'] = (None, 0)

    if medium_cards:
        path = output_dir / f"{safe}_gaps_BONUS.apkg"
        build_apkg(medium_cards, f"{lecture_title} :: Gap (Bonus)", str(path))
        result['medium'] = (str(path), len(medium_cards))
    else:
        result['medium'] = (None, 0)

    return result
