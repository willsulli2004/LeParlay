# Limits

Where this breaks, what it costs, and what I would do with another week.
Numbers were measured on 2026-12-10 unless marked as an estimate.

## Today's size

- 1 league, 10 members, about 10 legs a week, 15 rounds so far (142 picks).
- `season.json` is 139 KB; the whole site is under 200 KB with no libraries.
- `cache/` is 29 MB after a full backtest.

## What it costs

Measured on four real legs with `claude-sonnet-5-5` ($2 in / $10 out per
million tokens):

| | Per leg |
|---|---|
| Model calls | 3 |
| Tool calls | 3-4 |
| Input tokens | ~9,500 |
| Output tokens | ~470 |
| Cost | **about $0.024** |

So a week of 10 legs is about $0.24, an 18-week season about $4.30, and the
full 126-leg backtest about $3. Legs with no line cost nothing: the model is
never called. A cached leg costs nothing either.

Most of the input is the same system prompt and tool list sent three times per
leg. Prompt caching is not turned on, and it would cut that part by roughly 90%.

## At 10x the data

"10x" here means 10 leagues, or one league with 100 legs a week.

| Thing | Today | At 10x | Breaks? |
|---|---|---|---|
| LLM cost | $0.24 / week | $2.40 / week, ~$43 / season | No. It scales in a straight line, and it is small. |
| Grading time | ~20 s a leg, one at a time in `grade` | ~35 min a week | Annoying. The backtest already runs 4 at once; `grade` should too. |
| Anthropic rate limits | 4 parallel requests | 40 would hit per-minute limits on a new account | Yes, without a queue. The SDK retries twice and then the leg fails. |
| Sleeper players list | 14.7 MB download, once a day, trimmed to 136 KB | Same: it does not grow with leagues | No. |
| Sleeper / ESPN calls | ~5 per week, cached forever once final | Same per NFL week; +3 per league for league data | No. Far under Sleeper's 1,000 calls/minute. |
| `resolve_player` | Scans ~2,700 players per lookup | Same | No, but it rebuilds its typo table every call. Slow in a loop of thousands. |
| `season.json` | 139 KB, one file, loaded whole | 1.4 MB | Starts to hurt on cellular. Split it per week and load a week when it is opened. |
| `verdicts.json` | One file, rewritten on every grade | Fine in size, but two runs at once would overwrite each other | Yes, if graded in parallel from two places. |
| The sheet layout | Fixed: 10 legs per block, members in A2:A11 | A league with 12 members does not fit | Yes. The layout is hard-coded in `sheet.py` and `sheet_write.py`. |
| Human review | 2 legs of 129 | ~20 a week | This becomes the real bottleneck, not the software. |

## Known weak spots at any size

**The agent**
- **It cannot see what the sportsbook voided.** Week 10, Drake Maye: he left
  after 4 passes, the book cancelled the leg, and the agent graded it a MISS.
  Sleeper and ESPN only say what happened on the field.
- **Surname-only and nickname picks.** "Herbert", "Warren", "Jettas", "K9" send
  it to review. Safe, but a human would not hesitate. Fixed case by case in
  `data/aliases.json`.
- **Unlined legs are never graded.** By design. 3 are left after the slip rewrite.
- **Traded players.** A player with no stats row is looked up by his *current*
  team, so "did he play in week 5?" can be checked against the wrong game.
  That is how Marvin Harrison Jr. came back as "HOU @ TEN".
- **Undocumented stats.** Sleeper's `anytime_tds` matched every case checked,
  but no return touchdown has been tested.
- **Zero-stat players.** Sleeper sometimes says a player "played" with no
  stats at all (Cam Skattebo, week 6). The agent refuses to call those.
- **Not deterministic without the cache.** The same leg can come back with a
  different confidence. The cache hides this; `--fresh` exposes it.

**The data**
- **The sheet is not a perfect answer key.** The backtest found at least 6
  wrong results in it. I checked the 8 disagreements, not the 116 agreements.
- **Sleeper and ESPN endpoints are unofficial.** They can change or vanish with
  no notice. The cache keeps the demo working; new weeks would stop.
- **Payouts assume a $10 stake.** At least one real bet was $25, and some odds
  in the sheet are the boosted number and some are not.
- **Two-round weeks.** Who pays the second round is random, so only round 1 is
  checked against Sleeper's lowest scorer.

**The plumbing**
- **Google write access is a real key.** Anyone with
  `google-service-account.json` can edit the sheet.
- **`read-slips` trusts the model's reading.** Changed lines are flagged and I
  approve the plan, but I spot-checked 3 slips of 13 by eye, not all of them.
- **The scheduled Action has never run.** It also has no cache, so it
  re-downloads everything each time.
- **Corrections are keyed by leg id.** If a member's pick text is replaced with
  a different bet, an old correction or override silently applies to the new
  one. This already happened once (see the build log).

## With another week

In the order I would do them:

1. **Read results off the slips.** The "My Bets" screenshots show the book's own
   tick, cross or "cancelled" per leg. That is a better answer key than the
   sheet and it fixes the void blind spot. `read-slips` already sees the image.
2. **Audit the 116 agreements** against those slip marks, so the accuracy
   number is measured against the truth instead of against a sheet with errors.
3. **Turn on prompt caching** and grade legs 4 at a time in `grade`.
4. **Key overrides and corrections by leg id + pick text**, so a stale one
   cannot attach itself to a new pick.
5. **Per-week team lookup** for players with no stats row, from the week's
   rosters rather than today's.
6. **Record the stake and whether odds are boosted** per round in the sheet.
7. **Run the scheduled Action for real** for two weeks before trusting it.

## Deliberately out of scope

Accounts, a pick-entry form, payments, live odds, sending messages, other
leagues, native apps. Money is only recorded here, never moved.
