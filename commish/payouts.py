"""The one place parlay payout maths lives."""


def payout(odds, stake=10):
    """What a winning bet returns (stake included) at American odds.

    Positive odds: profit is stake x odds / 100.      +43166 on $10 -> $4,326.60
    Negative odds: profit is stake x 100 / |odds|.    -200   on $10 -> $15.00
    Returns None when no odds were recorded: we never estimate.
    """
    if odds is None or odds == 0:
        return None
    if odds > 0:
        profit = stake * odds / 100
    else:
        profit = stake * 100 / abs(odds)
    return round(stake + profit, 2)
