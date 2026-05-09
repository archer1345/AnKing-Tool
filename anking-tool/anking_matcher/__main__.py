"""
__main__.py — CLI entry point.

Default judge: Sonnet 4.5 (handles vocab across all specialties).
Judge now uses scope windows from the actual lecture material.

Output structure:
  outputs/<lecture>/
    coverage_report.html
    matched_cards.csv
    extracted_facts.json
    anki_search_high_confidence.txt   <- AnKing cards that match in-scope content
    <lecture>_gaps_OBJECTIVES.apkg    <- HIGH-priority gap cards (must do)
    <lecture>_gaps_BONUS.apkg         <- MEDIUM-priority (optional)
"""

import argparse
import os
import sys
from pathlib import Path


def cmd_index(args):
    from anking_matcher.core.anking_parser import parse_anking_file
    from anking_matcher.core.retriever import build_or_load_index

    print(f"\n=== INDEXING ANKING DECK ===\n")
    cards = parse_anking_file(args.anking_file)
    print(f"[parse] {len(cards):,} cards from {args.anking_file}")

    cards, retriever = build_or_load_index(
        cards, index_path=args.index_path, force_rebuild=args.force,
    )
    print(f"\n[OK] Index ready at {args.index_path}")
    print(f"  Cards: {len(cards):,}")


def cmd_match(args):
    from anking_matcher.core.anking_parser import parse_anking_file
    from anking_matcher.core.lecture_parser import load_lecture
    from anking_matcher.core.retriever import load_full_index
    from anking_matcher.core.concept_extractor import extract_concepts, save_facts
    from anking_matcher.core.matcher import match_facts_to_cards, coverage_audit
    from anking_matcher.core.gap_filler import generate_gap_cards, build_priority_split_apkgs
    from anking_matcher.core.reporter import (
        write_matched_csv, write_missed_csv,
        write_anki_search_string, write_html_report,
    )
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: Set ANTHROPIC_API_KEY environment variable")
        print("  Windows PowerShell:  $env:ANTHROPIC_API_KEY = 'sk-ant-...'")
        sys.exit(1)
    client = anthropic.Anthropic(api_key=api_key)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"\n=== ANKING LECTURE MATCHER ===")
    print(f"Extract model: {args.extract_model}")
    print(f"Judge model:   {args.judge_model}")
    print(f"Mode:          STRICT scope-bound (judge sees lecture context)\n")

    print(f"[1/7] Loading AnKing index from {args.index_path}")
    if not Path(args.index_path).exists():
        print(f"\nERROR: Index not found. Run first:")
        print(f"  python -m anking_matcher index <All_of_Anking.txt>\n")
        sys.exit(1)
    cards, retriever = load_full_index(args.index_path)
    print(f"      -> {len(cards):,} cards")

    print(f"\n[2/7] Loading lecture: {args.pdf}")
    lecture = load_lecture(args.pdf, transcript_path=args.transcript, title=args.title)
    print(f"      -> {len(lecture.slides)} slides, "
          f"{len(lecture.objectives)} objectives detected"
          + (f", transcript ({len(lecture.transcript):,} chars)"
             if lecture.transcript else ""))

    if lecture.objectives:
        print(f"      -> objectives provided to extractor + judge as scope anchor:")
        for i, obj in enumerate(lecture.objectives, 1):
            txt = obj if isinstance(obj, str) else getattr(obj, 'text', str(obj))
            print(f"           {i}. {txt[:80].strip()}")

    print(f"\n[3/7] Extracting concepts with Claude")
    facts = extract_concepts(lecture, client, model=args.extract_model)
    save_facts(facts, str(out_dir / "extracted_facts.json"))
    print(f"      -> {len(facts)} atomic facts")

    print(f"\n[4/7] Matching facts to AnKing cards (scope-bound Claude judge)")
    match_results = match_facts_to_cards(
        facts, cards, retriever, client,
        lecture=lecture,                   # <-- pass lecture for scope window
        top_k_per_query=args.top_k,
        max_judge_per_fact=args.max_judge,
        judge_model=args.judge_model,
        use_judge=not args.no_judge,
        verbose=True,
    )

    print(f"\n[5/7] Coverage audit")
    audit = coverage_audit(facts, match_results)
    print(f"      -> {audit['covered_facts']}/{audit['total_facts']} facts covered "
          f"({audit['coverage_pct']:.1f}%)")
    print(f"      -> {len(audit['uncovered_high_priority'])} HIGH-priority gaps (objective-tied)")
    print(f"      -> {len(audit['uncovered_medium_priority'])} MEDIUM-priority gaps")
    print(f"      -> {len(audit['uncovered_low_priority'])} LOW-priority gaps (skipped)")

    print(f"\n[6/7] Writing outputs")
    already_have = set()
    if args.already_have:
        already_have = {c.guid for c in parse_anking_file(args.already_have)}
        print(f"      -> loaded {len(already_have)} already-have GUIDs")

    matched_csv = out_dir / "matched_cards.csv"
    n = write_matched_csv(facts, cards, match_results, str(matched_csv), already_have)
    print(f"      -> matched_cards.csv ({n} rows)")

    if already_have:
        missed_csv = out_dir / "missed_cards.csv"
        n = write_missed_csv(facts, cards, match_results, str(missed_csv), already_have)
        print(f"      -> missed_cards.csv ({n} rows)")
        search_txt = out_dir / "anki_search_string.txt"
        n = write_anki_search_string(str(missed_csv), str(search_txt))
        print(f"      -> anki_search_string.txt ({n} ankihub_ids)")

    # Auto-generate the high-confidence search string
    print(f"      -> building high-confidence AnkiHub search string")
    import csv as _csv
    with open(matched_csv, 'r', encoding='utf-8') as f:
        rows = list(_csv.DictReader(f))
    seen = set()
    high_ids = []
    for r in rows:
        if r.get('tier') == 'high' and r.get('ankihub_id') and r['ankihub_id'] not in seen:
            seen.add(r['ankihub_id'])
            high_ids.append(r['ankihub_id'])
    high_search_path = out_dir / "anki_search_high_confidence.txt"
    with open(high_search_path, 'w', encoding='utf-8') as f:
        f.write("# Paste this into Anki Browse search bar to find all high-confidence cards:\n\n")
        f.write(' OR '.join(f"ankihub_id:{i}" for i in high_ids))
        f.write(f"\n\n# {len(high_ids)} unique high-confidence cards\n")
    print(f"      -> anki_search_high_confidence.txt ({len(high_ids)} cards)")

    html_path = out_dir / "coverage_report.html"
    write_html_report(facts, cards, match_results, audit, str(html_path), lecture.title)
    print(f"      -> coverage_report.html")

    # ── PRIORITY-SPLIT GAP APKGs ─────────────────────────────────────────────
    print(f"\n[7/7] Generating gap-fill cards (split by priority)")
    high_uncovered = [facts[i] for i in audit['uncovered_high_priority']]
    medium_uncovered = [facts[i] for i in audit['uncovered_medium_priority']]
    all_uncovered = high_uncovered + medium_uncovered

    apkg_results = {'high': (None, 0), 'medium': (None, 0)}
    if all_uncovered and not args.no_gap_fill:
        gap_cards = generate_gap_cards(all_uncovered, client, model=args.extract_model)
        if gap_cards:
            apkg_results = build_priority_split_apkgs(gap_cards, lecture.title, out_dir)
            if apkg_results['high'][0]:
                print(f"      -> {Path(apkg_results['high'][0]).name} "
                      f"({apkg_results['high'][1]} HIGH-priority cards)")
            if apkg_results['medium'][0]:
                print(f"      -> {Path(apkg_results['medium'][0]).name} "
                      f"({apkg_results['medium'][1]} MEDIUM-priority cards)")
    else:
        print(f"      -> skipped")

    # ── FINAL SUMMARY ────────────────────────────────────────────────────────
    print(f"\n{'='*60}")
    print(f"DONE — {lecture.title}")
    print(f"{'='*60}")

    high_anking = len(high_ids)
    high_gaps = apkg_results['high'][1]
    medium_gaps = apkg_results['medium'][1]

    must_do_total = high_anking + high_gaps
    optional_total = medium_gaps

    print(f"\nMUST-STUDY (lecture-scope):")
    print(f"  - {high_anking:>4} AnKing cards (paste anki_search_high_confidence.txt into Anki)")
    print(f"  - {high_gaps:>4} HIGH-priority gap cards (import the OBJECTIVES apkg)")
    print(f"  ----")
    print(f"  - {must_do_total:>4} cards total — your core study deck")

    if optional_total > 0:
        print(f"\nBONUS (only if time before exam):")
        print(f"  - {optional_total} MEDIUM-priority gap cards (import BONUS apkg or skip)")

    print(f"\nNEXT STEPS IN ANKI:")
    print(f"  1. Open {html_path}")
    print(f"  2. In Anki: Browse -> paste contents of {high_search_path.name}")
    print(f"     -> Ctrl+A -> right-click -> Toggle Suspend (unsuspends them)")
    if apkg_results['high'][0]:
        print(f"  3. In Anki: File -> Import -> {Path(apkg_results['high'][0]).name}")
    if apkg_results['medium'][0]:
        print(f"  4. (Optional) Import {Path(apkg_results['medium'][0]).name} if you have time")
    print()


def main():
    parser = argparse.ArgumentParser(
        prog="anking_matcher",
        description="Match medical lectures to AnKing cards. Find gaps. Fill them.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_index = sub.add_parser("index", help="Build BM25 index from AnKing export")
    p_index.add_argument("anking_file", help="Path to All_of_Anking.txt")
    p_index.add_argument("--index-path", default="anking_index.pkl")
    p_index.add_argument("--force", action="store_true")
    p_index.set_defaults(func=cmd_index)

    p_match = sub.add_parser("match", help="Match a lecture to AnKing cards")
    p_match.add_argument("pdf", help="Path to lecture PDF")
    p_match.add_argument("--transcript", help="Path to transcript (.txt or .vtt)")
    p_match.add_argument("--already-have",
                         help="Optional: smart-search export to diff against")
    p_match.add_argument("--title", help="Lecture title")
    p_match.add_argument("--index-path", default="anking_index.pkl")
    p_match.add_argument("--output-dir", default="output")
    p_match.add_argument("--extract-model", default="claude-sonnet-4-5",
                         help="Claude model for extraction (default: Sonnet 4.5)")
    p_match.add_argument("--judge-model", default="claude-sonnet-4-5",
                         help="Claude model for judging (default: Sonnet 4.5)")
    p_match.add_argument("--top-k", type=int, default=20)
    p_match.add_argument("--max-judge", type=int, default=30)
    p_match.add_argument("--no-judge", action="store_true")
    p_match.add_argument("--no-gap-fill", action="store_true")
    p_match.set_defaults(func=cmd_match)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
