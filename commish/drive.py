"""pull-slips: copies bet-slip screenshots from a Google Drive folder to data/raw/slips/.

Uses the same service account as the sheet writer, with READ-ONLY Drive access.
The service account only sees folders shared with its email, so this cannot
browse the rest of my Drive. data/raw/ is gitignored: screenshots are never
committed or published.
"""
import sys

from . import config, slips

DRIVE_API = "https://www.googleapis.com/drive/v3/files"
READ_ONLY = ["https://www.googleapis.com/auth/drive.readonly"]


def drive_session():
    """A requests-style session that adds the service account's login to each call."""
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.service_account import Credentials
    if not config.GOOGLE_KEY_FILE.exists():
        sys.exit(f"No Google key file at {config.GOOGLE_KEY_FILE}. See docs/SHEET_WRITE_SETUP.md.")
    credentials = Credentials.from_service_account_file(str(config.GOOGLE_KEY_FILE), scopes=READ_ONLY)
    return AuthorizedSession(credentials)


def list_folder(session, folder_id):
    """[{id, name, size}] for every file directly inside the folder."""
    files, page_token = [], None
    while True:
        params = {"q": f"'{folder_id}' in parents and trashed = false",
                  "fields": "nextPageToken, files(id, name, size)", "pageSize": 200,
                  "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
        if page_token:
            params["pageToken"] = page_token
        response = session.get(DRIVE_API, params=params, timeout=60)
        if response.status_code in (403, 404):
            sys.exit("Google Drive refused the request. Check that the Google Drive API is enabled for "
                     "the project and the folder is shared with the service account's email. "
                     f"Google said: {response.json().get('error', {}).get('message', response.text)[:300]}")
        response.raise_for_status()
        data = response.json()
        files += data.get("files", [])
        page_token = data.get("nextPageToken")
        if not page_token:
            return files


def pull_slips(session=None, folder_id=None, target=None):
    """Download new or changed screenshots. Returns (downloaded, skipped, ignored) name lists."""
    folder_id = folder_id or config.DRIVE_SLIPS_FOLDER
    target = target or config.SLIPS_DIR
    if not folder_id:
        sys.exit("DRIVE_SLIPS_FOLDER is not set in .env (the folder's id or its whole URL).")
    session = session or drive_session()
    target.mkdir(parents=True, exist_ok=True)

    downloaded, skipped, ignored = [], [], []
    for item in list_folder(session, folder_id):
        name = item["name"]
        # Only files named like a slip (Week5_P1.png) are taken. Path() keeps just the
        # final part of the name, so an odd Drive file name can never write outside the folder.
        destination = target / slips.safe_name(name)
        if slips.slip_key(name) is None:
            ignored.append(name)
            continue
        if destination.exists() and str(destination.stat().st_size) == item.get("size"):
            skipped.append(name)  # already have this exact file
            continue
        response = session.get(f"{DRIVE_API}/{item['id']}", params={"alt": "media", "supportsAllDrives": "true"},
                               timeout=120)
        response.raise_for_status()
        destination.write_bytes(response.content)
        downloaded.append(name)
    return downloaded, skipped, ignored
