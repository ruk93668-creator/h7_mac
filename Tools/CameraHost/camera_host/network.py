"""网络视频适配：重组和 CRC 始终使用工程原 Receiver。"""

from collections import deque
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
import logging
import socket
import threading
import time

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, QTimer, Signal
from PySide6.QtGui import QImage, QImageReader

import udp_video_receiver as wire

from .orientation import rotated_image, validate_rotation

LOG = logging.getLogger(__name__)


def _validated_config(config):
    result = dict(config)
    result["bind"] = str(IPv4Address(config.get("bind", "192.168.50.10")))
    result["peer_ip"] = str(IPv4Address(config.get("peer_ip", "192.168.50.2")))
    if IPv4Address(result["peer_ip"]).is_unspecified or IPv4Address(result["peer_ip"]).is_multicast:
        raise ValueError("相机 IP 必须是有效单播 IPv4 地址")
    for key, default in (("port", 5600), ("web_port", 8080)):
        value = config.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
            raise ValueError(f"{key} 必须是 1–65535 的整数")
        result[key] = value
    result["web_enabled"] = bool(config.get("web_enabled", False))
    result["rotation_degrees"] = validate_rotation(config.get("rotation_degrees", 0))
    return result


def _decode_jpeg(jpeg):
    # 先读尺寸再解码，限制 CRC 正确但尺寸异常的 JPEG 内存开销。
    buffer = QBuffer()
    buffer.setData(QByteArray(jpeg))
    buffer.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buffer, b"JPEG")
    size = reader.size()
    if size.width() <= 0 or size.height() <= 0 or size.width() * size.height() > wire.DISPLAY_MAX_PIXELS:
        return QImage()
    return reader.read()


def _encode_jpeg(image):
    buffer = QBuffer()
    if image.isNull() or not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "JPEG", 90):
        raise ValueError("无法编码旋转后的网页图像")
    return bytes(buffer.data())


class _PreviewServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False

    def __init__(self, port):
        self.changed = threading.Condition()
        self.sequence = 0
        self.jpeg = None
        self.closed = False
        self.slots = threading.BoundedSemaphore(4)
        self.clients = {}
        self.client_lock = threading.Lock()
        self.close_lock = threading.Lock()
        super().__init__(("127.0.0.1", port), _PreviewHandler)
        self.socket.settimeout(0.05)
        self.worker = threading.Thread(target=self._serve, name="CameraHost-Web", daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            self.closed = True
            self.server_close()
            raise

    def _serve(self):
        # accept 最多等待 50ms，关闭不依赖无限等待的 BaseServer.shutdown。
        while not self.closed:
            self._handle_request_noblock()

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        worker = threading.Thread(target=self.process_request_thread, args=(request, client_address),
                                  name="CameraHost-WebClient", daemon=True)
        with self.client_lock:
            if self.closed:
                self.slots.release()
                self.shutdown_request(request)
                return
            # 已完成线程只有经 is_alive 确认后才移出所有者记录。
            self.clients = {thread: sock for thread, sock in self.clients.items() if thread.is_alive()}
            self.clients[worker] = request
            try:
                worker.start()
            except RuntimeError:
                self.clients.pop(worker)
                self.slots.release()
                self.shutdown_request(request)
                raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def publish(self, jpeg):
        with self.changed:
            if not self.closed:
                self.jpeg = jpeg
                self.sequence += 1
                self.changed.notify_all()

    def close(self, timeout=1.0):
        deadline = time.monotonic() + max(0.0, timeout)
        if not self.close_lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
            return False
        try:
            with self.client_lock:
                self.closed = True
                clients = tuple(self.clients.items())
            with self.changed:
                self.changed.notify_all()
            self.server_close()
            # 主动唤醒慢客户端；仅 daemon 标记不能作为资源退休证明。
            for _thread, client in clients:
                try:
                    client.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                client.close()
            for thread in (self.worker, *(thread for thread, _client in clients)):
                if thread.ident is not None:
                    thread.join(max(0.0, deadline - time.monotonic()))
            retired = not self.worker.is_alive() and not any(thread.is_alive() for thread, _ in clients)
            if retired:
                with self.client_lock:
                    self.clients.clear()
                with self.changed:
                    self.jpeg = None
            return retired
        finally:
            self.close_lock.release()


class _PreviewHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(0.5)
        super().setup()

    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path == "/":
            body = b'<!doctype html><meta charset="utf-8"><title>CameraHost</title><img src="/stream.mjpg">'
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path != "/stream.mjpg":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=camerahost")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        sequence = 0
        try:
            while True:
                with self.server.changed:
                    self.server.changed.wait_for(
                        lambda: self.server.closed or sequence != self.server.sequence, timeout=0.5)
                    if self.server.closed:
                        return
                    if self.server.jpeg is None or sequence == self.server.sequence:
                        continue
                    jpeg, sequence = self.server.jpeg, self.server.sequence
                header = f"--camerahost\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n\r\n"
                self.wfile.write(header.encode("ascii") + jpeg + b"\r\n")
        except OSError:
            return


class NetworkCameraBackend(QObject):
    """仅在 GUI 线程调用 start/stop；Socket、解码和 HTTP 归工作线程。"""

    status_changed = Signal(str)
    frame_ready = Signal(QImage)
    stats_changed = Signal(dict)
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._socket = None
        self._preview = None
        self._rotation_degrees = 0
        self._web_rotation_degrees = None
        self._web_rotation_errors = 0
        self._latest = None
        self._serial = self._displayed = 0
        self._stats = {}
        self._status = "未连接"
        self._emitted_status = None
        self._error = None
        self._next_stats = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._publish)

    @property
    def is_running(self):
        return (self._thread is not None and self._thread.is_alive()) or self._preview is not None

    def set_rotation(self, degrees):
        """GUI仅提交显示角度；网页旋转与编码由接收线程执行，不重启会话。"""
        degrees = validate_rotation(degrees)
        with self._lock:
            self._rotation_degrees = degrees

    def start(self, config):
        if self.is_running:
            self.error.emit("网络接收器已启动，请先断开")
            return False
        try:
            config = _validated_config(config)
        except (ValueError, TypeError) as error:
            self.error.emit(str(error))
            return False
        self._stop.clear()
        with self._lock:
            self._latest = None
            self._stats = {}
            self._rotation_degrees = config["rotation_degrees"]
            self._web_rotation_degrees = None
            self._web_rotation_errors = 0
            self._status = "正在绑定本机端口…"
            self._error = None
            self._serial = self._displayed = 0
        self._next_stats = 0.0
        self._thread = threading.Thread(target=self._receive, args=(config,),
                                        name="CameraHost-UDP", daemon=True)
        try:
            self._thread.start()
        except RuntimeError as error:
            # 线程未创建时不能 join；调用者仍可安全执行幂等 stop。
            self._stop.set()
            if self._thread.ident is None:
                self._thread = None
            with self._lock:
                self._status = "连接失败"
            self.error.emit(f"无法创建网络接收线程：{error}")
            return False
        self._timer.start()
        self._publish()
        return True

    def stop(self):
        deadline = time.monotonic() + 1.5
        self._stop.set()
        # close 仅唤醒 recvfrom，真正资源销毁仍由接收线程 finally 负责。
        with self._lock:
            sock = self._socket
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None and self._thread.ident is not None:
            self._thread.join(max(0.0, deadline - time.monotonic()))
            if self._thread.is_alive():
                self.error.emit("网络线程未能及时退出，暂不允许重连")
                return False
        with self._lock:
            preview = self._preview
        if preview is not None:
            if not preview.close(max(0.0, deadline - time.monotonic())):
                self.error.emit("本机网页客户端仍在退出，暂不允许重连")
                return False
            with self._lock:
                if self._preview is preview:
                    self._preview = None
        self._thread = None
        self._timer.stop()
        with self._lock:
            self._latest = None
            self._web_rotation_degrees = None
            self._status = "未连接"
        self.status_changed.emit("未连接")
        self._emitted_status = "未连接"
        return True

    def _publish(self):
        with self._lock:
            status, error = self._status, self._error
            self._error = None
            image = self._latest if self._serial != self._displayed else None
            self._displayed = self._serial
            stats = dict(self._stats)
        if status != self._emitted_status:
            self._emitted_status = status
            self.status_changed.emit(status)
        if error:
            self.error.emit(error)
        if image is not None:
            self.frame_ready.emit(image)
        now = time.monotonic()
        if now >= self._next_stats:
            self._next_stats = now + 0.5
            self.stats_changed.emit(stats)

    def snapshot(self):
        """返回线程安全快照；不会借出 Receiver 或图像缓冲的可写引用。"""
        with self._lock:
            return {**self._stats, "status": self._status, "running": self.is_running,
                    "rotation_degrees": self._rotation_degrees,
                    "web_rotation_degrees": self._web_rotation_degrees,
                    "web_rotation_errors": self._web_rotation_errors}

    def _receive(self, config):
        receiver = wire.Receiver(peer_ip=config["peer_ip"])
        preview = None
        sock = None
        timestamps = deque(maxlen=256)
        decoded = rejected = 0
        last_frame = 0.0
        width = height = 0
        latest_jpeg = latest_image = None
        attempted_web_frame = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
            sock.settimeout(0.05)
            sock.bind((config["bind"], config["port"]))
            with self._lock:
                self._socket = sock
                self._status = "已连接，等待视频"
            if config["web_enabled"]:
                try:
                    preview = _PreviewServer(config["web_port"])
                    with self._lock:
                        self._preview = preview
                except (OSError, RuntimeError) as error:
                    # 网页预览是可选功能，占用端口不能中止 UDP 视频。
                    with self._lock:
                        self._error = f"本机网页预览不可用（UDP仍运行）：{error}"
            while not self._stop.is_set():
                now = time.monotonic()
                try:
                    datagram, peer = sock.recvfrom(65535)
                except socket.timeout:
                    receiver.expire(now)
                    frame = None
                except OSError:
                    if self._stop.is_set():
                        break
                    raise
                else:
                    now = time.monotonic()
                    frame = receiver.feed(datagram, peer, now)
                if frame is not None:
                    image = _decode_jpeg(frame.jpeg)
                    if image.isNull():
                        rejected += 1
                    else:
                        last_frame = now
                        timestamps.append(now)
                        decoded += 1
                        width, height = image.width(), image.height()
                        # 只缓存最近一帧原始副本，回到0度可恢复原JPEG字节。
                        latest_jpeg, latest_image = frame.jpeg, image
                        with self._lock:
                            self._latest = image
                            self._serial += 1
                if preview is not None and latest_jpeg is not None:
                    with self._lock:
                        angle = self._rotation_degrees
                    web_frame = (decoded, angle)
                    if web_frame != attempted_web_frame:
                        attempted_web_frame = web_frame
                        try:
                            # 输入CRC仍核验原JPEG；仅网页显示副本需要旋转后编码。
                            jpeg = latest_jpeg if angle == 0 else _encode_jpeg(rotated_image(latest_image, angle))
                            with self._lock:
                                # 连点期间角度可能已变，旧编码结果不能覆盖新方向。
                                if angle == self._rotation_degrees and not self._stop.is_set():
                                    preview.publish(jpeg)
                                    self._web_rotation_degrees = angle
                        except (OSError, RuntimeError, ValueError) as error:
                            LOG.exception("网页旋转失败")
                            with self._lock:
                                self._web_rotation_errors += 1
                                self._error = f"网页旋转失败（接收仍运行）：{error}"
                while timestamps and now - timestamps[0] > 2.0:
                    timestamps.popleft()
                fps = (len(timestamps) - 1) / (timestamps[-1] - timestamps[0]) if len(timestamps) > 1 else 0.0
                status = "接收视频中" if last_frame and now - last_frame < 3.0 else (
                    "视频中断，等待相机恢复" if last_frame else "已连接，等待视频")
                with self._lock:
                    self._status = status
                    self._stats = {**asdict(receiver.stats), "fps": round(fps, 2),
                                   "width": width, "height": height, "decoded_frames": decoded,
                                   "decode_errors": rejected, "pending_frames": receiver.pending_count,
                                   "rotation_degrees": self._rotation_degrees,
                                   "web_rotation_degrees": self._web_rotation_degrees,
                                   "web_rotation_errors": self._web_rotation_errors}
        except Exception as error:
            LOG.exception("网络接收失败")
            with self._lock:
                self._status = "连接失败"
                self._error = f"无法接收视频：{error}。请检查本机IP、端口占用和Windows防火墙。"
        finally:
            if sock is not None:
                sock.close()
            if preview is not None:
                retired = preview.close()
                with self._lock:
                    if retired and self._preview is preview:
                        self._preview = None
                    elif not retired:
                        self._status = "网页资源仍在退出"
                        self._error = "本机网页客户端未能及时退出，请再次断开后重连"
            with self._lock:
                self._socket = None
