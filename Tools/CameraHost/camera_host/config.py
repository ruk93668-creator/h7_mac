"""配置按版本校验；磁盘写入失败不阻止视频使用。"""

import json
import os
from pathlib import Path
import tempfile
from ipaddress import IPv4Address

from .orientation import validate_rotation


DEFAULTS = {
    "version": 1, "mode": "network", "bind": "192.168.50.10",
    "peer_ip": "192.168.50.2", "port": 5600, "web_enabled": False,
    "web_port": 8080, "device_id": "", "format_id": "",
    "url": "http://192.168.50.2/",
    "rotation_degrees": 0,
}


def data_directory():
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "CameraHost"


def validate_network(config):
    """本机地址用于 Socket 绑定，不修改 Windows 网卡配置。"""
    bind = IPv4Address(config["bind"])
    peer = IPv4Address(config["peer_ip"])
    if bind.is_multicast or int(bind) == 0xFFFFFFFF:
        raise ValueError("本机 IPv4 必须是有效网卡地址或 0.0.0.0")
    if peer.is_unspecified or peer.is_multicast or int(peer) == 0xFFFFFFFF:
        raise ValueError("相机 IPv4 必须是单播地址")
    for name in ("port", "web_port"):
        value = config[name]
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
            raise ValueError("端口必须为 1–65535")
    if not isinstance(config["web_enabled"], bool):
        raise ValueError("网页预览开关无效")
    validate_rotation(config.get("rotation_degrees", 0))
    return {**config, "bind": str(bind), "peer_ip": str(peer)}


class ConfigManager:
    def __init__(self, path=None):
        self.path = Path(path) if path else data_directory() / "settings.json"
        self.warning = ""

    def load(self):
        try:
            if not self.path.exists():
                return dict(DEFAULTS)
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
                raise ValueError("不支持的配置版本")
            result = {key: raw.get(key, value) for key, value in DEFAULTS.items()}
            for key in ("mode", "bind", "peer_ip", "device_id", "format_id", "url"):
                if not isinstance(result[key], str) or len(result[key]) > 4096:
                    raise ValueError("配置字段类型或长度无效")
            if result["mode"] not in ("network", "usb"):
                raise ValueError("未知摄像头模式")
            return validate_network(result)
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.warning = f"配置未加载，已使用默认值；原文件保留：{error}"
            return dict(DEFAULTS)

    def save(self, config):
        config = validate_network({**DEFAULTS, **config})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix="settings-", suffix=".tmp", delete=False) as output:
                temporary = Path(output.name)
                json.dump(config, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()
