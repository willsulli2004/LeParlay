"""The line parser decides which legs the agent is even allowed to grade."""
import pytest

from commish.parser import parse_line
from commish.resolve import normalize, resolve_team


@pytest.mark.parametrize("text, kind, line", [
    ("Nabers o56.5 rec yds", "over", 56.5),
    ("Nabers receiving over 56.5", "over", 56.5),
    ("Bryce Young o 190 passing yards ", "over", 190),
    ("Maye 1.5 passing td over", "over", 1.5),
    ("Herbert over 2 tds ", "over", 2),
    ("Bengals/Falcons under 52.5", "under", 52.5),
    ("Bengals Falcons u52.5", "under", 52.5),
    ("Bijan 117+ all purpose", "threshold", 116.5),
    ("K9 20+ receiving yards", "threshold", 19.5),
    ("Josh Cameron over 75+ receiving yards", "threshold", 74.5),
    ("Derrick Henry 90.5+ rush+rec yds", "over", 90.5),   # a half-point "+" is an over
    ("Christian McCaffrey o107.5 rush+rec yds", "over", 107.5),
    ("Bijan Robinson 125+ rush+rec yds", "threshold", 124.5),
    ("Vikings -3.5", "spread", -3.5),
    ("Giants +10.5", "spread", 10.5),
    ("Vikings -10 1/2", "spread", -10.5),
    ("Cinci-7", "spread", -7),
    ("Colts +3.5 Alt line ", "spread", 3.5),
    ("Raiders ML", "moneyline", 0),
    ("Pats moneyline", "moneyline", 0),
    ("Gibbs anytime td", "anytime_td", 0.5),
    ("Ceedee Lamb TD", "anytime_td", 0.5),
    ("Bijan tuddy", "anytime_td", 0.5),
    ("Mendoza 1 passing TD ", "unclear", 1),
])
def test_lines_are_found(text, kind, line):
    assert parse_line(text) == {"kind": kind, "line": line}


@pytest.mark.parametrize("text", [
    "Nabers over", "Devonta Smith over", "Vikings to cover", "Texans",
    "Josh Allen rushing over", "jt over", "Henny yards ", "Cam ward over🤨", "", None,
])
def test_no_line_means_none(text):
    # These must go to review as "no line recorded", never to a guess.
    assert parse_line(text) is None


def test_hyphenated_names_are_not_spreads():
    assert parse_line("Smith-Njigba TD") == {"kind": "anytime_td", "line": 0.5}


def test_team_names():
    assert normalize("Smith-Njigba") == "smithnjigba"
    assert resolve_team("Pats")[0] == {"team": "NE", "name": "New England Patriots", "confidence": 1.0}
    assert resolve_team("Cinci")[0]["team"] == "CIN"
    assert resolve_team("Tampa Bay")[0]["team"] == "TB"
    assert resolve_team("Houston")[0]["team"] == "HOU"
    # Two New York teams: both come back, neither is certain.
    assert {c["team"] for c in resolve_team("New York")} == {"NYG", "NYJ"}
    assert all(c["confidence"] < 0.75 for c in resolve_team("New York"))
