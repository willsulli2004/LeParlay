# Architecture

Written to be read out loud. Two halves that never talk to each other directly:
a Python agent that **writes** JSON files, and a web page that **reads** them.

## The big picture

    Google Sheet ──download──▶ data/raw/LeParlay.xlsx   (private, gitignored)
                                      │
                                 sheet.py parses it
                                      │
    Sleeper + ESPN ──▶ sources.py ──▶ tools.py ◀── agent.py ◀──▶ Claude API
        (cached in cache/)                           │
                                                     ▼
                                   data/verdicts.json, week_results.json,
                                   aliases.json, overrides.json   (committed)
                                                     │
                                     sheet.public_season() merges it all
                                                     ▼
                         site/data/season.json + report_card.json   (committed)
                                                     │
                                          git push ─▶ GitHub Pages
                                                     ▼
                              site/index.html + app.js on a phone

The arrow that matters most: **nothing flows from the website back to the
agent.** The site is three static files plus two JSON files. It has no key, no
login, no form, and makes no request except for its own JSON.

## Following one leg through the system

Take Ethan's week 12 pick, `Caleb Williams o256.5 pass yds`.

1. **Import.** `sheet.parse_sheet()` opens the workbook and finds the "Week 12"
   block. Column A of each leg row is a formula like `=Members!$A$7`; the code
   reads the row number out of the formula and looks the name up, rather than
   trusting a cached value. Column B is the pick text, column C the result.
   Column D (comments) is never read. The leg gets the id `2026-w12-r1-ethan`.
2. **Gate.** `parser.parse_line()` scans the text with regular expressions and
   finds "over 256.5". If it found nothing, the leg would be marked
   `NEEDS_REVIEW: no line recorded` right here and the model would never be called.
3. **Agent loop.** `agent.run_agent()` sends Claude the pick text, the week, and
   the list of tools. Claude answers with tool calls, not prose:
   - `resolve_player("Caleb Williams")` → one candidate, confidence 1.0
   - `get_player_stats(player_id, 12)` → 345 passing yards, game final
   - `submit_verdict(...)` → HIT, confidence 0.97, evidence value 345
   Each tool call is run by `tools.run_tool()`, and the result is sent back in
   the next message. The loop ends when Claude calls `submit_verdict`.
4. **Safety net.** `agent.check_verdict()` redoes the comparison in plain
   Python: is 345 over 256.5? Yes, so HIT stands. If the model had said MISS,
   or its confidence were under 0.75, the verdict would become `NEEDS_REVIEW`.
5. **Save.** The verdict goes into `data/verdicts.json` and into `cache/`, so
   running the same leg again costs nothing.
6. **Merge.** `sheet.final_verdict()` picks the official result: my review
   decision if there is one, else the sheet's W/L, else the agent's verdict.
   Here the sheet already says W, so the leg shows as "human-graded" with the
   agent's reasoning available underneath.
7. **Publish.** `public_season()` writes the leg, the leaderboard and the stats
   into `site/data/season.json`. `git push` triggers the Pages workflow.
8. **Display.** `site/app.js` fetches the JSON and builds the page. Tapping the
   leg opens the agent's reasoning and evidence.

## Every file

### `commish/` (the Python package)

| File | What it does |
|---|---|
| `__main__.py` | The command line. One small function per command (`cmd_grade`, `cmd_backtest`, ...) and the argument parser. `build_site()` is the single function that writes `season.json`. |
| `config.py` | Paths and settings in one place. Reads `.env`. Holds the confidence threshold (0.75), the model name, the $10 buy-in. |
| `sheet.py` | Reads the spreadsheet. `parse_sheet()` returns everything including raw pick text (private). `public_season()` returns the cleaned version that is safe to publish. `final_verdict()` is the human-beats-agent rule. |
| `leaderboard.py` | Rebuilds the sheet's Leaderboard tab: correct, wrong, win %, times paid, rank. Also `round_status()` (HIT / MISS / PENDING). The push-and-void-are-wins rule lives here as `WIN_RESULTS`. |
| `parser.py` | Finds a betting line in free text with regular expressions. No AI. This is the gate in front of the agent. |
| `profanity.py` | A short word list and a mask (`f***`), plus optional hand-written clean text per leg. Applied to everything that gets published. |
| `cache.py` | A 30-line file cache: one JSON file per request under `cache/`. |
| `sources.py` | Every outside data call: Sleeper (state, players, weekly stats, league matchups) and ESPN (scoreboard). All cached. A finished week is cached forever, an unfinished one for an hour. |
| `resolve.py` | Turns "Henny", "Pats", "McCaffery" into real players and teams, each with a confidence. Checks saved aliases, then full name, then surname / first name / initials, then typo-tolerant matching. |
| `tools.py` | The six tools Claude can call, as plain Python functions, plus `submit_verdict`'s schema. `TOOL_SCHEMAS` is what the API is shown; `run_tool()` executes a call and returns errors as data. |
| `agent.py` | The Commish. The system prompt, the tool-use loop (`run_agent`), the arithmetic re-check (`settle`, `check_verdict`), and `grade_leg`, which ties the gate, the cache and the loop together. |
| `grading.py` | The `grade` and `review` commands. Runs the agent over a week, records new aliases, finds the lowest fantasy scorer, saves my review answers. |
| `backtest.py` | Grades legs a human already graded, without showing the agent the answer, and writes the report card. `summarize()` does the counting. |
| `payouts.py` | One function: American odds + stake → payout. |
| `stats.py` | The dashboard's stats block: who sank the parlay, one-leg-away rounds, payouts, hit rate by leg type. |
| `recap.py` | Fills in a group-chat message from `season.json`. No AI, sends nothing. |
| `sheet_write.py` | **The only file that writes to the Google Sheet.** Builds a plan, prints it, waits for "yes", re-reads every target cell live, then writes. Covers the one-time overhaul, filling blank results (`push-grades`) and reviewed corrections (`fix-results`). |
| `slips.py` | Sends bet-slip screenshots to Claude and turns its reading into planned sheet changes. Refuses low-confidence or still-lineless rewrites. |
| `drive.py` | Copies screenshots from one shared Drive folder to `data/raw/slips/`. Read-only access. |

### `data/` (committed, hand-editable)

| File | What it holds |
|---|---|
| `members.json` | Sleeper roster number → member name. No usernames. |
| `aliases.json` | Nickname → player, with confidence and a status. I can edit it; `needs_review` entries are ignored until I approve them. |
| `verdicts.json` | Everything the agent decided, with its reasoning, evidence and the tool calls it made. |
| `week_results.json` | Each week's lowest fantasy scorer and who they buy for. |
| `overrides.json` | My answers from `review`. Created the first time I review a leg. |
| `pushed_grades.json` | Which results `push-grades` wrote into the sheet and who graded them, so the page can still badge them "agent-graded". If I change the cell by hand later, it shows as human-graded. |
| `result_corrections.json` | Sheet results I confirmed were wrong, with the reason. The only input to `fix-results`. |
| `backtest_notes.json` | What I found when I checked each backtest disagreement by hand. |
| `display_overrides.json` | Optional clean display text per leg. Empty now that the sheet text is clean. |
| `raw/` | **Gitignored.** The spreadsheet and the bet-slip screenshots. |

### `site/` (what GitHub Pages serves)

| File | What it does |
|---|---|
| `index.html` | The page skeleton: one `<section>` per dashboard section. |
| `style.css` | Mobile-first styles, light and dark via `prefers-color-scheme`. |
| `app.js` | Fetches `data/season.json` and `data/report_card.json` and builds the page. Uses `textContent` only, so pick text can never inject HTML. No libraries, no build step. |
| `data/season.json` | Leaderboard, every round and leg, stats. |
| `data/report_card.json` | The backtest result. |

### Everything else

| File | What it does |
|---|---|
| `.github/workflows/pages.yml` | Copies `site/` to GitHub Pages on every push. No Python, no secrets. |
| `.github/workflows/weekly-grade.yml` | Optional. Tuesdays: `grade --week last`, commit the JSON. Skips itself until three repo secrets exist. |
| `tests/` | 93 tests. The model and Google are faked, so they need no network and cost nothing. One test compares our leaderboard with the real sheet's own numbers when the private sheet is present. |
| `.env.example` | The variable names with no values. |
| `requirements.txt` | `anthropic`, `requests`, `openpyxl`, `python-dotenv`, `pytest`, `gspread`. |

## Why it is an agent and not a script

A script would need me to tell it, for every pick, which player, which stat,
which game. The model decides that itself, leg by leg:

- `Bears ML` → it calls `resolve_team`, then `get_game_result`.
- `Bijan Robinson 125+ rush+rec yds` → `resolve_player`, `get_player_stats`,
  then it adds rushing and receiving yards and says so.
- `Skatt td` → the lookup finds nothing, so it tries the full name it suspects
  ("Cam Skattebo"), confirms it, and proposes a new alias.
- `JJ 100+` → the lookup returns five players. It stops and asks for a human.

The Python around it is deliberately distrustful: a gate before the model, an
arithmetic check after it, a confidence floor, and a rule that a human's answer
always wins.

## Where secrets live

| Secret | Lives in | Never in |
|---|---|---|
| Anthropic API key | `.env`, or a GitHub Actions secret | the repo, `site/`, any log |
| Google service-account key | `google-service-account.json` (gitignored) | the repo |
| Sleeper league id, sheet id, Drive folder id | `.env` | the repo |
| The raw sheet and screenshots | `data/raw/` (gitignored) | the repo, `site/` |

`SAFETY_CHECKLIST.md` records the scan that confirms this.
