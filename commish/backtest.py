"""Backtest: grade old legs with the agent and compare with the sheet's W/L.

The sheet is the answer key. The agent never sees it: grade_leg() is given
only the pick text and the week. Output: site/data/report_card.json.

Every human-graded leg lands in exactly one bucket:
  no_line    the text has no line, so the agent was never asked
  agree      agent gave a verdict and the sheet says the same
  disagree   agent gave a verdict and the sheet says the opposite
  abstained  agent said NEEDS_REVIEW

League rule: a PUSH or VOID counts as a win, so those agree with a sheet "W".
"""
import json
from concurrent.futures import ThreadPoolExecutor

from . import agent, config, grading, parser, profanity, sheet, sources
from .leaderboard import WIN_RESULTS

AGENT_WINS = ("HIT", "PUSH", "VOID")
AGENT_COLUMNS = ["HIT", "MISS", "PUSH", "VOID", "NEEDS_REVIEW"]


def summarize(rows):
    """Turn the per-leg rows into the headline numbers. Pure function, unit tested."""
    buckets = {name: [row for row in rows if row["bucket"] == name]
               for name in ("no_line", "agree", "disagree", "abstained")}
    decided = len(buckets["agree"]) + len(buckets["disagree"])
    sent = decided + len(buckets["abstained"])
    confusion = {sheet_result: {column: 0 for column in AGENT_COLUMNS} for sheet_result in ("W", "L")}
    for row in rows:
        if row["bucket"] != "no_line":
            confusion[row["sheet"]][row["agent"]] += 1
    return {
        "human_graded_legs": len(rows),
        "no_line": len(buckets["no_line"]),
        "sent_to_agent": sent,
        "agent_decided": decided,
        "agent_abstained": len(buckets["abstained"]),
        "agree": len(buckets["agree"]),
        "disagree": len(buckets["disagree"]),
        # Accuracy only counts legs where the agent committed to a verdict.
        "accuracy": len(buckets["agree"]) / decided if decided else None,
        # Share of all human-graded legs the agent graded correctly by itself.
        "auto_graded_correctly": len(buckets["agree"]) / len(rows) if rows else None,
        "confusion": confusion,
    }


def check_payers(parsed, weeks):
    """Compare Sleeper's lowest scorer of week N-1 with the sheet's payer of week N, round 1."""
    checks = []
    for rnd in parsed["rounds"]:
        if rnd["week"] not in weeks or rnd["round_number"] != 1 or not rnd["paid_by"]:
            continue
        if rnd["week"] == 1:
            checks.append({"week": 1, "sheet_paid_by": rnd["paid_by"], "sleeper_lowest": None,
                           "match": None, "note": "No earlier week to take the lowest scorer from."})
            continue
        lowest = grading.lowest_scorer(rnd["week"] - 1)
        name = lowest["lowest_scorer"] if lowest else None
        checks.append({"week": rnd["week"], "sheet_paid_by": rnd["paid_by"], "sleeper_lowest": name,
                       "lowest_points": lowest["points"] if lowest else None,
                       "match": name == rnd["paid_by"] if lowest else None})
    return checks


def run_backtest(weeks, fresh=False):
    parsed = sheet.parse_sheet()
    display_overrides = profanity.load_overrides()
    sources.players()  # download once here, not once per thread

    jobs = []  # (round, leg, cleaned text)
    for rnd in parsed["rounds"]:
        for leg in rnd["legs"]:
            if rnd["week"] in weeks and leg["raw_text"] and leg["result"]:
                text, _ = profanity.clean_for_display(leg["leg_id"], leg["raw_text"], display_overrides)
                jobs.append((rnd, leg, text))

    print(f"Backtesting {len(jobs)} human-graded legs from weeks {min(weeks)}-{max(weeks)}...")
    # Four legs at a time: each one mostly waits on the network.
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda job: agent.grade_leg(job[2], job[0]["week"], fresh=fresh), jobs))

    verdicts = grading.load_json(config.VERDICTS)
    notes = grading.load_json(config.BACKTEST_NOTES)  # leg id -> what a human found on checking
    rows = []
    for (rnd, leg, text), verdict in zip(jobs, results):
        grading.record_aliases(verdict.pop("new_aliases", []))
        verdict["reasoning"] = profanity.mask(verdict["reasoning"])
        verdicts[leg["leg_id"]] = {"leg_id": leg["leg_id"], "week": rnd["week"], "raw_text": text, **verdict}

        sheet_win = leg["result"] in WIN_RESULTS
        if parser.parse_line(text) is None:
            bucket = "no_line"
        elif verdict["verdict"] == "NEEDS_REVIEW":
            bucket = "abstained"
        else:
            bucket = "agree" if (verdict["verdict"] in AGENT_WINS) == sheet_win else "disagree"
        rows.append({
            "leg_id": leg["leg_id"], "week": rnd["week"], "round_label": rnd["round_label"],
            "member": leg["member"], "text": text, "sheet": "W" if sheet_win else "L",
            "agent": verdict["verdict"], "bucket": bucket, "confidence": verdict["confidence"],
            "reasoning": verdict["reasoning"], "evidence": verdict["evidence"],
            "human_check": notes.get(leg["leg_id"]),
        })
    grading.save_json(config.VERDICTS, dict(sorted(verdicts.items())))

    # Remember each week's lowest scorer, so the dashboard can show who should have paid.
    week_results = grading.load_json(config.WEEK_RESULTS)
    for week in weeks:
        lowest = grading.lowest_scorer(week)
        if lowest:
            week_results[str(week)] = lowest
    grading.save_json(config.WEEK_RESULTS, dict(sorted(week_results.items(), key=lambda kv: int(kv[0]))))

    payer_checks = check_payers(parsed, weeks)
    checked = [check for check in payer_checks if check["match"] is not None]
    # Honesty check. Some sheet results were corrected (fix-results) after the agent
    # flagged them and I confirmed them on the sportsbook slip. Those legs now
    # "agree", but that agreement is circular, so the report also gives the
    # score as it stood before any correction.
    corrections = grading.load_json(config.RESULT_CORRECTIONS)
    corrected = [row for row in rows if row["leg_id"] in corrections and row["bucket"] == "agree"]
    summary = summarize(rows)
    decided = summary["agent_decided"]
    summary["corrected_after_agent_flag"] = len(corrected)
    summary["agree_before_corrections"] = summary["agree"] - len(corrected)
    summary["accuracy_before_corrections"] = (
        (summary["agree"] - len(corrected)) / decided if decided else None)

    report = {
        "weeks": f"{min(weeks)}-{max(weeks)}",
        "model": config.MODEL,
        "prompt_version": agent.PROMPT_VERSION,
        "confidence_threshold": config.CONFIDENCE_THRESHOLD,
        "summary": summary,
        "corrected": [dict(row, human_check=corrections[row["leg_id"]].get("reason")) for row in corrected],
        "disagreements": [row for row in rows if row["bucket"] == "disagree"],
        "abstained": [row for row in rows if row["bucket"] == "abstained"],
        "no_line": [{"leg_id": row["leg_id"], "member": row["member"], "text": row["text"]}
                    for row in rows if row["bucket"] == "no_line"],
        "payer_check": {
            "rule": "The lowest fantasy scorer of week N buys the first parlay of week N+1.",
            "matched": sum(1 for check in checked if check["match"]),
            "checked": len(checked),
            "weeks": payer_checks,
        },
    }
    config.SITE_DATA.mkdir(parents=True, exist_ok=True)
    config.REPORT_CARD_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    return report


def print_report(report):
    s = report["summary"]
    print(f"\nHuman-graded legs: {s['human_graded_legs']}")
    print(f"  no line recorded (agent never asked): {s['no_line']}")
    print(f"  sent to the agent:                    {s['sent_to_agent']}")
    print(f"    agreed with the sheet:    {s['agree']}")
    print(f"    disagreed with the sheet: {s['disagree']}")
    print(f"    abstained (sent to review): {s['agent_abstained']}")
    if s["accuracy"] is not None:
        print(f"Accuracy when it gave a verdict: {s['accuracy']:.1%} ({s['agree']}/{s['agent_decided']})")
    if s.get("corrected_after_agent_flag"):
        print(f"  of which {s['corrected_after_agent_flag']} agree only because the sheet was corrected after "
              f"the agent flagged them. Before corrections: {s['accuracy_before_corrections']:.1%} "
              f"({s['agree_before_corrections']}/{s['agent_decided']})")
    print("\nConfusion table (rows = sheet, columns = agent):")
    print("      " + "".join(f"{column:>14}" for column in AGENT_COLUMNS))
    for sheet_result, counts in s["confusion"].items():
        print(f"  {sheet_result}   " + "".join(f"{counts[column]:>14}" for column in AGENT_COLUMNS))
    print("\nDisagreements:")
    for row in report["disagreements"]:
        print(f"  {row['leg_id']}: {row['text']!r} sheet={row['sheet']} agent={row['agent']}")
        print(f"      {row['reasoning']}")
        if row["human_check"]:
            print(f"      CHECK: {row['human_check']}")
    print("\nAbstained:")
    for row in report["abstained"]:
        print(f"  {row['leg_id']}: {row['text']!r} sheet={row['sheet']} agent={row['agent']}")
        print(f"      {row['reasoning']}")
    payer = report["payer_check"]
    print(f"\nLowest scorer vs 'Paid by': {payer['matched']}/{payer['checked']} weeks match")
    for check in payer["weeks"]:
        if check["match"] is False:
            print(f"  week {check['week']}: sheet says {check['sheet_paid_by']}, "
                  f"Sleeper's week {check['week'] - 1} lowest was {check['sleeper_lowest']}")
