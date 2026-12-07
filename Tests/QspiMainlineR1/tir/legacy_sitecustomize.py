"""独立旧对照的静默导入观察器；不更改命令、断言、输出或退出状态。"""
import atexit
import ctypes
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import uuid


_started = time.monotonic_ns()
_identity = uuid.uuid4().hex


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _finish():
    row = {'schema_version':1,'observer_instance':_identity,'pid':os.getpid(),
           'started_monotonic_ns':_started,'finished_monotonic_ns':time.monotonic_ns(),
           'argv':list(sys.argv),'modules':[],'libraries':[],'errors':[]}
    try:
        root = Path(os.environ['TIR_RUNTIME_ROOT']).resolve()
        manifest_path = root / os.environ['TIR_RUNTIME_MANIFEST']
        if _sha(manifest_path) != os.environ['TIR_RUNTIME_MANIFEST_SHA256']:
            raise ValueError('runtime manifest changed')
        manifest = json.loads(manifest_path.read_bytes())
        if manifest['runtime_id'] != os.environ['TIR_RUNTIME_ID']:
            raise ValueError('runtime identity mismatch')
        files = {str((root/r['artifact_ref']).resolve()):r for r in manifest['files']}
        row['runtime_id'] = manifest['runtime_id']
        executable = next(r for r in manifest['files'] if r['kind']=='PYTHON_EXECUTABLE')
        if str(Path(sys.executable).resolve()) != manifest['python_executable_original'] or _sha(sys.executable)!=executable['sha256']:
            raise ValueError('unexpected Python interpreter')
        row['python_sha256'] = executable['sha256']
        # 只检查原程序已导入的包，绝不为制造“已使用”证据主动导入。
        for name, module in sorted(list(sys.modules.items())):
            if name.split('.')[0] not in {'unicorn','elftools'}:
                continue
            path = getattr(module,'__file__',None)
            if not path:
                continue
            path = Path(path).resolve(); bound = files.get(str(path))
            if not bound or _sha(path)!=bound['sha256']:
                raise ValueError('undeclared or changed imported module: '+name)
            row['modules'].append({'module':name,'logical_path':bound['logical_path'],'sha256':bound['sha256']})
        native = sys.modules.get('unicorn.unicorn_py3.unicorn')
        library = getattr(native,'uclib',None) if native else None
        if library is not None:
            path = Path(library._name).resolve(); bound = files.get(str(path))
            if not bound or _sha(path)!=bound['sha256']:
                raise ValueError('undeclared Unicorn native library')
            row['libraries'].append({'logical_path':bound['logical_path'],'sha256':bound['sha256']})
        if os.name == 'nt':
            kernel = ctypes.WinDLL('kernel32',use_last_error=True)
            kernel.GetModuleHandleW.argtypes=[ctypes.c_wchar_p];kernel.GetModuleHandleW.restype=ctypes.c_void_p
            kernel.GetModuleFileNameW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_uint32];kernel.GetModuleFileNameW.restype=ctypes.c_uint32
            expected = {r['original_path']:r for r in manifest['files'] if r['kind']=='PYTHON_RUNTIME'}
            for name in (f'python{sys.version_info.major}{sys.version_info.minor}.dll','python3.dll'):
                handle = kernel.GetModuleHandleW(name)
                if not handle:
                    continue
                text = ctypes.create_unicode_buffer(32768)
                if not kernel.GetModuleFileNameW(handle,text,len(text)):
                    raise ValueError('cannot identify actual Python DLL')
                path = Path(text.value).resolve(); bound = expected.get(str(path))
                if not bound or _sha(path)!=bound['sha256']:
                    raise ValueError('undeclared Python DLL')
                row['libraries'].append({'logical_path':bound['logical_path'],'sha256':bound['sha256']})
    except BaseException as exc:
        row['errors'].append(type(exc).__name__+': '+str(exc))
    row['status'] = 'PASS' if not row['errors'] else 'INVALID'
    try:
        output = Path(os.environ['TIR_LEGACY_IMPORT_AUDIT'])
        with (output/(_identity+'.json')).open('xb') as stream:
            stream.write(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')+b'\n')
    except BaseException:
        # 原程序的退出状态不因观察器写入异常而改变；父进程会拒绝缺失记录。
        pass


if os.environ.get('TIR_LEGACY_IMPORT_AUDIT'):
    atexit.register(_finish)
