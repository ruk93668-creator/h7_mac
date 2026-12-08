"""方向、配置兼容和真实旋转按钮回归。"""

import json
from pathlib import Path
import tempfile
import unittest

from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication

from camera_host.camera import CameraManager
from camera_host.config import ConfigManager, DEFAULTS
from camera_host.gui import MainWindow, VideoWidget
from camera_host.orientation import rotated_image, validate_rotation
from test_application import Backend

APP = QApplication.instance() or QApplication([])


class NetworkSpy(Backend):
    def __init__(self):
        super().__init__()
        self.angles = []

    def set_rotation(self, angle):
        self.angles.append(angle)


class OrientationTests(unittest.TestCase):
    def test_clockwise_angles_and_source_pixels_unchanged(self):
        image = QImage(2, 3, QImage.Format.Format_RGB32)
        colors = [QColor(name) for name in ("red", "green", "blue", "yellow", "cyan", "magenta")]
        for index, color in enumerate(colors):
            image.setPixelColor(index % 2, index // 2, color)
        expected = {
            0: [[0, 1], [2, 3], [4, 5]],
            90: [[4, 2, 0], [5, 3, 1]],
            180: [[5, 4], [3, 2], [1, 0]],
            270: [[1, 3, 5], [0, 2, 4]],
        }
        for angle, pixels in expected.items():
            output = rotated_image(image, angle)
            self.assertEqual((output.width(), output.height()), (len(pixels[0]), len(pixels)))
            for y, row in enumerate(pixels):
                for x, index in enumerate(row):
                    self.assertEqual(output.pixelColor(x, y), colors[index])
        self.assertEqual((image.width(), image.height()), (2, 3))
        self.assertEqual([image.pixelColor(x, y) for y in range(3) for x in range(2)], colors)

    def test_config_migration_persistence_and_invalid_angles(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            legacy = {key: value for key, value in DEFAULTS.items() if key != "rotation_degrees"}
            path.write_text(json.dumps(legacy), encoding="utf-8")
            manager = ConfigManager(path)
            self.assertEqual(manager.load()["rotation_degrees"], 0)
            manager.save({**DEFAULTS, "rotation_degrees": 270})
            self.assertEqual(manager.load()["rotation_degrees"], 270)
            before = path.read_bytes()
            for angle in (True, 90.0, "90", -90, 360, None):
                with self.subTest(angle=angle), self.assertRaises(ValueError):
                    manager.save({**DEFAULTS, "rotation_degrees": angle})
                self.assertEqual(path.read_bytes(), before)

    def test_preview_rotates_current_and_new_frames_but_keeps_source(self):
        widget = VideoWidget()
        widget.resize(400, 400)
        image = QImage(320, 240, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        widget.show_frame(image)
        widget.set_rotation(90)
        self.assertEqual(widget.image.size(), image.size())
        self.assertLess(widget.pixmap().width(), widget.pixmap().height())
        widget.clear_video()
        self.assertEqual(widget.rotation_degrees, 90)
        widget.show_frame(image)
        self.assertLess(widget.pixmap().width(), widget.pixmap().height())
        widget.set_rotation(0)
        self.assertGreater(widget.pixmap().width(), widget.pixmap().height())
        self.assertEqual(widget.image.pixelColor(0, 0), QColor("red"))

    def test_rotation_button_cycles_persists_and_does_not_restart_camera(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            network, usb = NetworkSpy(), Backend()
            manager = CameraManager(network, usb)
            window = MainWindow(manager, usb, ConfigManager(path))
            window.resize(980, 720)
            window.show()
            window.connect_button.click()
            before = list(network.calls)
            image = QImage(320, 240, QImage.Format.Format_RGB32)
            image.fill(QColor("blue"))
            network.frame_ready.emit(image)
            for angle in (90, 180, 270, 0):
                window.rotate_button.click()
                APP.processEvents()
                self.assertEqual(window.preview.rotation_degrees, angle)
                self.assertEqual(manager.rotation_degrees, angle)
                self.assertEqual(network.angles[-1], angle)
                self.assertEqual(ConfigManager(path).load()["rotation_degrees"], angle)
                self.assertIn(f"{angle}°", window.rotate_button.text())
                self.assertEqual(window.preview.image.size(), image.size())
            self.assertEqual(network.calls, before)
            self.assertLessEqual(window.rotate_button.geometry().right(), window.rotate_button.parentWidget().width())
            window.rotate_button.click()
            window.disconnect_button.click()
            self.assertEqual(window.preview.rotation_degrees, 90)
            self.assertTrue(window.close())
            restored_net, restored_usb = NetworkSpy(), Backend()
            restored = MainWindow(CameraManager(restored_net, restored_usb), restored_usb, ConfigManager(path))
            self.assertEqual(restored.preview.rotation_degrees, 90)
            self.assertEqual(restored_net.angles[-1], 90)
            self.assertTrue(restored.close())

    def test_invalid_rotation_rejected_before_any_backend_change(self):
        network, usb = NetworkSpy(), Backend()
        manager = CameraManager(network, usb)
        for angle in (True, -1, 360, 90.0):
            with self.subTest(angle=angle), self.assertRaises(ValueError):
                manager.set_rotation(angle)
            self.assertEqual(manager.rotation_degrees, 0)
            self.assertEqual(network.angles, [])


if __name__ == "__main__":
    unittest.main()
