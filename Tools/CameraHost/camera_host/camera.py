"""统一摄像头入口；切换前必须完成旧后端资源退休。"""

from PySide6.QtCore import QObject, Signal

from .orientation import validate_rotation


class CameraManager(QObject):
    frame_ready = Signal(object)
    status_changed = Signal(str)
    stats_changed = Signal(dict)
    error = Signal(str)

    def __init__(self, network, usb, parent=None):
        super().__init__(parent)
        self.backends = {"network": network, "usb": usb}
        self.active = None
        self.rotation_degrees = 0
        for backend in self.backends.values():
            backend.frame_ready.connect(lambda frame, owner=backend: self._forward(owner, self.frame_ready, frame))
            backend.status_changed.connect(lambda text, owner=backend: self._forward(owner, self.status_changed, text))
            backend.stats_changed.connect(lambda stats, owner=backend: self._forward(owner, self.stats_changed, stats))
            backend.error.connect(lambda text, owner=backend: self._forward(owner, self.error, text))

    def _forward(self, owner, signal, value):
        if owner is self.active:
            signal.emit(value)

    def set_rotation(self, degrees):
        """更新显示方向；网页后台异步应用，不重启摄像头会话。"""
        angle = validate_rotation(degrees)
        setter = getattr(self.backends["network"], "set_rotation", None)
        if setter is not None:
            setter(angle)
        self.rotation_degrees = angle

    def connect_camera(self, mode, config):
        if mode not in self.backends:
            self.error.emit("未知摄像头模式")
            return False
        if not self.disconnect_camera():
            return False
        self.active = self.backends[mode]
        try:
            result = self.active.start(dict(config))
        except (ValueError, OSError, RuntimeError) as error:
            self.error.emit(str(error))
            if self.active.stop():
                self.active = None
            return False
        if result is False:
            if self.active.stop():
                self.active = None
            return False
        return True

    def disconnect_camera(self):
        if self.active is not None:
            if not self.active.stop():
                self.error.emit("摄像头资源仍在退出，请稍后重试")
                return False
            self.active = None
        self.status_changed.emit("未连接")
        self.stats_changed.emit({"fps": 0, "width": 0, "height": 0})
        return True

    def shutdown(self):
        success = self.disconnect_camera()
        for backend in self.backends.values():
            success = backend.stop() and success
        return success
