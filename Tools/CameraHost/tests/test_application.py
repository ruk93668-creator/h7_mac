"""上层生命周期、配置和安全 URL 回归。"""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from camera_host.config import ConfigManager, DEFAULTS, validate_network
from camera_host.platform import validated_url, open_browser, check_dependencies
from camera_host.camera import CameraManager
from camera_host.gui import MainWindow


APP = QApplication.instance() or QApplication([])


class Backend(QObject):
    frame_ready = Signal(object)
    status_changed = Signal(str)
    stats_changed = Signal(dict)
    error = Signal(str)
    devices_changed = Signal(list)

    def __init__(self):
        super().__init__()
        self.is_running = False
        self.available = True
        self.can_stop = True
        self.raises = False
        self.calls = []
        self.rechecks = 0

    def start(self, config):
        self.calls.append(("start", config))
        if self.raises:
            raise RuntimeError("injected start failure")
        self.is_running = True
        return True

    def stop(self):
        self.calls.append(("stop",))
        if self.can_stop:
            self.is_running = False
        return self.can_stop

    def recheck(self):
        self.rechecks += 1
        self.available = True
        return True

    def enumerate_devices(self):
        return [{"id": "device0", "name": "Mock USB", "formats": []}] if self.available else []


class ApplicationTests(unittest.TestCase):
    def test_config_first_run_and_atomic_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = ConfigManager(Path(directory) / "nested" / "settings.json")
            self.assertEqual(manager.load(), DEFAULTS)
            manager.save({**DEFAULTS, "port": 12345})
            self.assertEqual(manager.load()["port"], 12345)
            self.assertEqual(list(manager.path.parent.glob("*.tmp")), [])

    def test_corrupt_or_unknown_config_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for data in ("broken", "[]", '{"version":2}', '{"version":1,"port":true}',
                         '{"version":1,"mode":5}', '{"version":true}'):
                path.write_text(data)
                manager = ConfigManager(path)
                self.assertEqual(manager.load(), DEFAULTS)
                self.assertTrue(manager.warning)
                self.assertEqual(path.read_text(), data)

    def test_invalid_network(self):
        for patch_value in ({"port": 0}, {"port": 65536}, {"port": True}, {"peer_ip": "0.0.0.0"},
                            {"peer_ip": "224.0.0.1"}, {"bind": "bad"}, {"web_enabled": 1}):
            with self.subTest(value=patch_value), self.assertRaises(ValueError):
                validate_network({**DEFAULTS, **patch_value})

    def test_url_accepts_only_safe_http(self):
        for url in ("http://192.168.50.2/", "https://example.com:8443/a?q=中文"):
            self.assertTrue(validated_url(url).isValid())
        for url in ("", "example.com", "file:///C:/a", "javascript:alert(1)", "https://u:p@host/",
                    "https://host:0/", "http://host:99999/", "https://x/\ncmd", 'https://x/ a'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validated_url(url)

    def test_browser_uses_system_url_api(self):
        seen = []
        open_browser("https://example.com/", lambda url: seen.append(url.toString()) or True)
        self.assertEqual(seen, ["https://example.com/"])
        with self.assertRaises(OSError):
            open_browser("https://example.com/", lambda url: False)

    def test_missing_media_does_not_block_core(self):
        with tempfile.TemporaryDirectory() as directory:
            result = check_dependencies(directory)
            if os.name == "nt":
                self.assertFalse(result["usb_available"])
                self.assertEqual(len(result["missing_media_foundation"]), 4)
            self.assertIn("local_ipv4", result)

    def test_config_access_failure_and_save_failure_preserve_file(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = ConfigManager(Path(directory) / "settings.json")
            with patch.object(Path, "exists", side_effect=PermissionError("denied")):
                self.assertEqual(manager.load(), DEFAULTS)
                self.assertTrue(manager.warning)
            manager.save(DEFAULTS)
            before = manager.path.read_bytes()
            with patch("camera_host.config.os.replace", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    manager.save({**DEFAULTS, "port": 2000})
            self.assertEqual(manager.path.read_bytes(), before)
            self.assertEqual(list(manager.path.parent.glob("*.tmp")), [])

    def test_switch_retires_old_backend(self):
        network, usb = Backend(), Backend()
        manager = CameraManager(network, usb)
        self.assertTrue(manager.connect_camera("network", DEFAULTS))
        self.assertTrue(manager.connect_camera("usb", {}))
        self.assertFalse(network.is_running)
        self.assertTrue(usb.is_running)
        self.assertTrue(manager.shutdown())
        self.assertFalse(usb.is_running)

    def test_failed_stop_preserves_owner_and_blocks_switch(self):
        network, usb = Backend(), Backend()
        manager = CameraManager(network, usb)
        manager.connect_camera("network", DEFAULTS)
        network.can_stop = False
        self.assertFalse(manager.connect_camera("usb", {}))
        self.assertIs(manager.active, network)
        self.assertFalse(usb.calls)
        network.can_stop = True
        self.assertTrue(manager.shutdown())

    def test_start_exception_retains_owner_if_cleanup_fails(self):
        network, usb = Backend(), Backend()
        network.raises = True
        network.can_stop = False
        manager = CameraManager(network, usb)
        self.assertFalse(manager.connect_camera("network", DEFAULTS))
        self.assertIs(manager.active, network)
        network.can_stop = True
        self.assertTrue(manager.shutdown())

    def test_inactive_signal_does_not_change_active_view(self):
        network, usb = Backend(), Backend()
        manager = CameraManager(network, usb)
        seen = []
        manager.status_changed.connect(seen.append)
        manager.connect_camera("usb", {})
        network.status_changed.emit("stale network")
        usb.status_changed.emit("live usb")
        self.assertNotIn("stale network", seen)
        self.assertEqual(seen[-1], "live usb")
        manager.shutdown()

    def test_gui_environment_retry_and_close_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            network, usb = Backend(), Backend()
            manager = CameraManager(network, usb)
            window = MainWindow(manager, usb, ConfigManager(Path(directory) / "settings.json"))
            window.show()
            APP.processEvents()
            usb.available = False
            window.refresh_environment()
            self.assertTrue(usb.available)
            self.assertGreater(usb.rechecks, 0)
            self.assertEqual(window.usb_devices.currentData(), "device0")
            manager.connect_camera("network", DEFAULTS)
            network.can_stop = False
            self.assertFalse(window.close())
            self.assertTrue(window.isVisible())
            network.can_stop = True
            self.assertTrue(window.close())
            APP.processEvents()

    def test_optional_usb_environment_does_not_disable_network_or_browser(self):
        state = {**check_dependencies(), "usb_available": False,
                 "missing_media_foundation": ["mf.dll", "mfplat.dll", "mfreadwrite.dll", "evr.dll"]}
        with tempfile.TemporaryDirectory() as directory, patch("camera_host.gui.check_dependencies", return_value=state):
            network, usb = Backend(), Backend()
            manager = CameraManager(network, usb)
            window = MainWindow(manager, usb, ConfigManager(Path(directory) / "settings.json"))
            window.show()
            self.assertTrue(window.connect_camera())
            self.assertIs(manager.active, network)
            window.set_page(1)
            with patch("camera_host.gui.open_browser") as opener:
                window.launch_browser()
                opener.assert_called_once()
            window.mode.setCurrentIndex(1)
            self.assertFalse(window.connect_camera())
            self.assertIsNone(manager.active)
            self.assertTrue(window.close())
            APP.processEvents()

    def test_usb_connect_button_routes_frame_to_visible_preview(self):
        with tempfile.TemporaryDirectory() as directory:
            network, usb = Backend(), Backend()
            manager = CameraManager(network, usb)
            window = MainWindow(manager, usb, ConfigManager(Path(directory) / "settings.json"))
            window.show()
            window.mode.setCurrentIndex(1)
            window.connect_button.click()
            self.assertIs(manager.active, usb)
            self.assertEqual(usb.calls[-1][1]["device_id"], "device0")
            image = QImage(320, 240, QImage.Format.Format_RGB32)
            image.fill(0xFF228877)
            usb.frame_ready.emit(image)
            APP.processEvents()
            self.assertFalse(window.preview.image.isNull())
            self.assertEqual(window.preview.image.size(), image.size())
            self.assertFalse(window.preview.pixmap().isNull())
            window.disconnect_button.click()
            self.assertIsNone(manager.active)
            self.assertTrue(window.preview.image.isNull())
            self.assertTrue(window.close())
            APP.processEvents()


if __name__ == "__main__":
    unittest.main()
