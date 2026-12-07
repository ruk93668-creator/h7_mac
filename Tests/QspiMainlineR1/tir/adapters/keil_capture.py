"""Windows debugger-event observer for actual UV4 child process arguments.

This observes host build tools, never a target debugger or board. Every process
is stopped by Windows at CREATE_PROCESS_DEBUG_EVENT until its command line,
working directory and response files have been recorded. Missing observations
invalidate capture rather than being inferred from the UV4 summary.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime,timezone
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import struct
import threading
import time


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def windows_argv(command: str) -> list[str]:
    """Use the operating system command parser; retain raw text separately."""
    if os.name != "nt":
        raise OSError("Windows argument parsing requires Windows")
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(w.LPWSTR)
    count = ctypes.c_int()
    ptr = shell.CommandLineToArgvW(command, ctypes.byref(count))
    if not ptr:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return [ptr[i] for i in range(count.value)]
    finally:
        ctypes.WinDLL("kernel32").LocalFree(ctypes.cast(ptr, ctypes.c_void_p))


def capture(argv: list[str], cwd: Path, destination: Path, timeout_s: int) -> dict:
    """Capture real process creation/exit events and persist an immutable trace."""
    if os.name != "nt" or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise OSError("Capture requires 64-bit Windows Python")
    destination.mkdir(parents=True, exist_ok=False)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")

    class StartupInfo(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR),
                    ("lpTitle", w.LPWSTR), ("dwX", w.DWORD), ("dwY", w.DWORD),
                    ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                    ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD),
                    ("dwFillAttribute", w.DWORD), ("dwFlags", w.DWORD),
                    ("wShowWindow", w.WORD), ("cbReserved2", w.WORD),
                    ("lpReserved2", ctypes.c_void_p), ("hStdInput", w.HANDLE),
                    ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]

    class ProcessInfo(ctypes.Structure):
        _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                    ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

    class CreateProcess(ctypes.Structure):
        _fields_ = [("hFile", w.HANDLE), ("hProcess", w.HANDLE), ("hThread", w.HANDLE),
                    ("base", ctypes.c_void_p), ("offset", w.DWORD), ("size", w.DWORD),
                    ("tls", ctypes.c_void_p), ("start", ctypes.c_void_p),
                    ("image_name", ctypes.c_void_p), ("unicode", w.WORD)]

    class EventData(ctypes.Union):
        _fields_ = [("create", CreateProcess), ("raw", ctypes.c_byte * 160),
                    ("exit_code", w.DWORD), ("handle", w.HANDLE)]

    class DebugEvent(ctypes.Structure):
        _fields_ = [("code", w.DWORD), ("pid", w.DWORD), ("tid", w.DWORD),
                    ("data", EventData)]

    class BasicInfo(ctypes.Structure):
        _fields_ = [("reserved1", ctypes.c_void_p), ("peb", ctypes.c_void_p),
                    ("reserved2", ctypes.c_void_p * 2), ("pid", ctypes.c_size_t),
                    ("parent", ctypes.c_size_t)]

    class MemoryInfo(ctypes.Structure):
        _fields_=[('base',ctypes.c_void_p),('allocation_base',ctypes.c_void_p),('allocation_protect',w.DWORD),
                  ('region_size',ctypes.c_size_t),('state',w.DWORD),('protect',w.DWORD),('kind',w.DWORD)]

    kernel.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p,
        ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p, w.LPCWSTR,
        ctypes.POINTER(StartupInfo), ctypes.POINTER(ProcessInfo)]
    kernel.WaitForDebugEvent.argtypes = [ctypes.POINTER(DebugEvent), w.DWORD]
    kernel.ContinueDebugEvent.argtypes = [w.DWORD, w.DWORD, w.DWORD]
    kernel.ReadProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    kernel.WriteProcessMemory.argtypes = kernel.ReadProcessMemory.argtypes
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.DuplicateHandle.argtypes = [w.HANDLE,w.HANDLE,w.HANDLE,ctypes.POINTER(w.HANDLE),w.DWORD,w.BOOL,w.DWORD]
    kernel.CreatePipe.argtypes = [ctypes.POINTER(w.HANDLE),ctypes.POINTER(w.HANDLE),ctypes.c_void_p,w.DWORD]
    kernel.ReadFile.argtypes = [w.HANDLE,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p]
    kernel.WriteFile.argtypes = kernel.ReadFile.argtypes
    kernel.CloseHandle.argtypes = [w.HANDLE]
    kernel.TerminateProcess.argtypes = [w.HANDLE, w.UINT]
    kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE,w.DWORD,w.LPWSTR,ctypes.POINTER(w.DWORD)]
    kernel.VirtualQueryEx.argtypes=[w.HANDLE,ctypes.c_void_p,ctypes.POINTER(MemoryInfo),ctypes.c_size_t]
    kernel.VirtualQueryEx.restype=ctypes.c_size_t
    ntdll.NtQueryInformationProcess.argtypes = [w.HANDLE, w.ULONG, ctypes.c_void_p,
                                               w.ULONG, ctypes.c_void_p]

    def remote(handle, address, size):
        buf = ctypes.create_string_buffer(size)
        got = ctypes.c_size_t()
        if not kernel.ReadProcessMemory(handle, address, buf, size, ctypes.byref(got)) or got.value != size:
            raise ctypes.WinError(ctypes.get_last_error())
        return buf.raw

    def process_info(handle):
        basic = BasicInfo()
        if ntdll.NtQueryInformationProcess(handle, 0, ctypes.byref(basic), ctypes.sizeof(basic), None):
            raise OSError("Process basic information unavailable")
        wow = ctypes.c_size_t()
        if ntdll.NtQueryInformationProcess(handle, 26, ctypes.byref(wow), ctypes.sizeof(wow), None):
            raise OSError("WOW64 process information unavailable")
        bits = 32 if wow.value else 64
        peb = wow.value or basic.peb
        size, fmt, offset = (4, "<I", 0x10) if bits == 32 else (8, "<Q", 0x20)
        params = struct.unpack(fmt, remote(handle, peb + offset, size))[0]

        def unicode_at(offset):
            header = remote(handle, params + offset, 8 if bits == 32 else 16)
            length = struct.unpack_from("<H", header)[0]
            pointer = struct.unpack_from(fmt, header, 4 if bits == 32 else 8)[0]
            if length > 65534 or length % 2:
                raise ValueError("Invalid remote UNICODE_STRING")
            return remote(handle, pointer, length).decode("utf-16-le") if length else ""
        envptr=struct.unpack(fmt,remote(handle,params+(0x48 if bits==32 else 0x80),size))[0]
        info=MemoryInfo()
        if not envptr or not kernel.VirtualQueryEx(handle,envptr,ctypes.byref(info),ctypes.sizeof(info)):
            raise ValueError('Process environment mapping unavailable')
        raw=remote(handle,envptr,min(info.base+info.region_size-envptr,1024*1024))
        end=next((i for i in range(0,len(raw)-3,2) if raw[i:i+4]==b'\0\0\0\0'),None)
        if end is None:raise ValueError('Process environment terminator unavailable')
        environment={}
        for value in raw[:end].decode('utf-16-le').split('\0'):
            key,separator,content=value.partition('=')
            if separator and key.upper().startswith('TIR_'):environment[key.upper()]=content
        return int(basic.parent), unicode_at(0x40 if bits == 32 else 0x70), unicode_at(0x24 if bits == 32 else 0x38), (params,bits),environment

    stream_threads=[]; stream_errors=[]
    def observe_streams(handle, params, bits, pid, allow_absent=False):
        """Tee only host tool handles before its first instruction; retain UV4 pipes."""
        results={};pointer_size=4 if bits==32 else 8;fmt='<I' if bits==32 else '<Q'
        for label,offset in [('stdout',0x1c if bits==32 else 0x28),('stderr',0x20 if bits==32 else 0x30)]:
            original=struct.unpack(fmt,remote(handle,params+offset,pointer_size))[0]
            if original in (0,(1<<bits)-1):
                if allow_absent:
                    output=destination/f'{pid}.{label}.absent.bin';output.write_bytes(b'');results[label]=str(output)
                    continue
                raise ValueError(f'{label} original handle unavailable')
            forward=w.HANDLE();read=w.HANDLE();write=w.HANDLE();child=w.HANDLE()
            if not kernel.DuplicateHandle(handle,original,kernel.GetCurrentProcess(),ctypes.byref(forward),0,False,2):
                raise ctypes.WinError(ctypes.get_last_error())
            if not kernel.CreatePipe(ctypes.byref(read),ctypes.byref(write),None,65536):
                kernel.CloseHandle(forward);raise ctypes.WinError(ctypes.get_last_error())
            if not kernel.DuplicateHandle(kernel.GetCurrentProcess(),write,handle,ctypes.byref(child),0,True,2):
                for h in (forward,read,write):kernel.CloseHandle(h)
                raise ctypes.WinError(ctypes.get_last_error())
            kernel.CloseHandle(write)
            raw=struct.pack(fmt,child.value);buffer=ctypes.create_string_buffer(raw);written=ctypes.c_size_t()
            if not kernel.WriteProcessMemory(handle,params+offset,buffer,pointer_size,ctypes.byref(written)) or written.value!=pointer_size:
                raise ctypes.WinError(ctypes.get_last_error())
            output=destination/f'{pid}.{label}.bin';results[label]=str(output)
            def tee(reader=read,sink=forward,path=output):
                try:
                    with path.open('xb') as stream:
                        buf=ctypes.create_string_buffer(65536)
                        while True:
                            got=w.DWORD()
                            if not kernel.ReadFile(reader,buf,len(buf),ctypes.byref(got),None):
                                if ctypes.get_last_error()==109:break
                                raise ctypes.WinError(ctypes.get_last_error())
                            if not got.value:break
                            data=buf.raw[:got.value];stream.write(data)
                            at=0
                            while at<len(data):
                                forwarded=w.DWORD();chunk=ctypes.create_string_buffer(data[at:])
                                if not kernel.WriteFile(sink,chunk,len(data)-at,ctypes.byref(forwarded),None) or not forwarded.value:
                                    raise ctypes.WinError(ctypes.get_last_error())
                                at+=forwarded.value
                        stream.flush();os.fsync(stream.fileno())
                except Exception as exc:stream_errors.append(dict(path=str(path),error=repr(exc)))
                finally:
                    kernel.CloseHandle(reader);kernel.CloseHandle(sink)
            thread=threading.Thread(target=tee,daemon=True);thread.start();stream_threads.append(thread)
        return results

    def responses(arguments, work, pid):
        records = []
        visited = set()
        def expand(values):
            out = []; i = 0
            while i < len(values):
                value = values[i]; i += 1
                if value.lower() == "--via":
                    if i == len(values): raise ValueError("Missing --via input")
                    name = values[i]; i += 1
                elif value.startswith("@"):
                    name = value[1:]
                elif value.lower().startswith("--via="):
                    name = value.split("=", 1)[1]
                else:
                    out.append(value); continue
                p = (Path(work) / name).resolve()
                if p in visited: raise ValueError("Repeated/cyclic response file")
                visited.add(p)
                raw = p.read_bytes()
                dest = destination / f"response_{pid}_{len(records)}.raw"
                dest.write_bytes(raw)
                records.append(dict(path=str(p), artifact=str(dest), bytes=len(raw), sha256=_sha(p)))
                # ARMCC5 response files are ASCII/locale text; reject unknown encoding.
                text = raw.decode("utf-8-sig")
                out.extend(expand(windows_argv('tool ' + text.replace('\r', ' ').replace('\n', ' '))[1:]))
                visited.remove(p)
            return out
        return expand(arguments), records

    def preserve_file(path):
        # 在主机调试停点保存临时文件，不能等编译器删除后只保留摘要。
        path=Path(path);raw=path.read_bytes();digest=hashlib.sha256(raw).hexdigest()
        saved=destination/'bound_inputs'/digest
        saved.parent.mkdir(exist_ok=True)
        if not saved.exists():
            with saved.open('xb') as stream:
                stream.write(raw);stream.flush();os.fsync(stream.fileno())
        elif saved.read_bytes()!=raw:
            raise ValueError('Immutable host file snapshot differs')
        return dict(path=str(path),sha256=digest,bytes=len(raw),snapshot_path=str(saved))

    def bind_tool_inputs(arguments, work):
        """Capture linker objects before execution and tool outputs at exit."""
        tool = Path(arguments[0]).name.lower()
        inputs = []; outputs = [];output_value_indexes=set()
        for i,arg in enumerate(arguments[:-1]):
            if arg in ('-o','--output','--list'):output_value_indexes.add(i+1)
        for i, arg in enumerate(arguments[1:], 1):
            name = None
            if arg in ('-o','--output','--list') and i+1 < len(arguments):
                outputs.append(str((Path(work)/arguments[i+1]).resolve()))
                continue
            if arg == '--scatter' and i+1 < len(arguments):
                name = arguments[i+1]
            elif arg.startswith('--scatter='):
                name = arg.split('=',1)[1]
            elif i not in output_value_indexes and not arg.startswith('-') and (
                arg.lower().endswith(('.c','.cpp','.s','.o','.obj','.l','.lib','.sct')) or (Path(work)/arg).is_file()):
                name = arg
            if name:
                path = (Path(work)/name).resolve()
                if path.is_file() and str(path) not in [p['path'] for p in inputs]:
                    inputs.append(preserve_file(path))
        libraries = {}
        if Path(tool).stem == 'armlink':
            base = Path(arguments[0]).resolve().parent.parent/'lib'
            libraries = {str(p.resolve()):_sha(p) for p in base.rglob('*.l')} if base.is_dir() else {}
        return inputs, outputs, libraries

    import subprocess
    si = StartupInfo(); si.cb = ctypes.sizeof(si); si.dwFlags = 1; si.wShowWindow = 0
    pi = ProcessInfo()
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
    # DEBUG_PROCESS makes every descendant a debuggee; not DEBUG_ONLY_THIS_PROCESS.
    if not kernel.CreateProcessW(str(argv[0]), command, None, None, False,
                                  0x00000001 | 0x08000000, None, str(cwd), ctypes.byref(si), ctypes.byref(pi)):
        raise ctypes.WinError(ctypes.get_last_error())
    kernel.DebugSetProcessKillOnExit(True)
    handles = {}; rows = {}; active_instances={}; errors = []; start = time.monotonic(); timed_out = False
    trace_file = destination / 'process_trace.json'
    host_journal=destination/'host_events.jsonl';host_journal.touch(exist_ok=False)
    journal_sequence=0;previous_event=None
    def journal(kind,payload):
        nonlocal journal_sequence,previous_event
        journal_sequence+=1
        event=dict(schema_version=1,sequence=journal_sequence,previous_event_id=previous_event,kind=kind,payload=payload)
        body=json.dumps(event,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        previous_event=hashlib.sha256(body).hexdigest();event['event_id']=previous_event
        with host_journal.open('ab') as stream:
            stream.write(json.dumps(event,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')+b'\n')
            stream.flush();os.fsync(stream.fileno())
    def publish():
        value = dict(schema_version=1, mechanism='Windows DEBUG_PROCESS creation/exit events',
                     root_pid=pi.dwProcessId, processes=list(rows.values()), errors=errors,
                     timeout=timed_out, capture_complete=not errors and not handles and not timed_out,
                     host_event_journal=dict(path=str(host_journal),sha256=_sha(host_journal),bytes=host_journal.stat().st_size))
        trace_file.write_bytes((json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode('utf-8'))
        return value
    while True:
        if time.monotonic() - start > timeout_s and not timed_out:
            timed_out = True
            for h in handles.values(): kernel.TerminateProcess(h, 124)
        event = DebugEvent()
        if not kernel.WaitForDebugEvent(ctypes.byref(event), 100):
            code = ctypes.get_last_error()
            if code != 121: errors.append(dict(stage='WAIT',winerror=code)); break
            if timed_out and time.monotonic() - start > timeout_s + 10: break
            continue
        status = 0x00010002  # DBG_CONTINUE
        try:
            if event.code == 3:
                c = event.data.create
                if event.pid == pi.dwProcessId:
                    # The initial CreateProcess handles may be exactly the handles
                    # returned again in DEBUG_EVENT. Close each ownership once.
                    for initial in (pi.hThread,pi.hProcess):
                        if initial not in (c.hThread,c.hProcess):kernel.CloseHandle(initial)
                handles[event.pid] = c.hProcess
                instance=len(rows)+1
                row = dict(pid=event.pid,capture_id=instance,started_monotonic_ns=time.monotonic_ns(), started_utc=datetime.now(timezone.utc).isoformat(),exit_code=None)
                try:
                    parent, command, work, parameter_location,identity_environment = process_info(c.hProcess)
                    arguments = windows_argv(command)
                    row.update(parent_pid=parent,parent_capture_id=active_instances.get(parent),command_line=command,argv=arguments,cwd=work)
                    image=ctypes.create_unicode_buffer(32768);size=w.DWORD(len(image))
                    if not kernel.QueryFullProcessImageNameW(c.hProcess,0,image,ctypes.byref(size)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    executable = Path(image.value).resolve()
                    effective, via = responses(arguments, work, str(event.pid)+'-'+str(instance))
                    observed_inputs, outputs, libraries = bind_tool_inputs(effective, work)
                    row.update(parent_pid=parent, command_line=command, argv=arguments, cwd=work,
                               executable_path=str(executable),executable_sha256=_sha(executable), effective_argv=effective, response_files=via)
                    row.update(prelaunch_inputs=observed_inputs,expected_output_paths=outputs,
                               library_sha256_before=libraries,identity_environment=identity_environment)
                    is_tool=executable.name.lower() in ('armcc.exe','armasm.exe','armlink.exe','fromelf.exe')
                    if is_tool:
                        for key in ('TIR_RUN_ID','TIR_CELL_ID','TIR_INPUT_SET_ID','TIR_ATTEMPT_ID'):
                            if key in os.environ and identity_environment.get(key)!=os.environ[key]:
                                raise ValueError('Child identity environment differs: '+key)
                    row['raw_streams']=observe_streams(c.hProcess,*parameter_location,str(event.pid)+'-'+str(instance),allow_absent=not is_tool)
                    row['stream_capture']='HOST_PROCESS_PARAMETERS_TEE_BEFORE_FIRST_INSTRUCTION; *.absent.bin means observed absent standard handle, not a captured pipe'
                except Exception as exc:
                    row['capture_error'] = repr(exc); errors.append(dict(pid=event.pid,stage='CREATE',error=repr(exc)))
                rows[instance] = row;active_instances[event.pid]=instance
                if c.hFile: kernel.CloseHandle(c.hFile)
                journal('host_process_started',row)
                publish()
            elif event.code == 5:
                instance=active_instances.pop(event.pid,None)
                if instance is None: errors.append(dict(pid=event.pid,stage='EXIT_WITHOUT_CREATE'))
                else:
                    rows[instance].update(exit_code=int(event.data.exit_code), ended_monotonic_ns=time.monotonic_ns())
                    rows[instance]['completed_outputs'] = [preserve_file(Path(p))
                        for p in rows[instance].get('expected_output_paths',[]) if Path(p).is_file()]
                handle = handles.pop(event.pid, None)
                # ContinueDebugEvent closes debug process/thread handles on EXIT.
                # Closing them here races stream threads opening files at reused handles.
                journal('host_process_finished',rows.get(instance,dict(pid=event.pid)))
                publish()
            elif event.code == 6:
                if event.data.handle: kernel.CloseHandle(event.data.handle)
            elif event.code == 1:
                exception = struct.unpack_from('<I', bytes(event.data.raw))[0]
                if exception not in (0x80000003, 0x4000001F): status = 0x80010001
        finally:
            if not kernel.ContinueDebugEvent(event.pid, event.tid, status):
                errors.append(dict(stage='CONTINUE', winerror=ctypes.get_last_error()))
        if not handles and any(r['pid']==pi.dwProcessId for r in rows.values()): break
    for handle in handles.values():
        kernel.TerminateProcess(handle, 125); kernel.CloseHandle(handle)
    for thread in stream_threads:thread.join(timeout=10)
    if any(t.is_alive() for t in stream_threads):errors.append(dict(stage='STREAM_DRAIN_TIMEOUT'))
    errors.extend(dict(stage='STREAM_TEE',**e) for e in stream_errors)
    for row in rows.values():
        if row.get('raw_streams'):
            row['raw_stream_artifacts']={name:dict(path=p,sha256=_sha(Path(p)),bytes=Path(p).stat().st_size)
                for name,p in row['raw_streams'].items() if Path(p).is_file()}
    journal('host_capture_closed',dict(errors=errors,timeout=timed_out,pids=list(rows)))
    return publish()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cwd', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=1800)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    a = parser.parse_args(); command = a.command
    if command[:1] == ['--']: command = command[1:]
    result = capture(command, a.cwd, a.output, a.timeout)
    print(json.dumps({'capture_complete': result['capture_complete'], 'processes':len(result['processes'])}))
    if not result['capture_complete']: return 125
    return next(r['exit_code'] for r in result['processes'] if r['pid'] == result['root_pid'])


if __name__ == '__main__':
    raise SystemExit(main())
