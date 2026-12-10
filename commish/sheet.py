"""Reads LeParlay.xlsx and turns it into plain Python data.

parse_sheet()  -> everything from the sheet, including raw pick text (private).
public_season()-> the cleaned version that is safe to write to site/data/.

Column D comments on leg rows are never read into the result.
"""
import re
from datetime import datetime, timezone

import openpyxl
import requests

from . import config, profanity
from .leaderboard import build_leaderboard, round_status
from .stats import build_stats

# "Week 1", "Week 5 Pt2", "Week 12.2"
ROUND_LABEL = re.compile(r"^Week\s+(\d+)(?:\s*Pt\s*(\d+)|\.(\d+))?\s*$", re.IGNORECASE)
MEMBER_FORMULA = re.compile(r"^=Members!\$?A\$?(\d+)$", re.IGNORECASE)


def download_sheet():
    """Save a fresh .xlsx export of the Google Sheet over the local copy.

    Needs the sheet shared as "anyone with the link can view". The id lives in
    .env, so the link itself is never committed.
    """
    url = f"https://docs.google.com/spreadsheets/d/{config.SHEET_ID}/export?format=xlsx"
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    # A sheet that is not link-shared answers with an HTML login page, not a file.
    if not response.content.startswith(b"PK"):
        raise RuntimeError("Google did not return a spreadsheet. Is link sharing on?")
    config.RAW_SHEET.parent.mkdir(parents=True, exist_ok=True)
    config.RAW_SHEET.write_bytes(response.content)


def parse_round_label(label):
    """'Week 5 Pt2' -> (5, 2). 'Week 3' -> (3, 1). Not a round label -> None."""
    match = ROUND_LABEL.match(str(label).strip())
    if not match:
        return None
    week = int(match.group(1))
    round_number = int(match.group(2) or match.group(3) or 1)
    return week, round_number


def _text(value):
    """Cell value as a stripped string, or None when blank."""
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def _resolve_member(cell_value, member_by_row, warnings, where):
    """Column A holds a formula like =Members!$A$2. Look the name up by row number."""
    value = _text(cell_value)
    if value is None:
        return None
    match = MEMBER_FORMULA.match(value)
    if match:
        return member_by_row.get(int(match.group(1)))
    if value.startswith("="):
        warnings.append(f"{where}: could not read member formula {value!r}")
        return None
    return value  # a name typed in directly


def parse_sheet(path=None):
    """Parse the workbook. Returns {"members", "rounds", "warnings", "sheet_modified"}."""
    path = path or config.RAW_SHEET
    # data_only=False gives us the formulas, which is what we want for column A.
    workbook = openpyxl.load_workbook(path, data_only=False)
    warnings = []

    members_sheet = workbook["Members"]
    member_by_row = {}
    for row in range(2, 12):  # A2:A11
        name = _text(members_sheet.cell(row=row, column=1).value)
        if name:
            member_by_row[row] = name
    members = list(member_by_row.values())

    picks = workbook["Picks"]
    rounds = []
    for row in range(1, picks.max_row + 1):
        label = _text(picks.cell(row=row, column=1).value)
        parsed_label = parse_round_label(label) if label else None
        if not parsed_label:
            continue
        week, round_number = parsed_label
        round_id = f"{config.SEASON}-w{week:02d}-r{round_number}"

        paid_by = _text(picks.cell(row=row, column=3).value)
        if paid_by and paid_by not in members:
            warnings.append(f"{label}: 'Paid by' is {paid_by!r}, not a member")

        # Parlay odds sit in column D of the row under the header.
        odds = picks.cell(row=row + 1, column=4).value
        if odds is not None and not isinstance(odds, (int, float)):
            warnings.append(f"{label}: odds cell is not a number, ignored")
            odds = None
        if isinstance(odds, float):
            if odds.is_integer():
                odds = int(odds)
            else:
                warnings.append(f"{label}: odds {odds} is not a whole number (kept as is)")

        legs = []
        for leg_row in range(row + 2, row + 2 + config.LEGS_PER_ROUND):
            where = f"{label} row {leg_row}"
            member = _resolve_member(picks.cell(row=leg_row, column=1).value,
                                     member_by_row, warnings, where)
            if member is None:
                warnings.append(f"{where}: no member, row skipped")
                continue
            raw_text = _text(picks.cell(row=leg_row, column=2).value)
            result = _text(picks.cell(row=leg_row, column=3).value)
            if result:
                # W, L, P (push) or V (void). The full words are accepted too.
                result = {"PUSH": "P", "VOID": "V"}.get(result.upper(), result.upper())
                if result not in ("W", "L", "P", "V"):
                    warnings.append(f"{where}: result {result!r} is not W, L, P or V, treated as blank")
                    result = None
            if result and not raw_text:
                warnings.append(f"{where}: {member} has result {result} but no pick text")
            # Column 4 (comments) is deliberately not read here.
            legs.append({
                "leg_id": f"{round_id}-{member.lower()}",
                "row": leg_row,  # sheet row, used only when writing back
                "member": member,
                "raw_text": raw_text,
                "result": result,
            })

        rounds.append({
            "round_id": round_id,
            "row": row,
            "week": week,
            "round_number": round_number,
            "round_label": label,
            "paid_by": paid_by,
            "odds": odds,
            "status": round_status(legs, config.LEGS_PER_ROUND),
            "legs": legs,
        })

    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    return {
        "members": members,
        "rounds": rounds,
        "warnings": warnings,
        "sheet_modified": modified.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


SHEET_TO_VERDICT = {"W": "HIT", "L": "MISS", "P": "PUSH", "V": "VOID"}
# League rule: a push or void counts as a win. NEEDS_REVIEW counts as nothing yet.
VERDICT_TO_RESULT = {"HIT": "W", "MISS": "L", "PUSH": "W", "VOID": "W"}


def final_verdict(leg, agent_verdict, override, pushed=None):
    """Decide a leg's official verdict. Returns (verdict, graded_by).

    Order of authority: my review decision, then the sheet's W/L, then the agent.
    The agent can never overwrite a human.

    pushed = what push-grades wrote into this leg's cell, if anything. While the
    sheet still shows that same letter, the credit stays with whoever graded it.
    If someone has since changed the cell by hand, it counts as human-graded.
    """
    if override:
        return override["verdict"], "review"
    if leg["result"]:
        if pushed and pushed["result"] == leg["result"]:
            return SHEET_TO_VERDICT[leg["result"]], pushed["by"]
        return SHEET_TO_VERDICT[leg["result"]], "human"
    if agent_verdict:
        return agent_verdict["verdict"], "agent"
    return None, None


def public_season(parsed, display_overrides, verdicts=None, overrides=None, week_results=None,
                  pushed_grades=None):
    """Build the dict written to site/data/season.json.

    Raw pick text is replaced by cleaned display text. Returns (season, flagged)
    where flagged lists every leg the profanity filter touched.
    """
    verdicts, overrides, week_results = verdicts or {}, overrides or {}, week_results or {}
    pushed_grades = pushed_grades or {}
    flagged = []
    rounds = []
    for rnd in parsed["rounds"]:
        legs = []
        for leg in rnd["legs"]:
            text = None
            if leg["raw_text"]:
                text, words = profanity.clean_for_display(leg["leg_id"], leg["raw_text"], display_overrides)
                if words:
                    flagged.append({"leg_id": leg["leg_id"], "raw_text": leg["raw_text"],
                                    "words": words, "shown_as": text,
                                    "override": leg["leg_id"] in display_overrides})
            agent_verdict = verdicts.get(leg["leg_id"])
            verdict, graded_by = final_verdict(leg, agent_verdict, overrides.get(leg["leg_id"]),
                                               pushed_grades.get(leg["leg_id"]))
            public_leg = {
                "leg_id": leg["leg_id"],
                "member": leg["member"],
                "text": text,
                "verdict": verdict,
                "result": VERDICT_TO_RESULT.get(verdict),  # W / L / None, used by the leaderboard
                "graded_by": graded_by,
            }
            if agent_verdict:
                # Shown when a leg is tapped, even if a human has the final say.
                public_leg["agent"] = {
                    "verdict": agent_verdict["verdict"],
                    "confidence": agent_verdict["confidence"],
                    "parsed": agent_verdict["parsed"],
                    "evidence": agent_verdict["evidence"],
                    "reasoning": profanity.mask(agent_verdict["reasoning"]),
                }
            legs.append(public_leg)
        public_round = {key: rnd[key] for key in
                        ("round_id", "week", "round_number", "round_label", "paid_by", "odds")}
        public_round["status"] = round_status(legs, config.LEGS_PER_ROUND)
        # Last week's lowest fantasy scorer buys this week's first parlay.
        previous = week_results.get(str(rnd["week"] - 1))
        if previous and rnd["round_number"] == 1:
            public_round["sleeper_lowest_scorer"] = previous["lowest_scorer"]
        public_round["legs"] = legs
        rounds.append(public_round)

    leaderboard = build_leaderboard(parsed["members"], rounds, config.BUY_IN)
    paid_rounds = sum(1 for rnd in rounds if rnd["paid_by"])
    season = {
        "season": config.SEASON,
        "data_updated": parsed["sheet_modified"],
        "buy_in": config.BUY_IN,
        "members": parsed["members"],
        "leaderboard": leaderboard,
        "summary": {
            "parlays_hit": sum(1 for rnd in rounds if rnd["status"] == "HIT"),
            "parlays_missed": sum(1 for rnd in rounds if rnd["status"] == "MISS"),
            "rounds_paid": paid_rounds,
            "total_spent": paid_rounds * config.BUY_IN,
        },
        "stats": build_stats(rounds, parsed["members"], config.BUY_IN, config.LEGS_PER_ROUND),
        "rounds": rounds,
    }
    return season, flagged
