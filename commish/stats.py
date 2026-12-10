"""Season stats for the dashboard, worked out from the finished rounds.

Input is the public rounds list (the same data the page shows), so every
number here can be checked by hand against the Weeks section.
"""
from . import parser
from .leaderboard import WIN_RESULTS
from .payouts import payout

LEG_TYPES = ["ML", "Spread", "Total", "Prop", "TD", "Other"]
AGENT_TYPE_LABELS = {"moneyline": "ML", "spread": "Spread", "game_total": "Total",
                     "player_over_under": "Prop", "player_td": "TD"}
PARSER_KIND_LABELS = {"moneyline": "ML", "spread": "Spread", "anytime_td": "TD"}


def leg_type(leg):
    """ML / Spread / Total / Prop / TD / Other for one leg.

    The agent's reading of the pick is used when there is one. Otherwise the
    plain text parser decides.
    """
    agent_type = ((leg.get("agent") or {}).get("parsed") or {}).get("type")
    if agent_type in AGENT_TYPE_LABELS:
        return AGENT_TYPE_LABELS[agent_type]
    parsed = parser.parse_line(leg.get("text"))
    if parsed is None or parsed["kind"] == "unclear":
        return "Other"
    if parsed["kind"] in PARSER_KIND_LABELS:
        return PARSER_KIND_LABELS[parsed["kind"]]
    # over / under / threshold: two teams joined by a slash means a game total.
    return "Total" if "/" in leg["text"] else "Prop"


def sole_miss(rnd, legs_per_round=10):
    """The one leg that lost a parlay where every other leg won, or None."""
    losses = [leg for leg in rnd["legs"] if leg["result"] == "L"]
    wins = sum(1 for leg in rnd["legs"] if leg["result"] in WIN_RESULTS)
    if len(losses) == 1 and wins == legs_per_round - 1:
        return losses[0]
    return None


def build_stats(rounds, members, buy_in, legs_per_round=10):
    # --- What it would have paid ---
    paid_rounds = []
    for rnd in rounds:
        if not any(leg["result"] for leg in rnd["legs"]):
            continue  # nothing graded yet
        paid_rounds.append({
            "round_label": rnd["round_label"], "status": rnd["status"], "odds": rnd["odds"],
            "payout": payout(rnd["odds"], buy_in),  # None -> "odds not recorded"
            "losses": sum(1 for leg in rnd["legs"] if leg["result"] == "L"),
            # False while any leg is still ungraded: its loss count is not final.
            "complete": all(leg["result"] for leg in rnd["legs"]),
        })
    missed_with_odds = [r for r in paid_rounds if r["status"] == "MISS" and r["payout"] is not None]
    left_on_table = round(sum(r["payout"] for r in missed_with_odds), 2)

    # --- Sank the parlay ---
    one_leg_away = []
    sank = {member: 0 for member in members}
    for rnd in rounds:
        leg = sole_miss(rnd, legs_per_round)
        if leg:
            sank[leg["member"]] += 1
            one_leg_away.append({"round_label": rnd["round_label"], "member": leg["member"],
                                 "text": leg["text"], "odds": rnd["odds"],
                                 "cost": payout(rnd["odds"], buy_in)})

    # Biggest near-miss: fewest losing legs; ties go to the bigger payout.
    # Only fully graded parlays count, or a week with 1 loss and 7 blanks would "win".
    biggest = None
    finished = [r for r in missed_with_odds if r["complete"]]
    if finished:
        best = min(finished, key=lambda r: (r["losses"], -r["payout"]))
        biggest = {"round_label": best["round_label"], "losses": best["losses"], "payout": best["payout"]}

    # --- Hit rate by leg type ---
    def empty():
        return {leg_type_name: {"w": 0, "l": 0} for leg_type_name in LEG_TYPES}
    by_member = {member: empty() for member in members}
    overall = empty()
    for rnd in rounds:
        for leg in rnd["legs"]:
            if not leg["text"] or leg["result"] is None:
                continue
            key = "w" if leg["result"] in WIN_RESULTS else "l"
            kind = leg_type(leg)
            by_member[leg["member"]][kind][key] += 1
            overall[kind][key] += 1

    return {
        "stake": buy_in,
        "payouts": {
            "rounds": paid_rounds,
            "left_on_table": left_on_table,
            "missed_rounds_with_odds": len(missed_with_odds),
            "missed_rounds_without_odds": sum(1 for r in paid_rounds
                                              if r["status"] == "MISS" and r["payout"] is None),
            "biggest_near_miss": biggest,
        },
        "sank": {
            "by_member": [{"member": m, "count": sank[m]} for m in sorted(members, key=lambda m: -sank[m])],
            "one_leg_away": one_leg_away,
        },
        "leg_types": {"types": LEG_TYPES, "overall": overall,
                      "by_member": [{"member": m, **by_member[m]} for m in members]},
    }
