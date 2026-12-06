"""Reconstruct each declared project byte-for-byte and verify compiled source bindings."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from build import ROOT, BASE, FILES, configure

out=Path(sys.argv[1]).resolve()
summary=[]
for label in ('baseline_jpeg','baseline_raw','baseline_cm4','candidate_jpeg','candidate_raw','candidate_cm4','isolated_test'):
    directory=out/label
    binding=json.loads((directory/'input_binding.json').read_text())
    result=json.loads((directory/'result.json').read_text())
    digest=lambda b:hashlib.sha256(b).hexdigest()
    assert digest((directory/'input_binding.json').read_bytes())==result['input_binding_sha256']
    baseline=label.startswith('baseline')
    raw=subprocess.check_output(['git','show',BASE+':MDK-ARM/h7_mac.uvprojx'],cwd=ROOT) if baseline else (ROOT/'MDK-ARM/h7_mac.uvprojx').read_bytes()
    project=directory/'declared_project.uvprojx'
    project.write_bytes(raw)
    configure(project,not label.endswith('raw'),test=label=='isolated_test')
    assert digest(project.read_bytes())==binding['project_sha256'],label
    tree=out/('baseline_tree' if baseline else 'candidate_tree')
    for path,sha in binding['source_and_header_sha256'].items():
        assert digest((tree/path).read_bytes())==sha,(label,path)
    for row in binding['enabled_files']:
        p=(tree/'MDK-ARM'/row['path'].replace('\\','/')).resolve()
        assert digest(p.read_bytes())==row['sha256'],(label,row['path'])
        if label.endswith('cm4'): assert 'qspi' not in row['path'].lower()
    summary.append(dict(variant=label,bound_sources_and_headers=len(binding['source_and_header_sha256']),
                        enabled_files=len(binding['enabled_files']),project_reconstructed=True,
                        source_bytes_unchanged_after_build=True))
for path in FILES:
    assert (out/'candidate_tree'/path).read_bytes()==(ROOT/path).read_bytes() or path.endswith('.uvprojx'),path
(out/'binding_verification.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2))
