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

Both commands download the sheet fresh, show the plan, ask for `yes`, and then
re-read every target cell from the live sheet. If any of them changed in the
meantime, nothing at all is written.

Google Sheets keeps its own undo: **File > Version history** restores the sheet
to how it was before any write.

## Screenshots for `read-slips`

Put bet-slip screenshots in `data/raw/slips/` (gitignored) named by week and round:

    w05.png        week 5, first parlay
    w05-r2.png     week 5, second parlay
    w12-r1-b.png   a second screenshot of the same slip

Crop out anything you would not want sent to Anthropic's API (account balance,
name, bet id). Then:

    python -m commish read-slips --dry-run
    python -m commish read-slips

## Turning it off

Unshare the sheet from the robot's email, or delete the key in Google Cloud
Console (Service Accounts > Keys). Either one makes the key file useless.
