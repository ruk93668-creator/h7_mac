"""USB 摄像头：Qt 管理设备和帧生命周期，上层只接收独立图像。"""

import time
import logging
from collections import deque

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage

LOG = logging.getLogger(__name__)


def _multimedia():
    # USB 为可选能力，加载失败不能影响 UDP 和浏览器页面。
    from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink
    return QCamera, QMediaCaptureSession, QMediaDevices, QVideoSink


def _formats(device):
    formats = []
    for index, fmt in enumerate(device.videoFormats()):
        size = fmt.resolution()
        pixel = fmt.pixelFormat()
        pixel_name = getattr(pixel, "name", str(pixel))
        formats.append({
            "id": str(index), "width": size.width(), "height": size.height(),
            "min_fps": fmt.minFrameRate(), "max_fps": fmt.maxFrameRate(),
            "label": f"{size.width()} × {size.height()} · {fmt.maxFrameRate():g} FPS · {pixel_name}",
        })
    return formats


class UsbCameraBackend(QObject):
    """仅在 GUI 线程调用；QCamera 拥有设备，发出的 QImage 不再借用视频帧。"""

    status_changed = Signal(str)
    frame_ready = Signal(QImage)
    stats_changed = Signal(dict)
    error = Signal(str)
    devices_changed = Signal(list)

    def __init__(self, parent=None, *, multimedia_factory=None):
        super().__init__(parent)
        self.available = False
        self.unavailable_reason = ""
        self._types = None
        self._device_monitor = None
        self._camera = None
        self._session = None
        self._sink = None
        self._device_id = ""
        self._running = False
        self._generation = 0
        self._timestamps = deque(maxlen=120)
        self._last_frame = 0.0
        self._started = 0.0
        self._frames = 0
        self._received_video_frames = 0
        self._invalid_video_frames = 0
        self._image_conversion_errors = 0
        self._first_frame_at = 0.0
        self._last_error = ""
        self._reported_stall = False
        self._last_stats = 0.0
        self._watchdog = QTimer(self)
        self._watchdog.setInterval(1000)
        self._watchdog.timeout.connect(self._check_stream)
        self._factory = multimedia_factory or _multimedia
        self.recheck()

    @property
    def is_running(self):
        return self._running

    def recheck(self):
        """安装系统媒体组件后可重新检测；不需要重启其他视频后端。"""
        if self._running:
            return self.available
        try:
            self._types = self._factory()
            if self._device_monitor is None:
                self._device_monitor = self._types[2](self)
                self._device_monitor.videoInputsChanged.connect(self._devices_updated)
            self.available = True
            self.unavailable_reason = ""
        except (ImportError, OSError, RuntimeError) as exc:
            self.available = False
            self.unavailable_reason = f"USB 摄像头组件不可用：{exc}"
        return self.available

    def snapshot(self):
        """GUI 线程读取诊断值；不借出相机、视频帧或会话对象。"""
        try:
            active = bool(self._camera.isActive()) if self._camera is not None else False
        except RuntimeError:
            active = None
        return {"running": self._running, "frames": self._frames,
                "received_video_frames": self._received_video_frames,
                "invalid_video_frames": self._invalid_video_frames,
                "image_conversion_errors": self._image_conversion_errors,
                "camera_active": active, "last_error": self._last_error,
                "first_frame_ms": (self._first_frame_at - self._started) * 1000
                    if self._first_frame_at else None}

    def _report_error(self, message):
        self._last_error = str(message)
        self.error.emit(self._last_error)

    def enumerate_devices(self):
        if not self.available:
            return []
        try:
            return [{"id": bytes(d.id()).hex(), "name": d.description(), "formats": _formats(d)}
                    for d in self._types[2].videoInputs()]
        except (OSError, RuntimeError) as exc:
            self._report_error(f"枚举摄像头失败：{exc}")
            return []

    def _devices_updated(self):
        devices = self.enumerate_devices()
        self.devices_changed.emit(devices)
        if self._running and self._device_id not in {d["id"] for d in devices}:
            if self.stop():
                self.status_changed.emit("摄像头已拔出")
                self._report_error("USB 摄像头已断开，请重新选择设备。")

    def start(self, config):
        """按设备 ID 和格式编号启动；True 只表示已提交，首帧到达才进入预览。"""
        if self._running:
            self._report_error("请先断开当前 USB 摄像头。")
            return False
        if not self.available and not self.recheck():
            self._report_error(self.unavailable_reason)
            return False
        try:
            device_id = config.get("device_id", "")
            devices = self._types[2].videoInputs()
            device = next((d for d in devices if bytes(d.id()).hex() == device_id), None)
            if device is None:
                raise ValueError("所选 USB 摄像头不存在，请刷新设备列表。")
            LOG.info("USB connect: name=%s id=%s format_id=%s", device.description(), device_id,
                     config.get("format_id", "") or "auto")
            camera_type, session_type, _, sink_type = self._types
            self._camera = camera_type(device, self)
            format_id = config.get("format_id", "")
            if format_id not in (None, ""):
                index = int(format_id)
                formats = device.videoFormats()
                if index < 0 or index >= len(formats):
                    raise ValueError("摄像头格式已变化，请重新选择分辨率。")
                self._camera.setCameraFormat(formats[index])
            self._session = session_type(self)
            self._sink = sink_type(self)
            self._session.setCamera(self._camera)
            self._session.setVideoSink(self._sink)
            self._generation += 1
            generation, sink, camera = self._generation, self._sink, self._camera
            self._sink.videoFrameChanged.connect(
                lambda frame: self._session_frame(generation, sink, frame))
            self._camera.errorOccurred.connect(
                lambda *args: self._session_error(generation, camera, *args))
            self._device_id = device_id
            self._running = True
            self._frames = 0
            self._received_video_frames = 0
            self._invalid_video_frames = 0
            self._image_conversion_errors = 0
            self._first_frame_at = 0.0
            self._last_error = ""
            self._timestamps.clear()
            self._started = time.monotonic()
            self._last_frame = 0.0
            self._last_stats = 0.0
            self._reported_stall = False
            self.status_changed.emit("正在打开 USB 摄像头…")
            self._watchdog.start()
            self._camera.start()
            return self._running
        except (ValueError, TypeError, OSError, RuntimeError) as exc:
            self.stop()
            self._report_error(f"连接 USB 摄像头失败：{exc}")
            return False

    def stop(self):
        """先停止采集再拆除会话；未确认停止时保留对象并禁止切换。"""
        self._watchdog.stop()
        camera = self._camera
        if camera is not None:
            try:
                camera.stop()
                if camera.isActive():
                    self._report_error("USB 摄像头尚未停止，请稍后重试断开。")
                    return False
            except RuntimeError as exc:
                self._report_error(f"USB 摄像头停止失败：{exc}")
                return False
        self._running = False
        if camera is not None:
            LOG.info("USB stopped: device=%s frames=%s received=%s conversion_errors=%s",
                     self._device_id, self._frames, self._received_video_frames, self._image_conversion_errors)
        self._generation += 1
        if self._session is not None:
            self._session.setCamera(None)
            self._session.setVideoSink(None)
        # deleteLater 只在 Qt 所在线程销毁，避免视频回调访问已释放的对象。
        for obj in (self._sink, self._session, self._camera):
            if obj is not None:
                obj.deleteLater()
        self._sink = self._session = self._camera = None
        self._device_id = ""
        self._timestamps.clear()
        self.stats_changed.emit({"fps": 0.0, "width": 0, "height": 0, "frames": self._frames})
        self.status_changed.emit("已断开")
        return True

    def _session_frame(self, generation, sink, frame):
        # 已退休会话的排队回调不能把旧画面交给新连接。
        if generation == self._generation and sink is self._sink:
            self._on_frame(frame)

    def _session_error(self, generation, camera, *args):
        if generation == self._generation and camera is self._camera:
            self._on_error(*args)

    def _on_error(self, *args):
        if self._camera is None:
            return
        message = self._camera.errorString() or "系统无法打开摄像头。"
        self.stop()
        self.status_changed.emit("USB 摄像头异常")
        self._report_error(message + " 请检查设备占用、Windows 相机隐私权限和媒体组件。")

    def _on_frame(self, frame):
        if not self._running:
            return
        self._received_video_frames += 1
        if not frame.isValid():
            self._invalid_video_frames += 1
            return
        try:
            image = frame.toImage()
        except (OSError, RuntimeError):
            self._image_conversion_errors += 1
            return
        if image.isNull():
            self._image_conversion_errors += 1
            return
        # QVideoFrame 在回调结束后可能回到驱动；copy 保证 GUI 独立持有像素。
        image = image.copy()
        now = time.monotonic()
        first = self._frames == 0 or self._reported_stall
        if self._frames == 0:
            self._first_frame_at = now
            LOG.info("USB first frame: device=%s size=%sx%s latency_ms=%.1f",
                     self._device_id, image.width(), image.height(), (now - self._started) * 1000)
        self._frames += 1
        self._last_frame = now
        self._timestamps.append(now)
        self._reported_stall = False
        self.frame_ready.emit(image)
        if first:
            self.status_changed.emit("USB 摄像头预览中")
        if now - self._last_stats >= 0.5:
            self._last_stats = now
            elapsed = self._timestamps[-1] - self._timestamps[0]
            fps = (len(self._timestamps) - 1) / elapsed if elapsed > 0 else 0.0
            self.stats_changed.emit({"fps": fps, "width": image.width(), "height": image.height(),
                                     "frames": self._frames})

    def _check_stream(self):
        if not self._running:
            return
        reference = self._last_frame or self._started
        if time.monotonic() - reference > 5.0 and not self._reported_stall:
            self._reported_stall = True
            self.status_changed.emit("USB 摄像头暂无画面")
            self._report_error("5 秒未收到摄像头画面，请检查设备、相机权限或选择其他格式。")
