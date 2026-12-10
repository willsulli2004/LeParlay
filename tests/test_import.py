"""Tests for the sheet importer, leaderboard and profanity filter.

Most tests build a tiny fake workbook, so they run without the private sheet.
The last one compares against the real sheet and is skipped when it is absent.
"""
import openpyxl
import pytest

from commish import config, profanity, sheet
from commish.leaderboard import build_leaderboard, round_status

MEMBERS = ["Billy", "Avery", "Quilan", "Devon", "Brando", "Ethan", "Neil", "Nico", "Will", "Aiden"]


def make_workbook(tmp_path, rounds):
    """rounds: list of (label, paid_by, odds, [(pick, result, comment) x10])."""
    workbook = openpyxl.Workbook()
    members = workbook.active
    members.title = "Members"
    members["A1"] = "League Members"
    for i, name in enumerate(MEMBERS):
        members.cell(row=i + 2, column=1, value=name)
    picks = workbook.create_sheet("Picks")
    row = 4
    for label, paid_by, odds, legs in rounds:
        picks.cell(row=row, column=1, value=label)
        picks.cell(row=row, column=2, value="Paid by:")
        picks.cell(row=row, column=3, value=paid_by)
        picks.cell(row=row + 1, column=1, value="Member")
        picks.cell(row=row + 1, column=4, value=odds)
        for i, (pick, result, comment) in enumerate(legs):
            picks.cell(row=row + 2 + i, column=1, value=f"=Members!$A${i + 2}")
            picks.cell(row=row + 2 + i, column=2, value=pick)
            picks.cell(row=row + 2 + i, column=3, value=result)
            picks.cell(row=row + 2 + i, column=4, value=comment)
        row += 13
    path = tmp_path / "test.xlsx"
    workbook.save(path)
    return path


def legs(results, pick="Bears ML", comment=None):
    # "-" means a completely blank row; any other character is typed in as the result.
    return [(None, None, comment) if r == "-" else (pick, r, comment) for r in results]


def test_round_labels():
    assert sheet.parse_round_label("Week 1") == (1, 1)
    assert sheet.parse_round_label("Week 5 Pt2") == (5, 2)
    assert sheet.parse_round_label("Week 12.2") == (12, 2)
    assert sheet.parse_round_label("Member") is None


def test_round_status():
    def status(results):
        return round_status([{"result": r} for r in results])
    assert status(["W"] * 10) == "HIT"
    assert status(["W"] * 9 + ["L"]) == "MISS"
    assert status(["W"] * 9 + [None]) == "PENDING"  # blank is not a loss
    assert status([None] * 10) == "PENDING"


def test_members_come_from_row_number_and_comments_are_dropped(tmp_path):
    path = make_workbook(tmp_path, [
        ("Week 1", "Will", 43166, legs("WWWWWWWWWL", comment="SECRET TRASH TALK")),
        ("Week 5 Pt2", "Billy", None, legs("W?-WWWWWWW")),
    ])
    parsed = sheet.parse_sheet(path)
    first, second = parsed["rounds"]

    assert [leg["member"] for leg in first["legs"]] == MEMBERS
    assert first["round_id"] == "2026-w01-r1" and first["odds"] == 43166
    assert first["legs"][9]["leg_id"] == "2026-w01-r1-aiden"
    assert first["status"] == "MISS"
    assert "SECRET" not in repr(parsed)

    assert (second["week"], second["round_number"]) == (5, 2)
    assert second["legs"][1]["result"] is None  # "?" is not W or L
    assert second["legs"][2]["raw_text"] is None
    assert second["status"] == "PENDING"
    assert any("not W, L, P or V" in w for w in parsed["warnings"])


def test_decimal_odds_are_kept_and_warned(tmp_path):
    parsed = sheet.parse_sheet(make_workbook(tmp_path, [("Week 3", "Aiden", 10185.1, legs("L" * 10))]))
    assert parsed["rounds"][0]["odds"] == 10185.1
    assert any("10185.1" in w for w in parsed["warnings"])


def test_leaderboard_rank_and_payments():
    def rnd(paid_by, results):
        return {"paid_by": paid_by,
                "legs": [{"member": m, "result": r} for m, r in zip("ABC", results)]}
    rounds = [rnd("A", "WWW"), rnd("A", "WLW"), rnd("C", ["W", None, "L"])]
    board = {row["member"]: row for row in build_leaderboard(list("ABC"), rounds, 10)}
    # A: 3-0. B: 1-1 (50%). C: 2-1.
    assert [board[m]["rank"] for m in "ABC"] == [1, 3, 2]
    assert board["A"]["times_paid"] == 2 and board["A"]["dollars_paid"] == 20
    assert board["B"]["graded"] == 2 and board["B"]["win_pct"] == 0.5


def test_leaderboard_ties_share_a_rank():
    rounds = [{"paid_by": None, "legs": [{"member": m, "result": "W"} for m in "AB"]
               + [{"member": "C", "result": "L"}]}]
    board = build_leaderboard(list("ABC"), rounds, 10)
    assert [(row["member"], row["rank"]) for row in board] == [("A", 1), ("B", 1), ("C", 3)]


def test_profanity_filter():
    assert profanity.find_crude("Baker over pass yards") == []  # "ass" inside "pass" is fine
    assert profanity.mask("Wilson(fuck you)TD") == "Wilson(f*** you)TD"
    text, words = profanity.clean_for_display("x", "Michael Penis TD", {"x": "Michael Penix TD"})
    assert text == "Michael Penix TD" and words == ["penis"]


def test_public_season_has_no_raw_or_crude_text(tmp_path):
    path = make_workbook(tmp_path, [("Week 1", "Will", None, legs("W" * 10, pick="shit pick", comment="hidden"))])
    season, flagged = sheet.public_season(sheet.parse_sheet(path), {})
    dumped = repr(season)
    assert "shit" not in dumped and "hidden" not in dumped and "raw_text" not in dumped
    assert len(flagged) == 10
    assert season["rounds"][0]["legs"][0]["graded_by"] == "human"
    assert season["summary"] == {"parlays_hit": 1, "parlays_missed": 0, "rounds_paid": 1, "total_spent": 10}


@pytest.mark.skipif(not config.RAW_SHEET.exists(), reason="private sheet not present")
def test_leaderboard_matches_the_real_sheet():
    """Our numbers must equal the values Google Sheets itself calculated."""
    ours = build_leaderboard(*(lambda p: (p["members"], p["rounds"]))(sheet.parse_sheet()), config.BUY_IN)
    ours = {row["member"]: row for row in ours}
    cached = openpyxl.load_workbook(config.RAW_SHEET, data_only=True)["Leaderboard"]
    for rank, member, correct, wrong, graded, win_pct, times_paid, dollars in cached.iter_rows(
            min_row=4, max_row=13, values_only=True):
        row = ours[member]
        assert (row["rank"], row["correct"], row["wrong"], row["graded"]) == (rank, correct, wrong, graded)
        assert row["win_pct"] == pytest.approx(win_pct)
        assert (row["times_paid"], row["dollars_paid"]) == (times_paid, dollars)
