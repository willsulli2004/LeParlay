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
