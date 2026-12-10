# Build log

Decisions, dead ends, bugs and things the AI got wrong, newest at the bottom.

## 2026-12-10: Milestone 0, data-source spike

**Decisions**
- Sleeper is the primary stats source, ESPN is for final scores and cross-checks.
  Details and exact endpoints are in `DATA_SOURCES.md`.
- Use Sleeper's small weekly stats endpoint (570 KB) rather than the 2.1 MB one.
- Match players across Sleeper and ESPN by name + team. The plan had been to use
  the `espn_id` field in Sleeper's players list, but it was null for the first
  player checked (Jaxon Smith-Njigba), so ids can't be trusted.

**Surprises**
- Kicking was the expected gap, and it turned out not to be one: Sleeper has
  `xpm`/`fgm` and ESPN has them too.
- Sleeper and ESPN disagree on Washington's abbreviation (`WAS` vs `WSH`).
- Sleeper has an undocumented `anytime_tds` stat. It looks right but is only
  verified against one week, so it is flagged as a gap rather than assumed.
- The machine has Python 3.14, not 3.11. Fine for the brief ("3.11+"), but worth
  knowing if a dependency lags behind.

**Not done / open**
- Sleeper league endpoints (matchups, users, rosters) are unverified: no league id yet.
- `data/raw/LeParlay.xlsx` is not in place yet, so nothing sheet-related was checked.

## 2026-12-10: Milestone 1, import + basic dashboard

**Decisions**
- Sleeper league endpoints confirmed with the real league id (users, rosters,
  matchups all return what `DATA_SOURCES.md` expected). Gap 1 there is closed.
- `season.json` never contains raw pick text, only cleaned display text. The raw
  text stays in memory (and in the private sheet) for the agent to read later.
- "Data updated" is the sheet file's modified time, not the time the command ran,
  so re-running `import-sheet` on an unchanged sheet produces an identical file.
- The sheet is a Google Sheet, so `import-sheet` can download it itself when
  `SHEET_ID` is set in `.env`. Falls back to the local file when it is not.
- GitHub Pages can only serve a branch's root or `/docs`, not `/site`, so a
  12-line Actions workflow uploads `site/` instead. No build step, just a copy.
- The page builds everything with `textContent`, never `innerHTML`, so odd
  characters in a pick can't break or inject into the page.

**What the import found in the real sheet**
- Leaderboard matches the sheet's own calculated values for all 10 members
  (there is a test for this that runs whenever the private sheet is present).
- The sheet says 12 parlays missed, we say 14. The sheet is the one that is off:
  Week 5 and Week 12.2 have no HIT/MISS formula, so its COUNTIF skips them.
- Week 5, Devon: result `L` with no pick text. Counted as a loss, same as the
  sheet does, and listed as an import warning.
- Week 3 odds are `10185.1`. Kept and warned.
- Profanity filter flagged 2 legs; both now have hand-written overrides in
  `data/display_overrides.json`.

**Bugs**
- First Sleeper check crashed: `load_dotenv()` with no path fails when Python
  reads the script from stdin. `config.py` passes the path explicitly.
- Printing the sheet crashed on Windows (`cp1252` can't encode emoji/arrows).
  The CLI now switches stdout to UTF-8.
- One test failed on first run, and the bug was in the AI-written test helper,
  not the importer: it silently dropped the bad "?" result the test was about.
- The first two Pages deploys failed with "No artifacts named github-pages were
  found", two seconds after the same job had uploaded that artifact. The AI's
  first guess was that the action versions it wrote from memory (v3/v4) were
  stale, so it bumped them to the current releases. That did not fix it. Simply
  re-running the same job did, so it was a timing hiccup on GitHub's side and
  the version bump was a wrong diagnosis (harmless, and kept). If a deploy fails
  this way again: re-run it.

## 2026-12-10: Milestone 2, the agent grades a week

**Rules confirmed by Will**
- The lowest fantasy scorer in week N buys the parlay for week N+1 (weeks are offset).
- Who pays a second round is random and comes from the sheet. No logic is built on it.
- Sleeper roster -> member mapping confirmed. Only roster numbers are stored in
  `data/members.json`; Sleeper usernames stay out of the public repo.

**Decisions**
- Model: `claude-sonnet-5-5` by default (`COMMISH_MODEL` overrides it), medium effort.
- The loop is written by hand (`agent.run_agent`, ~40 lines) instead of using the
  SDK's tool-runner helper, because the loop has to stop at `submit_verdict` and
  because it is the part of the project I most need to be able to explain.
- This model does not allow forcing a tool call, so the prompt tells it to finish
  with `submit_verdict`, and the loop reminds it if it answers in plain text.
- Three safety nets around the model, all plain Python:
  1. `parser.parse_line` runs first. No line in the text -> NEEDS_REVIEW
     ("no line recorded") and the model is never called.
  2. `agent.check_verdict` redoes the arithmetic from the model's own line and
     evidence. A HIT that the numbers say is a MISS becomes NEEDS_REVIEW.
  3. Confidence under 0.75 becomes NEEDS_REVIEW.
- Authority order lives in one function, `sheet.final_verdict`: my review
  decision, then the sheet's W/L, then the agent.
- Switched to Sleeper's larger stats endpoint after all (Milestone 0 chose the
  small one). The large one records which team a player was on *that week*,
  which matters for traded players.
- A finished week is cached forever; an unfinished week for one hour. Otherwise
  stats fetched on Sunday would hide Monday night's players for good.
- Verdicts are cached by (model, prompt version, season, week, pick text). A
  second `grade --week 12` takes 3 seconds and makes no API calls.
- Refusal fallbacks (a beta API option that retries on another model) were left
  out to keep the loop simple. A refusal just becomes NEEDS_REVIEW.
- Pick text stored in `data/verdicts.json` is the cleaned display text, since
  that file is committed to a public repo.

**Bugs**
- `resolve_player("JJ")` returned only J.J. McCarthy. The first version stopped
  at the first kind of match (first name) and never checked initials, so Justin
  Jefferson was missing: exactly the example the brief warned about. Fixed by
  checking surname, first name and initials together. Caught by trying the
  resolver by hand before letting the model use it.

**Week 12 demo (both rounds, 20 legs, including ones a human already graded)**
- 14 legs had a human result and a gradeable line: the agent agreed on all 14.
- 3 legs were blank in the sheet and the agent graded them (Hubbard TD twice,
  Patriots ML): all HIT.
- 4 legs had no line -> "no line recorded".
- "JJ 100+" (twice) -> NEEDS_REVIEW: ambiguous player and no stat.
- It worked out "Skatt" = Cam Skattebo by itself and proposed the alias.

## 2026-12-10: Milestone 3, backtest and report card

Run against the live Google Sheet (downloaded by `import-sheet`), weeks 1-13,
model `claude-sonnet-5-5`, prompt v1. The agent only ever sees pick text + week.

**Result: 128 human-graded legs**
- 29 had no line -> never sent to the model.
- 99 sent to the agent: 82 agreed, 2 disagreed, 15 abstained (13 NEEDS_REVIEW,
  1 VOID, 1 PUSH).
- Accuracy when it committed to HIT/MISS: 97.6% (82/84).
- Graded correctly with no human help: 82 of 128 (64%). That, not 97.6%, is the
  honest "how much work does it save" number.

**The two disagreements: checked by hand against ESPN's box scores**
- Week 5, Brando, "Nabers 70+ receiving yards": sheet L, agent HIT. Sleeper and
  ESPN both say 121 yards. The sheet looks wrong here (the same week's second
  round has "Nabers receiving over 56.5" marked W).
- Week 10, Aiden, "Maye 1.5 passing td over": sheet W, agent MISS. Sleeper and
  ESPN both say Maye threw 4 passes and 0 TDs before leaving the game.
  The sheet looks wrong here too.
  Neither is changed: the sheet stays the official record until Will says so.

**Where the agent is weak (all 15 abstentions are listed on the dashboard)**
- Surname-only picks where several NFL players share it ("Herbert",
  "Montgomery", "Warren", "McCaffery"): it refuses to pick the famous one. Safe,
  but a human would not hesitate. Fix: confirm them once in `data/aliases.json`.
- Nicknames it could not confirm: "K9" (guessed Kenneth Walker but would not
  commit), "Jettas" (no idea), "JJ".
- Missing stat: "Bijan 125+", "JAKE FERGESON go for 20+".
- Two rule questions, not mistakes: "Cinci-7" won by exactly 7 (agent: PUSH,
  sheet: W), and Marvin Harrison Jr. did not play in week 5 (agent: VOID, sheet: L).

**Lowest scorer vs "Paid by": 10 of 12 weeks match**
- Week 8: sheet says Avery, Sleeper's week 7 lowest was Quilan.
- Week 13: sheet says Will, Sleeper's week 12 lowest was Avery.

**Honesty notes**
- Week 12 was used while building the agent, so its 14 agreeing legs are not a
  blind test. The prompt was not changed after seeing any backtest result.
- 97.6% is on the easier legs: anything ambiguous was abstained on, by design.

**Bugs / fixes**
- `SHEET_ID` in `.env` held the whole sheet URL, not just the id. `config.py`
  now accepts either.
- The backtest grades 4 legs at a time in threads, or it takes ~25 minutes.

## 2026-12-10: League rule change after the backtest

Will's ruling: a push or a voided leg counts as a win. Changes:
- `leaderboard.WIN_RESULTS = ("W", "P", "V")` is the one place the rule lives.
  PUSH/VOID still show under their own label on the page.
- The importer accepts `P` / `V` (or `PUSH` / `VOID`) in the sheet's Result column.
- Backtest re-scored from cache (no new API calls): 83 agree, 3 disagree,
  13 abstained -> **96.5% (83/86)**. The number went *down* from 97.6%, because
  the rule turned two former abstentions into verdicts: "Cinci-7" (PUSH, sheet W)
  now agrees, and Marvin Harrison Jr. not playing (VOID = win, sheet L) is now a
  third disagreement.
- The two possible sheet errors (Nabers week 5, Maye week 10) are left as they are.

## 2026-12-10: Scope change, the agent can write to the Google Sheet

Will asked for write access so the sheet itself can be overhauled: a P/V option
for results, and old picks rewritten with their real lines from bet-slip
screenshots. This was not in the original brief.

**Decisions**
- Access is a Google service account (key file gitignored, Sheets scope only),
  through the `gspread` library. Setup steps: `SHEET_WRITE_SETUP.md`.
- All writing lives in one file, `sheet_write.py`. Every write is: download
  fresh -> build a plan -> print it -> wait for "yes" -> re-read each target
  cell live -> write only if nothing moved. `--dry-run` stops after the plan.
- Nothing can change an existing W/L. `sheet-overhaul` touches formulas, one
  label and the dropdown; `read-slips` touches pick text and missing odds.
- `read-slips` refuses to write a "corrected" pick that the line parser still
  cannot read, or one the model is under 0.75 sure of. Those are listed instead.
- New formulas use plain `COUNTIF + COUNTIF + COUNTIF` for W/P/V rather than an
  array trick, so they read the same as the formulas already in the sheet.

**Not verified yet (be honest in the demo)**
- `sheet-overhaul`: the plan is verified (30 changes in a dry run against the
  live sheet). The actual write is untested until the service account exists.
- `read-slips`: tested with a fake model only. No real screenshot has been read
  yet, so the prompt may need tuning once there is one.

**Consequence for the backtest**
- Rewriting old picks changes what the backtest measures: most of the 29
  "no line recorded" legs become gradeable. The current report card is saved
  as the "before" in git (commit "League rule: push and void count as wins").

## 2026-12-10: Drive folder for slip screenshots

- Will connected the service account; a read of the live sheet through it works.
- New `pull-slips` command (`drive.py`): copies screenshots from one shared
  Drive folder into `data/raw/slips/`. Read-only Drive scope, plain `requests`
  calls to the Drive API through google-auth (already installed with gspread),
  so no new dependency.
- Slip names follow Will's convention: `Week5_P1`, `Week5_P2` (two screenshots
  of one slip), `Week5.2_P1` (second parlay of the week). All parts of a slip
  are sent to the model together, in order.
- "Pull into the repo" means the project folder, not git: the slips folder is
  gitignored because the repo is public.
- Files are only taken if named like a slip, and only the last part of a Drive
  file name is used, so a strangely named file can't be written outside the
  slips folder.
- Not verified: the real Drive download (needs the Drive API enabled and the
  folder shared). Tested with a fake Drive session only.

## 2026-12-10: First real run of read-slips (dry run only, nothing written)

Will connected Drive, pulled 26 screenshots (13 slips) and ran the dry runs.

**Bugs the real data exposed**
- Crash on Week 12.2: the two files are named `.PNG` but are really JPEGs, and
  the API rejects an image whose declared type is wrong. The code trusted the
  file extension. Now it reads the first bytes of the file (`slips.image_type`).
  The fake-model tests could never have caught this.
- One crash threw away 11 weeks of already-paid-for readings. Slip readings are
  now cached (keyed by the image bytes, the picks, the prompt and the model),
  and a failed slip is skipped instead of stopping the run. A repeat dry run
  takes seconds and costs nothing.
- The model wrote "Derrick Henry 90.5+ rush+rec yds". The parser read "90.5+"
  as "90 or more" (line 90.0). Wrong: a half-point plus is an over. Fixed in the
  parser and the prompt now forbids that form.
- The model is not deterministic: "Bryce Young 200+" was 0.60 confidence on the
  first run (left alone) and higher on the second (planned). The cache now pins
  whichever reading was shown, so what I approve is what gets written.

**New safety: lines that differ from the sheet are flagged**
- 19 of 118 planned changes replace a line the sheet already had with a
  different one from the slip (e.g. "Rams -3.5" -> -2.5, "Caleb Williams 280+"
  -> o256.5, "Josh Cameron 75+" -> o41.5). They print with ** LINE DIFFERS **.
- Spot-checked by eye against the screenshots for weeks 3, 12 and 12.2: every
  flagged line there matches the slip. The sheet text was written from memory.
- First version of the flag also fired on "3+ receptions" -> "o2.5 receptions"
  (same line, different wording). Now it compares the numbers only.

**Things the slips revealed about the data**
- Week 3: the slip says +81481, the sheet says 10185.1. Recorded odds are never
  overwritten, so this needs Will's decision.
- The stake is not always $10 (the week 12 slip is $25), and some slips carry
  an odds boost. "What it would have paid" has to say which number it uses.
- "My Bets" screenshots show the sportsbook's own tick/cross per leg, which
  is a better answer key than the sheet. Not used yet.

## 2026-12-10: Sheet overhauled, backtest re-run

Will ran `sheet-overhaul` and `read-slips` for real. Verified after a fresh
download: formulas, the W/L/P/V dropdown, 107 rewritten picks and 11 odds all
landed; a second `sheet-overhaul --dry-run` plans 0 changes.

**Backtest, before -> after the rewrite (same model, same prompt v1)**

|                               | Before (memory text) | After (slip lines) |
|-------------------------------|----------------------|--------------------|
| Human-graded legs             | 128                  | 129                |
| No line, agent never asked    | 29                   | 3                  |
| Agent agreed with sheet       | 83                   | 116                |
| Agent disagreed with sheet    | 3                    | 8                  |
| Agent abstained               | 13                   | 2                  |
| Agreement when it gave a verdict | 96.5% (83/86)     | 93.5% (116/124)    |
| Graded with no human help     | 65% (83/128)         | 90% (116/129)      |

Agreement with the sheet went *down* while the agent got more useful. The
reason: the sheet is not a perfect answer key.

**All 8 disagreements, checked by hand** (notes in `data/backtest_notes.json`,
shown on the dashboard under each one)
- 6 are sheet errors. The sportsbook's own tick/cross on the "My Bets"
  screenshots agrees with the agent: Pickens o67.5 (wk1), Kyren Williams TD,
  Nabers 75+, Marvin Harrison Jr. cancelled, Bijan 125+ (all wk5), Kenneth
  Walker o21.5 (wk7, 21 yards).
- 1 is probably a sheet error with no settled slip to prove it: Josh Cameron
  o41.5 (wk12.2), 58 yards on both Sleeper and ESPN.
- 1 is a real agent mistake: Drake Maye o1.5 pass TDs (wk10). The sportsbook
  CANCELLED the leg after he left the game early, and a void is a win. The agent
  saw 4 pass attempts, decided he "played", and graded MISS. The data sources
  cannot tell the agent what the book voided.
- So against the sportsbook rather than the sheet, the agent is right on at
  least 122 of 124 verdicts. I did not check the 116 agreeing legs by hand, so
  that is a floor on the sheet's errors, not a full audit.

**Bug: a stale display override silently replaced a corrected pick**
- `data/display_overrides.json` still mapped week 4 Devon to "Michael Penix
  over pass TD". After the sheet was fixed to "Michael Penix Jr. o1.5 pass TDs",
  the override kept feeding the agent the old lineless text, so it abstained.
  Overrides are keyed by leg id, not by the text they were written for.
  The sheet text is clean now (the filter flags 0 legs), so the file is emptied.

**Still open**
- 3 legs with no line: "Jettas over yards" (the slip shows it is Justin
  Jefferson o81.5), "Cedarius over yards" (CeeDee Lamb o88.5), "jt over"
  (Jonathan Taylor o68.5 rush yds). `read-slips` proposes some of these now.
- Cam Skattebo wk6: Sleeper says he played but has zero stats; agent abstained.
- Week 1 and week 3 odds in the sheet differ from the slips (boosted vs not).

## 2026-12-10: fix-results, correcting the sheet's own mistakes

- New command `fix-results`. It changes a W/L in the sheet, which nothing else
  is allowed to do, so it is deliberately narrow: it writes only what is listed
  in `data/result_corrections.json`. That file is hand-reviewed; the agent's
  verdicts never flow into it automatically. Same preview / "yes" / live
  re-check as the other writes.
- Six corrections on file, each confirmed by the sportsbook's own mark on a
  slip screenshot. Two disagreements are listed by the command but not written:
  Maye (the sheet is right) and Josh Cameron (no settled slip to confirm).
- This relaxes the rule from Milestone 2 ("the agent never overwrites a human
  result"). The rule that survives: the agent can *flag* a human result, and
  only a human-reviewed file can *change* it.
- Watch out in the demo: after these corrections the backtest will show higher
  agreement, but that is partly circular, because six of the answers were
  corrected after the agent pointed at them. The honest headline numbers are
  the "After (slip lines)" column above, measured before any correction.

## 2026-12-10: Milestone 4, stats, recap, polish, scheduled Action

**Built**
- `payouts.payout(odds, stake)`: the only place payout maths lives. Six tested
  cases including the brief's +43166 -> $4,326.60 and "no odds -> None".
- `stats.py` -> a `stats` block inside `season.json`: sank-the-parlay counts,
  one-leg-away rounds with what the miss cost, payout per round, money left on
  the table, biggest near-miss, hit rate by leg type per member.
- `recap --week N` -> `recaps/week-NN.txt` (gitignored). Sends nothing.
- `--week last` on `grade` and `recap`: the most recent week whose ESPN games
  are all final.
- Dashboard: five new sections, section links at the top, provenance footer.
- `.github/workflows/weekly-grade.yml`: optional Tuesday run of
  `grade --week last --download`, commits the JSON, then the Pages workflow
  redeploys. It exits quietly until three repo secrets are added.

**Decisions**
- No Chart.js. The only chart is ten bars, drawn with plain CSS widths, so the
  page still has zero dependencies and no network calls except its own JSON.
- The recap uses no AI. It is filled in from `season.json`, so it cannot say
  anything the dashboard doesn't. (An LLM-written recap would read better and
  could invent a stat; for a message going to nine friends that's a bad trade.)
- "One leg away" needs exactly one loss AND nine wins. A half-graded week with
  one loss so far does not count.
- Payouts are always on the $10 stake from the brief, even though one real slip
  was a $25 bet. The page says "on the $10 stake".
- Leg type comes from the agent's reading of the pick when there is one, and
  from the text parser otherwise.

**Bugs**
- "Biggest near-miss" first showed Week 13, "1 leg short". Week 13 has one loss
  and seven ungraded legs. The first version ranked by loss count without
  checking the round was finished. Caught by looking at the rendered page, not
  by a test; there is a test now.
- Re-running the backtest after `fix-results` showed 98.4%. That number is
  inflated: six legs agree only because the sheet was corrected after the agent
  flagged them. The report now carries both, and the dashboard headline is the
  pre-correction 93.5% (116/124) with the six corrected legs listed separately.

**Not verified**
- The scheduled Action has not run: it needs repo secrets only Will can add.
- The Action cannot use the local cache, so each run re-downloads Sleeper/ESPN
  data and pays for that week's ungraded legs (about 10 model calls).

## 2026-12-10: Milestone 5, docs and safety pass

- Wrote `README.md`, `ARCHITECTURE.md`, `LIMITS.md`, `SAFETY_CHECKLIST.md`.
- Secret scan over the working tree and all of git history: by pattern, and by
  the real values from `.env` and the service-account key (compared in memory,
  never printed). Zero hits. Column D comments: zero hits anywhere.
- Measured cost instead of estimating it: four real legs, 3 model calls each,
  about $0.024 a leg. (My guess before measuring was $0.04.)
- Test fixtures used the league's actual joke pick text. Swapped for made-up
  names; the crude words stay in the filter's tests because that is what they test.
- `DATA_SOURCES.md` still said the small stats endpoint was in use and that the
  league endpoints were unconfirmed. Both were out of date; fixed.

**What the AI got wrong across the whole build (for the demo)**
1. Diagnosed a GitHub Pages outage as stale action versions. A re-run fixed it.
2. Wrote a test helper that silently dropped the bad input the test was about.
3. First player resolver missed Justin Jefferson for "JJ", the brief's own example.
4. Trusted a file extension for image type; real phone screenshots broke it.
5. Parsed "90.5+" as "90 or more".
6. Let one failed slip throw away eleven paid-for readings (no caching).
7. Left a stale display override that fed the agent an old pick after the sheet
   was corrected.
8. Ranked "biggest near-miss" without checking the week was fully graded.
9. Reported a 98.4% backtest score that was inflated by corrections the agent
   itself had prompted. Now the pre-correction 93.5% is the headline.
10. The agent itself: graded a leg MISS that the sportsbook had voided.
Most were caught by running against real data or looking at the real page, not
by the tests written alongside the code.
- The Pages deploy failed a third time with the same "No artifacts named
  github-pages" error, again fixed by a re-run. Three times is not a hiccup: the
  deploy step was racing the upload inside one job. Split into a `build` job
  and a `deploy` job that waits for it. (Entry 1 in the list above was half
  right after all: it was never the action versions, but it was our workflow.)

## 2026-12-10: Week 13 graded by the agent

- `grade --week 13 --download`: 7 ungraded legs, 7 verdicts (4 HIT, 3 MISS),
  none sent to review. Lowest scorer: Nico (69.76), who buys week 14.
- Checked against the settled week 13 slip: 6 of the 7 match the sportsbook's
  marks exactly.
- The 7th is a wrong pick in the sheet, not a wrong grade. The sheet has Nico on
  "Bears ML" and the agent correctly says the Bears won. But the slip has no
  Bears moneyline: its tenth leg is "Jaxon Smith-Njigba to score 1+ TDs", which
  lost. `read-slips` had flagged this earlier ("No Bears ML on slip") and left
  it alone. The agent can only grade the text it is given.

## 2026-12-10: push-grades, closing the loop back to the sheet

- Will ran `grade --week 13` and expected the results to appear in the Google
  Sheet. They didn't: by design the agent only wrote JSON. That design missed
  the point of the project, which was to stop updating the sheet by hand.
- New `push-grades --week N` (and `grade --push`): fills the week's **blank**
  Result cells with the agent's verdicts or my review decisions. A cell that
  already has a result is never in the plan, so a human answer still can't be
  overwritten. NEEDS_REVIEW legs are left blank.
- Problem this created: once a grade is in the sheet it looks like any other
  sheet result, so the dashboard would have relabelled it "human-graded".
  `data/pushed_grades.json` records what was pushed and by whom. While the
  cell still holds that letter the badge stays "agent-graded"; if I change it
  by hand, it becomes a human result.
- Week 13: Will corrected Nico's pick to "JSN TD" first, the agent regraded it
  MISS, and 7 results were written (4 L, 3 W). A fresh download afterwards
  plans 0 changes. All 7 match the sportsbook's marks on the settled slip.
- Not done: the weekly GitHub Action does not push grades. It has no Google
  key, and an unattended write with nobody to approve the plan is a bad idea.

## 2026-12-10: Attack audit for the capstone brief

- **Top finding, fixed:** `read-slips` writes text the model read off an image
  into the sheet with "user entered" mode, and Sheets treats a cell starting
  with `=`, `+`, `-` or `@` as a formula. A crafted screenshot could have
  planted one. `slips.plan_round` now refuses such text (tested). The other
  writes were already safe: results are one of four fixed letters, odds are
  numbers, formulas are generated by the code.
- **Accepted, not fixed:** prompt injection through pick text. The arithmetic
  re-check uses the evidence number the model reports, not the number the tool
  returned. Mitigated by the preview before any sheet write and by the
  reasoning being shown on the page. Proper fix: compare against the tool trace.
- **Accepted:** the sheet is link-shared for reading; the service-account key
  on disk grants edit access.
- Restore test: fresh clone from GitHub, 94 tests pass (1 skipped: it needs
  the private sheet). HTTPS is enforced. `pip-audit`: no known vulnerabilities.
