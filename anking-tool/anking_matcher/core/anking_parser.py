"""
anking_parser.py — Parse AnKing tab-separated export into structured cards.

The AnKing .txt file format:
  - Tab-separated, 22 columns
  - Column 0: GUID (Anki internal ID)
  - Column 3: Front (HTML, may contain {{c1::cloze}} markers)
  - Column 4: Back/Extra
  - Column 20: AnkiHub UUID (this is what we use to point user back to cards)
  - Column 21: Tags (space-separated)
"""

import re
from dataclasses import dataclass
from typing import List


@dataclass
class AnKingCard:
    guid: str               # Anki internal GUID
    ankihub_id: str         # AnkiHub UUID — searchable in Anki via "ankihub_id:UUID"
    front_clean: str        # HTML stripped, cloze stripped — for embedding
    back_clean: str         # HTML stripped — extra context
    front_raw: str          # Original HTML — for display
    tags: str               # Space-separated tag string

    @property
    def searchable_text(self) -> str:
        """The combined text used for semantic search."""
        return (self.front_clean + " " + self.back_clean[:200]).strip()

    @property
    def anki_search_string(self) -> str:
        """Search string user pastes into Anki browser."""
        if self.ankihub_id:
            return f"ankihub_id:{self.ankihub_id}"
        return f'"{self.front_clean[:60]}"'


def _strip_html(text: str) -> str:
    """Remove HTML tags, decode common entities, normalize whitespace."""
    text = re.sub(r'<[^>]+>', ' ', text)
    text = (text.replace('&nbsp;', ' ')
                .replace('&amp;', '&')
                .replace('&lt;', '<')
                .replace('&gt;', '>')
                .replace('&quot;', '"'))
    text = re.sub(r'&[a-z]+;', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _strip_cloze(text: str) -> str:
    """Remove {{c1::answer::hint}} markers, keeping the answer text."""
    # {{c1::answer::hint}} → answer
    text = re.sub(r'\{\{c\d+::([^:}]+)::[^}]*\}\}', r'\1', text)
    # {{c1::answer}} → answer
    text = re.sub(r'\{\{c\d+::([^}]+)\}\}', r'\1', text)
    return text


def parse_anking_file(path: str, min_front_length: int = 8) -> List[AnKingCard]:
    """Parse an AnKing tab-separated export file.

    Uses csv module because card HTML often contains embedded newlines inside
    quoted fields — naive line splitting drops 60%+ of cards.
    """
    import csv as _csv
    import io

    # Read whole file, strip header lines, then feed to csv reader
    with open(path, 'r', encoding='utf-8') as f:
        raw = f.read()

    # Drop header lines (start with #)
    lines = [ln for ln in raw.splitlines(keepends=True) if not ln.startswith('#')]
    body = ''.join(lines)

    cards = []
    reader = _csv.reader(io.StringIO(body), delimiter='\t', quoting=_csv.QUOTE_MINIMAL)
    for parts in reader:
        if not parts or len(parts) < 21:
            continue

        guid = parts[0]
        if not guid or guid.startswith('<') or guid.startswith('#'):
            continue

        front_raw = parts[3] if len(parts) > 3 else ""
        back_raw = parts[4] if len(parts) > 4 else ""
        ankihub_id = parts[20] if len(parts) > 20 else ""
        tags = parts[21] if len(parts) > 21 else ""

        front_clean = _strip_cloze(_strip_html(front_raw))
        back_clean = _strip_cloze(_strip_html(back_raw))

        if len(front_clean) < min_front_length:
            continue

        cards.append(AnKingCard(
            guid=guid,
            ankihub_id=ankihub_id,
            front_clean=front_clean[:600],
            back_clean=back_clean[:400],
            front_raw=front_raw[:1500],
            tags=tags,
        ))

    return cards


if __name__ == "__main__":
    import sys
    cards = parse_anking_file(sys.argv[1])
    print(f"Parsed {len(cards):,} cards")
    print(f"\nFirst card:")
    c = cards[0]
    print(f"  GUID: {c.guid}")
    print(f"  AnkiHub ID: {c.ankihub_id}")
    print(f"  Front: {c.front_clean[:120]}")
    print(f"  Anki search: {c.anki_search_string}")
