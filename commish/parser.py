"""Finds the betting line inside a pick's free text. No AI involved.

This is the gate in front of the agent: if no line can be found, the leg is
marked NEEDS_REVIEW ("no line recorded") and the model is never asked to guess.

Forms handled: o56.5 / over 56.5 / u52.5 / under 52.5 / 117+ / -3.5 / +10.5 /
ML / anytime TD / TD.
"""
import re

NUMBER = r"\d+(?:\.\d+)?"
TD_WORD = re.compile(r"\b(tds?|tudd(?:y|ies)|touchdowns?)\b", re.IGNORECASE)
MONEYLINE = re.compile(r"\b(ml|money\s?line)\b", re.IGNORECASE)
THRESHOLD = re.compile(rf"({NUMBER})\s*\+(?!\d)")              # "117+"
HALF = re.compile(r"(\d+)\s+1/2")                              # "-10 1/2"
SPREAD = re.compile(rf"(?<!\d)([+-]{NUMBER})")                 # "-3.5", "+10.5", "Cinci-7"
OVER = re.compile(r"\b(over|o)(?![a-z])", re.IGNORECASE)       # "over", "o 190", "o56.5"
UNDER = re.compile(r"\b(under|u)(?![a-z])", re.IGNORECASE)
ANY_NUMBER = re.compile(NUMBER)


def parse_line(text):
    """Return {"kind", "line"} or None when the text has no usable line.

    kind is one of: threshold, over, under, spread, moneyline, anytime_td, unclear.
    "117+" becomes an over at 116.5, so reaching exactly 117 wins.
    "unclear" means a number is there but not what to do with it: the agent
    decides, and it is expected to send real doubt to review.
    """
    if not text or not text.strip():
        return None
    text = HALF.sub(lambda m: f"{m.group(1)}.5", text)  # "10 1/2" -> "10.5"

    threshold = THRESHOLD.search(text)
    if threshold:
        number = float(threshold.group(1))
        if not number.is_integer():
            # "90.5+" is already a half-point line: it means over 90.5, not 90 or more.
            return {"kind": "over", "line": number}
        return {"kind": "threshold", "line": number - 0.5}

    number = ANY_NUMBER.search(text)
    if number and OVER.search(text):
        return {"kind": "over", "line": float(number.group())}
    if number and UNDER.search(text):
        return {"kind": "under", "line": float(number.group())}

    spread = SPREAD.search(text)
    if spread:
        return {"kind": "spread", "line": float(spread.group(1))}

    if MONEYLINE.search(text):
        return {"kind": "moneyline", "line": 0.0}

    if number:
        return {"kind": "unclear", "line": float(number.group())}

    if TD_WORD.search(text):
        # A bare "TD" pick means the player scores at least one.
        return {"kind": "anytime_td", "line": 0.5}

    return None
