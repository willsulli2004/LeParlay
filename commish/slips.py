"""read-slips: Claude reads bet-slip screenshots and proposes exact pick text.

Screenshots live in data/raw/slips/ (gitignored, never committed). A slip
usually needs two screenshots, so the names are:
  Week5_P1.png  Week5_P2.png      the week's first parlay, parts 1 and 2
  Week5.2_P1.png Week5.2_P2.png   the week's second parlay
`pull-slips` copies them there from a Google Drive folder.

For each round the model is shown the screenshot(s) and the 10 picks as
written in the sheet. It answers with corrected text per member (real player
name + exact line) and the parlay odds. Low-confidence rows are listed but
never written. The writing itself is done by sheet_write.py after I say yes.
"""
import base64
import hashlib
import json
import re
from pathlib import Path

import anthropic

from . import cache, config, parser
from .sheet_write import change

# "Week5_P1", "Week 12.2_P2", "week5": week, optional ".round", optional "_P<part>".
SLIP_NAME = re.compile(r"^week[ _-]?0*(\d+)(?:\.(\d+))?(?:[ _-]?p(?:art)?[ _-]?(\d+))?$", re.IGNORECASE)
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}

SLIP_PROMPT = """These screenshots, in order, are parts of one parlay bet slip from a sportsbook (a long slip is split across screenshots, and a leg may appear in both where they overlap). Below is how each \
league member wrote their leg in our spreadsheet, casually and often without the line.

Match each slip leg to the member whose pick it is, and rewrite that pick so it names the player or \
team in full and states the exact line from the slip. Use these forms only:
  "Malik Nabers o56.5 rec yds"   "Josh Allen u1.5 pass TDs"   "Bijan Robinson 117+ rush+rec yds"
  "Vikings -3.5"   "Giants +10.5"   "Bears ML"   "Bengals/Falcons u52.5"   "Derrick Henry anytime TD"

  "Jake Elliott o1.5 XPM" (kicker extra points)
Write "N+" only when the slip itself shows a whole number with a plus ("50+"). A half-point line \
is always "o" or "u" ("o90.5"), never "90.5+".

Rules:
- Only use what is visible on the slip. If a member's leg is not on the slip, or you cannot tell \
which slip leg is theirs, set corrected_text to null and explain in note.
- If the sheet text is already exact, return it unchanged.
- confidence is your honest probability that the match and the line are both right.
- odds: the whole parlay's American odds as a number (+43166 -> 43166), or null if not shown.
Finish by calling submit_slip."""

SUBMIT_SLIP = {
    "name": "submit_slip",
    "description": "Report the corrected picks read from the bet slip.",
    "input_schema": {
        "type": "object",
        "properties": {
            "odds": {"type": ["number", "null"]},
            "legs": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "member": {"type": "string"},
                    "corrected_text": {"type": ["string", "null"]},
                    "confidence": {"type": "number"},
                    "note": {"type": "string"},
                },
                "required": ["member", "corrected_text", "confidence", "note"],
            }},
        },
        "required": ["odds", "legs"],
    },
}


def safe_name(file_name):
    """Just the last part of a file name, so it can only land inside the slips folder."""
    return Path(str(file_name).replace("\\", "/")).name


def slip_key(file_name):
    """'Week5.2_P1.png' -> (5, 2, 1) = week, round, part. Not a slip image -> None."""
    path = Path(safe_name(file_name))
    match = SLIP_NAME.match(path.stem.strip())
    if not match or path.suffix.lower() not in MEDIA_TYPES:
        return None
    return int(match.group(1)), int(match.group(2) or 1), int(match.group(3) or 1)


def find_slips(folder=None):
    """{(week, round_number): [image paths in part order]} from the file names."""
    folder = folder or config.SLIPS_DIR
    found = {}
    if not folder.exists():
        return found
    keyed = [(slip_key(path.name), path) for path in folder.iterdir()]
    for key, path in sorted((key, path) for key, path in keyed if key):
        found.setdefault(key[:2], []).append(path)
    return found


def image_type(data):
    """Work out the real image format from the file's first bytes.

    The file name cannot be trusted: phones save JPEGs with a .PNG name, and
    the API rejects an image whose declared type does not match its contents.
    """
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def read_slip(image_paths, rnd, client=None, fresh=False):
    """Ask the model to read one round's screenshots. Returns the submit_slip input."""
    content, fingerprint = [], hashlib.sha1()
    for path in image_paths:
        data = path.read_bytes()
        media_type = image_type(data)
        if media_type is None:
            raise ValueError(f"{path.name} is not a PNG, JPEG or WebP image")
        fingerprint.update(data)
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": media_type,
            "data": base64.standard_b64encode(data).decode("ascii")}})
    picks = "\n".join(f"- {leg['member']}: {leg['raw_text'] or '(blank)'}" for leg in rnd["legs"])
    content.append({"type": "text", "text": f"{rnd['round_label']} picks in the sheet:\n{picks}"})

    # Same screenshots + same picks + same prompt = same answer, with no second API call.
    key = json.dumps([config.MODEL, SLIP_PROMPT, fingerprint.hexdigest(), picks])
    cached = None if fresh else cache.load("slips", key)
    if cached:
        return cached
    client = client or anthropic.Anthropic()

    response = client.messages.create(
        model=config.MODEL, max_tokens=8000, system=SLIP_PROMPT, tools=[SUBMIT_SLIP],
        output_config={"effort": "medium"}, messages=[{"role": "user", "content": content}])
    for block in response.content:
        if block.type == "tool_use" and block.name == "submit_slip":
            cache.save("slips", key, dict(block.input))
            return dict(block.input)
    return {"odds": None, "legs": []}  # the model did not answer in the required form


def plan_round(rnd, slip):
    """Turn one round's slip reading into sheet changes.

    Returns (changes, skipped). skipped is a list of (member, reason) that I
    should look at by hand. Pure function: unit tested without any API.
    """
    changes, skipped = [], []
    legs = {leg["member"]: leg for leg in rnd["legs"]}
    for item in slip.get("legs", []):
        leg = legs.get(item.get("member"))
        if leg is None:
            skipped.append((item.get("member"), "not a member of this round"))
            continue
        new = (item.get("corrected_text") or "").strip()
        old = (leg["raw_text"] or "").strip()
        if not new:
            skipped.append((leg["member"], item.get("note") or "not found on the slip"))
        elif item.get("confidence", 0) < config.CONFIDENCE_THRESHOLD:
            skipped.append((leg["member"], f"low confidence ({item['confidence']:.2f}) for {new!r}: {item.get('note', '')}"))
        elif new[0] in "=+-@":
            # Google Sheets runs a cell that starts with one of these as a formula.
            # Text read off an image must never be able to become one.
            skipped.append((leg["member"], f"proposed text {new!r} starts like a spreadsheet formula, refused"))
        elif parser.parse_line(new) is None:
            skipped.append((leg["member"], f"proposed text {new!r} still has no line the parser can read"))
        elif new != old:
            why = f"{rnd['round_label']} {leg['member']}: line from slip"
            old_line, new_line = parser.parse_line(old), parser.parse_line(new)
            if old_line and old_line["line"] != new_line["line"] and old_line["kind"] != "unclear":
                # The sheet already had a line and the slip disagrees. Worth a second look,
                # because the W/L in the sheet was decided on the real bet.
                why += f"  ** LINE DIFFERS from sheet: {old_line['line']:g} -> {new_line['line']:g} **"
            changes.append(change("Picks", f"B{leg['row']}", leg["raw_text"], new, why))

    odds = slip.get("odds")
    if odds is not None and rnd["odds"] is None:  # never replace odds that are already recorded
        if float(odds).is_integer():
            odds = int(odds)
        changes.append(change("Picks", f"D{rnd['row'] + 1}", None, odds,
                              f"{rnd['round_label']}: parlay odds from slip"))
    return changes, skipped
