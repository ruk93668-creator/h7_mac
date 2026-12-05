"""Generate read-only printf files; never invoke Keil or a debug probe."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re

from h3_audit import parse_raw_stop
from h3_common import dump, sha_file

SUPERVISOR = 'g_h3_status.supervisor'
NETWORK = SUPERVISOR + '.network'
CAMERA = SUPERVISOR + '.camera'
DRIVER = 'g_network_status.driver'

START = {
    'network_terminal_sequence_start': NETWORK + '.sequence',
    'network_terminal_command_id_start': NETWORK + '.command_id',
    'network_terminal_hardware_state_start': NETWORK + '.hardware.state',
    'network_terminal_real_hardware_start': NETWORK + '.real_hardware',
    'camera_terminal_sequence_start': CAMERA + '.sequence',
    'camera_terminal_command_id_start': CAMERA + '.command_id',
    'camera_terminal_hardware_state_start': CAMERA + '.hardware.state',
    'camera_terminal_real_hardware_start': CAMERA + '.real_hardware',
}

INIT = {'irq_dma_error_start': DRIVER + '.irq_dma_error',
        'irq_mac_error_start': DRIVER + '.irq_mac_error',
        'mdio_wait_timeouts_start': DRIVER + '.mdio_wait_timeouts'}

END = {
    'controller_revision': 'g_h3_status.completed_revision',
    'controller_first_fault': 'g_h3_status.first_fault',
    'controller_command_result': 'g_h3_status.command_result',
    'controller_cleanup_result': 'g_h3_status.cleanup_result',
    'controller_timed_out': 'g_h3_status.timed_out',
    'supervisor_first_fault': SUPERVISOR + '.first_fault',
    'supervisor_command_id': NETWORK + '.command_id',
    'terminal_command_id': NETWORK + '.command_id',
    'terminal_sequence': NETWORK + '.sequence',
    'terminal_service': NETWORK + '.service',
    'terminal_requester': NETWORK + '.requester',
    'terminal_result': NETWORK + '.result',
    'terminal_real_hardware': NETWORK + '.real_hardware',
    'terminal_hardware_state': NETWORK + '.hardware.state',
    'terminal_hardware_flags': NETWORK + '.hardware.flags',
    'network_requested_operation': SUPERVISOR + '.network_config.requested_operation',
    'network_desired_running': SUPERVISOR + '.network_config.desired_running',
    'network_instance_owned': SUPERVISOR + '.network_config.instance_owned',
    'network_pending_valid': SUPERVISOR + '.network_config.pending_valid',
    'supervisor_planning': SUPERVISOR + '.planning',
    'active': SUPERVISOR + '.active',
    'uncertain': SUPERVISOR + '.uncertain',
    'camera_terminal_command_id': CAMERA + '.command_id',
    'camera_terminal_sequence': CAMERA + '.sequence',
    'camera_terminal_service': CAMERA + '.service',
    'camera_terminal_requester': CAMERA + '.requester',
    'camera_terminal_result': CAMERA + '.result',
    'camera_terminal_real_hardware': CAMERA + '.real_hardware',
    'camera_terminal_hardware_state': CAMERA + '.hardware.state',
    'camera_terminal_hardware_flags': CAMERA + '.hardware.flags',
    'driver_state': DRIVER + '.state',
    'udp_pcb': 'g_network_status.udp_pcb.used',
    'tcp_pcb': 'g_network_status.tcp_pcb.used',
    'tcp_seg': 'g_network_status.tcp_seg.used',
    'pbuf': 'g_network_status.pbuf.used',
    'heap': 'g_network_status.heap.used',
    'network_draining': 'g_network_status.draining',
    'network_flags': 'g_network_status.flags',
    'irq_dma_error_end': DRIVER + '.irq_dma_error',
    'irq_mac_error_end': DRIVER + '.irq_mac_error',
    'mdio_wait_timeouts_end': DRIVER + '.mdio_wait_timeouts',
}
for field in ('stage', 'tick_ms', 'macmdioar', 'macmdiodr', 'hclk_hz', 'mdc_clock_range', 'phy_address', 'phy_register', 'write'):
    END['first_mdio_fault_' + field] = DRIVER + '.first_mdio_fault.' + field


def generate(phase, run_id, software_sha, firmware_sha256, init_log=None):
    if phase not in ('init', 'start', 'end'):
        raise ValueError('unknown snapshot phase')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', run_id):
        raise ValueError('run_id must be 1-80 safe identifier characters')
    if not re.fullmatch(r'[0-9a-fA-F]{40}', software_sha) or not re.fullmatch(r'[0-9a-fA-F]{64}', firmware_sha256):
        raise ValueError('full software and firmware hashes required')
    metadata = {'run_id': run_id, 'software_sha': software_sha.lower(),
                'firmware_sha256': firmware_sha256.lower(), 'evidence_kind': 'hardware_keil_console'}
    lines = [f'printf("H3RAW {name}={value}\\n")' for name, value in metadata.items()]
    lines.append(f'printf("H3RAW snapshot_{phase}_tick_begin=%u\\n",uwTick)')
    mapping = dict({'init': INIT, 'start': START, 'end': END}[phase])
    if phase == 'end':
        if init_log is None:
            raise ValueError('end snapshot generation requires preserved pre-START INIT log')
        init_log = init_log.resolve()
        values, errors = parse_raw_stop([{'path': str(init_log), 'sha256': sha_file(init_log)}], init_log.parent)
        if errors or any(values.get(name) != value for name, value in metadata.items()):
            raise ValueError('pre-START INIT raw log identity/hash parse mismatch')
        counter = int(values['mdio_wait_timeouts_start'], 0)
        if not 0 <= counter <= 0xffffffff:
            raise ValueError('invalid MDIO start counter')
        mapping['mdio_wait_timeouts_delta'] = f'({DRIVER}.mdio_wait_timeouts - {counter}U)'
    for name, expression in mapping.items():
        fmt = '%d' if name in ('terminal_result', 'camera_terminal_result', 'controller_first_fault',
                               'controller_command_result', 'controller_cleanup_result', 'supervisor_first_fault') else '%u'
        lines.append(f'printf("H3RAW {name}={fmt}\\n",{expression})')
    lines.append(f'printf("H3RAW snapshot_{phase}_tick_end=%u\\n",uwTick)')
    if any(len(text) >= 240 for text in lines):
        raise ValueError('generated console command too long')
    return '\n'.join(lines) + '\n', mapping


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', required=True, choices=('init', 'start', 'end'))
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--software-sha', required=True)
    parser.add_argument('--firmware-sha256', required=True)
    parser.add_argument('--init-log', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    text, mapping = generate(args.phase, args.run_id, args.software_sha, args.firmware_sha256, args.init_log)
    with args.output.open('x', encoding='ascii', newline='\n') as target:
        target.write(text)
    dump(args.output.with_suffix(args.output.suffix + '.inputs.json'), {
        'phase': args.phase, 'run_id': args.run_id, 'software_sha': args.software_sha,
        'firmware_sha256': args.firmware_sha256, 'output_sha256': sha_file(args.output),
        'field_expressions': mapping, 'does_not_execute': True,
        'init_log_sha256': sha_file(args.init_log) if args.init_log else None})
    print(json.dumps({'generated': str(args.output), 'sha256': sha_file(args.output), 'executed': False}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
