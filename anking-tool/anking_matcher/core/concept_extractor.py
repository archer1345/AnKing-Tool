"""
concept_extractor.py — v3 with EXHAUSTIVE extraction prompt.

Changes from v2:
- Prompt now explicitly demands edge cases: "first pregnancy", "first exposure",
  hypersensitivity classifications, mechanism subtypes, drug names that came up.
- Asks Claude to extract ALL hypersensitivity reaction TYPE classifications
  (Type I/II/III/IV) for diseases mentioned.
- Asks for treatment + mechanism + classification for each disease entity.
"""

import json
import re
from dataclasses import dataclass, field, asdict
from typing import List, Optional


CONCEPT_EXTRACTION_PROMPT = """You are an expert medical study assistant helping a med student not miss any testable facts.

Below is a lecture (slides + transcript + objectives). Extract every atomic fact a student needs to know.

For each fact, output:
1. `fact` — clean declarative sentence
2. `concept` — short topical label (2-6 words)
3. `objective` — which objective number (1-N) or null
4. `priority` — "high" / "medium" / "low"
5. `queries` — 4-6 paraphrased search queries flashcard sources might use. Include synonyms, abbreviations, related vocabulary.

EXHAUSTIVENESS RULES (critical):
- For every clinical entity mentioned, generate facts for ALL of: definition, mechanism/etiology, clinical presentation, diagnosis/labs, treatment, classification (e.g., hypersensitivity type), associations.
- If a hypersensitivity reaction is mentioned, ALWAYS extract its TYPE (Type I/II/III/IV) as a separate fact.
- Edge cases like "can X happen on first pregnancy/exposure?" — extract these explicitly.
- Drug-disease associations (e.g., "warm AIHA is associated with SLE / drugs / cancer") — extract each association.
- Treatments must mention BOTH first-line AND alternatives where applicable.
- For each blood product/transfusion concept, extract: composition, indication, complications, threshold values.

JSON FORMATTING RULES:
- Use plain ASCII only. NO smart quotes, em-dashes, unicode arrows, degree symbols.
- Keep `fact` and each `query` under 200 characters.
- For temperatures write "37C" not "37 deg C".

Be exhaustive. Aim for 100-200 facts per lecture. Missing a fact is the worst possible outcome.

Output ONLY valid JSON:

```json
{{
  "facts": [
    {{
      "fact": "The most immunogenic Rh antigen is D.",
      "concept": "Rh antigen immunogenicity",
      "objective": 1,
      "priority": "high",
      "queries": ["Rh D most immunogenic", "most immunogenic Rh antigen", "D antigen alloimmunization", "Rh antigen ranking"]
    }}
  ]
}}
```

LECTURE CONTENT:
---
{lecture_content}
---

Output the JSON now."""


@dataclass
class ExtractedFact:
    fact: str
    concept: str
    objective: Optional[int] = None
    priority: str = "medium"
    queries: List[str] = field(default_factory=list)

    def all_search_strings(self) -> List[str]:
        out = [self.fact, self.concept] + self.queries
        return [s.strip() for s in out if s and s.strip()]


def _salvage_facts(text: str):
    salvaged = []
    depth = 0
    start = None
    in_string = False
    escape = False
    for i, ch in enumerate(text):
        if escape:
            escape = False
            continue
        if ch == '\\':
            escape = True
            continue
        if ch == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == '{':
            if depth == 0:
                start = i
            depth += 1
        elif ch == '}':
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    chunk = text[start:i + 1]
                    try:
                        obj = json.loads(chunk)
                        if isinstance(obj, dict) and "fact" in obj and "concept" in obj:
                            salvaged.append(obj)
                    except json.JSONDecodeError:
                        fixed = (chunk.replace('\u2018', "'").replace('\u2019', "'")
                                       .replace('\u201c', '"').replace('\u201d', '"')
                                       .replace('\u2013', '-').replace('\u2014', '-'))
                        try:
                            obj = json.loads(fixed)
                            if isinstance(obj, dict) and "fact" in obj and "concept" in obj:
                                salvaged.append(obj)
                        except json.JSONDecodeError:
                            pass
                    start = None
    return salvaged


def extract_concepts(lecture, anthropic_client, model: str = "claude-sonnet-4-5") -> List[ExtractedFact]:
    content = lecture.context_for_extraction()
    prompt = CONCEPT_EXTRACTION_PROMPT.format(lecture_content=content)

    print(f"[extract] Calling Claude ({model}) on {len(content):,} chars of lecture")
    print(f"[extract] Streaming response...")

    raw_chunks = []
    char_count = 0
    last_print = 0
    stop_reason = None

    with anthropic_client.messages.stream(
        model=model,
        max_tokens=32000,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        for event in stream:
            if hasattr(event, "type") and event.type == "content_block_delta":
                if hasattr(event.delta, "text"):
                    chunk = event.delta.text
                    raw_chunks.append(chunk)
                    char_count += len(chunk)
                    if char_count - last_print > 2000:
                        print(f"  ...streamed {char_count:,} chars", flush=True)
                        last_print = char_count

        final = stream.get_final_message()
        stop_reason = getattr(final, "stop_reason", "unknown")

    raw = "".join(raw_chunks)
    print(f"[extract] Done. {len(raw):,} chars total (stop_reason={stop_reason})")

    json_match = re.search(r'```json\s*([\s\S]*?)\s*```', raw)
    if json_match:
        json_text = json_match.group(1)
    else:
        first_brace = raw.find('{')
        if first_brace == -1:
            print(f"[extract] No JSON found")
            return []
        json_text = raw[first_brace:]

    data = None
    try:
        data = json.loads(json_text)
    except json.JSONDecodeError as e:
        print(f"[extract] Strict parse failed at char {e.pos}: {e.msg}")
        print(f"[extract] Salvaging via brace-walking...")
        salvaged = _salvage_facts(json_text)
        if salvaged:
            data = {"facts": salvaged}
            print(f"[extract] Recovered {len(salvaged)} facts despite parse error")
        else:
            return []

    facts = []
    for item in data.get('facts', []):
        if not isinstance(item, dict):
            continue
        try:
            fact_text = str(item.get('fact', '')).strip()
            concept_text = str(item.get('concept', '')).strip()
            if not fact_text or not concept_text:
                continue
            facts.append(ExtractedFact(
                fact=fact_text,
                concept=concept_text,
                objective=item.get('objective'),
                priority=str(item.get('priority', 'medium')),
                queries=[str(q) for q in (item.get('queries') or []) if q],
            ))
        except Exception as e:
            print(f"[extract] Skipping malformed fact: {e}")

    print(f"[extract] Got {len(facts)} valid facts")
    return facts


def save_facts(facts: List[ExtractedFact], path: str):
    with open(path, 'w', encoding='utf-8') as f:
        json.dump([asdict(fa) for fa in facts], f, indent=2)


def load_facts(path: str) -> List[ExtractedFact]:
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return [ExtractedFact(**item) for item in data]
