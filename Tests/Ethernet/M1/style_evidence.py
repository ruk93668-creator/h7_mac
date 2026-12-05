"""Reconstruct only the 17 indentation inputs and compare actual Flash bytes."""
import argparse
import hashlib
import json
import pathlib
import subprocess

import c_source_model
import flash_image_model

ROOT = pathlib.Path(__file__).resolve().parents[3]
OVERLAY = '9af62c56e72c528a95b78454b363bbfdf3ad44f0'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2)
        stream.write('\n')


def prepare(destination, output):
    destination = destination.resolve()
    if destination == ROOT or ROOT not in destination.parents:
        # The second condition also allows siblings in the explicitly named workspace output.
        workspace = pathlib.Path('D:/32/STM32H7/h7_mac_wk/output').resolve()
        if destination == ROOT or workspace not in destination.parents:
            raise ValueError('Use a separate clone below the workspace output directory')
    records = json.loads((ROOT / 'Docs/Ethernet/Integration/M1_Evidence/STYLE_NORMALIZATION.json').read_text(encoding='utf-8'))['files']
    rows = []
    for record in records:
        if not record['changed']:
            continue
        path = record['path']
        current = (destination / path).read_bytes()
        if sha(current) != record['after_sha256']:
            raise ValueError('Destination is not the reviewed indentation output: ' + path)
        before = subprocess.check_output(['git', 'show', OVERLAY + ':' + path], cwd=ROOT)
        if sha(before) != record['before_sha256']:
            # Include-order changes are held constant in both style variants.
            own = pathlib.Path(path).name.replace('.c', '.h').encode()
            needle = b'#include "eth_execution.h"\n'
            if not before.startswith(needle):
                raise ValueError('Unexpected style provenance: ' + path)
            before = before[len(needle):].replace(b'#include "' + own + b'"\n',
                b'#include "' + own + b'"\n' + needle, 1)
        if sha(before) != record['before_sha256']:
            raise ValueError('Cannot reconstruct exact pre-indentation bytes: ' + path)
        left, right = c_source_model.model(before), c_source_model.model(current)
        equivalent = (left['model']['tokens'] == right['model']['tokens'] and
            left['directive_hash'] == right['directive_hash'] and left['gap_hash'] == right['gap_hash'])
        if not equivalent:
            raise ValueError('Effective C/preprocessor difference: ' + path)
        (destination / path).write_bytes(before)
        rows.append({'path': path, 'before_sha256': sha(before), 'after_sha256': sha(current),
            'effective_tokens_equal': True, 'preprocessor_equal': True, 'macro_spacing_equal': True})
    write(output, {'status': 'PASS', 'destination': str(destination), 'files': rows,
        'scope': 'Indentation only; functional/include-order/UI changes stay identical in both builds',
        'hardware': 'NOT_RUN'})


def compare(before, after, output):
    rows = []
    for label, directory in [('before', before), ('after', after)]:
        record = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
        if record['status'] != 'PASS' or record['errors'] or record['warnings']:
            raise ValueError(label + ' build is not a verified 0E/0W PASS')
        images = {}
        metadata = {}
        for kind, parser in [('axf', flash_image_model.parse_elf), ('hex', flash_image_model.parse_hex)]:
            path = pathlib.Path(record['artifacts'][kind]['path'])
            data = path.read_bytes()
            if sha(data) != record['artifacts'][kind]['sha256']:
                raise ValueError('Artifact hash mismatch: ' + str(path))
            images[kind], metadata[kind] = parser(data)
        within = flash_image_model.compare_images(images['axf'], images['hex'])
        if not within['equal']:
            raise ValueError(label + ' AXF and HEX disagree')
        rows.append({'label': label, 'image': images['hex'], 'metadata': metadata,
            'axf_equals_hex': within, 'summary': flash_image_model.image_summary(images['hex'])})
    difference = flash_image_model.compare_images(rows[0]['image'], rows[1]['image'])
    for row in rows:
        del row['image']
    write(output, {'status': 'PASS' if difference['equal'] else 'FAIL',
        'comparison': difference, 'variants': rows, 'hardware': 'NOT_RUN'})
    return not difference['equal']


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    prep = commands.add_parser('prepare')
    prep.add_argument('destination', type=pathlib.Path)
    prep.add_argument('output', type=pathlib.Path)
    diff = commands.add_parser('compare')
    diff.add_argument('before', type=pathlib.Path)
    diff.add_argument('after', type=pathlib.Path)
    diff.add_argument('output', type=pathlib.Path)
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare(args.destination, args.output)
        return 0
    return compare(args.before, args.after, args.output)


if __name__ == '__main__':
    raise SystemExit(main())
