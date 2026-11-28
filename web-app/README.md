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

## Paired camera capture API

`camera_api.py` exposes `/api/kvc/snapshot-pair` for the pigem worker.
Restart the web app after adding this module. The API is inactive until called;
it does not schedule captures or upload to Drive by itself.

Both GET and POST require the `X-KVC-Monitor-Key` request header. Its value
must match `~/.config/mover-ctrl/capture-key` for the application user. This
is a dedicated camera key, separate from the Drive upload key. Provision it
from the pigem worker's private `config/capture-key` and keep mode 600.

GET reports `{"ready": true, "focus_wait": true}` when fresh camera frames are available;
it does not change camera settings. POST accepts:

```json
{
  "request_id": "20261129_120000_000000_0123456789ab",
  "wide_zoom": 100,
  "close_zoom": 175,
  "settle_seconds": 1.0
}
```

The response contains two base64 JPEGs with `view` and `zoom` metadata,
the same request ID, and `restored: true`. Camera-side zoom is applied before
each capture and the original zoom is restored and checked in a `finally`
block. Autofocus is temporarily enabled for each view. The previous focus mode and,
when originally in manual mode, its manual focus position are restored afterward.
Pan, tilt, and stage position are not set by this API. The live video view
changes briefly during capture.

The existing camera thread publishes its latest raw frame by reference. There
is no second camera stream or new per-frame image copy. JPEG encoding and frame
copies happen only on a capture request. Returned images bypass the dashboard's
software zoom/crop. Stale frames are rejected, and concurrent requests receive
HTTP 409 instead of creating an unbounded queue.

After a zoom change, the API waits at least two seconds and samples center-image
sharpness at low frequency. Four samples must remain stable for about one second
and must not be substantially below the best score observed for that view. The
sharpest frame in the stable window is encoded. Each view has a twelve-second
limit; failure returns HTTP 503 with `focus_not_stable` and no images. This camera
does not expose a focus-complete status, so image stability is a heuristic rather
than a guarantee that a particular object is in focus. Successful images include
`focus_checked: true` and a `sharpness` score. Zoom and focus restoration is checked
on both success and failure. Restart the app to activate this behavior.

The pigem worker handles the ten-minute schedule and Drive upload. Use GET for
readiness checks before enabling periodic capture. API tests mock hardware:

```bash
cd web-app
python -m unittest discover -s tests -p test_camera_api.py -v
```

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

For automatic recording, callers can supply an optional `subfolder` field in
`YYYY-MM-DD` form. Sending `label: "auto-record"` and `subfolder: "2026-11-29"`
stores the image under `auto-record/2026-11-29/`. Manual snapshots omit this
field and retain their existing one-level label folders. Successful responses
include the resulting `folderPath` list. A key-authenticated request containing
`check: true` reports `dated-subfolders-v1` capability without creating files.

When updating an existing Apps Script deployment, retain its actual
`ROOT_FOLDER_ID` and `UPLOAD_KEY`. Save the updated code and update that existing
deployment to a new version. The repository template alone does not change
the live Google-side receiver.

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
- `camera_api.py`: authenticated wide/close camera capture for the pigem worker.
- `database.py`: SQLite event log and legacy graph-data helpers.
- `config.py`: paths, environment configuration, and shared state.
- `drive_upload.py`: background upload queue and status.
- `apps-script/Code.gs`: Google-side receiver template.

The local development copy `../dev_web-app/`, legacy `old_app.py`, credentials,
databases, snapshots, caches, and controller runtime state are excluded from
this addition.
