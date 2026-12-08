"""适配层使用真实 Socket 和原 Receiver；不替代原协议测试。"""

from io import BytesIO
import json
from pathlib import Path
import socket
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.request import urlopen
import zlib

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "Tests" / "Ethernet" / "UdpVideo"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage, QColor
from PySide6.QtWidgets import QApplication
from camera_host.network import NetworkCameraBackend, _validated_config, _PreviewServer, _encode_jpeg
import udp_video_receiver as wire


def free_port(kind=socket.SOCK_DGRAM):
    with socket.socket(socket.AF_INET, kind) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def jpeg_bytes():
    image = QImage(320, 240, QImage.Format.Format_RGB32)
    image.fill(QColor("#3388bb"))
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "JPEG")
    return bytes(buffer.data())


def quadrant_jpeg():
    image = QImage(320, 240, QImage.Format.Format_RGB32)
    colors = [QColor("red"), QColor("green"), QColor("blue"), QColor("yellow")]
    for y in range(image.height()):
        for x in range(image.width()):
            image.setPixelColor(x, y, colors[(2 if y >= 120 else 0) + (1 if x >= 160 else 0)])
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "JPEG", 100)
    return bytes(buffer.data())


def read_web_frame(response):
    if response.readline() != b"--camerahost\r\n":
        raise AssertionError("missing multipart JPEG boundary")
    if response.readline().lower() != b"content-type: image/jpeg\r\n":
        raise AssertionError("missing JPEG content type")
    length = int(response.readline().split(b":")[1])
    if response.readline() != b"\r\n":
        raise AssertionError("missing JPEG header separator")
    jpeg = response.read(length)
    if len(jpeg) != length or response.read(2) != b"\r\n":
        raise AssertionError("incomplete JPEG body")
    return jpeg


def packets(frame_id, jpeg):
    for offset in range(0, len(jpeg), wire.MAX_FRAGMENT):
        payload = jpeg[offset:offset + wire.MAX_FRAGMENT]
        flags = (wire.FIRST if offset == 0 else 0) | (wire.LAST if offset + len(payload) == len(jpeg) else 0)
        yield wire.HEADER.pack(wire.MAGIC, wire.VERSION, flags, frame_id, offset,
                               len(jpeg), len(payload), 0, frame_id * 40, zlib.crc32(jpeg)) + payload


class NetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.jpeg = jpeg_bytes()

    def setUp(self):
        self.backend = NetworkCameraBackend()
        self.port = free_port()
        self.errors = []
        self.images = []
        self.backend.error.connect(self.errors.append)
        self.backend.frame_ready.connect(self.images.append)

    def tearDown(self):
        self.assertTrue(self.backend.stop())

    def wait(self, condition, seconds=2.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.app.processEvents()
            if condition():
                return True
            time.sleep(0.005)
        self.app.processEvents()
        return bool(condition())

    def start(self, **extra):
        result = self.backend.start({"bind": "127.0.0.1", "peer_ip": "127.0.0.1", "port": self.port, **extra})
        self.assertTrue(result)
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["status"] == "已连接，等待视频"))

    def send(self, datagrams):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            for datagram in datagrams:
                sock.sendto(datagram, ("127.0.0.1", self.port))

    def test_loopback_crc_decode_and_gui_delivery(self):
        self.start()
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: len(self.images) == 1))
        self.assertEqual((self.images[0].width(), self.images[0].height()), (320, 240))
        stats = self.backend.snapshot()
        self.assertEqual(stats["completed_frames"], 1)
        self.assertEqual(stats["crc_errors"], 0)
        self.assertEqual(stats["decode_errors"], 0)

    def test_crc_error_never_reaches_preview(self):
        self.start()
        datagrams = list(packets(1, self.jpeg))
        datagrams[-1] = datagrams[-1][:-1] + bytes([datagrams[-1][-1] ^ 1])
        self.send(datagrams)
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("crc_errors") == 1))
        self.assertEqual(self.images, [])

    def test_invalid_datagram_is_counted(self):
        self.start()
        self.send([b"not a camera packet"])
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("invalid_datagrams") == 1))
        self.assertEqual(self.images, [])

    def test_out_of_order_fragments_use_existing_receiver(self):
        self.start()
        self.send(reversed(list(packets(1, self.jpeg))))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 1))

    def test_completed_duplicate_is_not_displayed_twice(self):
        self.start()
        data = list(packets(1, self.jpeg))
        self.send(data + data)
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("retired_fragments", 0) > 0))
        self.assertEqual(self.backend.snapshot()["completed_frames"], 1)

    def test_valid_crc_invalid_jpeg_is_rejected(self):
        self.start()
        self.send(packets(1, b"not a jpeg"))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decode_errors") == 1))
        self.assertEqual(self.images, [])

    def test_port_is_exclusive(self):
        self.start()
        other = NetworkCameraBackend()
        errors = []
        other.error.connect(errors.append)
        try:
            self.assertTrue(other.start({"bind": "127.0.0.1", "peer_ip": "127.0.0.1", "port": self.port}))
            self.assertTrue(self.wait(lambda: bool(errors)))
            self.assertFalse(other.is_running)
        finally:
            self.assertTrue(other.stop())

    def test_repeated_start_is_rejected(self):
        self.start()
        self.assertFalse(self.backend.start({"port": self.port}))
        self.assertTrue(self.errors)

    def test_stop_releases_port_and_can_reconnect(self):
        for _ in range(3):
            self.start()
            self.assertTrue(self.backend.stop())
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.bind(("127.0.0.1", self.port))
        self.assertFalse(self.backend.is_running)

    def test_config_validation(self):
        for config in ({"port": 0}, {"port": 65536}, {"port": True}, {"peer_ip": "224.0.0.1"},
                       {"bind": "localhost"}, {"peer_ip": "0.0.0.0"}):
            with self.subTest(config=config):
                self.assertFalse(self.backend.start(config))
        self.assertFalse(self.backend.is_running)

    def test_optional_web_serves_exact_validated_jpeg(self):
        port = free_port(socket.SOCK_STREAM)
        self.start(web_enabled=True, web_port=port)
        self.assertTrue(self.wait(lambda: self.backend._thread.is_alive()))
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 1))
        with urlopen(f"http://127.0.0.1:{port}/stream.mjpg", timeout=2) as response:
            self.assertIn("multipart/x-mixed-replace", response.headers["Content-Type"])
            self.assertEqual(response.readline(), b"--camerahost\r\n")
            response.readline()
            length = int(response.readline().split(b":")[1])
            self.assertEqual(response.readline(), b"\r\n")
            self.assertEqual(response.read(length), self.jpeg)
        self.assertTrue(self.backend.stop())
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", port))

    def test_partial_frame_expires_without_preview(self):
        self.start()
        self.send(list(packets(1, self.jpeg))[:1])
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("timed_out_frames") == 1))
        self.assertEqual(self.images, [])
        self.assertEqual(self.backend.snapshot()["pending_frames"], 0)

    def test_stream_interruption_and_recovery(self):
        self.start()
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 1))
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["status"] == "视频中断，等待相机恢复", 3.5))
        self.send(packets(2, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 2))
        self.assertEqual(self.backend.snapshot()["status"], "接收视频中")

    def test_source_filter(self):
        self.assertTrue(self.backend.start({"bind": "127.0.0.1", "peer_ip": "127.0.0.2", "port": self.port}))
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["status"] == "已连接，等待视频"))
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("foreign_datagrams", 0) > 0))
        self.assertEqual(self.images, [])

    def test_gui_remains_responsive_and_fps_is_received_rate(self):
        self.start()
        from PySide6.QtCore import QTimer
        ticks = []
        timer = QTimer()
        timer.setInterval(5)
        timer.timeout.connect(lambda: ticks.append(time.monotonic()))
        timer.start()
        def sender():
            # 连续会话保持同一个源端口，符合原 Receiver 的 active_peer 契约。
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                for index in range(1, 11):
                    for datagram in packets(index, self.jpeg):
                        sock.sendto(datagram, ("127.0.0.1", self.port))
                    time.sleep(0.04)
        thread = threading.Thread(target=sender)
        thread.start()
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 10))
        thread.join()
        timer.stop()
        self.assertGreater(len(ticks), 10)
        self.assertGreater(self.backend.snapshot()["fps"], 15)
        self.assertLess(self.backend.snapshot()["fps"], 35)

    def test_web_port_failure_does_not_stop_network(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            self.start(web_enabled=True, web_port=occupied.getsockname()[1])
            self.assertTrue(self.wait(lambda: bool(self.errors)))
            self.send(packets(1, self.jpeg))
            self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 1))
            self.assertTrue(self.backend.is_running)

    def test_receive_thread_creation_failure_rolls_back(self):
        with patch("camera_host.network.threading.Thread.start", side_effect=RuntimeError("thread budget exhausted")):
            self.assertFalse(self.backend.start({"bind": "127.0.0.1", "peer_ip": "127.0.0.1", "port": self.port}))
        self.assertIsNone(self.backend._thread)
        self.assertFalse(self.backend.is_running)
        self.assertTrue(self.backend.stop())
        self.assertTrue(self.errors)
        self.start()

    def test_web_thread_creation_failure_releases_listener(self):
        port = free_port(socket.SOCK_STREAM)
        with patch("camera_host.network.threading.Thread.start", side_effect=RuntimeError("thread budget exhausted")):
            with self.assertRaises(RuntimeError):
                _PreviewServer(port)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", port))

    def test_four_slow_web_clients_are_retired_before_stop_returns(self):
        port = free_port(socket.SOCK_STREAM)
        self.start(web_enabled=True, web_port=port)
        self.assertTrue(self.wait(lambda: self.backend._preview is not None))
        preview = self.backend._preview
        clients = []
        try:
            for _ in range(4):
                client = socket.create_connection(("127.0.0.1", port), timeout=1)
                client.sendall(b"GET /stream.mjpg HTTP/1.1\r\nHost: localhost\r\n")
                clients.append(client)
            self.assertTrue(self.wait(lambda: len(preview.clients) == 4))
            workers = tuple(preview.clients)
            self.assertEqual(len(workers), 4)
            started = time.monotonic()
            self.assertTrue(self.backend.stop())
            self.assertLess(time.monotonic() - started, 1.5)
            self.assertFalse(preview.worker.is_alive())
            self.assertFalse(any(worker.is_alive() for worker in workers))
            self.assertEqual(preview.clients, {})
            self.assertIsNone(self.backend._preview)
            self.assertFalse(self.backend.is_running)
        finally:
            for client in clients:
                client.close()

    def test_unretired_web_owner_blocks_reconnect_and_can_retry_stop(self):
        preview = Mock()
        preview.close.return_value = False
        self.backend._preview = preview
        self.assertFalse(self.backend.stop())
        self.assertTrue(self.backend.is_running)
        self.assertIs(self.backend._preview, preview)
        self.assertFalse(self.backend.start({"port": self.port}))
        preview.close.return_value = True
        self.assertTrue(self.backend.stop())
        self.assertIsNone(self.backend._preview)
        self.assertFalse(self.backend.is_running)
        self.start()

    def test_optional_web_constructor_error_does_not_stop_udp(self):
        with patch("camera_host.network._PreviewServer", side_effect=RuntimeError("thread budget exhausted")):
            self.start(web_enabled=True)
            self.assertTrue(self.wait(lambda: bool(self.errors)))
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot().get("decoded_frames") == 1))
        self.assertTrue(self.backend.is_running)

    def test_missing_local_ip_fails_without_hanging(self):
        self.assertTrue(self.backend.start({"bind": "192.0.2.1", "peer_ip": "192.0.2.2", "port": self.port}))
        self.assertTrue(self.wait(lambda: bool(self.errors)))
        self.assertFalse(self.backend.is_running)

    def test_rotation_validation_and_start_config(self):
        for angle in (-90, 45, 360, True, "90", None):
            with self.subTest(angle=angle):
                with self.assertRaises(ValueError):
                    self.backend.set_rotation(angle)
                self.assertFalse(self.backend.start({"rotation_degrees": angle}))
        self.start(rotation_degrees=270)
        self.assertEqual(self.backend.snapshot()["rotation_degrees"], 270)
        self.assertIsNone(self.backend.snapshot()["web_rotation_degrees"])

    def test_web_rotation_four_angles_uses_same_frame_and_returns_original_bytes(self):
        port = free_port(socket.SOCK_STREAM)
        jpeg = quadrant_jpeg()
        self.start(web_enabled=True, web_port=port)
        self.send(packets(1, jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_degrees"] == 0))
        receiver_thread, udp_socket, preview = self.backend._thread, self.backend._socket, self.backend._preview
        source_image = self.backend._latest
        with urlopen(f"http://127.0.0.1:{port}/stream.mjpg", timeout=2) as response:
            self.assertEqual(read_web_frame(response), jpeg)
            # 每次继续读同一HTTP连接；没有新UDP帧也必须重新发布当前图像。
            expected = {
                90: [(0, 0, 255), (255, 0, 0), (255, 255, 0), (0, 128, 0)],
                180: [(255, 255, 0), (0, 0, 255), (0, 128, 0), (255, 0, 0)],
                270: [(0, 128, 0), (255, 255, 0), (255, 0, 0), (0, 0, 255)],
            }
            for angle in (90, 180, 270, 0):
                self.backend.set_rotation(angle)
                self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_degrees"] == angle))
                data = read_web_frame(response)
                if angle == 0:
                    self.assertEqual(data, jpeg)
                    continue
                image = QImage.fromData(data)
                self.assertFalse(image.isNull())
                self.assertEqual((image.width(), image.height()), (240, 320) if angle in (90, 270) else (320, 240))
                points = [(image.width() // 4, image.height() // 4),
                          (image.width() * 3 // 4, image.height() // 4),
                          (image.width() // 4, image.height() * 3 // 4),
                          (image.width() * 3 // 4, image.height() * 3 // 4)]
                for point, color in zip(points, expected[angle]):
                    actual = image.pixelColor(*point)
                    self.assertLess(max(abs(component - wanted) for component, wanted in
                                        zip((actual.red(), actual.green(), actual.blue()), color)), 15)
        stats = self.backend.snapshot()
        self.assertEqual(stats["completed_frames"], 1)
        self.assertEqual(stats["decoded_frames"], 1)
        self.assertEqual(stats["crc_errors"], 0)
        self.assertEqual(stats["web_rotation_errors"], 0)
        self.assertEqual((stats["width"], stats["height"]), (320, 240))
        self.assertIs(self.backend._thread, receiver_thread)
        self.assertIs(self.backend._socket, udp_socket)
        self.assertIs(self.backend._preview, preview)
        self.assertIs(self.backend._latest, source_image)
        self.assertEqual(len(self.images), 1)

    def test_rotation_during_encoding_cannot_publish_old_angle(self):
        port = free_port(socket.SOCK_STREAM)
        self.start(web_enabled=True, web_port=port)
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_degrees"] == 0))
        preview = self.backend._preview
        started, release = threading.Event(), threading.Event()
        def encode(image):
            if image.width() == 240:
                started.set()
                if not release.wait(1):
                    raise RuntimeError("test encode was not released")
            return _encode_jpeg(image)
        with patch("camera_host.network._encode_jpeg", side_effect=encode):
            try:
                self.backend.set_rotation(90)
                self.assertTrue(self.wait(started.is_set))
                self.backend.set_rotation(180)
                release.set()
                self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_degrees"] == 180))
                self.assertEqual(preview.sequence, 2)  # 原0度和最终180度，过期90度未发布。
            finally:
                release.set()
        self.assertEqual(self.backend.snapshot()["completed_frames"], 1)

    def test_web_encoding_failure_preserves_udp_and_last_valid_frame(self):
        port = free_port(socket.SOCK_STREAM)
        self.start(web_enabled=True, web_port=port)
        self.send(packets(1, self.jpeg))
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_degrees"] == 0))
        preview = self.backend._preview
        with patch("camera_host.network._encode_jpeg", side_effect=ValueError("injected JPEG encode failure")):
            self.backend.set_rotation(90)
            self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_errors"] == 1))
            self.assertTrue(self.backend.is_running)
            self.assertEqual(preview.jpeg, self.jpeg)
            self.assertEqual(preview.sequence, 1)
            self.assertEqual(self.backend.snapshot()["web_rotation_degrees"], 0)
            self.assertEqual(self.backend.snapshot()["completed_frames"], 1)
            self.assertEqual(self.backend.snapshot()["crc_errors"], 0)
        self.backend.set_rotation(180)
        self.assertTrue(self.wait(lambda: self.backend.snapshot()["web_rotation_degrees"] == 180))
        self.assertEqual(preview.sequence, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
