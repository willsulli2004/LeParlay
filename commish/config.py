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

SEASON = int(os.getenv("SEASON") or 2026)
BUY_IN = 10  # dollars per parlay, same as the sheet's "Buy-in per week"
LEGS_PER_ROUND = 10

# Optional: the Google Sheet's id (the long string in its URL). When set,
# import-sheet downloads a fresh copy first, so nothing is downloaded by hand.
SHEET_ID = os.getenv("SHEET_ID") or ""
