"""recap: drafts a group-chat message for one week. It only writes a text file.

No AI here on purpose: every sentence is filled in from numbers in
season.json, so the recap can never say something the dashboard does not.
Nothing is sent anywhere. I copy the text myself.
"""
from . import config
from .leaderboard import WIN_RESULTS
from .stats import sole_miss


def money(amount):
    return f"${amount:,.2f}"


def hot_streaks(rounds, members, up_to_week, minimum=3):
    """Members who have won their last `minimum` or more graded legs, longest first."""
    streaks = []
    for member in members:
        results = [leg["result"] for rnd in rounds if rnd["week"] <= up_to_week
                   for leg in rnd["legs"] if leg["member"] == member and leg["result"]]
        run = 0
        for result in reversed(results):
            if result not in WIN_RESULTS:
                break
            run += 1
        if run >= minimum:
            streaks.append((member, run))
    return sorted(streaks, key=lambda pair: -pair[1])


def round_lines(rnd, payouts_by_label):
    """The sentences about one parlay."""
    label = rnd["round_label"]
    losers = [leg for leg in rnd["legs"] if leg["result"] == "L"]
    waiting = [leg for leg in rnd["legs"] if leg["text"] and leg["result"] is None]
    would_pay = payouts_by_label.get(label)
    pay_text = f" It would have paid {money(would_pay)} on ${config.BUY_IN}." if would_pay else ""

    if rnd["status"] == "HIT":
        return [f"{label}: WE HIT. All 10 legs came in." + (f" That's {money(would_pay)}." if would_pay else "")]
    if rnd["status"] == "PENDING":
        lines = [f"{label}: still alive, {len(waiting)} leg(s) not graded yet."] if waiting else []
        return lines
    alone = sole_miss(rnd, config.LEGS_PER_ROUND)
    if alone:
        return [f"{label}: one leg away. {alone['member']}'s {alone['text']} was the only miss." + pay_text]
    names = ", ".join(f"{leg['member']} ({leg['text']})" for leg in losers)
    line = f"{label}: dead, {len(losers)} legs missed: {names}." + pay_text
    if waiting:
        line += f" {len(waiting)} leg(s) still not graded."
    return [line]


def build_recap(season, week, lowest):
    """Return the recap text. season = season.json contents; lowest = lowest_scorer() result or None."""
    rounds = [rnd for rnd in season["rounds"] if rnd["week"] == week]
    payouts_by_label = {r["round_label"]: r["payout"] for r in season["stats"]["payouts"]["rounds"]}
    lines = [f"LeParlay week {week} recap", ""]

    for rnd in rounds:
        lines += round_lines(rnd, payouts_by_label)
    if not any(leg["text"] for rnd in rounds for leg in rnd["legs"]):
        lines.append(f"No picks were recorded for week {week}.")
    lines.append("")

    if lowest:
        lines.append(f"{lowest['lowest_scorer']} had the low score in fantasy ({lowest['points']} pts) "
                     f"and is buying the week {week + 1} parlay.")
    else:
        lines.append(f"Week {week} fantasy scores aren't final, so nobody is on the hook for next week yet.")

    streaks = hot_streaks(season["rounds"], season["members"], week)
    if streaks:
        lines.append("Hot: " + ", ".join(f"{member} ({run} straight)" for member, run in streaks[:3]) + ".")
    leader = season["leaderboard"][0]
    lines.append(f"Season leader: {leader['member']} at {leader['correct']}-{leader['wrong']}.")
    lines += ["", "Full board: https://willsulli2004.github.io/LeParlay/"]
    return "\n".join(lines) + "\n"
