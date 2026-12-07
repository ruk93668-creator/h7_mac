"""FIFO/SDRAM/DCMI 原断言迁移的冻结输入、构建计划和独立执行器。

准备本模块不执行旧脚本；真正的编译必须交由统一 ArmToolchain。
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

from ..hashes import IntegrityError,canonical_bytes,raw_sha256,structural_digest
from ..snapshot import materialize,verify_snapshot
from .qspi_mock import _runner_bindings


BASE="ad559e33c7bb9985be1f5d968069dd32b50ab237"
INPUT="3f02925785c0dfda3fadbd155b01abcf46fd0e32"
VARIANTS={"main":BASE,"candidate":INPUT}
ROOTS=["CM7","Common","Board","Drivers","MDK-ARM","Middlewares","ThirdParty"]
NEGATIVES=[('64KiB window cannot fit stream',b'0x00010000UL'),('zero window rejected',b'0x00000000UL'),
           ('non power-of-two window rejected',b'0x00030000UL'),('window beyond chip rejected',b'0x08000000UL')]
MMAN=b'#define PROT_READ 1\n#define PROT_WRITE 2\n#define MAP_PRIVATE 1\n#define MAP_ANONYMOUS 2\n#define MAP_FIXED_NOREPLACE 4\nvoid *mmap(void *, unsigned, int, int, int, int);\n'
SCATTER='LR_TEST 0x08000000 0x100000 { ER_TEST 0x08000000 { .ANY (+RO) } RW_TEST 0x20000000 0x80000 { .ANY (+RW +ZI) } }\n'


def _git(repo,*args):
    repo=Path(repo).resolve();r=subprocess.run(["git","-c","safe.directory="+str(repo),*args],cwd=repo,capture_output=True)
    if r.returncode:raise IntegrityError(r.stderr.decode("utf-8",errors="replace"))
    return r.stdout


def _ast(repo,revision,path):
    raw=_git(repo,"show",revision+":"+path)
    return raw,ast.parse(raw.decode("utf-8").replace("\r\n","\n").replace("\r","\n"))


def _names(tree):
    names=[]
    for node in tree.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="names" for t in node.targets):names=ast.literal_eval(node.value)
        elif isinstance(node,ast.AugAssign) and isinstance(node.target,ast.Name) and node.target.id=="names":names+=ast.literal_eval(node.value)
    return names


def _loop(tree,name):
    return next(n for n in ast.walk(tree) if isinstance(n,ast.For) and isinstance(n.target,ast.Tuple) and any(isinstance(t,ast.Name) and t.id==name for t in n.target.elts))


def discover(repo: Path | str) -> dict:
    """核对原 C、Python 条件和执行循环；重复显示名使用原 ordinal。"""
    dcmi_raw,dcmi_tree=_ast(repo,BASE,"Tests/DcmiReplaceTarget/run_tests.py")
    names=_names(dcmi_tree)
    if len(names)!=133:raise IntegrityError("DCMI original case selector count changed")
    current=ast.parse(Path(__file__).read_text(encoding="utf-8"))
    function=next(n for n in current.body if isinstance(n,ast.FunctionDef) and n.name=="dcmi_worker")
    if ast.dump(_loop(dcmi_tree,"id"),include_attributes=False)!=ast.dump(_loop(function,"id"),include_attributes=False):
        raise IntegrityError("DCMI original hardware observer/predicate changed")
    sdram_raw,sdram_tree=_ast(repo,BASE,"Tests/SdramRange/run_tests.py")
    fixture=Path(__file__).resolve().parents[2]/"fixtures/sdram_assertions.py"
    evaluate=next(n for n in ast.parse(fixture.read_text(encoding="utf-8")).body if isinstance(n,ast.FunctionDef) and n.name=="evaluate")
    start=next(n for n in sdram_tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Tuple) and any(isinstance(v,ast.Name) and v.id=="base" for v in t.elts) for t in n.targets))
    stop=next(n for n in sdram_tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="header" for t in n.targets))
    selected=[n for n in sdram_tree.body if start.lineno<=n.lineno<stop.lineno]
    if [ast.dump(n,include_attributes=False) for n in selected]!=[ast.dump(n,include_attributes=False) for n in evaluate.body[:len(selected)]]:
        raise IntegrityError("SDRAM layout Python assertions changed")
    native_negative=_loop(sdram_tree,"label")
    original_check=next(n for n in ast.walk(native_negative) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=="check")
    adapted_check=next(n for n in ast.walk(evaluate.body[len(selected)]) if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name) and n.value.func.id=="check")
    if ast.dump(original_check,include_attributes=False)!=ast.dump(adapted_check,include_attributes=False):raise IntegrityError("SDRAM negative compile predicate changed")
    fifo_raw=_git(repo,"show",BASE+":Tests/MjpegSdramFifo/fifo_test.c")
    return dict(schema_version=1,coverage="NOT_RUN",hardware="NOT_RUN",original_runners_executed=False,
       fifo=dict(source_revision=BASE,source="Tests/MjpegSdramFifo/fifo_test.c",sha256=hashlib.sha256(fifo_raw).hexdigest(),
                 cases=[dict(case_id=i,display_name=f"FIFO-{i:02d}" if i<16 else "PayloadCase") for i in range(1,17)],assertion_count_kind="NOT_RECORDED"),
       dcmi=dict(source_revision=BASE,entry_sha256=hashlib.sha256(dcmi_raw).hexdigest(),
                 cases=[dict(case_id=i,display_name=name) for i,name in enumerate(names)]),
       sdram=dict(source_revision=BASE,entry_sha256=hashlib.sha256(sdram_raw).hexdigest(),fixture_sha256=raw_sha256(fixture),
                  expected_observation_count=26,dynamic_case_ids="native check() append ordinal; names retained"))


def _include_flags(root,paths):
    flags=[]
    for value in paths:flags += ["-I",str(root/value)]
    return flags


def prepare(repo: Path | str,workspace: Path | str,variant: str,optimization: str) -> dict:
    """冻结产品与原测试字节，产生显式构建单元；不执行任何编译。"""
    if variant not in VARIANTS or optimization not in {"O0","O2"}:raise IntegrityError("known variant and explicit optimization required")
    repo,workspace=Path(repo).resolve(),Path(workspace).resolve();workspace.mkdir(parents=True,exist_ok=False)
    mapping=discover(repo)
    test_prefixes=["Tests/MjpegSdramFifo","Tests/SdramRange","Tests/DcmiReplaceTarget","Tests/CameraStreamState/stubs","Tests/CameraMjpegStage03B/jpeg_fixture.inc"]
    files=_git(repo,"ls-tree","-r","--name-only",BASE,*test_prefixes).decode().splitlines()
    overlays=[]
    for path in files:
        data=_git(repo,"show",BASE+":"+path)
        overlays.append(dict(target_path=path,source_revision=BASE,source_path=path,before_sha256=None,after_sha256=hashlib.sha256(data).hexdigest(),reason="Frozen original history assertion fixture only"))
    product=materialize(repo,VARIANTS[variant],workspace/"product",paths=ROOTS,overlays=overlays)
    if raw_sha256(product.root/mapping["fifo"]["source"])!=mapping["fifo"]["sha256"]:raise IntegrityError("FIFO assertions changed")
    project=product.root/"MDK-ARM/h7_mac.uvprojx";target=next(t for t in ET.parse(project).findall("./Targets/Target") if t.findtext("TargetName")=="h7_mac_CM7")
    project_includes=[];observed_dirs=[]
    for value in target.findtext(".//Cads/VariousControls/IncludePath").split(";"):
        if not value:continue
        path=(project.parent/value.replace("\\","/")).resolve()
        if not path.is_relative_to(product.root):raise IntegrityError("Keil IncludePath outside snapshot")
        project_includes.append(path);observed_dirs.append(dict(path="product/"+path.relative_to(product.root).as_posix(),exists=path.is_dir()))
    project_includes.append(product.root/"CM7/ApplicationV3/Runtime")
    shared=[]
    for path in project_includes:shared += ["-I",str(path)]
    config=product.root/"CM7/BSP/QSPI/bsp_qspi_hal_config.h"
    if config.is_file():shared += ["--preinclude",str(config)]
    generated=workspace/"generated";generated.mkdir();(generated/"sys").mkdir()
    with (generated/"sys/mman.h").open("xb") as stream:stream.write(MMAN)
    fifo_source='#define main UnusedHostMain\n#include "'+os.path.relpath(product.root/"Tests/MjpegSdramFifo/fifo_test.c",generated).replace("\\","/")+'"\n#undef main\nvoid *mmap(void *address, unsigned size, int protection, int flags, int fd, int offset)\n{ (void)address; (void)size; (void)protection; (void)flags; (void)fd; (void)offset; return 0; }\nunsigned HistoryRun(unsigned id) { if (id < 15U) Run(id+1U); else PayloadCase(); return 0U; }\n'
    with (generated/"fifo_wrapper.c").open("xb") as stream:stream.write(fifo_source.encode("utf-8"))
    fifo_flags=["--cpu","Cortex-M7","--c99","--split_sections","-D__disable_irq=Test_FifoDisableIrq","-I",str(generated),"-I",str(product.root/"Tests/MjpegSdramFifo/stubs"),*shared]
    _,sdram_tree=_ast(repo,BASE,"Tests/SdramRange/run_tests.py")
    sdram_loop=next(n for n in sdram_tree.body if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="d")
    sdram_paths=ast.literal_eval(sdram_loop.iter)
    sdram_flags=["--cpu","Cortex-M7","--c99",*_include_flags(product.root,sdram_paths),*shared]
    header=(product.root/"CM7/BSP/SDRAM/bsp_sdram.h").read_bytes();negatives=[]
    for ordinal,(label,value) in enumerate(NEGATIVES):
        scratch=generated/f"negative_{ordinal}";scratch.mkdir()
        data=header.replace(b"0x00400000UL",value)
        with (scratch/"bsp_sdram.h").open("xb") as stream:stream.write(data)
        negatives.append(dict(label=label,source=str(product.root/"Tests/SdramRange/layout_probe.c"),flags=["--cpu","Cortex-M7","--c99","-I",str(scratch),*sdram_flags[3:]],
              generated_header_sha256=hashlib.sha256(data).hexdigest(),original_header_sha256=hashlib.sha256(header).hexdigest(),
              transformation="original bytes.replace(0x00400000UL,value); do not repair missing literal",replacement=value.decode("ascii")))
    _,dcmi_tree=_ast(repo,BASE,"Tests/DcmiReplaceTarget/run_tests.py")
    dcmi_loop=next(n for n in dcmi_tree.body if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=="inc")
    dcmi_flags=["--cpu","Cortex-M7","--c99","-DSTM32H747xx","-DCORE_CM7","-DUSE_HAL_DRIVER","--preinclude",str(product.root/"CM7/BSP/Camera/bsp_dcmi_hal_config.h"),*_include_flags(product.root,ast.literal_eval(dcmi_loop.iter))]
    components=dict(
      fifo=dict(sources=[str(generated/"fifo_wrapper.c")],flags=fifo_flags,entry="HistoryRun",scatter_text=SCATTER,cases=mapping["fifo"]["cases"],instruction_limit=100000000),
      sdram=dict(sources=[str(product.root/"Tests/SdramRange/layout_probe.c")],flags=sdram_flags,object_only=True,negative_compiles=negatives,expected_observation_count=26),
      dcmi=dict(sources=[str(product.root/"Tests/DcmiReplaceTarget/dcmi_test.c"),*[str(product.root/f"Drivers/STM32H7xx_HAL_Driver/Src/{name}.c") for name in ("stm32h7xx_hal_dcmi","stm32h7xx_hal_dma","stm32h7xx_hal_dma_ex","stm32h7xx_hal_gpio")]],
                flags=dcmi_flags,entry="Dcmi_TestRun",scatter_path=str(product.root/"Tests/DcmiReplaceTarget/test.sct"),link_flags=["--keep=*(.framework_init)"],cases=mapping["dcmi"]["cases"],instruction_limit=50000000))
    generated_bindings=[dict(path=p.relative_to(generated).as_posix(),sha256=raw_sha256(p),bytes=p.stat().st_size) for p in sorted(generated.rglob("*")) if p.is_file()]
    identity=dict(variant=variant,optimization=optimization,product_snapshot=product.input_set_id,mapping=mapping,generated_sources=generated_bindings,
                  runner_sources=_runner_bindings(),project_include_observations=observed_dirs)
    result=dict(variant=variant,optimization=optimization,mapping=mapping,configuration=identity,input_set_id=structural_digest("tir.history-input",identity),
                product_snapshot=product.to_dict(),components=components,coverage="NOT_RUN",hardware="NOT_RUN")
    with (workspace/"prepared.json").open("xb") as stream:stream.write(canonical_bytes(result)+b"\n")
    verify_snapshot(product)
    return result


def _image(path):
    from elftools.elf.elffile import ELFFile
    with path.open("rb") as stream:
        e=ELFFile(stream);entry=e.header["e_entry"]
        syms={s.name:s["st_value"] for s in e.get_section_by_name(".symtab").iter_symbols()}
        sections=[(s["sh_addr"],s.data()) for s in e.iter_sections() if s["sh_flags"]&2 and s["sh_type"]=="SHT_PROGBITS" and s["sh_size"]]
    return entry,syms,sections


def fifo_worker(image):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_R2,UC_ARM_REG_PC
    _,syms,sections=_image(image);cases=[]
    assert_symbol='__aeabi_assert' if '__aeabi_assert' in syms else 'abort'
    for case in range(16):
        u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
        for addr,size in ((0x08000000,0x100000),(0x20000000,0x80000),(0xD0000000,0x1000000),(0x01000000,0x1000)):u.mem_map(addr,size)
        for addr,data in sections:u.mem_write(addr,data)
        failure={}
        def check(machine,address,size,context):
            if address==(syms[assert_symbol]&~1):
                if assert_symbol=='__aeabi_assert':
                    ptr=machine.reg_read(UC_ARM_REG_R0)
                    failure.update(line=machine.reg_read(UC_ARM_REG_R2),expression=bytes(machine.mem_read(ptr,300)).split(b'\0')[0].decode())
                else:failure.update(line=None,expression='ARMCC optimized standard assert reached abort')
                machine.emu_stop()
        u.hook_add(UC_HOOK_CODE,check,begin=syms[assert_symbol]&~1,end=syms[assert_symbol]&~1)
        u.reg_write(UC_ARM_REG_SP,0x2007fff0);u.reg_write(UC_ARM_REG_LR,0x01000001);u.reg_write(UC_ARM_REG_R0,case)
        error=None
        try:u.emu_start(syms['HistoryRun']|1,0x01000000,count=100000000)
        except Exception as exc:error=str(exc)
        passed=not error and not failure and u.reg_read(UC_ARM_REG_PC)==0x01000000
        cases.append(dict(case_id=case+1,status='PASS' if passed else 'ERROR' if error else 'FAIL',original_pass_predicate=passed,
                          failure=failure,error=error,assertion_count=None,assertion_count_kind='NOT_RECORDED',terminal_marker_seen=u.reg_read(UC_ARM_REG_PC)==0x01000000))
    return dict(cases=cases,status='PASS' if all(r['status']=='PASS' for r in cases) else 'NEEDS_FIX',hardware='NOT_RUN')


def sdram_worker(object_file,negative_results,fixture):
    from elftools.elf.elffile import ELFFile
    with object_file.open('rb') as stream:
        e=ELFFile(stream);symbol=e.get_section_by_name('.symtab').get_symbol_by_name('g_layout')[0]
        section=e.get_section(symbol['st_shndx']);offset=symbol['st_value']-section['sh_addr']
        data=struct.unpack('<10I',section.data()[offset:offset+40])
    spec=importlib.util.spec_from_file_location('tir_original_sdram_assertions',fixture)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    result=module.evaluate(data,negative_results)
    for i,row in enumerate(result['cases']):row.update(case_id=i,status='PASS' if row['pass'] else 'FAIL',assertion_count=None,assertion_count_kind='NOT_RECORDED')
    result.update(status='PASS' if all(r['pass'] for r in result['cases']) else 'NEEDS_FIX',hardware='NOT_RUN')
    return result


def dcmi_worker(image):
    from unicorn import Uc,UC_ARCH_ARM,UC_MODE_THUMB,UC_MODE_MCLASS,UC_HOOK_MEM_READ,UC_HOOK_MEM_WRITE
    from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR,UC_ARM_REG_R0,UC_ARM_REG_PC
    entry,symbols,sections=_image(image)
    names=['未初始化拒绝调用', '初始化不自动采集', '参数边界和对齐', 'ISR拒绝启动/停止', '关中断拒绝启动/停止', '空闲Stop', '清理旧事件和硬件挂起', 'Active重复Start拒绝', 'DMA完成尚无Frame', '正常Snapshot完成', '连续两帧和ERR/OVR重启', '同步错先通知再Stop', '溢出先通知再Stop', '错误和Frame同时到达', '真实DMA TE错误', '纯FIFO错误回调', '过滤其他句柄回调', '早到Frame拒绝', 'Start HAL_ERROR', 'Start HAL_BUSY', 'Start HAL_TIMEOUT', 'Abort无回调仍能Stop恢复', 'HAL Stop虚假成功仍核对DMA', 'HAL Stop超时但恢复硬件', 'HAL Stop错误但恢复硬件', 'DMA无法停下时超时并阻止Start', '恢复DMA DeInit失败', '恢复DMA Init失败', '恢复DCMI DeInit失败', '恢复DCMI Init失败', 'ABORT+Lock遗留恢复', 'Stop后迟到回调丢弃', 'NULL Take不消费', '读清期间完成IRQ延后交付', '读清期间新错误不丢失', 'PRIMASK=1保持及中断延后', '未处理硬件错误覆盖FRAME', 'Stop保留已完成事件', '控制接口重入BUSY', '真实异步Abort完成IRQ', '遗留DCMI Lock停止恢复', 'Stop等待Tick回绕', '新Start清除旧完成', '读出错误后Frame仍不变成功', '非法Start不清事件', '重复Stop不产生完成事件', 'Snapshot: Normal Stop', 'Snapshot: DMA stuck', 'Snapshot: DMA DeInit error', 'Snapshot: DMA Init error', 'Snapshot: DCMI DeInit error', 'Snapshot: DCMI Init error', 'Snapshot: HAL Stop timeout', 'Snapshot: HAL Stop IO error', 'Continuous: Normal Stop', 'Continuous: DMA stuck', 'Continuous: DMA DeInit error', 'Continuous: DMA Init error', 'Continuous: DCMI DeInit error', 'Continuous: DCMI Init error', 'Continuous: HAL Stop timeout', 'Continuous: HAL Stop IO error', 'No events', 'TC only', 'FRAME only', 'M0 TC then FRAME', 'FRAME then M0 TC', 'M1 TC then FRAME', 'FRAME then M1 TC', 'M0 invalid CT', 'M1 invalid CT', 'Invalid target', 'DCMI error blocks pairing', 'DMA error blocks pairing', 'Duplicate TC', 'Duplicate FRAME', 'CT switched before pair', '20 alternating pairs', 'Fault gate', 'Snapshot gate', 'Start resets pairing', 'Error does not rearm FRAME', 'M0 success', 'M1 success', 'NULL buffer', 'Unaligned buffer', 'Invalid target', 'No callback grant', 'Wrong mode', 'Not RUNNING', 'Wrong completed target', 'DMA disabled', 'Not DBM', 'Target active', 'Insufficient pre margin', 'NDTR exceeds frame', 'Address overflow', 'Partial overlap', 'Same active buffer', 'HAL ERROR', 'HAL BUSY', 'HAL TIMEOUT', 'Write ignored', 'CT changes during write', 'NDTR reloads', 'Post margin missed', 'DMA stops during write', 'DBM clears during write', 'New DCMI error', 'New DMA error', 'New TC pending', 'Second replacement rejected', 'PRIMASK preserved', 'Normal NDTR decrement', 'Pre DCMI error', 'Pre DMA error', 'Pre TC pending', 'FRAME-M0 callback replacement', 'M1-FRAME callback replacement', 'M0: same old address rejected', 'M0: old range forward overlap rejected', 'M0: old range backward overlap rejected', 'M0: old end adjacency allowed', 'M0: old start adjacency allowed', 'M0: old range overflow fault', 'M0: overlap restores PRIMASK=1', 'M1: same old address rejected', 'M1: old range forward overlap rejected', 'M1: old range backward overlap rejected', 'M1: old end adjacency allowed', 'M1: old start adjacency allowed', 'M1: old range overflow fault', 'M1: overlap restores PRIMASK=1']
    fields=['fail_line', 'checks', 'dma_init', 'dcmi_init', 'dma_deinit', 'nvic_enabled', 'nvic_cleared', 'dma_callback', 'dcmi_callback', 'dma_cr', 'dcmi_cr', 'request', 'ready', 'result', 'event_flags', 'dcmi_error', 'dma_error', 'stop_required', 'primask', 'active', 'start_calls', 'stop_calls']
    rows=[]
    for id,name in enumerate(names):
     u=Uc(UC_ARCH_ARM,UC_MODE_THUMB|UC_MODE_MCLASS)
     for a,n in [(0x08000000,0x100000),(0x20000000,0x40000),(0x01000000,0x1000),(0x40020000,0x10000),(0x48020000,0x1000),(0x58020000,0x10000),(0x5C001000,0x1000),(0xE0000000,0x10000),(0xD0000000,0x10000)]:u.mem_map(a,n)
     for a,d in sections:u.mem_write(a,d)
     access={'sdram':0,'started':False,'model_error':None}
     def word(address):return struct.unpack('<I',u.mem_read(address,4))[0]
     def put(address,value):u.mem_write(address,struct.pack('<I',value&0xFFFFFFFF))
     def memory(uc,kind,address,size,value,data):
      if 0xD0000000<=address<0xD0010000:access['sdram']+=1
      if kind==16 and address==0x48020010:put(address,word(0x48020008)&word(0x4802000C))
      if kind==16 and address==0x40020010 and word(symbols['g_stuck_stream']):put(address,word(address)|1)
      if kind==17:
       if address==0x40020008:put(0x40020000,word(0x40020000)&~value)
       if address==0x48020014:
        put(0x48020008,word(0x48020008)&~value);put(0x48020010,word(0x48020010)&~value)
       if address==0x40020010 and value&1:access['started']=True
    
     u.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,memory)
     u.reg_write(UC_ARM_REG_SP,0x2003FFF0);u.reg_write(UC_ARM_REG_LR,0x01000001);u.reg_write(UC_ARM_REG_R0,id)
     error=None
     try:u.emu_start(entry|1,0x01000000,count=50000000,timeout=10000000)
     except Exception as exc:error=str(exc)
     state=dict(zip(fields,struct.unpack('<13Ii8I',u.mem_read(symbols['g_result'],88))))
     passed=error is None and u.reg_read(UC_ARM_REG_PC)==0x01000000 and u.reg_read(UC_ARM_REG_R0)==0 and not state['fail_line'] and not access['sdram']
     rows.append(dict(name=name,result='PASS' if passed else 'FAIL',state=state,access=access,error=error))
     print(id,rows[-1]['result'],name,state,access,error)

    for ordinal,row in enumerate(rows):
        row.update(case_id=ordinal,status='ERROR' if row['error'] else row['result'],assertion_count=row['state']['checks'],assertion_count_kind='EXECUTED_COUNTER')
    return dict(cases=rows,status='PASS' if all(row['result']=='PASS' for row in rows) else 'NEEDS_FIX',hardware='NOT_RUN')


def worker(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--component',choices=('fifo','dcmi','sdram'),required=True);parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--request',type=Path,required=True)
    parser.add_argument('--optimization',choices=('O0','O2'),required=True)
    args=parser.parse_args(argv);request=json.loads(args.request.read_bytes())
    if request['optimization']!=args.optimization:raise IntegrityError('worker optimization context mismatch')
    if args.component=='fifo':result=fifo_worker(args.image)
    elif args.component=='dcmi':result=dcmi_worker(args.image)
    else:result=sdram_worker(args.image,request['negative_results'],Path(request['assertion_fixture']))
    result.update(optimization=args.optimization,component=args.component)
    with args.output.open('xb') as stream:stream.write(canonical_bytes(result)+b'\n')
    return int(result['status']!='PASS')


if __name__=='__main__':raise SystemExit(worker())
