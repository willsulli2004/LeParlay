"""The only file that writes to the Google Sheet.

Rules it enforces:
  - Every command first builds a list of planned changes and prints it.
  - Nothing is written until I type "yes".
  - Just before writing, each cell is read back from the live sheet. If any
    cell no longer holds what the plan expected, nothing at all is written.
  - An existing result in column C is only ever changed by fix-results, and
    only to a value listed in data/result_corrections.json, which I review by hand.
  - push-grades fills in BLANK result cells with the agent's verdicts (or my
    review decisions). It can never replace a result that is already there.

Access is through a Google service account whose key file is gitignored.
Setup steps: docs/SHEET_WRITE_SETUP.md
"""
import sys

from . import config

RESULT_OPTIONS = ["W", "L", "P", "V"]


def change(sheet_name, cell, old, new, why):
    return {"sheet": sheet_name, "cell": cell, "old": old, "new": new, "why": why}


def status_formula(first_row, last_row):
    """HIT/MISS for one round. P (push) and V (void) count as wins."""
    cells = f"$C${first_row}:$C${last_row}"
    wins = "+".join(f'COUNTIF({cells},"{letter}")' for letter in ("W", "P", "V"))
    return f'=IF(COUNTIF({cells},"L")>0,"MISS",IF({wins}={config.LEGS_PER_ROUND},"HIT",""))'


def correct_formula(row):
    """Leaderboard "Correct" for one member: W + P + V."""
    return "+".join(f'COUNTIFS(Picks!$A:$A,$B{row},Picks!$C:$C,"{letter}")'
                    for letter in ("W", "P", "V")).join(["=", ""])


def plan_overhaul(parsed, current):
    """Work out the one-time sheet upgrade. Returns (changes, dropdown_ranges).

    parsed  = sheet.parse_sheet() result (gives each round's row number).
    current = function (sheet_name, cell) -> what the downloaded copy holds there.
    """
    changes, dropdown_ranges = [], []
    for rnd in parsed["rounds"]:
        row = rnd["row"]
        first_leg, last_leg = row + 2, row + 1 + config.LEGS_PER_ROUND
        for cell, new, why in [
            (f"D{row}", "Parlay:", "label was missing"),
            (f"E{row}", status_formula(first_leg, last_leg), "HIT/MISS formula: push and void count as wins"),
        ]:
            old = current("Picks", cell)
            if old != new:
                changes.append(change("Picks", cell, old, new, f"{rnd['round_label']}: {why}"))
        dropdown_ranges.append(f"C{first_leg}:C{last_leg}")

    for row in range(4, 4 + len(parsed["members"])):  # Leaderboard C4:C13
        cell, new = f"C{row}", correct_formula(row)
        old = current("Leaderboard", cell)
        if old != new:
            changes.append(change("Leaderboard", cell, old, new, "Correct = W + P + V"))
    return changes, dropdown_ranges


VERDICT_TO_LETTER = {"HIT": "W", "MISS": "L", "PUSH": "P", "VOID": "V"}


def plan_grade_push(parsed, verdicts, overrides, week):
    """Plan writing grades into the week's blank Result cells.

    Returns (changes, pushed, waiting). pushed maps leg id -> {"result", "by"}
    for the record of who graded what. waiting lists legs still needing review.
    A cell that already holds a result is never included.
    """
    changes, pushed, waiting = [], {}, []
    for rnd in parsed["rounds"]:
        if rnd["week"] != week:
            continue
        for leg in rnd["legs"]:
            if not leg["raw_text"] or leg["result"]:
                continue  # no pick, or a result is already there: leave it alone
            override = overrides.get(leg["leg_id"])
            verdict = override["verdict"] if override else verdicts.get(leg["leg_id"], {}).get("verdict")
            if verdict not in VERDICT_TO_LETTER:
                waiting.append(f"{rnd['round_label']} {leg['member']} ({leg['raw_text']}): "
                               + ("needs review" if verdict else "not graded yet"))
                continue
            by = "review" if override else "agent"
            letter = VERDICT_TO_LETTER[verdict]
            changes.append(change("Picks", f"C{leg['row']}", None, letter,
                                  f"{rnd['round_label']} {leg['member']} ({leg['raw_text']}): {verdict}, graded by {by}"))
            pushed[leg["leg_id"]] = {"result": letter, "by": by}
    return changes, pushed, waiting


def plan_result_fixes(parsed, corrections):
    """Turn the hand-reviewed corrections file into sheet changes.

    Returns (changes, problems). A correction is skipped, with a reason, if the
    leg does not exist or the value is not W/L/P/V. Legs that already hold the
    corrected result produce no change, so re-running is harmless.
    """
    legs = {leg["leg_id"]: (rnd, leg) for rnd in parsed["rounds"] for leg in rnd["legs"]}
    changes, problems = [], []
    for leg_id, item in corrections.items():
        new = str(item.get("result", "")).upper()
        if leg_id not in legs:
            problems.append(f"{leg_id}: no such leg in the sheet")
        elif new not in RESULT_OPTIONS:
            problems.append(f"{leg_id}: result {item.get('result')!r} is not one of {'/'.join(RESULT_OPTIONS)}")
        else:
            rnd, leg = legs[leg_id]
            if leg["result"] != new:
                changes.append(change("Picks", f"C{leg['row']}", leg["result"], new,
                                      f"{rnd['round_label']} {leg['member']} ({leg['raw_text']}): {item.get('reason', '')}"))
    return changes, problems


def print_plan(changes, dropdown_ranges=()):
    for item in changes:
        print(f"  {item['sheet']}!{item['cell']}  ({item['why']})")
        print(f"      was: {item['old']!r}")
        print(f"      new: {item['new']!r}")
    if dropdown_ranges:
        print(f"  Result dropdown becomes {'/'.join(RESULT_OPTIONS)} on {len(dropdown_ranges)} rounds "
              f"({dropdown_ranges[0]} ... {dropdown_ranges[-1]}). Existing results are not touched.")


def confirm(count):
    answer = input(f"\nWrite {count} change(s) to the live Google Sheet? Type yes to continue: ")
    return answer.strip().lower() == "yes"


def open_spreadsheet():
    """Connect with the service account. Imported here so the rest of the
    project runs without gspread or a key file."""
    import gspread
    if not config.GOOGLE_KEY_FILE.exists():
        sys.exit(f"No Google key file at {config.GOOGLE_KEY_FILE}. See docs/SHEET_WRITE_SETUP.md.")
    if not config.SHEET_ID:
        sys.exit("SHEET_ID is not set in .env.")
    # Sheets scope only: this key cannot browse or touch anything else in Drive.
    client = gspread.service_account(filename=config.GOOGLE_KEY_FILE,
                                     scopes=["https://www.googleapis.com/auth/spreadsheets"])
    return client.open_by_key(config.SHEET_ID)


def _same(live, expected):
    """Compare a live cell with the planned 'old' value. 43166 and '43166' are equal."""
    blank = (None, "")
    if live in blank and expected in blank:
        return True
    return str(live).strip() == str(expected).strip()


def apply_changes(changes, dropdown_ranges=()):
    """Write the plan. Aborts without writing if the live sheet moved under us."""
    from gspread.utils import ValidationConditionType, ValueInputOption, ValueRenderOption
    spreadsheet = open_spreadsheet()

    by_sheet = {}
    for item in changes:
        by_sheet.setdefault(item["sheet"], []).append(item)

    # 1. Check every cell still holds what we planned against.
    for sheet_name, items in by_sheet.items():
        worksheet = spreadsheet.worksheet(sheet_name)
        live = worksheet.batch_get([item["cell"] for item in items],
                                   value_render_option=ValueRenderOption.formula)
        for item, value_range in zip(items, live):
            live_value = value_range[0][0] if value_range and value_range[0] else None
            if not _same(live_value, item["old"]):
                sys.exit(f"Stopped, nothing written: {sheet_name}!{item['cell']} is now {live_value!r}, "
                         f"expected {item['old']!r}. Run import-sheet and try again.")

    # 2. Write.
    for sheet_name, items in by_sheet.items():
        spreadsheet.worksheet(sheet_name).batch_update(
            [{"range": item["cell"], "values": [[item["new"]]]} for item in items],
            value_input_option=ValueInputOption.user_entered)  # so formulas are stored as formulas
    if dropdown_ranges:
        picks = spreadsheet.worksheet("Picks")
        for cell_range in dropdown_ranges:
            picks.add_validation(cell_range, ValidationConditionType.one_of_list,
                                 RESULT_OPTIONS, strict=True, showCustomUi=True)
    print(f"Wrote {len(changes)} change(s)" + (f" and {len(dropdown_ranges)} dropdowns." if dropdown_ranges else "."))
