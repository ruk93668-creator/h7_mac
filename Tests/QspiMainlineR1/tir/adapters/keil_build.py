"""隔离 Keil Rebuild，使用主机调试事件捕获真实工具参数和退出状态。"""
from __future__ import annotations

import hashlib
import ctypes
import json
import os
from pathlib import Path
import re
import sys
import uuid
import xml.etree.ElementTree as ET

from ..hashes import structural_digest
from ..planner import validate_build_plan
from ..toolchain import ArmToolchain, ToolchainError, raw_hash, dependency_paths, parse_map,diagnostic_counts


def _path(cwd, value):
    return (Path(cwd)/value.replace('\\','/')).resolve()


def _arg(argv, option):
    for i,value in enumerate(argv):
        if value==option and i+1<len(argv):return argv[i+1]
        if value.startswith(option+'='):return value.split('=',1)[1]
    return None


def _write(path, value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as stream:
        stream.write((json.dumps(value,ensure_ascii=False,indent=2)+'\n').encode('utf-8'))


def _source_snapshot(tree,output):
    rows=[]
    for path in sorted(tree.rglob('*')):
        if path.is_file() and not path.is_relative_to(output) and path.suffix.lower() in ('.c','.h','.s','.inc','.sct','.uvprojx'):
            rows.append(dict(path='product/'+path.relative_to(tree).as_posix(),sha256=raw_hash(path),bytes=path.stat().st_size))
    return structural_digest('tir.source-snapshot',rows)


def _file_version(path,destination):
    version=ctypes.WinDLL('version',use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes=[ctypes.c_wchar_p,ctypes.c_void_p]
    version.GetFileVersionInfoW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
    size=version.GetFileVersionInfoSizeW(str(path),None)
    if not size:raise ToolchainError('UV4 file version resource unavailable')
    data=ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(str(path),0,size,data):raise ctypes.WinError(ctypes.get_last_error())
    destination.write_bytes(data.raw)


class KeilRebuildAdapter:
    def __init__(self, manager, run_root, context, uv4='D:/32/UV4/UV4.exe'):
        self.manager=manager;self.root=Path(run_root).resolve();self.context=dict(context)
        self.uv4=Path(uv4).resolve()

    @staticmethod
    def prepare(tree, target_name, mode):
        """Only an isolated, non-Git snapshot is mutable; formal project is forbidden."""
        tree=Path(tree).resolve();project=tree/'MDK-ARM/h7_mac.uvprojx'
        if (tree/'.git').exists():raise ToolchainError('Formal worktree must never be configured')
        raw=project.read_bytes();document=ET.fromstring(raw)
        target=next(t for t in document.findall('./Targets/Target') if t.findtext('TargetName')==target_name)
        original_target=ET.tostring(target)
        if mode not in ('JPEG','RAW','CM4','COEX'):raise ToolchainError('Unknown build mode')
        common=target.find('./TargetOption/TargetCommonOption')
        for hook in ('BeforeCompile','BeforeMake','AfterMake'):
            for name in ('RunUserProg1','RunUserProg2'):
                if common.findtext(hook+'/'+name) not in (None,'0'):
                    raise ToolchainError('Unreviewed project user-program hook')
        # Diagnostics-only observation overlay is identical for baseline/candidate.
        common.find('CreateBatchFile').text='1'
        misc=target.find('.//LDads/Misc')
        misc.text=(misc.text or '')+'\n--verbose'
        if target_name.endswith('CM7'):
            defines=target.find('.//Cads/VariousControls/Define')
            tokens=[x for x in (defines.text or '').split(',') if not x.startswith('APP_VIDEO_MJPEG_MODE=')]
            tokens.append('APP_VIDEO_MJPEG_MODE='+('0' if mode=='RAW' else '1'))
            defines.text=','.join(tokens)
        project.write_bytes(ET.tostring(document,encoding='utf-8',xml_declaration=True))
        config=ET.tostring(target.find('./TargetOption')).decode()
        units=[];excluded=[]
        for group in target.findall('./Groups/Group'):
            group_name=group.findtext('GroupName')
            group_off=group.findtext('./GroupOption/CommonProperty/IncludeInBuild')=='0'
            for file in group.findall('./Files/File'):
                relative=file.findtext('FilePath');source=_path(project.parent,relative)
                reason=None
                if group_off:reason='excluded_group'
                elif file.findtext('./FileOption/CommonProperty/IncludeInBuild')=='0':reason='excluded_file'
                elif file.findtext('FileType') not in ('1','2'):reason='non_translation_unit'
                if reason:
                    excluded.append(dict(path=relative,reason=reason));continue
                if not source.is_relative_to(tree) or not source.is_file():raise ToolchainError('Project input outside snapshot or absent')
                kind='ASSEMBLE' if file.findtext('FileType')=='2' else 'COMPILE'
                logical='product/'+source.relative_to(tree).as_posix()
                configuration=structural_digest('tir.keil-effective-config',dict(target=config,
                    group=ET.tostring(group.find('GroupOption')).decode() if group.find('GroupOption') is not None else None,
                    file=ET.tostring(file.find('FileOption')).decode() if file.find('FileOption') is not None else None))
                unit_id=structural_digest('tir.expected-unit',dict(target=target_name,mode=mode,kind=kind,source=logical,config=configuration))
                units.append(dict(schema_version=1,unit_id=unit_id,kind=kind,
                    source=dict(logical_path=logical,physical_path=str(source),sha256=raw_hash(source)),
                    effective_config_digest=configuration,target=target_name,mode=mode,
                    project_origin=dict(project_sha256=raw_hash(project),group=group_name,file_entry=relative)))
        link_id=structural_digest('tir.expected-link',dict(target=target_name,mode=mode,units=[u['unit_id'] for u in units]))
        return dict(schema_version=1,tree=str(tree),project=str(project),target=target_name,mode=mode,
                    original_project_sha256=hashlib.sha256(raw).hexdigest(),project_sha256=raw_hash(project),
                    original_target_sha256=hashlib.sha256(original_target).hexdigest(),
                    overlay=['CreateBatchFile=1','LDads/Misc += --verbose','CM7 product mode selection'],
                    target_options_xml=config,expected_units=units,excluded_inputs=excluded,
                    expected_link_id=link_id,expected_input_units=[u['unit_id'] for u in units],
                    output_directory=str(_path(project.parent,common.findtext('OutputDirectory'))),
                    output_name=common.findtext('OutputName'))

    def rebuild(self, prepared, timeout_ms=1800000):
        """Observe actual UV4/ARMCC/ARMASM/armlink/fromelf process creation/exit."""
        p=prepared;tree=Path(p['tree']);project=Path(p['project'])
        if 'expected_links' not in p:raise ToolchainError('Prepared Keil plan requires bound full ExpectedLinks')
        validate_build_plan(p['expected_units'],p['expected_links'])
        if not tree.is_relative_to(self.root):raise ToolchainError('Build snapshot must live inside run root')
        if raw_hash(project)!=p['project_sha256']:raise ToolchainError('Prepared project changed')
        output=Path(p['output_directory'])
        if output.exists() and any(output.iterdir()):raise ToolchainError('Complete Rebuild requires an empty isolated output directory')
        attempt=self.manager.attempts.get(self.context['attempt_id'])
        if set(attempt['expected_unit_ids'])!={u['unit_id'] for u in p['expected_units']}:
            raise ToolchainError('Frozen attempt units differ from Keil plan')
        if attempt['expected_link_ids']!=[p['expected_link_id']]:raise ToolchainError('Frozen attempt link mismatch')
        folder=self.root/'keil'/uuid.uuid4().hex;folder.mkdir(parents=True,exist_ok=False)
        snapshot_before=_source_snapshot(tree,output)
        log=folder/'rebuild.log';trace_folder=folder/'capture'
        command=[str(self.uv4),'-j2','-r',str(project),'-t',p['target'],'-o',str(log)]
        helper=Path(__file__).with_name('keil_capture.py')
        invocation=[sys.executable,str(helper),'--cwd',str(project.parent),'--output',str(trace_folder),
                    '--timeout',str(max(1,timeout_ms//1000)),'--',*command]
        process=self.manager.spawn(invocation,tree,cell_id=self.context['cell_id'],input_set_id=self.context['input_set_id'],
            attempt_id=self.context['attempt_id'],role='KEIL_REBUILD',timeout_ms=timeout_ms+15000)
        trace_path=trace_folder/'process_trace.json'
        trace=json.loads(trace_path.read_text(encoding='utf-8')) if trace_path.is_file() else {'capture_complete':False,'processes':[],'errors':['capture helper did not publish trace']}
        binder=ArmToolchain(self.manager,self.root,self.context)
        issues=[];compiled=[];assembled=[];links=[];by_source={os.path.normcase(u['source']['physical_path']):u for u in p['expected_units']};producers={}
        build_id=self.context.get('build_record_id') or uuid.uuid4().hex
        shared=binder._bind(log,'build_log') if log.exists() else None
        rawlog=log.read_bytes() if log.exists() else b''
        summary=re.findall(rb'(\d+) Error\(s\), (\d+) Warning\(s\)',rawlog)
        all_rows=sorted(trace['processes'],key=lambda row:row.get('started_monotonic_ns',0))
        process_ids={r['capture_id']:uuid.uuid5(uuid.NAMESPACE_URL,process['process_id']+'/'+str(r['capture_id'])).hex for r in all_rows}
        tool_record_ids={r['capture_id']:uuid.uuid4().hex for r in all_rows}
        rows_by_pid={r['capture_id']:r for r in all_rows}
        compilation_owners={}
        for row in all_rows:
            if Path(row.get('executable_path','')).name.lower()!='armcc.exe':continue
            sources=[_path(row['cwd'],x) for x in row.get('effective_argv',[])[1:] if not x.startswith('-') and x.lower().endswith(('.c','.cpp'))]
            unit=next((by_source.get(os.path.normcase(str(s))) for s in sources if os.path.normcase(str(s)) in by_source),None)
            if unit and unit['kind']=='COMPILE':compilation_owners[row['capture_id']]=unit
        helper_owners={}
        for row in all_rows:
            if row['capture_id'] in compilation_owners:continue
            tool=Path(row.get('executable_path','')).name.lower()
            if tool not in ('armasm.exe','armlink.exe'):continue
            parent=row.get('parent_capture_id');visited=set()
            while parent in rows_by_pid and parent not in visited:
                if parent in compilation_owners:
                    helper_owners[row['capture_id']]=parent;break
                visited.add(parent);parent=rows_by_pid[parent].get('parent_capture_id')
        # Host events were captured before execution; materialize their exact observations.
        for row in all_rows:
            if not row.get('argv'):continue
            tool=Path(row.get('executable_path',row['argv'][0])).name.lower()
            identity='--vsn' in row.get('effective_argv',[])
            role='TOOL_IDENTITY' if identity else {'armcc.exe':'COMPILE','armasm.exe':'ASSEMBLE','armlink.exe':'LINK','fromelf.exe':'FROMELF'}.get(tool,'HOST_AUXILIARY')
            if row['capture_id'] in helper_owners:role='COMPILER_INTERNAL'
            streams=row.get('raw_stream_artifacts',{})
            if set(streams)!={'stdout','stderr'}:issues.append('raw stream observation incomplete: '+str(row['pid']));continue
            observed=dict(schema_version=1,process_id=process_ids[row['capture_id']],parent_process_id=process_ids.get(row.get('parent_capture_id'),process['process_id']),
                run_id=attempt['run_id'],cell_id=self.context['cell_id'],input_set_id=self.context['input_set_id'],attempt_id=self.context['attempt_id'],
                role=role,argv=row['argv'],cwd=row['cwd'],pid=row['pid'],host_parent_pid=row.get('parent_pid'),
                allowed_environment=row.get('identity_environment',{}),environment_capture_scope='ACTUAL_REMOTE_TIR_IDENTITY_ALLOWLIST; other inherited values bound by observer ProcessRecord',
                executable_sha256=row['executable_sha256'],executable_path=row.get('executable_path'),
                utc_started=row['started_utc'],monotonic_started=row['started_monotonic_ns'],
                monotonic_elapsed=row.get('ended_monotonic_ns',row['started_monotonic_ns'])-row['started_monotonic_ns'],
                exit_code=row['exit_code'],termination_reason='EXITED' if row['exit_code'] is not None else 'UNKNOWN',
                stdout_artifact=binder._bind(streams['stdout']['path'],'stdout'),stderr_artifact=binder._bind(streams['stderr']['path'],'stderr'),
                stdout_path=streams['stdout']['path'],stderr_path=streams['stderr']['path'],
                stream_capture=row.get('stream_capture'),stream_presence={k:'ABSENT_IN_PROCESS_PARAMETERS' if '.absent.' in v['path'] else 'PIPE_TEE' for k,v in streams.items()},
                tree_containment='OBSERVER_PARENT_WINDOWS_JOB',tree_reaped=row['exit_code'] is not None,
                child_command_coverage='DEBUG_PROCESS_START_EXIT',status='SUCCEEDED' if row['exit_code']==0 else 'ERROR',
                validation_status='VALID' if trace.get('capture_complete') else 'INVALID')
            self.manager.log.append('process_started',observed.copy())
            self.manager.attempts.attach_process(self.context['attempt_id'],observed['process_id'])
            _write(self.root/'processes'/observed['process_id']/'record.json',observed)
            self.manager.log.append('process_finished',observed)
        internal_records={}
        def preserved(observation,role,owner,pid,index):
            saved=Path(observation.get('snapshot_path',''))
            if not saved.is_file() or raw_hash(saved)!=observation['sha256']:
                issues.append('compiler internal temporary bytes not preserved before deletion: '+observation['path']);return None
            bound=binder._bind(saved,role)
            bound['logical_path']=f'artifacts/compiler-internal/{compilation_owners[owner]["unit_id"]}/{pid}/{role}/{index}'
            bound['observed_path']=observation['path']
            return bound
        # 编译器内部汇编及部分链接属于所属 C 单元，不重复计入工程汇编单元或最终链接。
        for row in all_rows:
            owner=helper_owners.get(row['capture_id'])
            if owner is None:continue
            argv=row.get('effective_argv',[]);cwd=Path(row['cwd'])
            snapshots={os.path.normcase(str(Path(x['path']).resolve())):x for x in row.get('prelaunch_inputs',[])}
            ordered=[];skip=set()
            for i,flag in enumerate(argv[:-1]):
                if flag in ('-o','--output','--list'):skip.add(i+1)
            for i,token in enumerate(argv[1:],1):
                if i in skip or token.startswith('-'):continue
                observation=snapshots.get(os.path.normcase(str(_path(cwd,token))))
                if observation is None:continue
                bound=preserved(observation,'input',owner,row['capture_id'],len(ordered))
                if bound is not None:
                    predecessor=next((previous for previous in reversed(internal_records.get(owner,[]))
                        if any(os.path.normcase(item['observed_path'])==os.path.normcase(bound['observed_path'])
                               and item['sha256']==bound['sha256'] for item in previous['output_artifacts'])),None)
                    if predecessor:
                        bound['producer_record_id']=predecessor['record_id'];bound['provenance']='PRIOR_COMPILER_INTERNAL_OUTPUT'
                    else:
                        bound['generated_by_compile_process_id']=process_ids[owner];bound['provenance']='OBSERVED_GENERATED_INPUT_DURING_PARENT_COMPILATION'
                    ordered.append(bound)
            outputs=[preserved(x,'output',owner,row['capture_id'],i) for i,x in enumerate(row.get('completed_outputs',[]))]
            outputs=[x for x in outputs if x is not None]
            if not ordered or (row.get('exit_code')==0 and not outputs):issues.append('compiler internal input/output closure incomplete: '+str(row['pid']))
            for output_item in outputs:
                output_item['producer_process_id']=process_ids[row['capture_id']]
            helper=dict(schema_version=1,record_id=tool_record_ids[row['capture_id']],kind='COMPILER_INTERNAL',
                cell_id=self.context['cell_id'],input_set_id=self.context['input_set_id'],attempt_id=self.context['attempt_id'],
                process_id=process_ids[row['capture_id']],parent_compile_record_id=tool_record_ids[owner],
                parent_compile_process_id=process_ids[owner],owner_expected_unit_id=compilation_owners[owner]['unit_id'],
                operation='PARTIAL_LINK' if '--partial' in argv else 'GENERATED_ASSEMBLY',
                argv=row['argv'],effective_argv=argv,cwd_raw=row['cwd'],executable=binder._bind(row['executable_path'],'tool'),
                ordered_inputs=ordered,output_artifacts=outputs,
                diagnostics_artifacts=[binder._bind(x['path'],'diagnostic_stream') for x in row.get('raw_stream_artifacts',{}).values()],
                exit_code=row['exit_code'],termination_reason='EXITED' if row['exit_code'] is not None else 'UNKNOWN',
                status='SUCCEEDED' if row['exit_code']==0 else 'ERROR',validation_status='VALID' if ordered and outputs else 'INVALID',
                planning_scope='COMPILER_INTERNAL_PROCESS; not an additional ExpectedUnit or final ExpectedLink')
            binder._publish(helper);internal_records.setdefault(owner,[]).append(helper)
        # Child process arguments and exits were observed at OS debug stop points, never guessed from this summary.
        for row in all_rows:
            if not row.get('argv'):issues.append('process argv unavailable');continue
            executable=Path(row.get('executable_path',row['argv'][0]));tool=executable.name.lower()
            if tool not in ('armcc.exe','armasm.exe','armlink.exe','fromelf.exe'):continue
            if '--vsn' in row.get('effective_argv',[]):continue
            if row['capture_id'] in helper_owners:continue
            argv=row['effective_argv'];cwd=Path(row['cwd'])
            record=dict(schema_version=1,record_id=tool_record_ids[row['capture_id']],cell_id=self.context['cell_id'],input_set_id=self.context['input_set_id'],
                attempt_id=self.context['attempt_id'],build_record_id=build_id,
                process_id=process_ids[row['capture_id']],capture_parent_process_id=process['process_id'],
                pid=row['pid'],parent_pid=row['parent_pid'],argv=row['argv'],argv_raw=row['argv'],effective_argv=argv,cwd_raw=row['cwd'],
                response_files=[binder._bind(f['path'],'response_file') for f in row['response_files']],
                executable=binder._bind(executable,'tool'),exit_code=row['exit_code'],
                termination_reason='EXITED' if row['exit_code'] is not None else 'UNKNOWN',
                status='SUCCEEDED' if row['exit_code']==0 else 'ERROR',validation_status='VALID',
                output_artifacts=[],diagnostics_artifacts=[shared] if shared else [],
                diagnostic_stream_scope='HOST_PROCESS_PARAMETERS_TEE_BEFORE_FIRST_INSTRUCTION')
            streams=row.get('raw_stream_artifacts',{})
            if set(streams)=={'stdout','stderr'}:
                record['diagnostics_artifacts']=[binder._bind(x['path'],'diagnostic_stream') for x in streams.values()]
                rawstreams=b''.join(Path(x['path']).read_bytes() for x in streams.values())
                record['warning_count'],record['error_count']=diagnostic_counts(rawstreams.decode('utf-8',errors='replace'))
                record['count_evidence_refs']=record['diagnostics_artifacts']
            else:issues.append('individual tool streams absent')
            outname=_arg(argv,'-o') or _arg(argv,'--output');outpath=_path(cwd,outname) if outname else None
            if tool in ('armcc.exe','armasm.exe'):
                kind='COMPILE' if tool=='armcc.exe' else 'ASSEMBLE';record['kind']=kind
                tool_name='armcc' if kind=='COMPILE' else 'armasm';binder.tools[tool_name]=executable
                identity=binder._identity(tool_name)
                candidates=[_path(cwd,x) for x in argv[1:] if not x.startswith('-') and x.lower().endswith(('.c','.cpp','.s'))]
                unit=next((by_source.get(os.path.normcase(str(s))) for s in candidates if os.path.normcase(str(s)) in by_source),None)
                if not unit or unit['kind']!=kind:
                    issues.append('unexpected or ambiguous source unit: '+str(candidates));continue
                record['expected_unit_id']=unit['unit_id'];record['source']=unit['source'];record['effective_config_digest']=unit['effective_config_digest']
                record['translation_unit']=binder._unit_source(unit['source']['physical_path'],unit['unit_id'])
                record['requested_optimization']='PROJECT' if kind=='COMPILE' else 'NOT_APPLICABLE'
                opts=[x for x in argv if re.fullmatch(r'-O[0-3]',x)]
                record['observed_optimization']=opts[0] if kind=='COMPILE' and len(opts)==1 else ('NOT_APPLICABLE' if kind=='ASSEMBLE' else None)
                if kind=='COMPILE' and len(opts)!=1:issues.append('compiler optimization not explicit')
                if kind=='COMPILE':
                    record['compiler_sha256']=row['executable_sha256'];record['compiler']=identity
                    owned=internal_records.get(row['capture_id'],[])
                    record['compiler_internal_record_ids']=[r['record_id'] for r in owned]
                    record['compiler_internal_process_ids']=[r['process_id'] for r in owned]
                else:
                    bound=record['translation_unit']
                    record.update(assembler=identity,original_source=bound,assembled_source=bound,preprocessing=None,
                        effective_config=dict(cpu=_arg(argv,'--cpu'),instruction_set='SOURCE_DIRECTIVES',fpu=_arg(argv,'--fpu'),
                            abi=_arg(argv,'--apcs'),endianness=None,defines=[argv[i+1] for i,x in enumerate(argv[:-1]) if x=='--pd'],
                            includes=[x[2:] for x in argv if x.startswith('-I')],extra_flags=argv[1:]),listing_artifact=None,
                        config_evidence_note='Instruction directives and flags retained; absent explicit FPU/endianness flags remain null, not inferred')
                    listing=_arg(argv,'--list')
                    if listing and outpath:
                        candidate=outpath.parent/listing
                        if candidate.is_file():record['listing_artifact']=binder._bind(candidate,'assembly_listing')
                if outpath and outpath.is_file():
                    record['output_artifacts']=[binder._object_artifact(outpath,unit['unit_id'])];producers[os.path.normcase(str(outpath))]=record
                    if kind=='COMPILE' and internal_records.get(row['capture_id']):
                        completed=next((x for x in row.get('completed_outputs',[]) if os.path.normcase(str(Path(x['path']).resolve()))==os.path.normcase(str(outpath))),None)
                        if completed is None or completed['sha256']!=record['output_artifacts'][0]['sha256']:
                            issues.append('parent compiler completed object does not match actual TU output')
                        else:
                            record['completed_object_observation']=preserved(completed,'parent-completed-object',row['capture_id'],row['capture_id'],0)
                        partials=[r for r in internal_records[row['capture_id']] if r['operation']=='PARTIAL_LINK']
                        final=[x for r in partials for x in r['output_artifacts'] if os.path.normcase(x['observed_path'])==os.path.normcase(str(outpath))]
                        if partials and (not final or final[-1]['sha256']!=record['output_artifacts'][0]['sha256']):
                            issues.append('last internal partial link output differs from parent compiler object')
                elif record['status']=='SUCCEEDED':issues.append('compiler object absent')
                depname=_arg(argv,'--depend');dep=_path(cwd,depname) if depname else tree/'absent-dependency-list'
                if dep.is_file():
                    try:record['dependency_files']=[binder._bind(d,'dependency') for d in dependency_paths(dep,cwd)]
                    except Exception as exc:issues.append(str(exc))
                else:issues.append(kind+' dependency record absent')
                binder._dependency_record(record,Path(unit['source']['physical_path']),dep)
                (compiled if kind=='COMPILE' else assembled).append(record)
            elif tool=='armlink.exe':
                record.update(kind='LINK',expected_link_id=p['expected_link_id'],ordered_inputs=[],resolved_libraries=[],map_artifact=None,symbol_report_artifact=None)
                binder.tools['armlink']=executable;record['linker']=binder._identity('armlink');record['started']=True
                for token in argv[1:]:
                    if token.lower().endswith(('.o','.obj')):
                        obj=_path(cwd,token);producer=producers.get(os.path.normcase(str(obj)))
                        if not producer:issues.append('link input has no producer: '+str(obj));continue
                        bound=producer['output_artifacts'][0]
                        before=next((i for i in row.get('prelaunch_inputs',[]) if os.path.normcase(i['path'])==os.path.normcase(str(obj))),None)
                        if before is None or before['sha256']!=bound['sha256']:issues.append('object not verified before linker launch')
                        record['ordered_inputs'].append(dict(**bound,kind='OBJECT',expected_unit_id=producer['expected_unit_id'],
                            producer_kind=producer['kind'],producer_record_id=producer['record_id'],output_role='object',occurrence=1))
                record['expected_inputs']=[dict(expected_unit_id=u,output_role='object',occurrence=1) for u in p['expected_input_units']]
                scatter=_arg(argv,'--scatter')
                record['scatter']=dict(**binder._bind(_path(cwd,scatter),'scatter'),included_files=[],resolved_symbols={}) if scatter else None
                if not scatter:issues.append('link scatter argument absent')
                record['entry']={'requested':_arg(argv,'--entry') or 'linker_default','resolved_symbol':None,'resolved_address':None}
                mapname=_arg(argv,'--list');mapfile=_path(cwd,mapname) if mapname else None
                if mapfile and not mapfile.is_file() and outpath is not None and Path(mapname).name==mapname:
                    # ARMCC5 places an unqualified listing name beside its image.
                    mapfile=outpath.parent/mapname
                    record['map_path_rule']='UNQUALIFIED_LIST_NAME_RELATIVE_TO_IMAGE_OUTPUT_DIRECTORY'
                if mapfile and mapfile.is_file():
                    record['map_artifact']=binder._bind(mapfile,'map');record['resources']=parse_map(mapfile)
                    record['output_artifacts'].append(record['map_artifact'])
                    record['symbol_report_artifact']=record['map_artifact']
                    maptext=mapfile.read_text(encoding='utf-8',errors='replace')
                    entry_address=re.search(r'Image Entry point\s*:\s*0x([0-9a-fA-F]+)',maptext)
                    if entry_address:record['entry']['resolved_address']=int(entry_address[1],16)
                    requested=record['entry']['requested']
                    if requested in record['resources']['symbols']:record['entry']['resolved_symbol']=requested
                    members=re.findall(r'(?m)^Loading member (.+?) from (.+?)\.$',maptext)
                    for name in re.findall(r'(?m)^Selecting library (.+)\.$',maptext):
                        library=Path(name).resolve();before=row.get('library_sha256_before',{}).get(str(library))
                        if before is None or before!=raw_hash(library):issues.append('library provenance missing or changed: '+str(library))
                        record['resolved_libraries'].append(dict(**binder._bind(library,'tool'),selected_members=[m for m,lib in members if lib==library.name]))
                    if members and not record['resolved_libraries']:issues.append('library member paths unavailable')
                else:issues.append('MAP absent')
                if outpath and outpath.is_file():record['output_artifacts'].append(binder._bind(outpath,'axf'))
                else:issues.append('AXF absent')
                links.append(record)
            else:
                record['kind']='FROMELF'
                if outpath and outpath.is_file():record['output_artifacts'].append(binder._bind(outpath,'hex'))
            # Tool records are explicit, but shared child output remains an evidence limitation.
            binder._publish(record)
        observed=compiled+assembled
        if len(observed)!=len(p['expected_units']) or {r['expected_unit_id'] for r in observed}!={u['unit_id'] for u in p['expected_units']}:
            issues.append('ExpectedUnit correspondence incomplete or duplicate')
        if len(links)!=1:issues.append('ExpectedLink correspondence incomplete')
        if links and [r['expected_unit_id'] for r in links[0]['ordered_inputs']]!=p['expected_input_units']:
            issues.append('ExpectedLink order differs from project plan')
        if not trace.get('capture_complete'):issues.append('actual child capture incomplete')
        if raw_hash(project)!=p['project_sha256']:issues.append('project changed during build')
        if not summary or summary[-1]!=(b'0',b'0'):issues.append('zero-error/zero-warning build not proven')
        if any(r.get('exit_code')!=0 for r in trace['processes'] if Path(r.get('argv',[''])[0]).name.lower() in ('armcc.exe','armasm.exe','armlink.exe','fromelf.exe')):
            issues.append('actual tool child failed')
        # UV4 owns private pipes. A build log is not falsely advertised as each child's raw streams.
        if not all(r.get('raw_stream_artifacts') for r in all_rows):issues.append('individual process raw streams incomplete')
        snapshot_after=_source_snapshot(tree,output)
        if snapshot_before!=snapshot_after:issues.append('frozen source/project snapshot changed')
        config=ET.fromstring(p['target_options_xml'])
        compiler_config=config.find('.//Cads/VariousControls')
        defines=(compiler_config.findtext('Define') or '').split(',') if compiler_config is not None else []
        includes=(compiler_config.findtext('IncludePath') or '').split(';') if compiler_config is not None else []
        preincludes=[]
        for row in compiled:
            arguments=row['effective_argv']
            for i,flag in enumerate(arguments[:-1]):
                if flag=='--preinclude' and arguments[i+1] not in preincludes:preincludes.append(arguments[i+1])
        toolchain_record=dict(schema_version=1,record_id=uuid.uuid4().hex,kind='TOOLCHAIN_SNAPSHOT',tools=binder.identities)
        _write(self.root/'records/toolchain'/(toolchain_record['record_id']+'.json'),toolchain_record)
        version_file=folder/'uv4.version.bin';_file_version(self.uv4,version_file)
        project_binding=binder._bind(project,'project')
        project_binding.update(target_name=p['target'],target_options_digest=structural_digest('tir.keil-target-options',p['target_options_xml']))
        scatter_ref=links[0]['scatter']['artifact_ref'] if links and links[0].get('scatter') else ''
        resources=links[0].get('resources') if links else None
        if resources is not None:
            resources=dict(**resources,units='bytes',static_stack_evidence='NOT_PARSED_FROM_CALLGRAPH; null is not zero')
            callgraph=output/(p['output_name']+'.htm')
            if callgraph.is_file():
                graph=callgraph.read_text(encoding='utf-8',errors='replace')
                stack=re.search(r'Maximum Stack Usage =\s*(\d+)',graph)
                if stack:
                    resources['static_stack']=int(stack[1]);resources['static_stack_evidence']='LINKER_CALLGRAPH_MAXIMUM; not dynamic task stack usage'
                resources['callgraph_artifact']=binder._bind(callgraph,'callgraph')
        batch_files=[binder._bind(f,'build_batch') for f in tree.rglob('*') if f.is_file() and f.suffix.lower() in ('.bat','.lnp')]
        artifacts=[]
        for directory in [output]:
            if directory.exists():
                artifacts.extend(binder._bind(f,f.suffix.lower().lstrip('.')) for f in directory.iterdir() if f.is_file() and f.suffix.lower() in ('.axf','.hex','.map','.htm'))
        realizations=[dict(expected_unit_id=r['expected_unit_id'],attempt_id=self.context['attempt_id'],state='SUCCEEDED' if r['status']=='SUCCEEDED' else 'FAILED',producer_record_id=r['record_id']) for r in observed]
        result=dict(schema_version=1,record_id=build_id,run_id=attempt['run_id'],cell_id=self.context['cell_id'],input_set_id=self.context['input_set_id'],
            attempt_id=self.context['attempt_id'],kind='KEIL_BUILD',process_id=process['process_id'],project=project_binding,
            uv4=dict(logical_tool_id='uv4',executable_artifact=binder._bind(self.uv4,'tool'),sha256=raw_hash(self.uv4),version_artifact=binder._bind(version_file,'tool_version')),
            target=p['target'],mode=p['mode'],invocation=dict(argv_raw=command,cwd_raw=str(project.parent),requested_action='REBUILD'),prepared=p,
            effective_config=dict(defines=[x for x in defines if x],includes=[x for x in includes if x],preincludes=preincludes,
                file_overrides=[dict(unit_id=u['unit_id'],effective_config_digest=u['effective_config_digest'],project_origin=u['project_origin']) for u in p['expected_units']],
                toolchain_ref=toolchain_record['record_id'],rte_inputs=[binder._bind(f,'rte_input') for rte in (tree/'RTE',tree/'MDK-ARM/RTE') for f in rte.rglob('*') if f.is_file()],scatter_ref=scatter_ref),
            expected_units=p['expected_units'],expected_links=p['expected_links'],unit_realizations=realizations,
            isolated_output_root=str(output),snapshot_digest_before=snapshot_before,snapshot_digest_after=snapshot_after,
            output_artifacts=artifacts,resource_report=resources,build_batch_artifacts=batch_files,count_evidence_refs=[shared] if shared else [],
            observed_compile_record_ids=[r['record_id'] for r in compiled],assembly_record_refs=[r['record_id'] for r in assembled],
            link_record_ids=[r['record_id'] for r in links],actual_process_trace=binder._bind(trace_path,'process_trace') if trace_path.exists() else None,
            build_log_artifacts=[shared] if shared else [],exit_code=process['exit_code'],termination_reason=process['termination_reason'],
            error_count=int(summary[-1][0]) if summary else None,warning_count=int(summary[-1][1]) if summary else None,
            actual_command_capture_complete=trace.get('capture_complete',False),
            status='SUCCEEDED' if not issues else 'ERROR',coverage_status='COMPLETE' if not issues else 'INCOMPLETE',
            validation_status='VALID' if not issues else 'INVALID',issues=issues)
        _write(self.root/'records/keil'/(build_id+'.json'),result)
        return result
