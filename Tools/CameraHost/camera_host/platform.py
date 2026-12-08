"""环境检测与系统浏览器调用，不执行用户输入的命令。"""

import os
from pathlib import Path
import sys

from PySide6.QtCore import QLibraryInfo, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtNetwork import QNetworkInterface, QAbstractSocket


MEDIA_HELP = "https://support.microsoft.com/en-us/windows/experience/platform-variants/media-feature-pack-for-windows-n"
CAMERA_HELP = "https://support.microsoft.com/en-us/windows/privacy/windows-camera-microphone-and-privacy"
VC_HELP = "https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist"


def validated_url(text):
    text = text.strip()
    if not text or len(text) > 4096 or any(character.isspace() or ord(character) < 32 for character in text):
        raise ValueError("请输入完整的 HTTP 或 HTTPS 地址，不能包含空白")
    url = QUrl(text, QUrl.ParsingMode.StrictMode)
    if (not url.isValid() or url.scheme().lower() not in ("http", "https") or
            not url.host() or url.userInfo() or url.port(1) == 0):
        raise ValueError("仅支持不含账户密码的 HTTP / HTTPS 网页地址")
    return url


def open_browser(text, opener=None):
    url = validated_url(text)
    if not (opener or QDesktopServices.openUrl)(url):
        raise OSError("Windows 未能打开默认浏览器，请检查默认应用设置")


def local_ipv4():
    addresses = []
    for interface in QNetworkInterface.allInterfaces():
        if not interface.flags() & QNetworkInterface.InterfaceFlag.IsUp:
            continue
        for entry in interface.addressEntries():
            if entry.ip().protocol() == QAbstractSocket.NetworkLayerProtocol.IPv4Protocol:
                addresses.append({"name": interface.humanReadableName(), "ip": entry.ip().toString()})
    return addresses


def check_dependencies(system_root=None):
    """USB 附加组件缺失只禁用 USB；核心库已随 EXE 内置。"""
    windows = sys.platform == "win32"
    root = Path(system_root or os.environ.get("SystemRoot", "C:/Windows"))
    missing = [name for name in ("mf.dll", "mfplat.dll", "mfreadwrite.dll", "evr.dll")
               if windows and not (root / "System32" / name).exists()]
    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    qt_media = (plugins / "multimedia" / "windowsmediaplugin.dll").exists() if windows else True
    try:
        from PySide6 import QtMultimedia  # 可选导入，网络功能不依赖它。
        multimedia = QtMultimedia is not None
        import_error = ""
    except (ImportError, OSError) as error:
        multimedia = False
        import_error = str(error)
    return {
        "windows": windows, "python_bundled": bool(getattr(sys, "frozen", False)),
        "missing_media_foundation": missing, "qt_multimedia": multimedia,
        "windows_media_plugin": qt_media, "usb_available": not missing and multimedia and qt_media,
        "usb_error": import_error, "media_help": MEDIA_HELP, "camera_help": CAMERA_HELP,
        "vc_help": VC_HELP, "local_ipv4": local_ipv4(),
    }
