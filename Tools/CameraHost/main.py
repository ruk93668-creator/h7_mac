"""源码和单文件 EXE 共用的启动入口。"""

import argparse
import ctypes
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys


def bootstrap():
    os.environ["QT_MEDIA_BACKEND"] = "windows"
    if not getattr(sys, "frozen", False):
        root = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(root / "Tests" / "Ethernet" / "UdpVideo"))


def main():
    bootstrap()
    parser = argparse.ArgumentParser(description="CameraHost Windows 网络 / USB 摄像头")
    parser.add_argument("--self-test", type=Path, help="执行内置离线部署烟测并保存报告")
    parser.add_argument("--diagnostics", type=Path, help="保存环境检测报告后退出")
    parser.add_argument("--usb-device", help="部署烟测指定USB设备名称，避免误测默认摄像头")
    parser.add_argument("--usb-format", default="", help="部署烟测指定设备格式编号，空值为自动")
    args = parser.parse_args()
    try:
        from PySide6.QtWidgets import QApplication
        from camera_host.config import data_directory, ConfigManager
        from camera_host.platform import check_dependencies
        from camera_host.network import NetworkCameraBackend
        from camera_host.usb import UsbCameraBackend
        from camera_host.camera import CameraManager
        from camera_host.gui import MainWindow
    except (ImportError, OSError) as error:
        message = (f"CameraHost 内置运行库无法加载：{error}\n请确认 EXE 完整并使用 Windows x64。\n"
                   "微软运行库说明：https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist")
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(0, message, "CameraHost 启动失败", 0x10)
        return 1
    app = QApplication(sys.argv[:1])
    app.setApplicationName("CameraHost")
    app.setOrganizationName("CameraHost")
    try:
        folder = data_directory()
        folder.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(folder / "CameraHost.log", maxBytes=2 * 1024 * 1024,
                                      backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)
    except OSError:
        logging.getLogger().addHandler(logging.NullHandler())
    from PySide6.QtCore import qInstallMessageHandler, QtMsgType
    def qt_message(kind, context, message):
        level = logging.WARNING if kind in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) else logging.INFO
        logging.getLogger("CameraHost.Qt").log(level, "%s: %s", context.category, message)
    qInstallMessageHandler(qt_message)
    def exception_hook(kind, value, traceback):
        logging.getLogger("CameraHost").error("未处理异常", exc_info=(kind, value, traceback))
    sys.excepthook = exception_hook
    if args.diagnostics:
        import json
        args.diagnostics.parent.mkdir(parents=True, exist_ok=True)
        args.diagnostics.write_text(json.dumps(check_dependencies(), ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    if args.self_test:
        from camera_host.selftest import run
        return run(app, args.self_test, usb_device=args.usb_device, usb_format=args.usb_format)
    network, usb = NetworkCameraBackend(), UsbCameraBackend()
    manager = CameraManager(network, usb)
    window = MainWindow(manager, usb, ConfigManager())
    window.show()
    # closeEvent先退休资源；系统退出时再执行幂等清理。
    app.aboutToQuit.connect(manager.shutdown)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
