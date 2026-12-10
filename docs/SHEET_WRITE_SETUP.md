# Giving the Commish write access to the Google Sheet

Reading the sheet needs nothing but its link. Writing needs a Google
**service account**: a robot Google identity with its own email address that
you share the sheet with, exactly like sharing with a person. About 10 minutes,
done once. It is free.

## What you are creating

- A key file, `google-service-account.json`, in the project folder.
  **It is a secret.** Anyone holding it can edit the sheet. It is gitignored;
  never commit it, paste it in chat, or put it in `site/`.
- The key can only reach sheets you share with the robot's email, and the code
  asks for the Sheets permission only (not the rest of your Drive).

## Steps

1. Go to <https://console.cloud.google.com/> and sign in with the Google account
   that owns the sheet.
2. Top bar > project picker > **New project**. Name it `leparlay` > **Create**,
   then select it.
3. Menu > **APIs & Services** > **Library**. Search **Google Sheets API** >
   **Enable**.
4. Menu > **IAM & Admin** > **Service Accounts** > **Create service account**.
   Name it `commish` > **Create and continue** > skip the optional steps > **Done**.
5. Click the new account > **Keys** tab > **Add key** > **Create new key** >
   **JSON** > **Create**. A `.json` file downloads.
6. Move that file into the project folder (next to `.env`) and rename it
   `google-service-account.json`.
7. Open the file in a text editor and copy the `client_email` value. It looks like
   `commish@leparlay-123456.iam.gserviceaccount.com`.
8. Open the LeParlay Google Sheet > **Share** > paste that email > role
   **Editor** > untick "Notify people" > **Share**.

If step 5 says key creation is blocked by an organisation policy, you are signed
in with a school or work account. Use a personal Google account for the project
and share the sheet with the robot from the account that owns the sheet.

## Check it works

Nothing is written by a dry run:

    python -m commish sheet-overhaul --dry-run

Then the real thing. It prints every cell it will change and waits for `yes`:

    python -m commish sheet-overhaul

## What can write, and what it can touch

| Command | Writes | Never touches |
|---|---|---|
| `sheet-overhaul` | HIT/MISS formulas (Picks column E), the missing "Parlay:" label, Leaderboard "Correct" formulas, the Result dropdown options (W/L/P/V) | any pick text, any existing result |
| `read-slips` | pick text (Picks column B), parlay odds where none are recorded | results, formulas, odds already recorded |
| `push-grades` | **blank** result cells (Picks column C) for one week, with the agent's verdict or my review decision | any cell that already holds a result; pick text; other weeks |
| `fix-results` | an existing result (Picks column C), only for legs listed in `data/result_corrections.json` and only to the value written there | anything else; any leg not in that file |

`fix-results` is the only thing that can change a W/L. It does not take the
agent's word for anything: it writes what is in `data/result_corrections.json`,
a file edited by hand after checking each leg against the sportsbook slip.

All three commands download the sheet fresh, show the plan, ask for `yes`, and then
re-read every target cell from the live sheet. If any of them changed in the
meantime, nothing at all is written.

Google Sheets keeps its own undo: **File > Version history** restores the sheet
to how it was before any write.

## Screenshots: Google Drive folder -> `pull-slips` -> `read-slips`

The same service account can copy bet-slip screenshots out of one Drive folder.
It gets **read-only** Drive access and can only see folders shared with it.

One-time setup:

1. Google Cloud Console > **APIs & Services** > **Library** > **Google Drive API**
   > **Enable** (same `leparlay` project as before).
2. In Google Drive, open the slips folder > **Share** > paste the service
   account's email (the `client_email` in the key file, the same one the sheet
   is shared with) > role **Viewer** > **Share**.
3. Copy the folder's URL from the browser and add it to `.env`:

       DRIVE_SLIPS_FOLDER=https://drive.google.com/drive/folders/...

File names (a slip usually needs two screenshots):

    Week5_P1.png   Week5_P2.png       week 5, first parlay, parts 1 and 2
    Week5.2_P1.png Week5.2_P2.png     week 5, second parlay

Anything in the folder not named this way is ignored. Then:

    python -m commish pull-slips            # Drive folder -> data/raw/slips/
    python -m commish read-slips --dry-run  # show what would change in the sheet
    python -m commish read-slips            # asks for "yes" before writing

The screenshots land in `data/raw/slips/`, which is gitignored. They are on
your machine for the agent to read but are **not** committed: the repo is
public, and slips can show an account name, balance and bet id. For the same
reason, crop out anything you would not want sent to Anthropic's API.

## Turning it off

Unshare the sheet from the robot's email, or delete the key in Google Cloud
Console (Service Accounts > Keys). Either one makes the key file useless.
