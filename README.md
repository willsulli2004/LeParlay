# LeParlay Commish

Every week the lowest scorer in our 10-person fantasy football league buys a
$10 ten-leg parlay, and every member picks one leg. This project replaces the
hand-updated spreadsheet arguments with two things:

1. **The Commish (an agent).** A Python agent that uses the Anthropic API with
   tool use. For each leg it reads the free-text pick, works out what it means,
   decides which tools to call to get the facts, and returns a verdict with
   evidence and reasoning. When it is unsure it says so and queues the leg for
   a human instead of guessing.
2. **The dashboard.** A static, mobile-first page the league opens on their
   phones: leaderboard, every week's legs with the agent's reasoning, who sank
   the parlay, what it would have paid, and the agent's report card.

**Live dashboard: <https://willsulli2004.github.io/LeParlay/>**

No server runs anywhere. The agent runs on my machine (or as a scheduled
GitHub Action) and writes JSON files; the site is plain files on GitHub Pages
that read that JSON. The site never calls the Anthropic API and holds no secrets.

## How well does the agent grade?

Backtested on weeks 1-13 against the league's own results
(`python -m commish backtest`):

| | |
|---|---|
| Human-graded legs | 129 |
| No line written down, agent never asked | 3 |
| Agent gave a verdict | 124 |
| Agreed with our sheet | 116 (93.5%) |
| Sent to human review | 2 |

Of the 8 disagreements, 6 turned out to be mistakes in our sheet (confirmed
against the sportsbook's own bet slips), 1 is probably one, and 1 is a real
agent mistake. Details are on the dashboard and in `docs/BUILD_LOG.md`.

## Setup

Python 3.11 or newer.

    python -m venv .venv
    .venv\Scripts\activate            (Windows)   or   source .venv/bin/activate
    pip install -r requirements.txt
    copy .env.example .env            then fill it in

`.env` (gitignored, never committed):

| Variable | Needed for | What it is |
|---|---|---|
| `ANTHROPIC_API_KEY` | grade, backtest, read-slips | Claude API key |
| `SLEEPER_LEAGUE_ID` | grade, backtest, recap | our Sleeper league id |
| `COMMISH_MODEL` | optional | defaults to `claude-sonnet-5-5` |
| `SHEET_ID` | optional | the Google Sheet's id or URL; lets `import-sheet` download it |
| `DRIVE_SLIPS_FOLDER` | optional | Drive folder of bet-slip screenshots |
| `GOOGLE_KEY_FILE` | optional | path to the service-account key, if not `google-service-account.json` |

Without `SHEET_ID`, put the sheet at `data/raw/LeParlay.xlsx` by hand.
Writing to the sheet and reading from Drive need a Google service account:
see `docs/SHEET_WRITE_SETUP.md`.

## Commands

All run as `python -m commish <command>`.

**Every week**

| Command | What it does |
|---|---|
| `import-sheet` | Download the sheet (if `SHEET_ID` is set), rebuild `site/data/season.json`, print import warnings and what the profanity filter flagged. Safe to re-run. |
| `grade --week N` | Run the agent on that week's ungraded legs and find the lowest fantasy scorer. `--week last` = latest finished week. `--include-graded` also grades legs a human already graded (the human result still wins). `--fresh` ignores cached verdicts. |
| `review --week N` | Show the legs the agent queued for review. Type H / M / P / V or Enter to skip. Saved to `data/overrides.json`. |
| `recap --week N` | Draft a group-chat message into `recaps/`. Sends nothing. |
| `build` | Rebuild the site JSON from the sheet, the verdicts and my overrides. |

**Evidence**

| Command | What it does |
|---|---|
| `backtest --weeks 1-13` | Grade human-graded legs without showing the agent the answer, compare, and write `site/data/report_card.json`. Also checks Sleeper's lowest scorer against the sheet's "Paid by". |

**Writing to the Google Sheet** (each one prints its plan and waits for `yes`; `--dry-run` stops after the plan)

| Command | What it does |
|---|---|
| `sheet-overhaul` | One-time: W/L/P/V dropdown, HIT/MISS and leaderboard formulas that count push/void as wins. |
| `pull-slips` | Copy bet-slip screenshots from the Drive folder to `data/raw/slips/`. |
| `read-slips` | Claude reads the screenshots and rewrites each pick with the real name and exact line. |
| `push-grades --week N` | Write that week's grades (the agent's, or my review decisions) into the sheet's **blank** Result cells. Never replaces a result that is already there. `grade --week N --push` does both steps. |
| `fix-results` | Apply the hand-reviewed corrections in `data/result_corrections.json`. The only command that can change an existing W/L. |

Tests: `python -m pytest` (93 tests, no network or API calls).

## A normal week

    python -m commish import-sheet          # pull the latest picks
    python -m commish grade --week last     # agent grades, finds who buys next
    python -m commish review --week 13      # I decide anything it was unsure of
    python -m commish push-grades --week 13 # write the grades into the sheet
    python -m commish recap --week 13       # draft the group-chat message
    git add data site && git commit -m "Week 13" && git push    # site redeploys

## Where the data comes from

- **Picks, results, payers, parlay odds:** our league's Google Sheet. The raw
  sheet is never committed; only cleaned JSON is.
- **Fantasy scores (who buys next week):** Sleeper's public league API.
- **Player stats:** Sleeper's weekly stats. **Final scores:** ESPN's public
  scoreboard. Both are free and keyless; exact endpoints are in
  `docs/DATA_SOURCES.md`.
- **Exact lines for old picks:** bet-slip screenshots, read by Claude and
  written back to the sheet after I approve each change.

These are real results from a real league, not sample data.

## Rules the code enforces

- A human result beats the agent. My review decision beats both.
- No line in the pick text means "needs review: no line recorded". The model
  is not even called.
- A push or a voided leg counts as a win (league rule).
- Payouts are computed from recorded odds on a $10 stake. No odds, no number.
- Money is only recorded. Nothing here moves money, sends messages, or takes picks.

## More

- `docs/ARCHITECTURE.md`: every file and how data flows through them
- `docs/BUILD_LOG.md`: decisions, bugs, and what the AI got wrong
- `docs/LIMITS.md`: where it breaks at 10x and what I'd do next
- `docs/DATA_SOURCES.md`: the endpoints, checked before building on them
- `docs/SHEET_WRITE_SETUP.md`: Google service-account setup
- `SAFETY_CHECKLIST.md`: safety pass results
