# Mover Control Web App

Dash dashboard for the existing mover controller. The repository-level README
continues to describe the CLI; this document covers the web application.

## Features

- Stage status, servo power, speed, target position, and alarm reset through
  `../mover-ctrl.py`.
- Webcam stream with zoom, pan/tilt, focus controls, and JPEG snapshots.
- Snapshot downloads and background uploads to Google Drive.
- KVC reference position calculated from momentum.

The stage controls and KVC reference calculation are independent. Entering a
momentum does not move the stage.

## Installation and startup

The current installation uses Python 3.9.25. The direct dependency versions used
there are listed in `requirements.txt`. Camera focus control also requires
`v4l2-ctl` on the host.

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r web-app/requirements.txt
cd web-app
python app.py
```

The dashboard uses port 8050. The current entry point binds to all interfaces and
enables Dash debug mode; use the intended trusted control network.

The CLI must be executable and have permission to access its configured serial
device. The application user also needs access to the webcam. Starting the app
opens the camera, and opening the dashboard requests controller status.

Restart the app and reload the browser after changing its Python source files.

## Local configuration

`config.py` loads an optional `.env` in the repository root:

```dotenv
DATABASE_NAME=mover_dashboard.db
WEBCAM_INDEX=0
```

These are the defaults. A relative database path is resolved against the
repository root; an absolute path is also supported. The app creates its SQLite
tables on startup, but the database's parent directory must already exist.

### Stage position state

The CLI requires a local `offset.txt` in the repository root, containing two
finite numbers:

```text
<offset_mm> <last_saved_position_mm>
```

Restore the stage's established local state before using the controller. Do not
replace an existing stage's values with example values or values from another
stage. This file is runtime state and is intentionally excluded from Git.

The CLI subtracts the offset when reporting positions. Servo OFF records the
displayed position; servo ON recalculates the offset to preserve that position.
The web app does not normalize or rewrite the offset when refreshing status.

## Snapshots and Google Drive

Enter a label in the field above **Take Snapshot (.jpg)**. Each snapshot is
downloaded by the browser and queued for upload to the matching label folder
under the configured Drive parent folder. Blank or whitespace-only labels use
`nolabel`. The label is kept for the browser session.

The status below the button changes from `Drive: uploading…` to
`Drive: saved to <label>`, or reports a failure. A Drive failure does not prevent
the browser download. Uploads are queued in memory; wait for completion before
restarting the app.

### Apps Script receiver

The receiver source is in `apps-script/Code.gs`. For a new installation:

1. Create a parent folder in the destination Google account's Drive.
2. Create a standalone Apps Script project using the same account.
3. Copy `Code.gs` into the project and replace `YOUR_DRIVE_FOLDER_ID` with the
   parent folder ID in the Apps Script editor.
4. Run `setup` and authorize access. It creates an `UPLOAD_KEY` script property.
5. Deploy as a web app, with **Execute as: Me** and **Who has access: Anyone**.
6. Copy the deployment URL ending in `/exec` and the `UPLOAD_KEY` property value
   into the private host configuration below.

Use Apps Script's default Cloud project for this setup. The receiver checks the
shared key before accessing Drive and reuses existing label folders. Repeated
requests with the same filename return the existing file rather than creating
a duplicate.

See the [Apps Script web app documentation](https://developers.google.com/apps-script/guides/web)
for deployment details.

### Private host configuration

The running application user's home directory must contain:

```text
~/.config/mover-ctrl/
├── drive-upload.json
└── drive-upload-key
```

For a new installation, copy `drive-upload.example.json` to the private
configuration directory and edit its placeholders. Set `proxy` to the local
HTTP proxy URL when required, or leave it as `null`.

Save only the `UPLOAD_KEY` value in `drive-upload-key`. Restrict the directory
permissions to `700` and both files to `600`. Keep deployment URLs, keys, and
site-specific proxy settings out of the repository.

The uploader uses Python's standard library and applies the proxy only to its
own HTTP requests. It retries connection failures up to three attempts. Google
OAuth client JSON files are not required by this Apps Script integration.

## KVC position reference

The graph and accepted input range are fixed at **600–1000 MeV/c**.
The reference gives the KVC x-position in Geant4 coordinates at **z = 610 mm**:

```text
x [mm] = 4.7141e-04 × mom² - 1.05059056 × mom + 729.633891
```

No fit uncertainties are displayed. These values are a reference; the KVC
position still needs adjustment during beam time.

## Files

- `app.py`: application entry point and startup.
- `layout.py`: dashboard layout.
- `callbacks.py`: UI callbacks and KVC reference calculation.
- `hardware.py`: CLI subprocess wrappers.
- `streaming.py`: camera capture and video stream.
- `database.py`: SQLite event log and legacy graph-data helpers.
- `config.py`: paths, environment configuration, and shared state.
- `drive_upload.py`: background upload queue and status.
- `apps-script/Code.gs`: Google-side receiver template.

The local development copy `../dev_web-app/`, legacy `old_app.py`, credentials,
databases, snapshots, caches, and controller runtime state are excluded from
this addition.
