"""
lecture_parser.py — Extract text from lecture PDF and (optional) transcript.

Slides give you the structured outline; transcripts give you the verbal
emphasis and the "this is high-yield" hints. Fusing them yields better
concept extraction than either alone.
"""

import re
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Slide:
    number: int
    text: str

    def __post_init__(self):
        self.text = re.sub(r'\s+', ' ', self.text).strip()


@dataclass
class Lecture:
    title: str
    slides: List[Slide] = field(default_factory=list)
    transcript: Optional[str] = None
    objectives: List[str] = field(default_factory=list)

    @property
    def all_slide_text(self) -> str:
        return "\n\n".join(f"[Slide {s.number}] {s.text}" for s in self.slides)

    def context_for_extraction(self) -> str:
        """Build the text payload sent to Claude for concept extraction."""
        parts = [f"# Lecture: {self.title}"]
        if self.objectives:
            parts.append("## Objectives")
            for i, obj in enumerate(self.objectives, 1):
                parts.append(f"{i}. {obj}")
        parts.append("## Slides")
        parts.append(self.all_slide_text)
        if self.transcript:
            parts.append("## Transcript")
            parts.append(self.transcript[:30000])  # cap to avoid context blowup
        return "\n\n".join(parts)


def parse_pdf(path: str) -> List[Slide]:
    """Extract text per page from a PDF. PyPDF2 is reliable enough for slide decks."""
    from PyPDF2 import PdfReader
    reader = PdfReader(path)
    slides = []
    for i, page in enumerate(reader.pages, 1):
        text = page.extract_text() or ""
        if len(text.strip()) < 20:
            continue
        slides.append(Slide(number=i, text=text))
    return slides


def parse_transcript(path: str) -> str:
    """Read a transcript file. Handles .txt and .vtt (YouTube/Panopto subtitle format)."""
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        raw = f.read()

    if path.lower().endswith('.vtt'):
        # Strip WEBVTT headers, timestamps, cue settings
        lines = []
        for line in raw.splitlines():
            line = line.strip()
            if not line or line == 'WEBVTT':
                continue
            if '-->' in line:  # timestamp line
                continue
            if re.match(r'^\d+$', line):  # cue index
                continue
            lines.append(line)
        return ' '.join(lines)

    # Plain text transcript — just collapse whitespace
    return re.sub(r'\s+', ' ', raw).strip()


def detect_objectives(slides: List[Slide]) -> List[str]:
    """Heuristic: find the 'objectives' slide and pull out enumerated items."""
    for slide in slides[:5]:  # objectives almost always in first 5 slides
        if 'objective' not in slide.text.lower():
            continue
        # Split on numbered items: "1. foo 2. bar 3. baz"
        items = re.split(r'(?<=[a-z\.])\s+(?=\d{1,2}\.\s)', slide.text)
        # Clean each
        objectives = []
        for item in items:
            item = re.sub(r'^\d{1,2}\.\s*', '', item).strip()
            if 'objective' in item.lower()[:30]:
                continue  # skip the heading itself
            if 20 < len(item) < 400:
                objectives.append(item)
        if objectives:
            return objectives
    return []


def load_lecture(pdf_path: str, transcript_path: Optional[str] = None,
                 title: Optional[str] = None) -> Lecture:
    """Load a lecture from PDF + optional transcript."""
    slides = parse_pdf(pdf_path)
    transcript = parse_transcript(transcript_path) if transcript_path else None
    objectives = detect_objectives(slides)

    if title is None:
        # Use PDF filename
        from pathlib import Path
        title = Path(pdf_path).stem.replace('_', ' ')

    return Lecture(
        title=title,
        slides=slides,
        transcript=transcript,
        objectives=objectives,
    )


if __name__ == "__main__":
    import sys
    lec = load_lecture(sys.argv[1])
    print(f"Title: {lec.title}")
    print(f"Slides: {len(lec.slides)}")
    print(f"Objectives detected: {len(lec.objectives)}")
    for i, obj in enumerate(lec.objectives, 1):
        print(f"  {i}. {obj[:100]}")
    print(f"\nFirst slide preview:")
    if lec.slides:
        print(f"  {lec.slides[0].text[:200]}")
