# Safety checklist

## Course checklist (to be filled in by Will)

Replace each line with an item from the course's checklist and tick it off.

- [ ] 1. _placeholder_
- [ ] 2. _placeholder_
- [ ] 3. _placeholder_
- [ ] 4. _placeholder_
- [ ] 5. _placeholder_
- [ ] 6. _placeholder_
- [ ] 7. _placeholder_
- [ ] 8. _placeholder_
- [ ] 9. _placeholder_
- [ ] 10. _placeholder_

## Safety pass results

Run on 2026-12-10 against the working tree and the full git history
(`git log -p --all`, 46 tracked files). Re-run before the demo if anything changes.

### Secrets

| Check | Result |
|---|---|
| `.env` is gitignored | Yes (`.gitignore` line 2) |
| `cache/` is gitignored | Yes |
| `data/raw/` (sheet + screenshots) is gitignored | Yes |
| `google-service-account.json` is gitignored | Yes |
| `recaps/` is gitignored | Yes |
| Any of those ever committed, in any commit | No |
| Pattern scan (Anthropic key, GitHub token, private key block, Google API key, AWS key): working tree / history / `site/` | 0 / 0 / 0 |
| My real Anthropic API key, searched by value | 0 / 0 / 0 |
| Service account's real email, key id and client id, by value | 0 / 0 / 0 |
| Sleeper league id, Sheet id, Drive folder id, by value | 0 / 0 / 0 |

One pattern hit that is not a secret: `docs/SHEET_WRITE_SETUP.md` contains a
made-up example address (`commish@leparlay-123456.iam.gserviceaccount.com`).

### The public site

| Check | Result |
|---|---|
| API keys or tokens anywhere under `site/` | None |
| The site calls the Anthropic API | No. `app.js` fetches only `data/season.json` and `data/report_card.json` |
| External scripts, fonts, trackers or CDNs | None. The page references no outside URL |
| All paths relative (works from the Pages sub-folder, no localhost) | Yes |
| Pick text can inject HTML | No. Everything is set with `textContent` |
| Raw pick text (`raw_text`) in `site/data/` | 0 occurrences |

### Private content

| Check | Result |
|---|---|
| Column D comments in the sheet | 3 |
| Any of the 3 in the working tree / git history / `site/` | 0 / 0 / 0 |
| Crude words in `site/` | 0 |
| Crude words in committed `data/*.json` | 0 |
| Crude words elsewhere in the repo | Only the filter's own word list (`commish/profanity.py`) and its tests, which need them to test the filter |
| Bet-slip screenshots committed | No. They can show an account balance and bet ids |
| Sleeper usernames committed | No. `data/members.json` holds roster numbers and first names only |

### What the agent is allowed to do

| Check | Result |
|---|---|
| Moves money, places bets, sends messages | No. None of that exists in the code |
| Can change a human's W/L by itself | No. Only `fix-results` can, and only from a hand-reviewed file |
| Can write its own grades to the sheet | Only into blank Result cells, through `push-grades`, after the plan is shown and approved |
| Writes to the Google Sheet without showing the plan | No. Every write prints the plan and waits for "yes" |
| Guesses when a pick has no line | No. It is marked "no line recorded" before the model is called |

### Things a reader should know are not perfect

- **`.idea/` is in the first commit.** PyCharm settings were committed before
  the ignore rule existed. They hold editor settings and local paths, no
  secrets. They were removed from tracking but remain in history.
- **The Google Sheet is shared "anyone with the link can view"** so
  `import-sheet` can download it. The link is only in `.env`, but anyone who
  obtains it can read the sheet, including the column D comments.
- **Screenshots were sent to Anthropic's API** by `read-slips`, including one
  showing a sportsbook account balance. They are not in the repo.
- **The service-account key grants edit access to the sheet.** To revoke it,
  unshare the sheet from the service account or delete the key in Google Cloud.
- **The weekly Action needs three repo secrets** and has not been run. GitHub
  masks secrets in logs; the workflow never echoes them.
