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
