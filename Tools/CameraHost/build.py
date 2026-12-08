"""可复现构建入口；最终 Release 仅有 CameraHost.exe。"""

from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent


def main():
    if sys.platform != 'win32' or platform.architecture()[0] != '64bit':
        raise SystemExit('请在 Windows x64 Python 构建。')
    import PyInstaller
    import PySide6
    expected = {'PySide6': '6.11.2', 'pyinstaller': '6.22.3', 'pyinstaller-hooks-contrib': '2026.7'}
    actual = {name: importlib.metadata.version(name) for name in expected}
    if actual != expected:
        raise SystemExit(f'构建依赖不一致：{actual}，请安装 requirements-build.txt')
    build = ROOT / 'build'
    release = ROOT / 'Release'
    build.mkdir(exist_ok=True)
    release.mkdir(exist_ok=True)
    unexpected = [file.name for file in release.iterdir() if file.name != 'CameraHost.exe']
    if unexpected:
        raise SystemExit(f'Release 中有未授权覆盖的文件，保留现场：{unexpected}')
    # 第三方许可由已安装的对应版本提取，运行时无需附加文件。
    generated = ROOT / 'licenses' / 'generated'
    generated.mkdir(parents=True, exist_ok=True)
    for distribution in ('PySide6', 'PySide6_Essentials', 'PySide6_Addons', 'shiboken6', 'pyinstaller'):
        dist = importlib.metadata.distribution(distribution)
        for item in dist.files or []:
            path = str(item).replace('\\', '/')
            if '.dist-info/licenses/' in path or path.endswith('.dist-info/LICENSE'):
                source = Path(dist.locate_file(item))
                if source.is_file():
                    target = generated / distribution / Path(path.split('.dist-info/', 1)[1])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    result = subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
        '--distpath', str(release), '--workpath', str(build / 'pyinstaller'), str(ROOT / 'CameraHost.spec')],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (build / 'pyinstaller.log').write_bytes(result.stdout)
    if result.returncode:
        raise SystemExit(f'构建失败，查看 {build / "pyinstaller.log"}')
    exe = release / 'CameraHost.exe'
    sources = {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
               for path in sorted(ROOT.rglob('*.py')) if not any(name in path.parts for name in ('build', 'Release', '__pycache__'))}
    receiver = ROOT.parents[1] / 'Tests/Ethernet/UdpVideo/udp_video_receiver.py'
    manifest = {'built_utc': datetime.now(timezone.utc).isoformat(), 'python': sys.version,
        'platform': platform.platform(), 'dependencies': actual, 'exe_bytes': exe.stat().st_size,
        'exe_sha256': hashlib.sha256(exe.read_bytes()).hexdigest(), 'sources': sources,
        'build_inputs': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in (ROOT / 'CameraHost.spec', ROOT / 'requirements.txt', ROOT / 'requirements-build.txt')},
        'receiver_sha256': hashlib.sha256(receiver.read_bytes()).hexdigest()}
    (build / 'BUILD_MANIFEST.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'exe': str(exe), 'size': manifest['exe_bytes'], 'sha256': manifest['exe_sha256']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
