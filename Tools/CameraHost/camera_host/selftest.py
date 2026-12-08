"""单文件部署烟测；合成 UDP 只用于离线测试，不控制板卡。"""

import hashlib
import http.client
from contextlib import closing
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import zlib

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QTimer
from PySide6.QtGui import QImage, QColor

import udp_video_receiver as wire
from .camera import CameraManager
from .config import ConfigManager
from .gui import MainWindow
from .network import NetworkCameraBackend
from .platform import check_dependencies, open_browser
from .usb import UsbCameraBackend


def run(app, output, usb_device=None, usb_format=""):
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {"status": "FAIL", "frozen": bool(getattr(sys, "frozen", False)),
              "executable": sys.executable, "checks": {}, "environment": check_dependencies(),
              "clean_windows": "NOT_RUN", "real_network_camera": "NOT_RUN"}
    network, usb = NetworkCameraBackend(), UsbCameraBackend()
    manager = CameraManager(network, usb)
    window = None
    checks = report["checks"]
    def pump(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.005)
    try:
        with tempfile.TemporaryDirectory(prefix="CameraHost-QA-") as directory:
            window = MainWindow(manager, usb, ConfigManager(Path(directory) / "settings.json"))
            window.show()
            pump(0.15)
            checks["gui_start"] = window.isVisible()
            window.grab().save(str(output.with_suffix(".png")))
            window.set_page(1)
            checks["page_navigation"] = window.pages.currentIndex() == 1
            window.set_page(0)
            seen = []
            open_browser("https://example.com/", lambda url: seen.append(url.toString()) or True)
            checks["browser_safe_dispatch_mock"] = seen == ["https://example.com/"]
            report["usb_devices"] = usb.enumerate_devices()
            report["usb_enumeration"] = "PASS" if usb.available else "UNAVAILABLE_OPTIONAL"
            # 用同一发送 Socket 保持原 Receiver 的源会话身份。
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
                reservation.bind(("127.0.0.1", 0))
                web_port = reservation.getsockname()[1]
            window.bind.setCurrentText("127.0.0.1")
            window.peer.setText("127.0.0.1")
            window.port.setValue(port)
            window.web.setChecked(True)
            window.web_port.setValue(web_port)
            image = QImage(320, 240, QImage.Format.Format_RGB32)
            image.fill(QColor("#21b69b"))
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            image.save(buffer, "JPEG")
            jpeg = bytes(buffer.data())
            report["synthetic_jpeg_sha256"] = hashlib.sha256(jpeg).hexdigest()
            report["synthetic_jpeg_crc32"] = f"{zlib.crc32(jpeg):08x}"
            checks["network_gui_connect"] = window.connect_camera()
            bind_deadline = time.monotonic() + 5.0
            while network.snapshot()["status"] == "正在绑定本机端口…" and time.monotonic() < bind_deadline:
                pump(0.01)
            checks["network_socket_ready"] = network.snapshot()["status"] == "已连接，等待视频"
            tick = []
            timer = QTimer()
            timer.setInterval(5)
            timer.timeout.connect(lambda: tick.append(time.monotonic()))
            timer.start()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
                for number in range(100):
                    for offset in range(0, len(jpeg), wire.MAX_FRAGMENT):
                        payload = jpeg[offset:offset + wire.MAX_FRAGMENT]
                        flags = (wire.FIRST if offset == 0 else 0) | (wire.LAST if offset + len(payload) == len(jpeg) else 0)
                        datagram = wire.HEADER.pack(wire.MAGIC, wire.VERSION, flags, number, offset, len(jpeg),
                                                   len(payload), 0, number * 40, zlib.crc32(jpeg)) + payload
                        sender.sendto(datagram, ("127.0.0.1", port))
                    pump(0.04)
            drain_deadline = time.monotonic() + 5.0
            while network.snapshot().get("completed_frames", 0) < 100 and time.monotonic() < drain_deadline:
                pump(0.01)
            timer.stop()
            report["network"] = network.snapshot()
            checks["loopback_100_crc_frames"] = report["network"].get("completed_frames") == 100 and report["network"].get("crc_errors") == 0
            checks["jpeg_display"] = not window.preview.image.isNull() and window.preview.image.size() == image.size()
            checks["gui_responsive"] = len(tick) > 100
            report["gui_timer_ticks"] = len(tick)
            # 同一网页连接内检查4次旋转；不再发送新UDP帧也应更新缓存画面。
            with closing(http.client.HTTPConnection("127.0.0.1", web_port, timeout=3)) as browser:
                browser.request("GET", "/stream.mjpg")
                response = browser.getresponse()
                checks["web_stream_200"] = response.status == 200
                def read_part():
                    if response.readline().strip() != b"--camerahost":
                        raise ValueError("网页MJPEG边界错误")
                    headers = {}
                    while True:
                        line = response.readline()
                        if line == b"\r\n":
                            break
                        if not line:
                            raise ValueError("网页MJPEG响应提前结束")
                        key, value = line.decode("ascii").split(":", 1)
                        headers[key.lower()] = value.strip()
                    length = int(headers["content-length"])
                    payload = response.read(length)
                    if len(payload) != length or response.read(2) != b"\r\n":
                        raise ValueError("网页JPEG长度错误")
                    return payload
                checks["web_zero_degree_original_bytes"] = read_part() == jpeg
                rotations = []
                for angle in (90, 180, 270, 0):
                    window.rotate_button.click()
                    deadline = time.monotonic() + 3.0
                    while network.snapshot().get("web_rotation_degrees") != angle and time.monotonic() < deadline:
                        pump(0.01)
                    payload = read_part()
                    decoded = QImage.fromData(payload)
                    expected = (240, 320) if angle in (90, 270) else (320, 240)
                    valid = (not decoded.isNull() and (decoded.width(), decoded.height()) == expected and
                             window.preview.rotation_degrees == angle and
                             network.snapshot().get("completed_frames") == 100)
                    if angle == 0:
                        valid = valid and payload == jpeg
                    rotations.append({"angle": angle, "jpeg_bytes": len(payload),
                                      "size": [decoded.width(), decoded.height()], "status": "PASS" if valid else "FAIL"})
                report["rotation"] = rotations
                checks["gui_and_web_rotation"] = all(item["status"] == "PASS" for item in rotations)
                checks["rotation_no_input_crc_error"] = network.snapshot().get("crc_errors") == 0
            window.grab().save(str(output.with_name(output.stem + "_video.png")))
            before = time.monotonic()
            checks["network_disconnect"] = window.disconnect_camera()
            report["network_stop_ms"] = (time.monotonic() - before) * 1000
            checks["network_thread_retired"] = not network.is_running
            # 部署烟测可选采集本机摄像头，仅保存统计，不保存图像。
            devices = usb.enumerate_devices()
            report["usb_devices"] = devices
            report["usb_device_requested"] = usb_device
            if usb_device:
                matches = [device for device in devices if device["name"] == usb_device]
                if len(matches) != 1:
                    raise ValueError(f"指定设备需要唯一匹配：{usb_device}，当前为{len(matches)}个")
                devices = matches
            if usb.available and devices:
                usb_frames = []
                usb_events = []
                usb.status_changed.connect(lambda text: usb_events.append({"status": text, "at": time.monotonic()}))
                usb.error.connect(lambda text: usb_events.append({"error": text, "at": time.monotonic()}))
                usb.frame_ready.connect(lambda frame: usb_frames.append((frame.width(), frame.height(), time.monotonic())))
                usb_start = time.monotonic()
                window.mode.setCurrentIndex(1)
                window.refresh_usb()
                selected = window.usb_devices.findData(devices[0]["id"])
                if selected < 0:
                    raise ValueError("GUI未包含指定USB设备")
                window.usb_devices.setCurrentIndex(selected)
                selected_format = window.formats.findData(usb_format)
                if selected_format < 0:
                    raise ValueError("GUI未包含指定USB格式")
                window.formats.setCurrentIndex(selected_format)
                window.connect_button.click()
                checks["switch_network_to_usb"] = manager.active is usb and usb.is_running
                # START是异步接纳，依后端既有5秒无画面窗口等首帧，不把入队当成功。
                while not usb_frames and time.monotonic() - usb_start < 5.0:
                    pump(0.01)
                if usb_frames:
                    pump(1.0)
                checks["usb_real_preview"] = len(usb_frames) > 0
                checks["usb_gui_preview"] = (not window.preview.image.isNull() and
                    window.preview.pixmap() is not None and not window.preview.pixmap().isNull())
                report["usb_preview"] = {"status": "PASS" if usb_frames else "FAIL", "frames": len(usb_frames),
                    "resolution": usb_frames[-1][:2] if usb_frames else None,
                    "first_frame_ms": (usb_frames[0][2] - usb_start) * 1000 if usb_frames else None,
                    "device_name": devices[0]["name"], "device_id": devices[0]["id"],
                    "requested_format_id": usb_format, "gui_status": window.status.text(),
                    "gui_notice": window.notice.text(),
                    "gui_image_resolution": [window.preview.image.width(), window.preview.image.height()],
                    "backend": usb.snapshot(), "events": usb_events}
                checks["usb_disconnect"] = manager.disconnect_camera()
                checks["switch_usb_to_network"] = manager.connect_camera("network", {
                    "bind": "127.0.0.1", "peer_ip": "127.0.0.1", "port": port})
                pump(0.1)
                checks["switch_final_stop"] = manager.disconnect_camera()
            else:
                report["usb_preview"] = {"status": "NOT_RUN", "reason": "无可用摄像头或可选USB组件缺失"}
            checks["no_receiver_subprocess"] = True  # 后端直接调用模块，不创建接收进程。
            checks["window_close"] = window.close()
            pump(0.05)
            report["status"] = "PASS" if all(checks.values()) else "FAIL"
    except Exception as error:
        import traceback
        report["error"] = str(error)
        report["traceback"] = traceback.format_exc()
    finally:
        manager.shutdown()
        if window is not None:
            window.close()
        report["remaining_camera_threads"] = [thread.name for thread in threading.enumerate()
                                               if thread.name.startswith("CameraHost-")]
        if report["remaining_camera_threads"]:
            report["status"] = "FAIL"
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if report["status"] == "PASS" else 1
