"""摄像头与网页入口分开呈现，GUI 只展示后端的最新图像。"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QLineEdit, QSpinBox, QCheckBox, QStackedWidget, QFormLayout,
    QFrame, QSizePolicy, QTextBrowser, QApplication,
)

from .config import validate_network
from .platform import open_browser, check_dependencies, MEDIA_HELP, CAMERA_HELP
from .orientation import rotated_image, validate_rotation


STYLE = """
QWidget { background: #101720; color: #e7edf4; font: 10pt 'Microsoft YaHei UI'; }
QMainWindow { background: #101720; }
QFrame#sidebar { background: #0b1119; border-right: 1px solid #283442; }
QLabel#brand { color: #f6f9fc; font-size: 22px; font-weight: 700; background: transparent; }
QLabel#subtitle { color: #8d9fb2; background: transparent; }
QLabel#heading { font-size: 24px; font-weight: 600; }
QLabel#status { color: #5ee2bf; font-size: 13px; }
QLabel#notice { background: #3c2920; color: #ffc899; padding: 9px; border-radius: 6px; }
QFrame#card { background: #18222e; border: 1px solid #2a3949; border-radius: 10px; }
QFrame#card QLabel, QWidget#settingsPanel, QStackedWidget#settingsStack { background: transparent; }
QLineEdit, QSpinBox, QComboBox { background: #0e1721; border: 1px solid #344657;
 border-radius: 5px; padding: 7px; selection-background-color: #197d73; }
QComboBox QAbstractItemView { background: #18222e; selection-background-color: #197d73; }
QPushButton { border: 1px solid #35495c; background: #203142; border-radius: 6px; padding: 8px 16px; }
QPushButton:hover { background: #2b4356; }
QPushButton:disabled { color: #627080; border-color: #263340; }
QPushButton#primary { background: #24b69c; color: #081a17; border: none; font-weight: 600; }
QPushButton#primary:hover { background: #49cbb2; }
QPushButton#nav { border: none; text-align: left; padding: 12px; background: transparent; }
QPushButton#nav:checked { background: #173a3b; color: #7ce7d1; }
QLabel#preview { background: #070c12; color: #708399; border-radius: 10px; }
QTextBrowser { background: #18222e; border: 1px solid #2a3949; padding: 10px; }
"""


class VideoWidget(QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName("preview")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(400, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.image = QImage()
        self.rotation_degrees = 0
        self.clear_video()

    def clear_video(self):
        self.image = QImage()
        self.setPixmap(QPixmap())
        self.setText("等待摄像头画面\n连接后将在这里显示实时视频")

    def show_frame(self, image):
        if not image.isNull():
            self.image = image
            self._render()

    def set_rotation(self, degrees):
        self.rotation_degrees = validate_rotation(degrees)
        self._render()

    def _render(self):
        if not self.image.isNull():
            displayed = rotated_image(self.image, self.rotation_degrees)
            self.setPixmap(QPixmap.fromImage(displayed).scaled(
                self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()


def card():
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(12)
    return frame, layout


class MainWindow(QMainWindow):
    def __init__(self, manager, usb, config_manager):
        super().__init__()
        self.manager, self.usb, self.config_manager = manager, usb, config_manager
        self.config = config_manager.load()
        self.setWindowTitle("CameraHost")
        self.resize(1200, 790)
        self.setMinimumSize(980, 720)
        self.setStyleSheet(STYLE)
        about = self.menuBar().addMenu("关于")
        about.addAction("第三方许可", self.show_licenses)
        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(195)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(20, 30, 20, 20)
        brand = QLabel("CameraHost")
        brand.setObjectName("brand")
        side.addWidget(brand)
        sub = QLabel("WINDOWS CAMERA\nCONTROL DESK")
        sub.setObjectName("subtitle")
        side.addWidget(sub)
        side.addSpacing(35)
        self.pages = QStackedWidget()
        self.nav = []
        for index, name in enumerate(("摄像头", "网页访问", "环境与帮助")):
            button = QPushButton(name)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, page=index: self.set_page(page))
            self.nav.append(button)
            side.addWidget(button)
        side.addStretch()
        hint = QLabel("UDP / USB\n本地处理 · 无云端上传")
        hint.setObjectName("subtitle")
        side.addWidget(hint)
        layout.addWidget(sidebar)
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.pages.addWidget(self.camera_page())
        self.pages.addWidget(self.browser_page())
        self.pages.addWidget(self.help_page())
        self.set_page(0)
        manager.frame_ready.connect(self.preview.show_frame)
        manager.status_changed.connect(self.status.setText)
        manager.stats_changed.connect(self.show_stats)
        manager.error.connect(self.notify)
        manager.set_rotation(self.config["rotation_degrees"])
        usb.devices_changed.connect(self.refresh_usb)
        self.refresh_usb()
        self.mode.setCurrentIndex(0 if self.config["mode"] == "network" else 1)
        self.settings.setCurrentIndex(self.mode.currentIndex())
        self.refresh_environment()
        if config_manager.warning:
            self.notify(config_manager.warning)

    def page(self, title, subtitle):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(26, 26, 26, 22)
        layout.setSpacing(15)
        heading = QLabel(title)
        heading.setObjectName("heading")
        layout.addWidget(heading)
        hint = QLabel(subtitle)
        hint.setObjectName("subtitle")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return widget, layout

    def camera_page(self):
        page, layout = self.page("摄像头", "选择视频来源。连接只管理电脑端接收，不会启动或修改板卡固件。")
        controls, control_layout = card()
        bar = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.setObjectName("cameraMode")
        self.mode.addItems(("STM32H747 网络相机", "本机 USB 摄像头"))
        bar.addWidget(self.mode, 1)
        self.connect_button = QPushButton("连接摄像头")
        self.connect_button.setObjectName("primary")
        self.connect_button.clicked.connect(self.connect_camera)
        self.disconnect_button = QPushButton("断开")
        self.disconnect_button.clicked.connect(self.disconnect_camera)
        self.rotate_button = QPushButton(f"旋转90° · {self.config['rotation_degrees']}°")
        self.rotate_button.setObjectName("rotateCamera")
        self.rotate_button.setToolTip("每次顺时针90°，软件预览和本机MJPEG网页同步")
        self.rotate_button.clicked.connect(self.rotate_camera)
        bar.addWidget(self.connect_button)
        bar.addWidget(self.disconnect_button)
        bar.addWidget(self.rotate_button)
        control_layout.addLayout(bar)
        self.settings = QStackedWidget()
        self.settings.setObjectName("settingsStack")
        network = QWidget()
        network.setObjectName("settingsPanel")
        form = QFormLayout(network)
        form.setContentsMargins(0, 0, 0, 0)
        addresses = [entry["ip"] for entry in check_dependencies()["local_ipv4"]]
        self.bind = QComboBox()
        self.bind.setEditable(True)
        self.bind.setObjectName("bindAddress")
        self.bind.addItems(list(dict.fromkeys([self.config["bind"], *addresses, "0.0.0.0"])))
        self.bind.setCurrentText(self.config["bind"])
        self.bind.setToolTip("选择已配置的本机接收地址；不会更改 Windows 网卡设置")
        self.peer = QLineEdit(self.config["peer_ip"])
        self.peer.setObjectName("peerAddress")
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(self.config["port"])
        form.addRow("本机接收 IPv4", self.bind)
        row = QHBoxLayout()
        row.addWidget(self.peer, 3)
        row.addWidget(QLabel("UDP 端口"))
        row.addWidget(self.port)
        form.addRow("相机 IPv4", row)
        web = QHBoxLayout()
        self.web = QCheckBox("同时提供本机 MJPEG 网页")
        self.web.setChecked(self.config["web_enabled"])
        self.web_port = QSpinBox()
        self.web_port.setRange(1, 65535)
        self.web_port.setValue(self.config["web_port"])
        web.addWidget(self.web)
        web.addWidget(QLabel("127.0.0.1 端口"))
        web.addWidget(self.web_port)
        form.addRow(web)
        self.settings.addWidget(network)
        usb = QWidget()
        usb.setObjectName("settingsPanel")
        usb_form = QFormLayout(usb)
        usb_form.setContentsMargins(0, 0, 0, 0)
        usb_row = QHBoxLayout()
        self.usb_devices = QComboBox()
        self.usb_devices.setObjectName("usbDevices")
        self.usb_devices.currentIndexChanged.connect(self.refresh_formats)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(lambda: self.refresh_usb())
        usb_row.addWidget(self.usb_devices, 1)
        usb_row.addWidget(refresh)
        self.formats = QComboBox()
        usb_form.addRow("摄像头", usb_row)
        usb_form.addRow("视频格式", self.formats)
        self.settings.addWidget(usb)
        control_layout.addWidget(self.settings)
        self.mode.currentIndexChanged.connect(self.mode_changed)
        layout.addWidget(controls)
        self.notice = QLabel()
        self.notice.setObjectName("notice")
        self.notice.setWordWrap(True)
        self.notice.hide()
        layout.addWidget(self.notice)
        self.preview = VideoWidget()
        self.preview.set_rotation(self.config["rotation_degrees"])
        layout.addWidget(self.preview, 1)
        footer = QHBoxLayout()
        self.status = QLabel("未连接")
        self.status.setObjectName("status")
        self.metrics = QLabel("— × —  |  0.0 FPS")
        self.metrics.setObjectName("subtitle")
        footer.addWidget(self.status, 1)
        footer.addWidget(self.metrics)
        layout.addLayout(footer)
        return page

    def browser_page(self):
        page, layout = self.page("网页访问", "在 Windows 默认浏览器中打开网页，与摄像头接收独立运行。")
        box, inner = card()
        inner.addWidget(QLabel("网页地址"))
        self.url = QLineEdit(self.config["url"])
        self.url.setObjectName("browserUrl")
        self.url.setPlaceholderText("https://example.com 或 http://相机地址/")
        self.url.returnPressed.connect(self.launch_browser)
        inner.addWidget(self.url)
        button = QPushButton("使用默认浏览器打开")
        button.setObjectName("primary")
        button.clicked.connect(self.launch_browser)
        inner.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        self.browser_result = QLabel("支持 HTTP / HTTPS；不会嵌入浏览器。")
        self.browser_result.setWordWrap(True)
        inner.addWidget(self.browser_result)
        layout.addWidget(box)
        layout.addStretch()
        return page

    def help_page(self):
        page, layout = self.page("环境与帮助", "环境检查只读运行，不会自动下载安装或修改系统设置。")
        self.environment = QTextBrowser()
        self.environment.setOpenExternalLinks(False)
        self.environment.anchorClicked.connect(lambda url: self.open_help(url.toString()))
        layout.addWidget(self.environment, 1)
        refresh = QPushButton("重新检测")
        refresh.clicked.connect(self.refresh_environment)
        layout.addWidget(refresh, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    def set_page(self, index):
        self.pages.setCurrentIndex(index)
        for number, button in enumerate(self.nav):
            button.setChecked(number == index)

    def refresh_environment(self):
        import html
        state = check_dependencies()
        self._usb_available = state["usb_available"]
        if not self.usb.is_running:
            self.usb.recheck()
            self.refresh_usb()
        addresses = "<br>".join(html.escape(item["name"] + " · " + item["ip"]) for item in state["local_ipv4"])
        usb_status = "可用" if state["usb_available"] else "USB 附加环境缺失，网络视频与网页访问仍可用"
        self.environment.setHtml(f"""<h2>CameraHost 1.0</h2><p>USB 环境：{usb_status}</p>
            <p>Media Foundation 缺失：{html.escape(', '.join(state['missing_media_foundation']) or '无')}</p>
            <p>Qt Windows 视频插件：{'已就绪' if state['windows_media_plugin'] else '未找到'}</p>
            <p><a href='{MEDIA_HELP}'>微软 Media Feature Pack 安装说明</a><br>
            <a href='{CAMERA_HELP}'>微软摄像头权限说明</a></p>
            <h3>本机 IPv4</h3><p>{addresses or '未发现启用的 IPv4 网卡'}</p>
            <p>网络相机默认：192.168.50.2 → 192.168.50.10:5600。先配置好 Windows 网卡和板端目标地址。
            本软件只绑定接收地址，不会设置网卡、操作固件或自动添加防火墙规则。</p>
            <p>首次接收如被 Windows 防火墙询问，请按实际网络选择是否允许。
            切换摄像头会先关闭旧来源；退出程序会关闭 Socket、网页预览和摄像头。</p>
            <p>日志与设置：%LOCALAPPDATA%/CameraHost<br>第三方许可：菜单“关于 / 第三方许可”。</p>""")

    def refresh_usb(self, devices=None):
        if devices is None:
            if not self.usb.available:
                self.usb.recheck()
            devices = self.usb.enumerate_devices()
        selected = self.usb_devices.currentData() or self.config["device_id"]
        self.usb_devices.blockSignals(True)
        self.usb_devices.clear()
        self._devices = devices
        for device in devices:
            self.usb_devices.addItem(device["name"], device["id"])
        if not devices:
            self.usb_devices.addItem("未发现摄像头", "")
        index = self.usb_devices.findData(selected)
        self.usb_devices.setCurrentIndex(max(index, 0))
        self.usb_devices.blockSignals(False)
        self.refresh_formats()

    def refresh_formats(self):
        selected = self.formats.currentData() or self.config["format_id"]
        self.formats.clear()
        self.formats.addItem("自动选择", "")
        device = next((item for item in getattr(self, "_devices", []) if item["id"] == self.usb_devices.currentData()), None)
        for fmt in device["formats"] if device else []:
            self.formats.addItem(fmt["label"], fmt["id"])
        index = self.formats.findData(selected)
        self.formats.setCurrentIndex(max(index, 0))

    def mode_changed(self, index):
        if not self.disconnect_camera():
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(self.settings.currentIndex())
            self.mode.blockSignals(False)
            return
        self.settings.setCurrentIndex(index)

    def current_config(self):
        return {**self.config, "mode": "network" if self.mode.currentIndex() == 0 else "usb",
                "bind": self.bind.currentText().strip(), "peer_ip": self.peer.text().strip(),
                "port": self.port.value(), "web_enabled": self.web.isChecked(),
                "web_port": self.web_port.value(), "device_id": self.usb_devices.currentData() or "",
                "format_id": self.formats.currentData() or "", "url": self.url.text().strip(),
                "rotation_degrees": self.preview.rotation_degrees}

    def rotate_camera(self):
        angle = (self.preview.rotation_degrees + 90) % 360
        self.manager.set_rotation(angle)
        self.preview.set_rotation(angle)
        self.rotate_button.setText(f"旋转90° · {angle}°")
        self.persist()

    def persist(self):
        self.config = self.current_config()
        try:
            self.config_manager.save(self.config)
        except (OSError, ValueError) as error:
            self.notify(f"配置未能保存，当前会话仍可使用：{error}")

    def connect_camera(self):
        config = self.current_config()
        if config["mode"] == "network":
            try:
                config = validate_network(config)
            except ValueError as error:
                self.notify(str(error))
                return False
        elif not getattr(self, "_usb_available", True):
            self.notify("USB 媒体环境尚未就绪，请到“环境与帮助”安装系统组件后重新检测；网络相机仍可使用。")
            return False
        self.notice.hide()
        self.preview.clear_video()
        success = self.manager.connect_camera(config["mode"], config)
        if success:
            self.persist()
        return success

    def disconnect_camera(self):
        success = self.manager.disconnect_camera()
        if success:
            self.preview.clear_video()
        return success

    def show_stats(self, stats):
        width, height = stats.get("width", 0), stats.get("height", 0)
        self.metrics.setText(f"{width or '—'} × {height or '—'}  |  {stats.get('fps', 0):.1f} FPS"
                             + (f"  |  CRC 错误 {stats['crc_errors']}" if "crc_errors" in stats else ""))

    def notify(self, text):
        import logging
        logging.getLogger("CameraHost").warning(text)
        self.notice.setText(text)
        self.notice.show()

    def launch_browser(self):
        try:
            open_browser(self.url.text())
            self.browser_result.setText("已交给 Windows 默认浏览器。")
            self.persist()
        except (ValueError, OSError) as error:
            self.browser_result.setText(str(error))

    def open_help(self, url):
        try:
            open_browser(url)
        except (ValueError, OSError) as error:
            self.notify(str(error))

    def show_licenses(self):
        from pathlib import Path
        import sys
        from PySide6.QtWidgets import QDialog
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        dialog = QDialog(self)
        dialog.setWindowTitle("CameraHost · 第三方许可")
        dialog.resize(760, 550)
        layout = QVBoxLayout(dialog)
        text = QTextBrowser()
        try:
            text.setPlainText((base / "licenses" / "THIRD_PARTY.txt").read_text(encoding="utf-8"))
        except OSError:
            text.setPlainText("Qt / PySide6: LGPLv3 · https://www.qt.io/licensing/\nPython: PSF · https://www.python.org/psf/license/\n完整许可随源码和EXE内置。")
        layout.addWidget(text)
        close = QPushButton("关闭")
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    def closeEvent(self, event):
        if not self.manager.shutdown():
            event.ignore()
            self.notify("后台资源尚未停止，请稍后重试关闭")
            return
        self.persist()
        event.accept()
