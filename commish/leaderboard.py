"""Rebuilds the sheet's Leaderboard tab from the parsed rounds.

Sheet formulas being copied:
  Correct    = COUNTIFS(member, result "W")   (league rule: P and V also count)
  Wrong      = COUNTIFS(member, result "L")
  Win %      = Correct / (Correct + Wrong), or 0 with nothing graded
  Times Paid = number of rounds where the member is in "Paid by"
  $ Paid     = Times Paid x buy-in
  Rank       = RANK(Correct) + COUNTIFS(same Correct, higher Win %)
"""


# League rule (Will, Dec 2026): a push or a voided leg counts as a win.
WIN_RESULTS = ("W", "P", "V")


def round_status(legs, legs_per_round=10):
    """HIT = every leg won, MISS = any leg lost, otherwise PENDING. Blank is not a loss."""
    if any(leg["result"] == "L" for leg in legs):
        return "MISS"
    if sum(1 for leg in legs if leg["result"] in WIN_RESULTS) == legs_per_round:
        return "HIT"
    return "PENDING"


def build_leaderboard(members, rounds, buy_in):
    rows = []
    for member in members:
        legs = [leg for rnd in rounds for leg in rnd["legs"] if leg["member"] == member]
        correct = sum(1 for leg in legs if leg["result"] in WIN_RESULTS)
        wrong = sum(1 for leg in legs if leg["result"] == "L")
        graded = correct + wrong
        times_paid = sum(1 for rnd in rounds if rnd["paid_by"] == member)
        rows.append({
            "member": member,
            "correct": correct,
            "wrong": wrong,
            "graded": graded,
            "win_pct": correct / graded if graded else 0,
            "times_paid": times_paid,
            "dollars_paid": times_paid * buy_in,
        })

    for row in rows:
        more_correct = sum(1 for other in rows if other["correct"] > row["correct"])
        same_correct_better_pct = sum(
            1 for other in rows
            if other["correct"] == row["correct"] and other["win_pct"] > row["win_pct"]
        )
        # Like the sheet, members tied on both numbers share a rank.
        row["rank"] = 1 + more_correct + same_correct_better_pct

    # sorted() is stable, so tied members stay in sheet order.
    return sorted(rows, key=lambda row: row["rank"])
