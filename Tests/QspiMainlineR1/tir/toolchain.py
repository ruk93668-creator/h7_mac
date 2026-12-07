"""ARMCC5 工具调用与实际输入、对象和链接来源记录。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid


class ToolchainError(ValueError):
    pass


def raw_hash(path: Path | str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def artifact(path: Path | str) -> dict:
    p = Path(path).resolve()
    return dict(path=str(p), bytes=p.stat().st_size, sha256=raw_hash(p))


def dependency_paths(path: Path, cwd: Path) -> list[Path]:
    """ARMCC5 emits one target: dependency per line, including Windows drives."""
    values = []
    data = path.read_text(encoding="utf-8-sig").replace("\\\n", " ")
    for line in data.splitlines():
        if not line.strip():
            continue
        # The first colon followed by whitespace is the target separator.
        match = re.search(r":\s+", line)
        if not match:
            raise ToolchainError("Unrecognized ARMCC dependency line")
        name = line[match.end():].strip().strip('"')
        dependency = (cwd / name).resolve()
        if not dependency.is_file():
            raise ToolchainError(f"Dependency absent: {dependency}")
        if dependency not in values:
            values.append(dependency)
    return values


def diagnostic_counts(text: str) -> tuple[int, int]:
    """Count observed diagnostics, not the UV4 final summary."""
    errors = len(re.findall(r"(?im)^.*\b(?:fatal error|error)\s*:", text))
    warnings = len(re.findall(r"(?im)^.*\bwarning\s*:", text))
    return warnings, errors


class ArmToolchain:
    """Every actual invocation goes through ProcessManager and an allocated Attempt."""
    def __init__(self, manager, run_root: Path | str, context: dict, tools: dict | None = None):
        self.manager = manager
        self.root = Path(run_root).resolve()
        self.context = dict(context)
        for name in ("cell_id", "input_set_id", "attempt_id"):
            if not self.context.get(name):
                raise ToolchainError(f"Missing {name}")
        base = Path("D:/32/ARM/ARMCC/Bin")
        self.tools = {n: Path((tools or {}).get(n, base / (n + ".exe"))).resolve()
                      for n in ("armcc", "armasm", "armlink", "fromelf")}
        self.records = self.root / "records" / "tools"
        self.records.mkdir(parents=True, exist_ok=True)
        self.producers = {}
        self.identities = {}

    def _identity(self,name):
        if name not in self.identities:
            tool=self.tools[name];proc=self._run([tool,'--vsn'],self.root,'TOOL_IDENTITY')
            version=self.root/'inputs/tool_versions'/(name+'_'+uuid.uuid4().hex+'.json');version.parent.mkdir(parents=True,exist_ok=True)
            version.write_bytes((json.dumps(dict(process_id=proc['process_id'],stdout=proc['stdout_artifact'],stderr=proc['stderr_artifact'],exit_code=proc['exit_code']),indent=2)+'\n').encode('utf-8'))
            self.identities[name]=dict(logical_tool_id=name,executable_artifact=self._bind(tool,'tool'),
                sha256=raw_hash(tool),version_artifact=self._bind(version,'tool_version'))
        return self.identities[name]

    def _bind(self, path: Path | str, role="input") -> dict:
        """Copy original bytes into the run; never hash an unbound pathname alone."""
        source = Path(path).resolve()
        data = source.read_bytes(); digest = hashlib.sha256(data).hexdigest()
        dest = self.root / "inputs" / "blobs" / digest
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            if dest.read_bytes() != data:
                raise ToolchainError("Content-address collision")
        else:
            with dest.open("xb") as stream:
                stream.write(data)
        prefix = 'tools' if role == 'tool' else ('product' if role in ('source','dependency') else 'artifacts')
        return dict(logical_path=f'{prefix}/{digest}/{source.name}', physical_path=str(source), artifact_ref=dest.relative_to(self.root).as_posix(),
                    role=role, sha256=digest, bytes=len(data))

    def _run(self, argv, cwd, role, timeout_ms=120000) -> dict:
        return self.manager.spawn(list(map(str, argv)), Path(cwd),
            cell_id=self.context["cell_id"], input_set_id=self.context["input_set_id"],
            attempt_id=self.context["attempt_id"], role=role, timeout_ms=timeout_ms)

    def _base(self, kind, process, identifier) -> dict:
        stdout = Path(process["stdout_path"]).read_bytes()
        stderr = Path(process["stderr_path"]).read_bytes()
        diagnostic_artifacts=[self._bind(process['stdout_path'],'diagnostic_stream'),self._bind(process['stderr_path'],'diagnostic_stream')]
        warnings, errors = diagnostic_counts((stdout + stderr).decode("utf-8", errors="replace"))
        good = process["exit_code"] == 0 and process["termination_reason"] == "EXITED"
        return dict(schema_version=1, record_id=uuid.uuid4().hex, kind=kind,
                    cell_id=self.context["cell_id"], input_set_id=self.context["input_set_id"],
                    attempt_id=self.context["attempt_id"], build_record_id=self.context.get("build_record_id"),
                    process_id=process["process_id"], expected_unit_id=identifier,
                    argv=process["argv"], argv_raw=process["argv"], cwd_raw=process["cwd"],
                    response_files=[], exit_code=process["exit_code"], termination_reason=process["termination_reason"],
                    warning_count=warnings, error_count=errors,
                    count_evidence_refs=diagnostic_artifacts,
                    diagnostics_artifacts=diagnostic_artifacts,
                    output_artifacts=[], status="SUCCEEDED" if good else "ERROR", validation_status="VALID")

    def _publish(self, record):
        path = self.records / (record["record_id"] + ".json")
        with path.open("xb") as stream:
            stream.write((json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        self.manager.log.append("tool_record", dict(record_id=record["record_id"], kind=record["kind"],
            artifact=path.relative_to(self.root).as_posix(), sha256=raw_hash(path)))
        if record['kind'] in ('COMPILE','ASSEMBLE','LINK') and hasattr(self.manager.attempts,'attach_record'):
            self.manager.attempts.attach_record(self.context['attempt_id'],record['kind'],record)
        return record

    def _dependency_record(self, record, source, dependency_list):
        complete=record['status']=='SUCCEEDED' and record['validation_status']=='VALID'
        files=record.get('dependency_files') or [self._bind(source,'source')]
        manifest=dict(schema_version=1,record_id=uuid.uuid4().hex,kind='DEPENDENCY_MANIFEST',
            cell_id=self.context['cell_id'],input_set_id=self.context['input_set_id'],attempt_id=self.context['attempt_id'],
            process_id=record['process_id'],complete=complete,coverage='ACTUAL_TOOL_DEPENDENCIES' if complete else 'KNOWN_INPUTS_ONLY',
            dependency_files=files,raw_dependency_list=self._bind(dependency_list,'dependency_list') if dependency_list.is_file() else None)
        self._publish(manifest)
        record['dependency_manifest_id']=manifest['record_id']

    def _object_artifact(self,path,unit_id):
        bound=self._bind(path,'object')
        bound['logical_path']=f'artifacts/objects/{unit_id}.o'
        return bound

    def _unit_source(self,path,unit_id):
        definition=next(u for u in self.manager.attempts.get(self.context['attempt_id'])['expected_units'] if u['unit_id']==unit_id)
        bound=self._bind(path,'source');source=definition.get('source')
        if source is None or source.get('sha256')!=bound['sha256']:
            raise ToolchainError('Source bytes differ from frozen ExpectedUnit')
        bound['logical_path']=source['logical_path']
        return bound

    def identify(self) -> dict:
        return {name:self._identity(name) for name in self.tools}

    def compile(self, source, output, flags, optimization, unit_id):
        if unit_id not in self.manager.attempts.get(self.context['attempt_id'])['expected_unit_ids']:
            raise ToolchainError('Compile unit absent from frozen attempt')
        source, output = Path(source).resolve(), Path(output).resolve()
        if optimization not in ("O0", "O2"):
            raise ToolchainError("Only declared O0/O2 are supported")
        if any(re.fullmatch(r"-O[0-3]", str(f)) for f in flags):
            raise ToolchainError("Optimization is explicit, do not duplicate it in flags")
        if any(str(f).startswith(("--via", "@")) for f in flags):
            raise ToolchainError("Use explicit typed flags; hidden response options are not accepted")
        if output.exists():
            raise ToolchainError("Refusing pre-existing object output")
        output.parent.mkdir(parents=True, exist_ok=True)
        source_input = self._unit_source(source,unit_id)
        identity=self._identity('armcc')
        dep = output.with_suffix(output.suffix + ".d")
        command = [self.tools["armcc"], *flags, "-" + optimization, "--depend=" + str(dep),
                   "-c", source, "-o", output]
        proc = self._run(command, source.parent, "COMPILE")
        record = self._base("COMPILE", proc, unit_id)
        record.update(translation_unit=source_input, compiler_sha256=raw_hash(self.tools["armcc"]),
                      compiler=identity,
                      requested_optimization=optimization, observed_optimization="-"+optimization,
                      dependency_manifest_id=None, dependency_files=[])
        if source_input["sha256"] != raw_hash(source):
            record.update(validation_status="INVALID", status="ERROR", reason="Source changed while compiling")
        if record["status"] == "SUCCEEDED":
            try:
                if not output.is_file() or not dep.is_file():
                    raise ToolchainError("Successful compiler did not produce object/dependencies")
                record["dependency_files"] = [self._bind(p, "dependency") for p in dependency_paths(dep, source.parent)]
                record["output_artifacts"] = [self._object_artifact(output,unit_id)]
            except (OSError, ValueError) as exc:
                record.update(validation_status="INVALID", status="ERROR", reason=str(exc))
        self._dependency_record(record,source,dep)
        self._publish(record)
        if record["status"] == "SUCCEEDED": self.producers[str(output)] = record
        return record

    def assemble(self, source, output, flags, unit_id, *, dependencies=()):
        if unit_id not in self.manager.attempts.get(self.context['attempt_id'])['expected_unit_ids']:
            raise ToolchainError('Assembly unit absent from frozen attempt')
        source, output = Path(source).resolve(), Path(output).resolve()
        if output.exists(): raise ToolchainError("Refusing pre-existing object output")
        if any(re.fullmatch(r"-O[0-3]", str(f)) for f in flags):
            raise ToolchainError("C optimization does not apply to assembly")
        if any(str(f).startswith(("--via", "@")) for f in flags):
            raise ToolchainError("Assembly response parameters require explicit observation")
        output.parent.mkdir(parents=True, exist_ok=True)
        bound = self._unit_source(source,unit_id)
        # Includes must be explicit: never claim source-only dependency coverage.
        identity=self._identity('armasm');dep=output.with_suffix(output.suffix+'.d')
        proc = self._run([self.tools["armasm"], *flags, '--depend',dep,source, "-o", output], source.parent, "ASSEMBLE")
        record = self._base("ASSEMBLE", proc, unit_id)
        option=lambda key: flags[flags.index(key)+1] if key in flags and flags.index(key)+1<len(flags) else None
        record.update(assembler=identity, original_source=bound,
                      assembled_source=bound, preprocessing=None, requested_optimization="NOT_APPLICABLE",
                      observed_optimization="NOT_APPLICABLE", effective_argv=proc["argv"],
                      dependency_files=[self._bind(source), *[self._bind(p) for p in dependencies]],
                      dependency_manifest_id=None, listing_artifact=None,
                      effective_config=dict(cpu=option('--cpu'),instruction_set='THUMB' if '--thumb' in flags else ('ARM' if '--arm' in flags else None),
                        fpu=option('--fpu'),abi=option('--apcs'),endianness='BIG' if '--bigend' in flags else ('LITTLE' if '--littleend' in flags else None),defines=[],includes=[],extra_flags=list(flags)))
        if bound["sha256"] != raw_hash(source):
            record.update(validation_status="INVALID", status="ERROR", reason="Assembly source changed")
        if record["status"] == "SUCCEEDED":
            if output.is_file() and dep.is_file():
                record["output_artifacts"] = [self._object_artifact(output,unit_id)]
                record['dependency_files']=[self._bind(p,'dependency') for p in dependency_paths(dep,source.parent)]
            else: record.update(validation_status="INVALID",status="ERROR",reason="Missing assembly object")
        self._dependency_record(record,source,dep)
        self._publish(record)
        if record["status"] == "SUCCEEDED": self.producers[str(output)] = record
        return record

    def link(self, inputs, output, flags, link_id, scatter, entry, *, externals=()):
        attempt = self.manager.attempts.get(self.context['attempt_id'])
        if link_id not in attempt['expected_link_ids']:
            raise ToolchainError('Link absent from frozen attempt')
        expected_inputs = self.context.get('expected_links', {}).get(link_id)
        if expected_inputs is None:
            raise ToolchainError('ExpectedLink ordered input binding is required')
        expected_specs=[];expected_occurrences={}
        for item in expected_inputs:
            uid=item if isinstance(item,str) else item['expected_unit_id']
            expected_occurrences[uid]=expected_occurrences.get(uid,0)+1
            expected_specs.append(dict(expected_unit_id=uid,output_role='object',occurrence=expected_occurrences[uid]) if isinstance(item,str) else dict(item))
        actual_units = [r['expected_unit_id'] for r in inputs] + [e.get('expected_unit_id') for e in externals]
        if actual_units != [item['expected_unit_id'] for item in expected_specs]:
            raise ToolchainError('ExpectedLink ordered inputs do not close')
        output, scatter = Path(output).resolve(), Path(scatter).resolve()
        if output.exists(): raise ToolchainError("Refusing pre-existing image output")
        objects=[]; ordered=[]
        for record in inputs:
            if (record.get("attempt_id") != self.context["attempt_id"]
                    or record.get("cell_id") != self.context["cell_id"]
                    or record.get("input_set_id") != self.context["input_set_id"]
                    or record.get("status") != "SUCCEEDED" or record.get("validation_status") != "VALID"
                    or record.get("kind") not in ("COMPILE", "ASSEMBLE")):
                raise ToolchainError("Link producer belongs to another attempt or is invalid")
            obj = next(a for a in record["output_artifacts"] if a["role"]=="object")
            path = Path(obj["physical_path"])
            if raw_hash(path) != obj["sha256"]: raise ToolchainError("Link object bytes changed")
            objects.append(path)
            ordered.append(dict(kind="OBJECT",logical_path=obj['logical_path'],physical_path=str(path),artifact_ref=obj["artifact_ref"],
                                sha256=obj["sha256"],producer_kind=record["kind"],producer_record_id=record["record_id"],
                                expected_unit_id=record["expected_unit_id"],output_role="object",occurrence=1))
        for ext in externals:
            if not ext.get("provenance_ref") or not ext.get("expected_unit_id"):
                raise ToolchainError("External link input requires frozen provenance/ExpectedUnit")
            path=Path(ext["path"]).resolve()
            if raw_hash(path)!=ext["sha256"]: raise ToolchainError("External link input changed")
            objects.append(path); bound=self._bind(path,"external_link_input")
            ordered.append(dict(kind=ext["kind"],logical_path=bound['logical_path'],physical_path=str(path),artifact_ref=bound["artifact_ref"],
                                sha256=bound["sha256"],producer_kind="EXTERNAL",external_provenance=ext["provenance_ref"],
                                expected_unit_id=ext["expected_unit_id"],output_role=ext.get('output_role','library' if 'LIB' in ext['kind'] else 'object'),occurrence=1))
        occurrences={}
        for index,item in enumerate(ordered):
            uid=item['expected_unit_id'];occurrences[uid]=occurrences.get(uid,0)+1;item['occurrence']=occurrences[uid]
            if item['output_role']!=expected_specs[index]['output_role'] or item['occurrence']!=expected_specs[index]['occurrence']:
                raise ToolchainError('ExpectedLink roles or occurrences do not close')
        output.parent.mkdir(parents=True,exist_ok=True)
        mapfile=output.with_suffix('.map');symbols=output.with_suffix('.symbols.txt')
        bound_scatter=self._bind(scatter,"scatter")
        identity=self._identity('armlink')
        if re.search(r"(?m)^\s*#\s*include",scatter.read_text(encoding='utf-8-sig')):
            raise ToolchainError("Scatter includes require a declared dependency closure")
        # Freeze library bytes before linking; verbose MAP reveals actual selected paths/members.
        library_roots = [self.tools['armlink'].parent.parent/'lib']
        for i, flag in enumerate(flags):
            if str(flag) in ('--libpath','--userlibpath') and i+1<len(flags):
                library_roots.extend(Path(p) for p in str(flags[i+1]).split(','))
            elif str(flag).startswith(('--libpath=','--userlibpath=')):
                library_roots.extend(Path(p) for p in str(flag).split('=',1)[1].split(','))
        library_before = {str(p.resolve()):raw_hash(p) for root in library_roots if root.is_dir()
                          for p in root.rglob('*') if p.is_file() and p.suffix.lower() in ('.l','.lib')}
        command=[self.tools['armlink'],*objects,*flags,'--verbose','--entry',entry,'--scatter',scatter,
                 '--map','--symbols','--list',mapfile,'-o',output]
        proc=self._run(command,output.parent,'LINK')
        record=self._base('LINK',proc,None)
        record.pop('expected_unit_id');record.update(expected_link_id=link_id,
            linker=identity,effective_argv=proc['argv'],ordered_inputs=ordered,
            expected_inputs=expected_specs,
            resolved_libraries=[],scatter=dict(**bound_scatter,included_files=[],resolved_symbols={}),entry=dict(requested=entry,resolved_symbol=None,resolved_address=None),
            map_artifact=None,symbol_report_artifact=None,started=True)
        if raw_hash(scatter)!=bound_scatter['sha256']:
            record.update(validation_status='INVALID',status='ERROR',reason='Scatter changed while linking')
        if record['status']=='SUCCEEDED':
            if output.is_file() and mapfile.is_file():
                record['output_artifacts']=[self._bind(output,'axf'),self._bind(mapfile,'map')]
                record['map_artifact']=self._bind(mapfile,'map')
                record['symbol_report_artifact']=record['map_artifact']
                record['resources']=parse_map(mapfile)
                text=mapfile.read_text(encoding='utf-8',errors='replace')
                selected=re.findall(r'(?m)^Selecting library (.+)\.$',text)
                members=re.findall(r'(?m)^Loading member (.+?) from (.+?)\.$',text)
                try:
                    for name in selected:
                        path=Path(name).resolve()
                        if str(path) not in library_before or raw_hash(path)!=library_before[str(path)]:
                            raise ToolchainError('Selected library not frozen before link: '+str(path))
                        bound=self._bind(path,'tool')
                        record['resolved_libraries'].append(dict(**bound,selected_members=[m for m,lib in members if lib==path.name]))
                    if members and not selected:
                        raise ToolchainError('Library members present without resolved paths')
                except (OSError,ValueError) as exc:
                    record.update(validation_status='INVALID',status='ERROR',reason=str(exc))
                record['entry']['resolved_symbol']=entry
                record['entry']['resolved_address']=record['resources'].get('symbols',{}).get(entry)
            else: record.update(validation_status='INVALID',status='ERROR',reason='Missing image/MAP')
        return self._publish(record)

    def fromelf(self, axf, hexfile, *, combined=False):
        axf,hexfile=Path(axf).resolve(),Path(hexfile).resolve()
        if hexfile.exists():raise ToolchainError('Refusing pre-existing HEX output')
        source=self._bind(axf,'axf')
        proc=self._run([self.tools['fromelf'],'--i32combined' if combined else '--i32','--output',hexfile,axf],hexfile.parent,'FROMELF')
        record=self._base('FROMELF',proc,None);record['source']=source
        if record['status']=='SUCCEEDED':
            if hexfile.is_file():record['output_artifacts']=[self._bind(hexfile,'hex')]
            else:record.update(validation_status='INVALID',status='ERROR',reason='Missing HEX output')
        return self._publish(record)


def parse_map(path: Path | str) -> dict:
    """Retain raw MAP binding and extract only values explicitly present."""
    text=Path(path).read_text(encoding='utf-8',errors='replace')
    result=dict(map_sha256=raw_hash(path),rom=None,ram=None,zi=None,static_stack=None,symbols={})
    match=re.search(r'Total ROM\s+Size[^\n]*?\(Code\s*\+\s*RO Data\s*\+\s*RW Data\)\s+(\d+)',text)
    if match:result['rom']=int(match[1])
    match=re.search(r'Total RW\s+Size[^\n]*?\(RW Data\s*\+\s*ZI Data\)\s+(\d+)',text)
    if match:result['ram']=int(match[1])
    match=re.search(r'Total ZI\s+Size[^\n]*?\(ZI Data\)\s+(\d+)',text)
    if match:result['zi']=int(match[1])
    else:
        grand=re.search(r'(?m)^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+Grand Totals\s*$',text)
        if grand:result['zi']=int(grand[5])
    for line in text.splitlines():
        match=re.match(r'\s*(\S+)\s+0x([0-9a-fA-F]+)\s+(?:Thumb Code|ARM Code|Data|Number)',line)
        if match:result['symbols'][match[1]]=int(match[2],16)
    # Stack usage can be supplied by callgraph HTML, not invented from the MAP.
    return result
