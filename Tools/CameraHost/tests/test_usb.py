"""USB 生命周期单元测试；--hardware-report 另外执行真实设备烟测。"""

import json
import os
from pathlib import Path
import sys
import time
import unittest

os.environ.setdefault("QT_MEDIA_BACKEND", "windows")
from PySide6.QtCore import QObject, Signal, QSize, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from camera_host.usb import UsbCameraBackend

app = QApplication.instance() or QApplication([])


class FakeFormat:
    def resolution(self): return QSize(320, 240)
    def pixelFormat(self): return "JPEG"
    def minFrameRate(self): return 15.0
    def maxFrameRate(self): return 30.0


class FakeDevice:
    def __init__(self, identity=b"usb1", name="Fake USB Camera"):
        self.identity, self.name = identity, name
    def id(self): return self.identity
    def description(self): return self.name
    def videoFormats(self): return [FakeFormat()]


class FakeDevices(QObject):
    videoInputsChanged = Signal()
    inputs = []
    @classmethod
    def videoInputs(cls): return cls.inputs


class FakeCamera(QObject):
    errorOccurred = Signal(int, str)
    def __init__(self, device, parent):
        super().__init__(parent)
        self.device, self.active, self.stop_blocked = device, False, False
    def setCameraFormat(self, fmt): self.format = fmt
    def start(self): self.active = True
    def stop(self):
        if not self.stop_blocked: self.active = False
    def isActive(self): return self.active
    def errorString(self): return "test unplug"


class FakeSession(QObject):
    def setCamera(self, camera): self.camera = camera
    def setVideoSink(self, sink): self.sink = sink


class FakeSink(QObject):
    videoFrameChanged = Signal(object)


class FakeFrame:
    def __init__(self, valid=True): self.valid = valid
    def isValid(self): return self.valid
    def toImage(self):
        image = QImage(320, 240, QImage.Format.Format_RGB32)
        image.fill(0xFF336699)
        return image


def factory():
    return FakeCamera, FakeSession, FakeDevices, FakeSink


class UsbTests(unittest.TestCase):
    def setUp(self):
        FakeDevices.inputs = [FakeDevice()]
        self.backend = UsbCameraBackend(multimedia_factory=factory)
        self.errors = []
        self.backend.error.connect(self.errors.append)

    def tearDown(self):
        if self.backend._camera is not None:
            self.backend._camera.stop_blocked = False
        self.backend.stop()
        self.backend.deleteLater()
        app.processEvents()

    def test_enumeration_name_id_and_formats(self):
        devices = self.backend.enumerate_devices()
        self.assertEqual(devices[0]["id"], b"usb1".hex())
        self.assertEqual(devices[0]["name"], "Fake USB Camera")
        self.assertEqual(devices[0]["formats"][0]["width"], 320)
        self.assertEqual(devices[0]["formats"][0]["height"], 240)
        self.assertEqual(devices[0]["formats"][0]["max_fps"], 30)

    def test_start_frame_stats_and_stop(self):
        frames, stats = [], []
        self.backend.frame_ready.connect(frames.append)
        self.backend.stats_changed.connect(stats.append)
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex(), "format_id": "0"}))
        self.backend._on_frame(FakeFrame())
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].width(), 320)
        self.assertEqual(stats[-1]["height"], 240)
        self.assertTrue(self.backend.stop())
        self.assertFalse(self.backend.is_running)
        self.assertIsNone(self.backend._camera)

    def test_duplicate_start_rejected(self):
        config = {"device_id": b"usb1".hex()}
        self.assertTrue(self.backend.start(config))
        camera = self.backend._camera
        self.assertFalse(self.backend.start(config))
        self.assertIs(camera, self.backend._camera)

    def test_unknown_device_rejected(self):
        self.assertFalse(self.backend.start({"device_id": "missing"}))
        self.assertFalse(self.backend.is_running)
        self.assertTrue(self.errors)

    def test_stale_format_rejected(self):
        self.assertFalse(self.backend.start({"device_id": b"usb1".hex(), "format_id": "99"}))
        self.assertIsNone(self.backend._camera)

    def test_missing_component_is_optional_and_retryable(self):
        def missing(): raise ImportError("media DLL missing")
        other = UsbCameraBackend(multimedia_factory=missing)
        self.assertFalse(other.available)
        self.assertIn("media DLL missing", other.unavailable_reason)
        self.assertEqual(other.enumerate_devices(), [])
        self.assertFalse(other.start({}))
        other._factory = factory
        self.assertTrue(other.recheck())
        other.deleteLater()

    def test_hot_unplug_retires_session(self):
        changed = []
        self.backend.devices_changed.connect(changed.append)
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        FakeDevices.inputs = []
        self.backend._devices_updated()
        self.assertFalse(self.backend.is_running)
        self.assertIsNone(self.backend._camera)
        self.assertEqual(changed[-1], [])
        self.assertTrue(self.errors)

    def test_stop_failure_retains_resource(self):
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        camera = self.backend._camera
        camera.stop_blocked = True
        self.assertFalse(self.backend.stop())
        self.assertTrue(self.backend.is_running)
        self.assertIs(self.backend._camera, camera)
        camera.stop_blocked = False
        self.assertTrue(self.backend.stop())

    def test_camera_error_releases_and_allows_reconnect(self):
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        self.backend._on_error(1, "error")
        self.assertFalse(self.backend.is_running)
        self.assertIn("test unplug", self.errors[-1])
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))

    def test_stopped_or_invalid_frame_is_ignored(self):
        frames = []
        self.backend.frame_ready.connect(frames.append)
        self.backend._on_frame(FakeFrame())
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        self.backend._on_frame(FakeFrame(False))
        self.assertEqual(frames, [])

    def test_frame_stall_reported_once(self):
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        self.backend._started = time.monotonic() - 6
        self.backend._check_stream()
        self.backend._check_stream()
        self.assertEqual(len(self.errors), 1)

    def test_retired_session_callbacks_do_not_pollute_new_session(self):
        frames = []
        self.backend.frame_ready.connect(frames.append)
        config = {"device_id": b"usb1".hex()}
        self.assertTrue(self.backend.start(config))
        old_generation = self.backend._generation
        old_sink, old_camera = self.backend._sink, self.backend._camera
        self.assertTrue(self.backend.stop())
        self.assertTrue(self.backend.start(config))
        current_camera = self.backend._camera
        self.backend._session_frame(old_generation, old_sink, FakeFrame())
        self.backend._session_error(old_generation, old_camera, 1, "late error")
        self.assertEqual(frames, [])
        self.assertEqual(self.errors, [])
        self.assertTrue(self.backend.is_running)
        self.assertIs(self.backend._camera, current_camera)
        self.backend._session_frame(self.backend._generation, self.backend._sink, FakeFrame())
        self.assertEqual(len(frames), 1)

    def test_failed_stop_keeps_session_callback_identity(self):
        frames = []
        self.backend.frame_ready.connect(frames.append)
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        camera, sink, generation = self.backend._camera, self.backend._sink, self.backend._generation
        camera.stop_blocked = True
        self.assertFalse(self.backend.stop())
        self.assertEqual(self.backend._generation, generation)
        self.assertIs(self.backend._sink, sink)
        self.backend._session_frame(generation, sink, FakeFrame())
        self.assertEqual(len(frames), 1)
        camera.stop_blocked = False
        self.assertTrue(self.backend.stop())

    def test_snapshot_capture_counters_are_values_and_reset_on_start(self):
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        self.backend._on_frame(FakeFrame(False))
        self.backend._on_frame(FakeFrame())
        snapshot = self.backend.snapshot()
        self.assertEqual(snapshot["received_video_frames"], 2)
        self.assertEqual(snapshot["invalid_video_frames"], 1)
        self.assertEqual(snapshot["image_conversion_errors"], 0)
        self.assertEqual(snapshot["frames"], 1)
        self.assertTrue(snapshot["camera_active"])
        self.assertIsNotNone(snapshot["first_frame_ms"])
        snapshot["frames"] = 999
        self.assertEqual(self.backend.snapshot()["frames"], 1)
        self.assertTrue(self.backend.stop())
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        self.assertEqual(self.backend.snapshot()["received_video_frames"], 0)
        self.assertEqual(self.backend.snapshot()["frames"], 0)
        self.assertIsNone(self.backend.snapshot()["first_frame_ms"])

    def test_snapshot_conversion_failure_and_last_error(self):
        class EmptyFrame(FakeFrame):
            def toImage(self): return QImage()
        class BrokenFrame(FakeFrame):
            def toImage(self): raise RuntimeError("conversion failure")
        self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
        self.backend._on_frame(EmptyFrame())
        self.backend._on_frame(BrokenFrame())
        self.assertEqual(self.backend.snapshot()["received_video_frames"], 2)
        self.assertEqual(self.backend.snapshot()["image_conversion_errors"], 2)
        self.assertEqual(self.backend.snapshot()["frames"], 0)
        self.backend._on_error(1, "error")
        self.assertIn("test unplug", self.backend.snapshot()["last_error"])
        self.assertFalse(self.backend.snapshot()["running"])
        self.assertFalse(self.backend.snapshot()["camera_active"])

    def test_twenty_switch_cycles_no_live_objects(self):
        for _ in range(20):
            self.assertTrue(self.backend.start({"device_id": b"usb1".hex()}))
            self.assertTrue(self.backend.stop())
            app.processEvents()
            self.assertIsNone(self.backend._session)


def hardware_probe(path):
    backend = UsbCameraBackend()
    devices = backend.enumerate_devices()
    report = {"kind": "real_windows_qt_multimedia", "devices": devices,
              "physical_hot_unplug": "NOT_RUN", "two_camera_switch": "NOT_RUN", "cycles": []}
    if not devices:
        report["status"] = "NOT_RUN"
        report["reason"] = backend.unavailable_reason or "No USB camera enumerated"
    else:
        for cycle in range(3):
            frames, errors, stats = [], [], []
            def received(image): frames.append((time.monotonic(), image.width(), image.height()))
            backend.frame_ready.connect(received)
            backend.error.connect(errors.append)
            backend.stats_changed.connect(stats.append)
            started = backend.start({"device_id": devices[0]["id"]})
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                app.processEvents()
                time.sleep(0.005)
            stopped = backend.stop()
            backend.frame_ready.disconnect(received)
            backend.error.disconnect(errors.append)
            backend.stats_changed.disconnect(stats.append)
            elapsed = frames[-1][0] - frames[0][0] if len(frames)>1 else 0
            report["cycles"].append({"started": started, "stopped": stopped, "frames": len(frames),
                "fps": (len(frames)-1)/elapsed if elapsed else 0,
                "resolution": list(frames[-1][1:]) if frames else None, "errors": errors,
                "status": "PASS" if started and stopped and len(frames)>=10 and not errors else "FAIL"})
            app.processEvents()
        report["status"] = "PASS" if all(c["status"] == "PASS" for c in report["cycles"]) else "FAIL"
    backend.stop()
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    if len(sys.argv)>2 and sys.argv[1] == "--hardware-report":
        raise SystemExit(hardware_probe(sys.argv[2]))
    unittest.main(verbosity=2)
