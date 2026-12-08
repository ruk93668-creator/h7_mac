"""审计最终 Onefile 的全部 PE 依赖；宿主可加载不等于干净 Windows 已验证。"""

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

import pefile
from PyInstaller.archive.readers import CArchiveReader

HOST = Path(__file__).resolve().parents[1]

# 仅列出 Windows 10/11 x64 的系统依赖；任意宿主 System32 文件不自动视为系统保证。
SYSTEM_DLLS = set("""
advapi32.dll avrt.dll bcrypt.dll bcryptprimitives.dll cabinet.dll cfgmgr32.dll
clbcatq.dll combase.dll comctl32.dll comdlg32.dll crypt32.dll cryptbase.dll
cryptsp.dll d2d1.dll d3d11.dll d3d12.dll d3d9.dll d3dcompiler_47.dll dcomp.dll
dinput8.dll dnsapi.dll dsound.dll dwmapi.dll dwrite.dll dxgi.dll dxva2.dll
gdi32.dll gdiplus.dll hid.dll imm32.dll iphlpapi.dll kernel32.dll kernelbase.dll
ksuser.dll mfcore.dll mfuuid.dll mmdevapi.dll mpr.dll msacm32.dll msimg32.dll
msvcrt.dll mswsock.dll ncrypt.dll netapi32.dll normaliz.dll nsi.dll ntdll.dll
ntmarta.dll ole32.dll oleacc.dll oleaut32.dll opengl32.dll powrprof.dll
propsys.dll psapi.dll rasapi32.dll rpcrt4.dll sechost.dll secur32.dll setupapi.dll
shell32.dll shcore.dll shlwapi.dll user32.dll userenv.dll ucrtbase.dll urlmon.dll
usp10.dll uxtheme.dll version.dll win32u.dll windowscodecs.dll winhttp.dll
wininet.dll winmm.dll winscard.dll winspool.drv wintrust.dll wldap32.dll
wtsapi32.dll ws2_32.dll wmvcore.dll wlanapi.dll authz.dll dbghelp.dll imagehlp.dll
olepro32.dll sspicli.dll icuuc.dll uiautomationcore.dll
""".split())
USB_SYSTEM_DLLS = {"mf.dll", "mfplat.dll", "mfreadwrite.dll", "evr.dll"}
REQUIRED = ("python311.dll", "qwindows.dll", "qjpeg.dll", "windowsmediaplugin.dll")
FORBIDDEN = ("webengine", "cv2", "opencv", "ffmpegmediaplugin", "avcodec-", "avformat-",
             "avutil-", "swresample-", "swscale-", "numpy")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normalize(name):
    return name.replace("\\", "/")


def source_mapping(node, result):
    if isinstance(node, (tuple, list)):
        if len(node) == 3 and all(isinstance(v, str) for v in node) and node[2] in {"BINARY", "EXTENSION"}:
            result[normalize(node[0]).casefold()] = node[1]
        else:
            for item in node:
                source_mapping(item, result)


def imports_of(data):
    pe = pefile.PE(data=data, fast_load=True)
    try:
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        return [{"dll": entry.dll.decode("ascii", "replace"), "kind": kind}
                for attr, kind in (("DIRECTORY_ENTRY_IMPORT", "import"),
                                   ("DIRECTORY_ENTRY_DELAY_IMPORT", "delay_import"))
                for entry in getattr(pe, attr, [])]
    finally:
        pe.close()


def audit(exe, analysis):
    archive = CArchiveReader(str(exe))
    names = sorted(archive.toc)
    binary_names = [name for name in names if name.casefold().endswith((".dll", ".pyd"))]
    bundled = {normalize(name).rsplit("/", 1)[-1].casefold() for name in binary_names}
    sources = {}
    if analysis.exists():
        source_mapping(ast.literal_eval(analysis.read_text(encoding="utf-8")), sources)
    pure = []
    for name, entry in archive.toc.items():
        if entry[-1] == "z":
            pure.extend(archive.open_embedded_archive(name).toc)
    forbidden = [name for name in names + pure if any(token in name.casefold() for token in FORBIDDEN)]
    unexpected_executables = [name for name in names if name.casefold().endswith(".exe")]
    errors = []
    unknown = []
    binaries = []
    system = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32"
    for name in ["<CameraHost.exe bootloader>", *binary_names]:
        data = exe.read_bytes() if name.startswith("<") else archive.extract(name)
        imported = []
        try:
            entries = imports_of(data)
        except pefile.PEFormatError as error:
            errors.append({"binary": name, "error": str(error)})
            continue
        for entry in entries:
            dll = entry["dll"].casefold()
            if dll in bundled:
                category = "BUNDLED"
            elif dll.startswith(("api-ms-win-", "ext-ms-win-")):
                category = "WINDOWS_API_SET"
            elif dll in USB_SYSTEM_DLLS:
                category = "WINDOWS_OPTIONAL_MEDIA_FOUNDATION"
            elif dll in SYSTEM_DLLS:
                category = "WINDOWS_SYSTEM"
            else:
                category = "UNCLASSIFIED_NOT_PROVEN"
                unknown.append({"binary": name, **entry, "host_system32_exists": (system / entry["dll"]).exists()})
            imported.append({**entry, "category": category})
        binaries.append({"archive_path": name, "bytes": len(data), "sha256": digest(data),
                         "analysis_source": sources.get(normalize(name).casefold()), "dependencies": imported})
    missing = [name for name in REQUIRED if name not in bundled]
    receiver = "udp_video_receiver" in pure
    checks = {
        "analysis_toc_available": analysis.exists(),
        "required_runtime_plugins_bundled": not missing,
        "all_embedded_pe_files_inspected": len(binaries) == len(binary_names) + 1 and not errors,
        "no_forbidden_framework_or_ffmpeg": not forbidden,
        "no_embedded_external_python_or_helper_exe": not unexpected_executables,
        "original_receiver_module_in_pyz": receiver,
        "all_imports_bundled_or_explicit_system": not unknown,
    }
    return {"status": "PASS" if all(checks.values()) else "NEEDS_REVIEW", "checked_utc": datetime.now(timezone.utc).isoformat(),
            "exe": str(exe.resolve()), "exe_sha256": digest(exe.read_bytes()), "exe_bytes": exe.stat().st_size,
            "analysis_toc": str(analysis.resolve()), "analysis_sha256": digest(analysis.read_bytes()) if analysis.exists() else None,
            "checks": checks, "missing_required": missing, "forbidden_entries": forbidden,
            "unexpected_executables": unexpected_executables, "unknown_imports": unknown, "pe_errors": errors,
            "archive_entry_count": len(names), "embedded_pe_count": len(binary_names),
            "pyz_module_count": len(pure), "archive_names": names, "pyz_modules": sorted(pure), "binaries": binaries,
            "clean_windows": "NOT_RUN", "system_reference": {
                "icuuc.dll": "https://learn.microsoft.com/en-us/windows/win32/intl/international-components-for-unicode--icu-",
                "UIAutomationCore.dll": "https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-uiautomationoverview",
            }, "limitations": [
                "This is a static final-archive dependency audit, not clean Windows execution.",
                "A DLL found on this development host is not proof that a pristine machine provides it.",
                "Media Foundation is an optional USB dependency on Windows N; network preview must remain usable.",
                "Dynamic LoadLibrary targets may not appear in PE import tables; runtime module and plugin tests remain necessary.",
                "No embedded python.exe does not alone prove no subprocess invocation; review the source and process/runtime evidence.",
            ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, default=HOST / "Release/CameraHost.exe")
    parser.add_argument("--analysis", type=Path, default=HOST / "build/pyinstaller/CameraHost/Analysis-00.toc")
    parser.add_argument("--output", type=Path, default=HOST.parents[1] / "output/CameraHost/BUNDLE_AUDIT.json")
    args = parser.parse_args()
    result = audit(args.exe, args.analysis)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("status", "checks", "exe_sha256", "embedded_pe_count", "unknown_imports")}, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
