import base64
import importlib
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from flask import Flask

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
camera = importlib.import_module("camera_api")
REQUEST_ID = "20261129_120000_000000_0123456789ab"


class CameraApiTests(unittest.TestCase):
    def setUp(self):
        parent = ROOT / "data" / "camera-api-tests"
        parent.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(prefix="case-", dir=parent)
        self.addCleanup(self.temporary.cleanup)
        key = Path(self.temporary.name) / "capture-key"
        key.write_text("test-capture-key\n")
        self.patch = patch.object(camera, "_key_file", key)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.app = Flask("camera_api_tests")
        camera.register_camera_api(self.app)
        self.client = self.app.test_client()
        self.headers = {"X-KVC-Monitor-Key": "test-capture-key"}
        self.payload = {"request_id": REQUEST_ID, "wide_zoom": 100,
                        "close_zoom": 175, "settle_seconds": 1.0}
        self.state = {"zoom_absolute": 175, "pan_absolute": -28800, "tilt_absolute": 36000,
                      "focus_absolute": 572, "focus_automatic_continuous": 0}
        self.focus_patch = patch.object(camera, "set_focus_control", side_effect=self.set_focus)
        self.focus_patch.start()
        self.addCleanup(self.focus_patch.stop)
        self.wait_patch = patch.object(camera, "wait_for_focus", return_value=(np.zeros((16, 24, 3), dtype=np.uint8), 100.0))
        self.wait_patch.start()
        self.addCleanup(self.wait_patch.stop)

    def post(self, payload=None):
        return self.client.post("/api/kvc/snapshot-pair",
                                json=payload if payload is not None else self.payload,
                                headers=self.headers)

    def set_focus(self, name, value):
        self.state[name] = int(value)

    def set_zoom(self, value):
        self.state["zoom_absolute"] = value

    def test_missing_or_wrong_key_never_changes_camera(self):
        with patch.object(camera, "set_zoom") as setter:
            for headers in ({}, {"X-KVC-Monitor-Key": "wrong"}):
                response = self.client.post("/api/kvc/snapshot-pair",
                                            json=self.payload, headers=headers)
                self.assertEqual(response.status_code, 403)
        setter.assert_not_called()

    def test_missing_key_file_fails_closed(self):
        camera._key_file.unlink()
        response = self.client.get("/api/kvc/snapshot-pair", headers=self.headers)
        self.assertEqual(response.status_code, 403)

    def test_get_is_read_only(self):
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "set_zoom") as setter, \
             patch.object(camera, "read_controls") as reader:
            response = self.client.get("/api/kvc/snapshot-pair", headers=self.headers)
        self.assertEqual(response.get_json(), {"ready": True, "focus_wait": True})
        setter.assert_not_called()
        reader.assert_not_called()

    def test_invalid_parameters_never_change_camera(self):
        for changes in [{"wide_zoom": True}, {"wide_zoom": 175}, {"close_zoom": 401},
                        {"settle_seconds": 0}, {"settle_seconds": float("nan")},
                        {"request_id": "../bad"}]:
            with self.subTest(changes=changes), patch.object(camera, "set_zoom") as setter:
                response = self.post(dict(self.payload, **changes))
                self.assertEqual(response.status_code, 400)
                setter.assert_not_called()

    def test_oversized_body_rejected(self):
        response = self.post(dict(self.payload, extra="x" * 5000))
        self.assertEqual(response.status_code, 413)

    def test_camera_not_ready_never_changes_zoom(self):
        with patch.object(camera, "camera_ready", return_value=False), \
             patch.object(camera, "set_zoom") as setter:
            response = self.post()
        self.assertEqual(response.status_code, 503)
        setter.assert_not_called()

    def test_busy_capture_is_not_queued(self):
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "take_pair") as capture:
            camera._capture_lock.acquire()
            try:
                response = self.post()
            finally:
                camera._capture_lock.release()
        self.assertEqual(response.status_code, 409)
        capture.assert_not_called()

    def test_real_jpeg_encoding_and_restoration_contract(self):
        frame = np.zeros((16, 24, 3), dtype=np.uint8)
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera, "set_zoom", side_effect=self.set_zoom) as setter, \
             patch.object(camera, "frame_after", return_value=frame), \
             patch.object(camera.time, "sleep"):
            response = self.post()
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertTrue(data["restored"])
        self.assertEqual(data["request_id"], REQUEST_ID)
        self.assertEqual(data["original_controls"], data["after_controls"])
        self.assertEqual([image["view"] for image in data["images"]], ["wide", "close"])
        self.assertEqual([image["zoom"] for image in data["images"]], [100, 175])
        for image in data["images"]:
            self.assertTrue(base64.b64decode(image["image"]).startswith(b"\xff\xd8\xff"))
            self.assertTrue(image["focus_checked"])
        self.assertEqual([call.args[0] for call in setter.call_args_list], [100, 175, 175])
        self.assertFalse(camera._capture_lock.locked())

    def test_frame_failure_restores_zoom_and_releases_lock(self):
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera, "set_zoom", side_effect=self.set_zoom), \
             patch.object(camera, "wait_for_focus", side_effect=camera.FocusError("timeout")), \
             patch.object(camera.time, "sleep"):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.state["zoom_absolute"], 175)
        self.assertFalse(camera._capture_lock.locked())

    def test_encoding_failure_also_restores_zoom(self):
        with patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera, "set_zoom", side_effect=self.set_zoom), \
             patch.object(camera, "frame_after", return_value=np.zeros((2, 2, 3))), \
             patch.object(camera.cv2, "imencode", return_value=(False, None)), \
             patch.object(camera.time, "sleep"):
            with self.assertRaises(camera.CaptureError):
                camera.take_pair(100, 175, 1.0)
        self.assertEqual(self.state["zoom_absolute"], 175)

    def test_restoration_failure_is_explicit(self):
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "take_pair", side_effect=camera.RestoreError("failed")):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json(), {"ok": False, "restored": False,
                                               "error": "restoration_failed"})
        self.assertFalse(camera._capture_lock.locked())

    def test_restoration_retries_once(self):
        attempts = []
        def setter(value):
            attempts.append(value)
            if len(attempts) == 1:
                raise camera.CaptureError("temporary failure")
            self.set_zoom(value)
        with patch.object(camera, "set_zoom", side_effect=setter), \
             patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera.time, "sleep"):
            camera.restore_zoom(175)
        self.assertEqual(attempts, [175, 175])

    def test_manual_focus_is_restored_after_autofocus(self):
        def focused(_):
            self.state["focus_absolute"] = 610
            return np.zeros((16, 24, 3), dtype=np.uint8), 120.0
        with patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera, "set_zoom", side_effect=self.set_zoom), \
             patch.object(camera, "wait_for_focus", side_effect=focused), \
             patch.object(camera.time, "sleep"):
            images, before, after = camera.take_pair(100, 175, 1.0)
        self.assertEqual(after, before)
        self.assertEqual(after["focus_absolute"], 572)
        self.assertEqual(after["focus_automatic_continuous"], 0)
        self.assertTrue(all(image["focus_checked"] for image in images))

    def test_autofocus_failure_returns_no_images(self):
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera, "set_zoom", side_effect=self.set_zoom), \
             patch.object(camera, "set_focus_control"), \
             patch.object(camera.time, "sleep"):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error"], "focus_not_stable")
        self.assertNotIn("images", response.get_json())
        self.assertEqual(self.state["zoom_absolute"], 175)

    def test_focus_restore_failure_is_explicit_after_zoom_restore(self):
        def setter(name, value):
            if name == "focus_automatic_continuous" and value == 0:
                raise camera.CaptureError("restore failed")
            self.set_focus(name, value)
        with patch.object(camera, "camera_ready", return_value=True), \
             patch.object(camera, "read_controls", side_effect=lambda: dict(self.state)), \
             patch.object(camera, "set_zoom", side_effect=self.set_zoom), \
             patch.object(camera, "set_focus_control", side_effect=setter), \
             patch.object(camera.time, "sleep"):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertFalse(response.get_json()["restored"])
        self.assertEqual(self.state["zoom_absolute"], 175)

    def test_focus_wait_requires_a_stable_window(self):
        self.wait_patch.stop()
        clock = [0.0]
        frames = [np.full((4, 4, 3), i, dtype=np.uint8) for i in range(4)]
        calls = []
        def frame_after(not_before, timeout):
            calls.append(not_before)
            clock[0] = max(clock[0], not_before)
            return frames[len(calls) - 1]
        with patch.object(camera.time, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(camera, "frame_after", side_effect=frame_after), \
             patch.object(camera, "sharpness", side_effect=[100.0, 102.0, 101.0, 100.0]):
            frame, score = camera.wait_for_focus(1.0)
        self.assertIs(frame, frames[1])
        self.assertEqual(score, 102.0)
        self.assertGreaterEqual(calls[0], 2.0)
        self.assertGreaterEqual(clock[0], 3.0)

    def test_hunting_or_low_sharpness_times_out(self):
        self.wait_patch.stop()
        for scores in ([100.0, 20.0, 120.0, 25.0] * 10, [1.0] * 40):
            clock = [0.0]
            def frame_after(not_before, timeout):
                if not_before > clock[0] + timeout:
                    clock[0] += timeout
                    raise camera.CaptureError("timeout")
                clock[0] = max(clock[0], not_before)
                return np.zeros((4, 4, 3), dtype=np.uint8)
            with patch.object(camera.time, "monotonic", side_effect=lambda: clock[0]), \
                 patch.object(camera, "frame_after", side_effect=frame_after), \
                 patch.object(camera, "sharpness", side_effect=scores):
                with self.assertRaises(camera.FocusError):
                    camera.wait_for_focus(1.0, timeout=4.0)

    def test_sharpness_metric_distinguishes_blurred_edges(self):
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        frame[30:70, 30:70] = 255
        blurred = camera.cv2.GaussianBlur(frame, (9, 9), 3)
        self.assertGreater(camera.sharpness(frame), camera.sharpness(blurred))

    def test_only_zoom_control_is_written(self):
        with patch.object(camera.subprocess, "run") as run:
            camera.set_zoom(100)
        command = run.call_args.args[0]
        self.assertEqual(command[-1], "--set-ctrl=zoom_absolute=100")

    def test_publishing_keeps_reference_without_copying(self):
        frame = np.zeros((2, 3, 3), dtype=np.uint8)
        camera.publish_raw_frame(frame, time.monotonic())
        self.assertIs(camera._raw_frame, frame)
        self.assertTrue(camera.camera_ready())

    def test_stale_frame_is_not_ready(self):
        camera.publish_raw_frame(np.zeros((2, 2, 3)), time.monotonic() - 4)
        self.assertFalse(camera.camera_ready())

    def test_snapshot_waits_for_new_frames_after_settling(self):
        camera.publish_raw_frame(np.zeros((2, 2, 3)), time.monotonic() - 1)
        not_before = time.monotonic() + 0.03
        expected = np.full((2, 2, 3), 9, dtype=np.uint8)
        def producer():
            for _ in range(8):
                time.sleep(0.01)
                camera.publish_raw_frame(expected, time.monotonic())
        thread = threading.Thread(target=producer)
        thread.start()
        try:
            result = camera.frame_after(not_before, timeout=1.0)
        finally:
            thread.join()
        self.assertTrue(np.array_equal(result, expected))
        self.assertIsNot(result, expected)

    def test_missing_fresh_frames_times_out(self):
        with self.assertRaises(camera.CaptureError):
            camera.frame_after(time.monotonic() + 1, timeout=0.01)


if __name__ == "__main__":
    unittest.main()
