"""Paths and settings in one place. Secrets come from .env, never from code."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Private input (gitignored)
RAW_SHEET = ROOT / "data" / "raw" / "LeParlay.xlsx"
CACHE_DIR = ROOT / "cache"

# Committed, hand-editable data
DISPLAY_OVERRIDES = ROOT / "data" / "display_overrides.json"

# Public output read by the dashboard
SITE_DATA = ROOT / "site" / "data"
SEASON_JSON = SITE_DATA / "season.json"
REPORT_CARD_JSON = SITE_DATA / "report_card.json"
RECAP_DIR = ROOT / "recaps"  # drafted group-chat messages (gitignored)

SEASON = int(os.getenv("SEASON") or 2026)
BUY_IN = 10  # dollars per parlay, same as the sheet's "Buy-in per week"
LEGS_PER_ROUND = 10

# Optional: the Google Sheet's id (the long string in its URL). When set,
# import-sheet downloads a fresh copy first, so nothing is downloaded by hand.
SHEET_ID = os.getenv("SHEET_ID") or ""
if "/d/" in SHEET_ID:
    # The whole URL was pasted: keep just the id between /d/ and the next slash.
    SHEET_ID = SHEET_ID.split("/d/")[1].split("/")[0]

# --- Writing to the Google Sheet (see docs/SHEET_WRITE_SETUP.md) ---
# Service-account key file. It is a secret: gitignored, never committed.
GOOGLE_KEY_FILE = ROOT / (os.getenv("GOOGLE_KEY_FILE") or "google-service-account.json")
SLIPS_DIR = ROOT / "data" / "raw" / "slips"  # bet-slip screenshots, private
# Google Drive folder holding the screenshots: its id, or the whole folder URL.
DRIVE_SLIPS_FOLDER = (os.getenv("DRIVE_SLIPS_FOLDER") or "").split("?")[0].rstrip("/").split("/")[-1]

# --- Agent settings ---
SLEEPER_LEAGUE_ID = os.getenv("SLEEPER_LEAGUE_ID") or ""
MODEL = os.getenv("COMMISH_MODEL") or "claude-sonnet-5-5"
# Verdicts the agent is less sure of than this go to human review.
CONFIDENCE_THRESHOLD = 0.75
MAX_AGENT_TURNS = 10  # safety stop for the tool-use loop

# Committed, hand-editable data used by the agent
MEMBERS_JSON = ROOT / "data" / "members.json"      # Sleeper roster id -> member
ALIASES = ROOT / "data" / "aliases.json"           # nickname -> player
VERDICTS = ROOT / "data" / "verdicts.json"         # what the agent decided
# Results that push-grades wrote into the sheet, so the page can still say who graded them.
PUSHED_GRADES = ROOT / "data" / "pushed_grades.json"
# Result corrections I have checked by hand; the only source fix-results writes from.
RESULT_CORRECTIONS = ROOT / "data" / "result_corrections.json"
BACKTEST_NOTES = ROOT / "data" / "backtest_notes.json"  # my hand-written check of each disagreement
OVERRIDES = ROOT / "data" / "overrides.json"       # my review decisions (beat the agent)
WEEK_RESULTS = ROOT / "data" / "week_results.json" # lowest fantasy scorer per week
