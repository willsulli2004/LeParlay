"""Command line entry point: python -m commish <command>"""
import argparse
import json
import sys

from . import config, profanity, sheet


def cmd_import_sheet(args):
    """xlsx -> site/data/season.json. Safe to re-run: it rebuilds the file from scratch."""
    if config.SHEET_ID and not args.no_download:
        print("Downloading the Google Sheet...")
        sheet.download_sheet()
    if not config.RAW_SHEET.exists():
        sys.exit(f"No sheet found at {config.RAW_SHEET}. Set SHEET_ID in .env or put the file there.")

    parsed = sheet.parse_sheet()
    season, flagged = sheet.public_season(parsed, profanity.load_overrides())

    config.SITE_DATA.mkdir(parents=True, exist_ok=True)
    config.SEASON_JSON.write_text(json.dumps(season, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")

    legs = [leg for rnd in season["rounds"] for leg in rnd["legs"]]
    print(f"Wrote {config.SEASON_JSON.relative_to(config.ROOT)}: "
          f"{len(season['rounds'])} rounds, "
          f"{sum(1 for leg in legs if leg['text'])} picks, "
          f"{sum(1 for leg in legs if leg['result'])} graded.")

    print(f"\nImport warnings ({len(parsed['warnings'])}):")
    for warning in parsed["warnings"]:
        print("  -", warning)

    print(f"\nProfanity filter flagged {len(flagged)} leg(s):")
    for item in flagged:
        how = "override" if item["override"] else "auto-masked"
        print(f"  - {item['leg_id']}: {item['raw_text']!r} -> {item['shown_as']!r} ({how})")


def main():
    # Windows terminals default to an encoding that cannot print emoji.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(prog="commish", description="LeParlay Commish")
    commands = parser.add_subparsers(dest="command", required=True)

    import_parser = commands.add_parser("import-sheet", help="xlsx -> site/data/season.json")
    import_parser.add_argument("--no-download", action="store_true",
                               help="use the local xlsx even if SHEET_ID is set")
    import_parser.set_defaults(func=cmd_import_sheet)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
