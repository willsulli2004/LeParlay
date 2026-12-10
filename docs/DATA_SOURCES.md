# Data sources (Milestone 0 spike)

Checked on 2026-12-10 with plain `curl`/`urllib` requests: no API key, no login, no cookies.
Sleeper reported the current state as season 2026, week 14 (week 13 is the last finished week).

**Decision:** Sleeper is the primary source for player stats and league data.
ESPN is the source for final scores, and a second opinion for player stats.

## Confirmed working

### 1. Sleeper: NFL state
`GET https://api.sleeper.app/v1/state/nfl` (214 bytes)

Fields used: `season` ("2026"), `week` (14), `season_type` ("regular").
Feeds the `get_nfl_state()` tool.

### 2. Sleeper: players list
`GET https://api.sleeper.app/v1/players/nfl` (**14.7 MB**, 12,229 entries)

A dict keyed by `player_id`. Fields used: `player_id`, `full_name`, `first_name`,
`last_name`, `search_full_name`, `position`, `team`, `active`.
Team defenses are in the same dict, keyed by abbreviation (`"BAL"` → first_name
"Baltimore", last_name "Ravens"), which gives us team names for `resolve_team`.

Fetch at most once a day and cache it (Sleeper asks for this, and it is large).

### 3. Sleeper: weekly player stats
`GET https://api.sleeper.app/v1/stats/nfl/regular/{season}/{week}` (~570 KB)

A dict keyed by `player_id`; each value is a flat dict of stats. This endpoint is
not in Sleeper's public docs but is keyless and returned week 1 and week 13 of 2026.

| Need | Field(s) |
|---|---|
| Passing | `pass_yd`, `pass_td`, `pass_att`, `pass_cmp`, `pass_int` |
| Rushing | `rush_yd`, `rush_td`, `rush_att` |
| Receiving | `rec`, `rec_yd`, `rec_td`, `rec_tgt` |
| Rush + rec ("all purpose") | `rush_yd` + `rec_yd` (also pre-summed as `rush_rec_yd`) |
| Any TD | `anytime_tds` (see gap 3) |
| Kicking | `xpm`, `xpa`, `fgm`, `fga` |
| Played at all? | `gp` (1.0 when the player played) |

Spot check: Jaxon Smith-Njigba week 1 = 8 rec / 122 yds / 1 TD on Sleeper, and the
identical line in ESPN's box score.

A richer variant, `GET https://api.sleeper.com/stats/nfl/{season}/{week}?season_type=regular`
(2.1 MB), returns a list with the same stats plus `team`, `opponent`, `date` and
`game_id` per row. **This is the one the code uses** (changed in Milestone 2),
because it records which team a player was on that week.

### 4. ESPN: scoreboard (final scores)
`GET https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={season}&seasontype=2&week={week}` (~140 KB)

Fields used, per `events[]`: `id`, `shortName` ("NE @ SEA"), `date`,
`competitions[0].status.type.name` (`STATUS_FINAL` / `STATUS_SCHEDULED`) and
`.completed`, and per `competitions[0].competitors[]`: `homeAway`,
`team.abbreviation`, `team.displayName`, `score`, `winner`.
Week 13 returned 14 games, all `STATUS_FINAL`. Feeds `get_game_result(team, week)`;
margin and game total are computed from the two scores.

### 5. ESPN: game summary (box score)
`GET https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={event_id}`

Fields used: `boxscore.players[].statistics[]`, each with `name` (passing, rushing,
receiving, kicking, …), `keys`, and `athletes[].athlete.displayName` + `stats`.
Kicking is there (`fieldGoalsMade/fieldGoalAttempts`, `extraPointsMade/extraPointAttempts`,
as strings like `"1/1"`). `scoringPlays[].text` lists every score in words.
Used only as a cross-check or fallback, because it costs one request per game.

## Gaps and gotchas

1. **League endpoints: confirmed in Milestone 1** with the real league id
   (matchups return `roster_id` and `points`; rosters and users as expected).
   Original note: league endpoints not confirmed yet. `GET /v1/league/{league_id}/matchups/{week}`,
   `/users` and `/rosters` need the real league id. A fake id returns 404, so the
   route exists, but the response shape for *our* league is unverified until
   `SLEEPER_LEAGUE_ID` is set. Nothing gets built on it before that.
2. **Team abbreviations differ.** Sleeper says `WAS`, ESPN says `WSH`. (Both say `LAR`.)
   We keep one small mapping table.
3. **`anytime_tds` is undocumented.** In week 1 it equalled `rush_td + rec_td` for
   every player except one linebacker with a defensive TD, so it appears to count
   all touchdowns a player scored (not thrown). No return TD happened in the
   sample, so that case is unproven. For TD legs the agent uses `anytime_tds` and
   ESPN `scoringPlays` can settle a dispute.
4. **Sleeper `espn_id` is often null** (it was null for Smith-Njigba). Players are
   matched between the two sources by name + team, never by id.
5. **"Did not play" is inferred.** A player with no stats row, or a row with no `gp`,
   did not play. Rows with only `gms_active` exist (active, zero snaps counted),
   which is a grey area: those go to review rather than auto-VOID.
6. **The current week is empty until games are played.** Week 14 returned 0 stat rows
   and all-`STATUS_SCHEDULED` games. Grading must check the game is final first.
7. **These are unofficial endpoints** with no uptime promise and no published rate
   limit (Sleeper's docs say stay under 1,000 calls/minute). Everything is cached
   to `cache/`, so the demo never depends on them being up.
8. **No betting lines or odds from either source.** Lines come from the pick text;
   parlay odds come from the sheet. (ESPN's summary has a `pickcenter` block, but
   live odds are out of scope.)
