"""
reporter.py — Generate human-readable outputs.

Outputs:
  - missed_cards.csv     — for spreadsheet review and Anki search
  - matched_cards.csv    — all matched cards with confidence tier
  - coverage_report.html — visual coverage breakdown
"""

import csv
import html
from pathlib import Path
from typing import List, Dict


def write_matched_csv(facts, cards, match_results, output_path: str,
                      already_have_guids: set = None):
    """Write all matched cards to CSV with confidence + Anki search string."""
    if already_have_guids is None:
        already_have_guids = set()

    rows = []
    for fi, fact in enumerate(facts):
        for m in match_results.get(fi, {}).values():
            card = cards[m.card_idx]
            rows.append({
                "tier": m.tier,
                "score": round(m.score, 3),
                "in_my_deck": "yes" if card.guid in already_have_guids else "no",
                "ankihub_id": card.ankihub_id,
                "anki_search": card.anki_search_string,
                "card_front": card.front_clean[:200],
                "matched_fact": fact.fact,
                "fact_concept": fact.concept,
                "objective": fact.objective or "",
                "priority": fact.priority,
                "judge_verdict": m.judge_verdict or "",
            })

    rows.sort(key=lambda r: (
        {"high": 0, "medium": 1, "borderline": 2}.get(r["tier"], 3),
        -r["score"]
    ))

    with open(output_path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [
            "tier", "score", "in_my_deck", "ankihub_id", "anki_search",
            "card_front", "matched_fact", "fact_concept", "objective",
            "priority", "judge_verdict"
        ])
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def write_missed_csv(facts, cards, match_results, output_path: str,
                     already_have_guids: set):
    """Write only cards NOT in user's deck — these are what to unsuspend."""
    seen = set()
    rows = []
    for fi, fact in enumerate(facts):
        for m in match_results.get(fi, {}).values():
            card = cards[m.card_idx]
            if card.guid in already_have_guids:
                continue
            if card.guid in seen:
                continue
            seen.add(card.guid)
            rows.append({
                "tier": m.tier,
                "score": round(m.score, 3),
                "ankihub_id": card.ankihub_id,
                "anki_search": card.anki_search_string,
                "card_front": card.front_clean[:200],
                "first_matched_fact": fact.fact,
                "concept": fact.concept,
            })

    rows.sort(key=lambda r: (
        {"high": 0, "medium": 1, "borderline": 2}.get(r["tier"], 3),
        -r["score"]
    ))

    if rows:
        with open(output_path, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return len(rows)


def write_anki_search_string(missed_cards_csv: str, output_txt: str):
    """Build a single Anki browser search string that finds all missed cards."""
    import csv as _csv
    ankihub_ids = []
    with open(missed_cards_csv, 'r', encoding='utf-8') as f:
        for row in _csv.DictReader(f):
            if row.get('ankihub_id'):
                ankihub_ids.append(row['ankihub_id'])

    if not ankihub_ids:
        return 0

    # Anki search OR syntax — paste this into the browser
    search = " OR ".join(f"ankihub_id:{aid}" for aid in ankihub_ids)
    with open(output_txt, 'w', encoding='utf-8') as f:
        f.write("# Paste this into Anki Browse search bar to find all missed cards:\n\n")
        f.write(search + "\n\n")
        f.write(f"# {len(ankihub_ids)} cards total\n")
    return len(ankihub_ids)


# ── HTML report ────────────────────────────────────────────────────────────────

HTML_TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
         background: #0f1117; color: #e8eaf0; margin: 0; padding: 40px 24px; }}
  .container {{ max-width: 980px; margin: 0 auto; }}
  h1 {{ margin: 0 0 8px; font-size: 28px; font-weight: 600; }}
  .subtitle {{ color: #9ba8c8; margin-bottom: 32px; font-size: 14px; }}
  .stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 32px; }}
  .stat {{ background: #1a1d27; border: 1px solid #2a2d3a; border-radius: 12px; padding: 16px 20px; }}
  .stat .label {{ font-size: 11px; color: #7b8cde; text-transform: uppercase; letter-spacing: 0.08em; font-weight: 600; }}
  .stat .value {{ font-size: 28px; font-weight: 600; margin-top: 6px; }}
  .stat .value.warn {{ color: #ffb86c; }}
  .stat .value.ok   {{ color: #6eb5ff; }}
  .progress-wrap {{ margin: 16px 0 32px; }}
  .progress {{ height: 8px; background: #1a1d27; border-radius: 4px; overflow: hidden; }}
  .progress > div {{ height: 100%; background: #6eb5ff; }}
  .objective {{ background: #1a1d27; border: 1px solid #2a2d3a; border-radius: 12px;
                padding: 18px 22px; margin-bottom: 12px; }}
  .objective h3 {{ margin: 0 0 8px; font-size: 15px; font-weight: 500; }}
  .objective .meta {{ font-size: 13px; color: #9ba8c8; }}
  .fact {{ padding: 12px 16px; margin: 8px 0; border-left: 3px solid #2a2d3a; background: #14171f; border-radius: 0 8px 8px 0; }}
  .fact.uncovered {{ border-left-color: #ffb86c; }}
  .fact.covered {{ border-left-color: #6eb5ff; }}
  .fact .text {{ font-size: 14px; line-height: 1.55; }}
  .fact .matches {{ font-size: 12px; color: #9ba8c8; margin-top: 6px; }}
  .tier {{ display: inline-block; font-size: 10px; padding: 2px 8px; border-radius: 10px;
           font-weight: 700; letter-spacing: 0.05em; text-transform: uppercase; margin-right: 4px; }}
  .tier.high {{ background: rgba(110,181,255,0.15); color: #6eb5ff; }}
  .tier.medium {{ background: rgba(123,140,222,0.15); color: #7b8cde; }}
  .tier.borderline {{ background: rgba(255,184,108,0.15); color: #ffb86c; }}
</style></head><body><div class="container">
<h1>{title}</h1>
<div class="subtitle">{subtitle}</div>

<div class="stats">
  <div class="stat"><div class="label">Facts extracted</div><div class="value">{n_facts}</div></div>
  <div class="stat"><div class="label">Coverage</div><div class="value ok">{cov_pct}%</div></div>
  <div class="stat"><div class="label">Cards matched</div><div class="value">{n_cards_matched}</div></div>
  <div class="stat"><div class="label">Gaps to fill</div><div class="value warn">{n_gaps}</div></div>
</div>

<div class="progress-wrap">
  <div class="progress"><div style="width: {cov_pct}%"></div></div>
</div>

{body}

</div></body></html>"""


def write_html_report(facts, cards, match_results, audit, output_path: str,
                      lecture_title: str):
    fact_blocks = []
    # Group by objective
    by_obj = {}
    for fi, f in enumerate(facts):
        by_obj.setdefault(f.objective or 0, []).append((fi, f))

    for obj_num in sorted(by_obj.keys()):
        items = by_obj[obj_num]
        obj_label = f"Objective {obj_num}" if obj_num else "Other"
        obj_audit = audit["by_objective"].get(obj_num, {"covered": 0, "uncovered": 0})

        fact_html = []
        for fi, fact in items:
            matches = match_results.get(fi, {})
            has_strong = any(m.tier in ("high", "medium") for m in matches.values())
            cls = "covered" if has_strong else "uncovered"

            tiers = [m.tier for m in matches.values()]
            tier_pills = "".join(
                f'<span class="tier {t}">{t}</span>'
                for t in sorted(set(tiers), key=lambda x: {"high": 0, "medium": 1, "borderline": 2}.get(x, 3))
            )

            fact_html.append(f'''
            <div class="fact {cls}">
              <div class="text">{html.escape(fact.fact)}</div>
              <div class="matches">{tier_pills} {len(matches)} card(s) matched · {html.escape(fact.concept)}</div>
            </div>''')

        fact_blocks.append(f'''
        <div class="objective">
          <h3>{html.escape(obj_label)}</h3>
          <div class="meta">{obj_audit["covered"]} covered, {obj_audit["uncovered"]} uncovered</div>
          {"".join(fact_html)}
        </div>''')

    n_cards_matched = sum(len(m) for m in match_results.values())
    n_gaps = audit["total_facts"] - audit["covered_facts"]

    html_out = HTML_TEMPLATE.format(
        title=html.escape(f"AnKing Coverage: {lecture_title}"),
        subtitle=f"{audit['coverage_pct']:.0f}% of testable facts covered by AnKing",
        n_facts=audit["total_facts"],
        cov_pct=int(audit["coverage_pct"]),
        n_cards_matched=n_cards_matched,
        n_gaps=n_gaps,
        body="".join(fact_blocks),
    )

    Path(output_path).write_text(html_out, encoding='utf-8')
