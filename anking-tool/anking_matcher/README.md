# AnKing Lecture Matcher

Match medical school lectures to AnKing cards. Find what's missing. Auto-generate the gaps.

## What it does

1. **Reads your lecture** (PDF slides + optional transcript)
2. **Extracts every testable fact** Claude identifies in the lecture
3. **Searches all 28,000+ AnKing cards** semantically (BM25 + Claude judges every match)
4. **Tells you exactly which AnkiHub IDs to unsuspend** — paste into Anki Browse
5. **Auto-generates a .apkg** of cloze cards for facts AnKing doesn't cover
6. **Builds an HTML report** showing coverage by objective

## Why it works

- Smart search misses ~40% of relevant cards because it depends on tags
- This tool semantically matches lecture concepts to card content directly
- Claude is the final judge — it catches synonyms, paraphrases, abbreviations smart search misses

## Installation (Windows)

Open **PowerShell** and run:

```powershell
# 1. Install Python 3.10+ from python.org if you don't have it
python --version

# 2. Install the tool's dependencies
pip install anthropic PyPDF2 genanki numpy

# 3. Download or unzip this folder somewhere, then cd into it
cd C:\path\to\anking_matcher

# 4. Set your Anthropic API key (one time per terminal session)
$env:ANTHROPIC_API_KEY = "sk-ant-api03-YOUR-KEY-HERE"

# 5. Build the AnKing index (one-time, ~1 min)
python -m anking_matcher index "C:\path\to\All_of_Anking.txt"
```

## Usage

```powershell
# Match a lecture - slides only
python -m anking_matcher match "C:\Lectures\Zaloga.pdf"

# Match with transcript fusion (better results)
python -m anking_matcher match "C:\Lectures\Zaloga.pdf" `
    --transcript "C:\Lectures\Zaloga_transcript.txt"

# Compare against your existing smart-search export to find what you're missing
python -m anking_matcher match "C:\Lectures\Zaloga.pdf" `
    --transcript "C:\Lectures\Zaloga_transcript.txt" `
    --already-have "C:\Lectures\zaloga_smartsearch.txt"
```

## Outputs (saved in `output/` folder)

| File | What it does |
|---|---|
| `coverage_report.html` | Visual coverage breakdown by objective |
| `matched_cards.csv` | All matched AnKing cards with confidence tier |
| `missed_cards.csv` | Cards relevant but NOT in your deck — these are what to unsuspend |
| `anki_search_string.txt` | One-liner Anki search to find all missed cards at once |
| `extracted_facts.json` | Every atomic fact Claude pulled from the lecture |
| `<Lecture>_gaps.apkg` | Cloze cards for facts AnKing doesn't cover, ready to import |

## Workflow

1. Run the tool on a lecture
2. Open `coverage_report.html` to see the breakdown
3. Open Anki, click **Browse**, paste the contents of `anki_search_string.txt`
4. Select all → right-click → **Toggle Suspend** to unsuspend
5. Import the `_gaps.apkg` for any uncovered facts
6. Study like normal

## Cost per lecture

Roughly **$0.20–0.50** depending on lecture length, using Claude Haiku for matching and Sonnet for extraction.

## Configuration flags

```
--top-k 15              How many BM25 hits per query phrasing (default 15)
--max-judge 25          How many candidates Claude judges per fact (default 25)
--no-judge              Skip Claude judging (faster, lower quality)
--no-gap-fill           Don't generate gap-fill cards
--extract-model         Claude model for extraction (default claude-sonnet-4-5)
--judge-model           Claude model for judging (default claude-haiku-4-5-20251001)
```

## Troubleshooting

**"No module named anking_matcher"** → Make sure you `cd` into the folder containing the `anking_matcher` directory before running `python -m anking_matcher`.

**"Index not found"** → Run `python -m anking_matcher index <path-to-AnKing.txt>` first.

**Anthropic API errors** → Check `$env:ANTHROPIC_API_KEY` is set and you have credits at console.anthropic.com.

**PyPDF2 errors** → Some PDFs have weird encodings. If extraction fails, try opening the PDF in Acrobat and "Save As" a new PDF.
