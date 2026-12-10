"""Command line entry point: python -m commish <command>"""
import argparse
import json
import sys

import anthropic
import openpyxl

from . import backtest, config, drive, grading, profanity, recap, sheet, sheet_write, slips, sources


def build_site(show_details=False):
    """Sheet + agent verdicts + my overrides -> site/data/season.json.

    Rebuilds the file from scratch every time, so it is always safe to re-run.
    """
    if not config.RAW_SHEET.exists():
        sys.exit(f"No sheet found at {config.RAW_SHEET}. Set SHEET_ID in .env or put the file there.")
    parsed = sheet.parse_sheet()
    season, flagged = sheet.public_season(
        parsed,
        profanity.load_overrides(),
        verdicts=grading.load_json(config.VERDICTS),
        overrides=grading.load_json(config.OVERRIDES),
        week_results=grading.load_json(config.WEEK_RESULTS),
        pushed_grades=grading.load_json(config.PUSHED_GRADES),
    )
    config.SITE_DATA.mkdir(parents=True, exist_ok=True)
    config.SEASON_JSON.write_text(json.dumps(season, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")

    legs = [leg for rnd in season["rounds"] for leg in rnd["legs"]]
    counts = {who: sum(1 for leg in legs if leg["graded_by"] == who) for who in ("human", "agent", "review")}
    waiting = sum(1 for leg in legs if leg["verdict"] == "NEEDS_REVIEW")
    print(f"Wrote {config.SEASON_JSON.relative_to(config.ROOT)}: {len(season['rounds'])} rounds, "
          f"{sum(1 for leg in legs if leg['text'])} picks. Graded by human: {counts['human']}, "
          f"by my review: {counts['review']}, by agent: {counts['agent']} "
          f"({waiting} of those waiting for review).")

    if show_details:
        print(f"\nImport warnings ({len(parsed['warnings'])}):")
        for warning in parsed["warnings"]:
            print("  -", warning)
        print(f"\nProfanity filter flagged {len(flagged)} leg(s):")
        for item in flagged:
            how = "override" if item["override"] else "auto-masked"
            print(f"  - {item['leg_id']}: {item['raw_text']!r} -> {item['shown_as']!r} ({how})")


def cmd_import_sheet(args):
    if config.SHEET_ID and not args.no_download:
        print("Downloading the Google Sheet...")
        sheet.download_sheet()
    build_site(show_details=True)


def cmd_build(args):
    build_site()


def week_number(text):
    """A week number, or "last" for the most recent week whose games are all final."""
    if text != "last":
        return int(text)
    week = sources.latest_final_week()
    if week is None:
        sys.exit("No finished week found yet.")
    print(f"Most recent finished week: {week}")
    return week


def cmd_recap(args):
    """Draft a group-chat message for one week into recaps/. Nothing is sent."""
    week = week_number(args.week)
    build_site()
    season = json.loads(config.SEASON_JSON.read_text(encoding="utf-8"))
    text = recap.build_recap(season, week, grading.lowest_scorer(week))
    config.RECAP_DIR.mkdir(exist_ok=True)
    path = config.RECAP_DIR / f"week-{week:02d}.txt"
    path.write_text(text, encoding="utf-8")
    print(f"\n{text}\nSaved to {path.relative_to(config.ROOT)}. Copy it into the group chat yourself.")


def cmd_grade(args):
    args.week = week_number(args.week)
    if config.SHEET_ID and args.download:
        sheet.download_sheet()
    grading.grade_week(args.week, include_graded=args.include_graded, fresh=args.fresh)
    print()
    build_site()
    if args.push:
        print()
        push_grades(args.week)


def cmd_review(args):
    grading.review_week(args.week)


def parse_weeks(text):
    """'1-13' -> [1, ..., 13]. '7' -> [7]."""
    first, _, last = text.partition("-")
    return list(range(int(first), int(last or first) + 1))


def cmd_backtest(args):
    report = backtest.run_backtest(parse_weeks(args.weeks), fresh=args.fresh)
    backtest.print_report(report)
    print()
    build_site()


def fresh_sheet():
    """Download the live sheet (so plans are made against today's contents) and parse it."""
    if config.SHEET_ID:
        sheet.download_sheet()
    return sheet.parse_sheet()


def cmd_sheet_overhaul(args):
    """One-time upgrade of the Google Sheet: P/V in the Result dropdown and in the formulas."""
    parsed = fresh_sheet()
    workbook = openpyxl.load_workbook(config.RAW_SHEET, data_only=False)
    changes, dropdowns = sheet_write.plan_overhaul(
        parsed, lambda sheet_name, cell: workbook[sheet_name][cell].value)
    if not changes:
        print("Formulas and labels are already up to date.")
    print(f"Planned changes ({len(changes)}):")
    sheet_write.print_plan(changes, dropdowns)
    if args.dry_run:
        print("\nDry run: nothing written.")
    elif sheet_write.confirm(len(changes) + len(dropdowns)):
        sheet_write.apply_changes(changes, dropdowns)
    else:
        print("Nothing written.")


def push_grades(week, dry_run=False):
    """Write the week's grades into the sheet's blank Result cells, after showing the plan."""
    parsed = fresh_sheet()
    changes, pushed, waiting = sheet_write.plan_grade_push(
        parsed, grading.load_json(config.VERDICTS), grading.load_json(config.OVERRIDES), week)
    print(f"Week {week}: {len(changes)} blank result(s) to fill in:")
    sheet_write.print_plan(changes)
    for line in waiting:
        print("  left blank:", line)
    if not changes:
        print("Nothing to write.")
    elif dry_run:
        print("\nDry run: nothing written.")
    elif sheet_write.confirm(len(changes)):
        sheet_write.apply_changes(changes)
        record = grading.load_json(config.PUSHED_GRADES)
        record.update(pushed)
        grading.save_json(config.PUSHED_GRADES, dict(sorted(record.items())))
        sheet.download_sheet()  # pull the sheet back so the site matches it
        build_site()
    else:
        print("Nothing written.")


def cmd_push_grades(args):
    push_grades(week_number(args.week), dry_run=args.dry_run)


def cmd_fix_results(args):
    """Apply the hand-reviewed result corrections in data/result_corrections.json to the sheet."""
    parsed = fresh_sheet()
    corrections = grading.load_json(config.RESULT_CORRECTIONS)
    changes, problems = sheet_write.plan_result_fixes(parsed, corrections)
    for problem in problems:
        print("  skipped:", problem)
    print(f"{len(corrections)} reviewed correction(s) on file, {len(changes)} still to apply:")
    sheet_write.print_plan(changes)

    # Backtest disagreements that nobody has ruled on are listed, never written.
    report = grading.load_json(config.REPORT_CARD_JSON)
    open_items = [row for row in report.get("disagreements", []) if row["leg_id"] not in corrections]
    if open_items:
        print("\nNot included (no reviewed correction on file):")
        for row in open_items:
            print(f"  {row['leg_id']}: {row['text']!r} sheet={row['sheet']} agent={row['agent']}")

    if not changes:
        print("\nNothing to change.")
    elif args.dry_run:
        print("\nDry run: nothing written.")
    elif sheet_write.confirm(len(changes)):
        sheet_write.apply_changes(changes)
        print("Now run `python -m commish import-sheet` to pull the updated sheet.")
    else:
        print("Nothing written.")


def cmd_pull_slips(args):
    """Copy bet-slip screenshots from the Google Drive folder into data/raw/slips/."""
    downloaded, skipped, ignored = drive.pull_slips()
    print(f"Downloaded {len(downloaded)}, already had {len(skipped)}, ignored {len(ignored)}.")
    for name in downloaded:
        print("  new:", name)
    for name in ignored:
        print("  ignored (not named like Week5_P1.png):", name)
    found = slips.find_slips()
    print(f"\n{sum(len(paths) for paths in found.values())} screenshot(s) on disk covering "
          f"{len(found)} parlay(s): " + ", ".join(f"week {w}" + (f".{r}" if r > 1 else "") for w, r in sorted(found)))


def cmd_read_slips(args):
    """Read bet-slip screenshots and write the exact lines into the sheet's pick text."""
    found = slips.find_slips()
    if args.week:
        found = {key: paths for key, paths in found.items() if key[0] == args.week}
    if not found:
        sys.exit(f"No screenshots found in {config.SLIPS_DIR}. Run pull-slips, or name files like Week5_P1.png.")
    parsed = fresh_sheet()
    rounds = {(rnd["week"], rnd["round_number"]): rnd for rnd in parsed["rounds"]}

    all_changes = []
    for key, paths in sorted(found.items()):
        if key not in rounds:
            print(f"Week {key[0]} round {key[1]}: no such round in the sheet, skipped.")
            continue
        rnd = rounds[key]
        print(f"\n{rnd['round_label']}: reading {len(paths)} screenshot(s)...")
        try:
            reading = slips.read_slip(paths, rnd, fresh=args.fresh)
        except (ValueError, anthropic.APIError) as error:
            # One bad screenshot should not throw away the other weeks.
            print(f"  could not read this slip, skipped: {error}")
            continue
        changes, skipped = slips.plan_round(rnd, reading)
        sheet_write.print_plan(changes)
        for member, reason in skipped:
            print(f"  left alone: {member}: {reason}")
        all_changes += changes

    if not all_changes:
        print("\nNothing to change.")
    elif args.dry_run:
        print("\nDry run: nothing written.")
    elif sheet_write.confirm(len(all_changes)):
        sheet_write.apply_changes(all_changes)
        print("Now run `python -m commish import-sheet` to pull the updated sheet.")
    else:
        print("Nothing written.")


def main():
    # Windows terminals default to an encoding that cannot print emoji.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="commish", description="LeParlay Commish")
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("import-sheet", help="read the sheet (downloading it if SHEET_ID is set) and rebuild the site data")
    p.add_argument("--no-download", action="store_true", help="use the local xlsx even if SHEET_ID is set")
    p.set_defaults(func=cmd_import_sheet)

    p = commands.add_parser("build", help="rebuild site/data from the sheet, verdicts and overrides")
    p.set_defaults(func=cmd_build)

    p = commands.add_parser("grade", help="run the agent on a week's ungraded legs")
    p.add_argument("--week", required=True, help='a week number, or "last" for the latest finished week')
    p.add_argument("--download", action="store_true", help="download the Google Sheet first")
    p.add_argument("--push", action="store_true",
                   help="then write the grades into the sheet's blank Result cells (asks first)")
    p.add_argument("--include-graded", action="store_true",
                   help="also grade legs a human already graded (the human result still wins)")
    p.add_argument("--fresh", action="store_true", help="ignore cached verdicts and ask the model again")
    p.set_defaults(func=cmd_grade)

    p = commands.add_parser("review", help="decide the legs the agent queued for review")
    p.add_argument("--week", type=int, required=True)
    p.set_defaults(func=cmd_review)

    p = commands.add_parser("recap", help="draft a group-chat recap for a week into recaps/")
    p.add_argument("--week", required=True, help='a week number, or "last"')
    p.set_defaults(func=cmd_recap)

    p = commands.add_parser("backtest", help="grade human-graded legs and compare with the sheet")
    p.add_argument("--weeks", default="1-13", help="a range like 1-13, or one week")
    p.add_argument("--fresh", action="store_true", help="ignore cached verdicts and ask the model again")
    p.set_defaults(func=cmd_backtest)

    p = commands.add_parser("sheet-overhaul", help="one-time: add P/V to the Google Sheet's dropdown and formulas")
    p.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    p.set_defaults(func=cmd_sheet_overhaul)

    p = commands.add_parser("push-grades", help="write a week's grades into the sheet's blank Result cells")
    p.add_argument("--week", required=True, help='a week number, or "last"')
    p.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    p.set_defaults(func=cmd_push_grades)

    p = commands.add_parser("fix-results", help="apply my reviewed result corrections to the Google Sheet")
    p.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    p.set_defaults(func=cmd_fix_results)

    p = commands.add_parser("pull-slips", help="download bet-slip screenshots from the Google Drive folder")
    p.set_defaults(func=cmd_pull_slips)

    p = commands.add_parser("read-slips", help="read bet-slip screenshots and write exact lines into the sheet")
    p.add_argument("--week", type=int, help="only this week")
    p.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    p.add_argument("--fresh", action="store_true", help="ignore cached readings and ask the model again")
    p.set_defaults(func=cmd_read_slips)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
