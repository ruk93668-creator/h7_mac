# 单文件产物；只保留 Widgets 与 Windows 原生视频插件。
from pathlib import Path

host = Path(SPECPATH)
repo = host.parents[1]
a = Analysis([str(host / 'main.py')],
    pathex=[str(host), str(repo / 'Tests/Ethernet/UdpVideo')],
    binaries=[], datas=[(str(host / 'licenses'), 'licenses')],
    hiddenimports=['udp_video_receiver', 'PySide6.QtMultimedia'],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['tkinter', 'PIL', 'numpy', 'cv2', 'PySide6.QtWebEngineCore',
              'PySide6.QtWebEngineWidgets', 'PySide6.QtQml', 'PySide6.QtQuick'],
    noarchive=False)
plugins = {
    'platforms': {'qwindows.dll'},
    'imageformats': {'qjpeg.dll', 'qico.dll'},
    'multimedia': {'windowsmediaplugin.dll'},
    'styles': {'qmodernwindowsstyle.dll'},
    'networkinformation': {'qnetworklistmanager.dll'},
    'tls': {'qschannelbackend.dll'},
}
def keep(entry):
    name = entry[0].replace('\\', '/')
    parts = name.split('/')
    if 'plugins' in parts:
        at = parts.index('plugins')
        return len(parts) > at + 2 and parts[at + 1] in plugins and parts[-1] in plugins[parts[at + 1]]
    lower = parts[-1].lower()
    # 原生 Windows backend 不使用 FFmpeg。Qt 的 JPEG 解码不需要 Pillow。
    return not lower.startswith(('avcodec-', 'avformat-', 'avutil-', 'swresample-', 'swscale-'))
a.binaries = [entry for entry in a.binaries if keep(entry)]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='CameraHost', debug=False,
    bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    disable_windowed_traceback=False, runtime_tmpdir=None, uac_admin=False)
