import base64
from collections import deque
import hmac
import math
from pathlib import Path
import re
import subprocess
import threading
import time

import cv2
from flask import jsonify, request
import config

_capture_lock = threading.Lock()
_frames = threading.Condition()
_raw_frame = None
_frame_started = 0.0
_frame_number = 0
_key_file = Path.home() / ".config" / "mover-ctrl" / "capture-key"
_control_names = ("zoom_absolute", "pan_absolute", "tilt_absolute",
                  "focus_absolute", "focus_automatic_continuous")


class CaptureError(Exception):
    pass


class RestoreError(CaptureError):
    pass


class FocusError(CaptureError):
    pass


def publish_raw_frame(frame, started):
    global _raw_frame, _frame_started, _frame_number
    with _frames:
        _raw_frame = frame
        _frame_started = started
        _frame_number += 1
        _frames.notify_all()


def camera_ready():
    with _frames:
        return _raw_frame is not None and time.monotonic() - _frame_started < 3.0


def frame_after(not_before, timeout=5.0):
    deadline = time.monotonic() + timeout
    with _frames:
        first_number = _frame_number
        while True:
            if (_raw_frame is not None and _frame_started >= not_before
                    and _frame_number >= first_number + 3):
                return _raw_frame.copy()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CaptureError("Fresh camera frame timed out")
            _frames.wait(remaining)


def read_controls():
    try:
        result = subprocess.run(
            ["v4l2-ctl", "--device", f"/dev/video{config.WEBCAM_INDEX}",
             "--get-ctrl=" + ",".join(_control_names)],
            check=True, capture_output=True, text=True, timeout=5)
        values = {name: int(value) for name, value in re.findall(
            r"^([a-z_]+): (-?\d+)$", result.stdout, re.MULTILINE)}
        if set(values) != set(_control_names):
            raise ValueError
        return values
    except (OSError, ValueError, subprocess.SubprocessError):
        raise CaptureError("Camera controls are unavailable") from None


def set_zoom(value):
    try:
        subprocess.run(
            ["v4l2-ctl", "--device", f"/dev/video{config.WEBCAM_INDEX}",
             f"--set-ctrl=zoom_absolute={value}"],
            check=True, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        raise CaptureError("Camera zoom could not be set") from None


def set_focus_control(name, value):
    if name not in ("focus_automatic_continuous", "focus_absolute"):
        raise CaptureError("Invalid focus control")
    try:
        subprocess.run(
            ["v4l2-ctl", "--device", f"/dev/video{config.WEBCAM_INDEX}",
             f"--set-ctrl={name}={int(value)}"],
            check=True, capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        raise CaptureError("Camera focus control could not be set") from None


def sharpness(frame):
    height, width = frame.shape[:2]
    roi = frame[height // 5:4 * height // 5, width // 5:4 * width // 5]
    if roi.shape[1] > 640:
        roi = cv2.resize(roi, (640, round(roi.shape[0] * 640 / roi.shape[1])))
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_32F).var())


def wait_for_focus(settle, timeout=12.0):
    started = time.monotonic()
    deadline = started + timeout
    not_before = started + max(2.0, settle)
    samples = deque(maxlen=4)
    best_score = 0.0
    while time.monotonic() < deadline:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            frame = frame_after(not_before, timeout=remaining)
        except CaptureError:
            raise FocusError("Fresh frames did not arrive while waiting for focus") from None
        now = time.monotonic()
        score = sharpness(frame)
        if not math.isfinite(score):
            raise FocusError("Invalid focus measurement")
        best_score = max(best_score, score)
        samples.append((now, score, frame))
        if len(samples) == 4 and samples[-1][0] - samples[0][0] >= 0.9:
            scores = [sample[1] for sample in samples]
            highest, lowest = max(scores), min(scores)
            if lowest >= max(20.0, best_score * 0.8) and highest - lowest <= highest * 0.15:
                selected = max(samples, key=lambda sample: sample[1])
                return selected[2], selected[1]
        not_before = now + 0.35
    raise FocusError("Autofocus did not stabilize before the timeout")


def restore_zoom(original):
    for attempt in range(2):
        try:
            set_zoom(original)
            time.sleep(0.2)
            if read_controls()["zoom_absolute"] != original:
                raise CaptureError("Zoom readback differs")
            return
        except CaptureError:
            if attempt == 1:
                raise RestoreError("Camera zoom restoration failed") from None
            time.sleep(0.2)


def restore_camera(before):
    failure = None
    try:
        restore_zoom(before["zoom_absolute"])
    except RestoreError as error:
        failure = error
    for attempt in range(2):
        try:
            autofocus = before["focus_automatic_continuous"]
            set_focus_control("focus_automatic_continuous", autofocus)
            if not autofocus:
                set_focus_control("focus_absolute", before["focus_absolute"])
            time.sleep(0.2)
            after = read_controls()
            if after["focus_automatic_continuous"] != autofocus:
                raise CaptureError("Focus mode readback differs")
            if not autofocus and after["focus_absolute"] != before["focus_absolute"]:
                raise CaptureError("Manual focus readback differs")
            break
        except CaptureError:
            if attempt == 1:
                raise RestoreError("Camera focus restoration failed") from None
            time.sleep(0.2)
    if failure is not None:
        raise failure


def take_pair(wide, close, settle):
    before = read_controls()
    images = []
    try:
        for view, zoom in (("wide", wide), ("close", close)):
            set_zoom(zoom)
            if read_controls()["zoom_absolute"] != zoom:
                raise CaptureError("Camera zoom readback differs")
            set_focus_control("focus_automatic_continuous", 1)
            if read_controls()["focus_automatic_continuous"] != 1:
                raise FocusError("Autofocus could not be enabled")
            frame, focus_score = wait_for_focus(settle)
            ok, buffer = cv2.imencode(".jpg", frame)
            if not ok:
                raise CaptureError("JPEG encoding failed")
            images.append({"view": view, "zoom": zoom,
                           "image": base64.b64encode(buffer.tobytes()).decode("ascii"),
                           "focus_checked": True, "sharpness": round(focus_score, 2)})
    finally:
        restore_camera(before)
    after = read_controls()
    if after["zoom_absolute"] != before["zoom_absolute"]:
        raise RestoreError("Camera zoom changed before completion")
    return images, before, after


def authorized():
    try:
        key = _key_file.read_text().strip().encode("utf-8")
    except OSError:
        return False
    supplied = request.headers.get("X-KVC-Monitor-Key", "").encode("utf-8")
    return bool(key) and len(supplied) <= 512 and hmac.compare_digest(key, supplied)


def valid_request(data):
    if not isinstance(data, dict):
        return False
    request_id = data.get("request_id")
    wide, close = data.get("wide_zoom"), data.get("close_zoom")
    settle = data.get("settle_seconds")
    return (isinstance(request_id, str)
            and re.fullmatch(r"\d{8}_\d{6}_\d{6}_[0-9a-f]{12}", request_id) is not None
            and type(wide) is int and type(close) is int and 100 <= wide < close <= 400
            and type(settle) in (int, float) and math.isfinite(settle) and 0.5 <= settle <= 5)


def register_camera_api(server):
    @server.route("/api/kvc/snapshot-pair", methods=["GET", "POST"])
    def snapshot_pair():
        if not authorized():
            return jsonify(ok=False, error="unauthorized"), 403
        if request.method == "GET":
            return jsonify(ready=camera_ready(), focus_wait=True)
        if request.content_length is None or request.content_length > 4096:
            return jsonify(ok=False, error="request_too_large"), 413
        data = request.get_json(silent=True)
        if not valid_request(data):
            return jsonify(ok=False, error="invalid_request"), 400
        if not camera_ready():
            return jsonify(ok=False, error="camera_not_ready"), 503
        if not _capture_lock.acquire(blocking=False):
            return jsonify(ok=False, error="camera_busy"), 409
        try:
            images, before, after = take_pair(data["wide_zoom"], data["close_zoom"],
                                             data["settle_seconds"])
            return jsonify(ok=True, request_id=data["request_id"], restored=True,
                           original_controls=before, after_controls=after, images=images)
        except RestoreError:
            server.logger.error("KVC camera zoom/focus restoration failed; check camera settings.")
            return jsonify(ok=False, restored=False, error="restoration_failed"), 500
        except FocusError:
            server.logger.warning("KVC autofocus did not stabilize; no images returned.")
            return jsonify(ok=False, restored=True, error="focus_not_stable"), 503
        except Exception:
            server.logger.error("KVC paired camera capture failed.")
            return jsonify(ok=False, error="capture_failed"), 503
        finally:
            _capture_lock.release()
