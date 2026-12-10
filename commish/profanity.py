"""Keeps crude pick text off the public page.

Two layers:
1. data/display_overrides.json maps a leg id to hand-written clean text.
2. Anything still containing a word from CRUDE_WORDS gets that word starred out.
"""
import json
import re

from . import config

# Small on purpose: these are the words that actually show up in group chats.
CRUDE_WORDS = [
    "fuck", "fucking", "fucked", "shit", "bitch", "penis", "dick", "cock",
    "pussy", "cunt", "ass", "asshole", "bastard", "slut", "whore", "retard",
    "fag", "nigga",
]

# \b makes "ass" match as a whole word only, so "pass" and "Cassius" are safe.
_PATTERN = re.compile(r"\b(" + "|".join(CRUDE_WORDS) + r")\b", re.IGNORECASE)


def find_crude(text):
    """Return the crude words found in text (lowercased), in order."""
    return [m.group(1).lower() for m in _PATTERN.finditer(text or "")]


def mask(text):
    """Star out crude words, keeping the first letter: 'fuck' -> 'f***'."""
    return _PATTERN.sub(lambda m: m.group(1)[0] + "*" * (len(m.group(1)) - 1), text)


def load_overrides():
    if not config.DISPLAY_OVERRIDES.exists():
        return {}
    return json.loads(config.DISPLAY_OVERRIDES.read_text(encoding="utf-8"))


def clean_for_display(leg_id, raw_text, overrides):
    """Return (public text, list of flagged words). An override wins over masking."""
    flagged = find_crude(raw_text)
    if leg_id in overrides:
        # The override itself still goes through the mask, as a safety net.
        return mask(overrides[leg_id]), flagged
    return mask(raw_text), flagged
