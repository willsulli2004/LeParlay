"""Tests for payout maths, season stats and the recap text."""
import pytest

from commish import recap, stats
from commish.payouts import payout


@pytest.mark.parametrize("odds, expected", [
    (43166, 4326.60),      # the example from the brief
    (100, 20.00),
    (-200, 15.00),
    (-110, 19.09),
    (10185.1, 1028.51),    # a non-integer odds value from the sheet
    (None, None),          # no odds recorded -> no number, never an estimate
])
def test_payout_on_a_ten_dollar_stake(odds, expected):
    assert payout(odds) == expected


def test_payout_with_another_stake():
    assert payout(200, stake=25) == 75.00


def leg(member, result, text="Bears ML", agent_type=None):
    item = {"member": member, "result": result, "text": text}
    if agent_type:
        item["agent"] = {"parsed": {"type": agent_type}}
    return item


def make_round(label, week, results, odds=None, status="MISS"):
    members = list("ABCDEFGHIJ")
    return {"round_label": label, "week": week, "odds": odds, "status": status,
            "legs": [leg(m, None if r == "-" else r) for m, r in zip(members, results)]}


ROUNDS = [
    make_round("Week 1", 1, "WWWWWWWWWL", odds=43166),          # J alone sank it
    make_round("Week 2", 2, "LLWWWWWWWW", odds=1000),           # two misses
    make_round("Week 3", 3, "WWWWLWWWWW"),                      # E alone, no odds recorded
    make_round("Week 4", 4, "WWWW--WWWL", odds=500),            # one L but two blanks: not "one leg away"
    make_round("Week 5", 5, "----------", status="PENDING"),
]


def test_sank_the_parlay_and_money_left_on_the_table():
    result = stats.build_stats(ROUNDS, list("ABCDEFGHIJ"), 10)
    assert [(x["round_label"], x["member"], x["cost"]) for x in result["sank"]["one_leg_away"]] == [
        ("Week 1", "J", 4326.60), ("Week 3", "E", None)]
    assert {x["member"]: x["count"] for x in result["sank"]["by_member"] if x["count"]} == {"J": 1, "E": 1}
    pay = result["payouts"]
    assert pay["left_on_table"] == round(4326.60 + 110.00 + 60.00, 2)
    assert (pay["missed_rounds_with_odds"], pay["missed_rounds_without_odds"]) == (3, 1)
    assert pay["biggest_near_miss"] == {"round_label": "Week 1", "losses": 1, "payout": 4326.60}
    assert [r["round_label"] for r in pay["rounds"]] == ["Week 1", "Week 2", "Week 3", "Week 4"]
    # Week 4 has one loss but two ungraded legs, so it can't be the "biggest near-miss".
    only_week_4 = stats.build_stats([ROUNDS[3]], list("ABCDEFGHIJ"), 10)["payouts"]
    assert only_week_4["biggest_near_miss"] is None and only_week_4["left_on_table"] == 60.00
    assert pay["rounds"][2]["payout"] is None  # shown as "odds not recorded"


def test_leg_types():
    assert stats.leg_type(leg("A", "W", "Bears ML")) == "ML"
    assert stats.leg_type(leg("A", "W", "Vikings -3.5")) == "Spread"
    assert stats.leg_type(leg("A", "W", "Bengals/Falcons u52.5")) == "Total"
    assert stats.leg_type(leg("A", "W", "Malik Nabers o56.5 rec yds")) == "Prop"
    assert stats.leg_type(leg("A", "W", "Bijan Robinson anytime TD")) == "TD"
    assert stats.leg_type(leg("A", "W", "Nabers over")) == "Other"
    # The agent's reading wins over the text scan.
    assert stats.leg_type(leg("A", "W", "Herbert over 2 tds", agent_type="player_over_under")) == "Prop"


def test_leg_type_table_counts_push_and_void_as_wins():
    rounds = [{"round_label": "Week 1", "week": 1, "odds": None, "status": "MISS", "legs": [
        leg("A", "W", "Bears ML"), leg("A", "P", "Vikings -3"), leg("A", "L", "Rams -2.5"), leg("A", None, "Jets ML")]}]
    table = stats.build_stats(rounds, ["A"], 10)["leg_types"]
    assert table["by_member"][0]["Spread"] == {"w": 1, "l": 1}
    assert table["overall"]["ML"] == {"w": 1, "l": 0}  # the ungraded leg is not counted


def test_recap_says_who_sank_it_and_who_buys():
    season = {"rounds": ROUNDS, "members": list("ABCDEFGHIJ"),
              "stats": stats.build_stats(ROUNDS, list("ABCDEFGHIJ"), 10),
              "leaderboard": [{"member": "A", "correct": 4, "wrong": 0}]}
    text = recap.build_recap(season, 1, {"lowest_scorer": "C", "points": 71.2, "pays_for_week": 2})
    assert "one leg away. J's Bears ML was the only miss. It would have paid $4,326.60" in text
    assert "C had the low score in fantasy (71.2 pts) and is buying the week 2 parlay." in text
    two_misses = recap.build_recap(season, 2, None)
    assert "dead, 2 legs missed: A (Bears ML), B (Bears ML)." in two_misses
    assert "nobody is on the hook" in two_misses


def test_hot_streaks_stop_at_the_week_asked_for():
    streaks = dict(recap.hot_streaks(ROUNDS, list("ABCDEFGHIJ"), up_to_week=3))
    assert streaks["C"] == 3 and "E" not in streaks and "A" not in streaks
