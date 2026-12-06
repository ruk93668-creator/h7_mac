"""H3 optical labels: static identity/CRC and paired Gray counter cells.

Only an external recording of both physical screen regions can establish the
physical transition latency. Software draw/submit times remain diagnostics.
"""
from __future__ import annotations

import math
import struct
import zlib

from PIL import Image, ImageDraw, ImageStat

COLS, ROWS, CELL = 18, 12, 16
MARKER_RECT = (16, 16, 288, 192)
MASK = 0xFFFFFFFF
STATIC = struct.Struct('!HBBI')
MAGIC, VERSION = 0x4833, 1


def gray(value: int) -> int:
    value &= MASK
    return value ^ (value >> 1)


def ungray(value: int) -> int:
    answer = value
    while value:
        value >>= 1
        answer ^= value
    return answer & MASK


def bits(data: bytes) -> list[int]:
    return [(byte >> bit) & 1 for byte in data for bit in range(7, -1, -1)]


def render(session: int, sequence: int, elapsed_ms: int = 0) -> Image.Image:
    if not 0 <= session <= MASK or not 0 <= sequence <= MASK:
        raise ValueError('optical identity outside uint32')
    header = STATIC.pack(MAGIC, VERSION, 0, session)
    payload = bits(header + struct.pack('!I', zlib.crc32(header)))
    counter = gray(sequence)
    for bit in range(31, -1, -1):
        value = (counter >> bit) & 1
        payload.extend((value, 1 - value))
    assert len(payload) == 160
    image = Image.new('RGB', (320, 240), 'white')
    draw = ImageDraw.Draw(image)
    x, y, width, height = MARKER_RECT
    draw.rectangle((x, y, x + width - 1, y + height - 1), fill='black')
    for index, value in enumerate(payload):
        row, col = divmod(index, COLS - 2)
        left, top = x + (col + 1) * CELL, y + (row + 1) * CELL
        draw.rectangle((left, top, left + CELL - 1, top + CELL - 1), fill='white' if value else 'black')
    draw.text((8, 214), f'H3 {session:08x}  #{sequence:08x}', fill='black')
    draw.text((8, 227), f'PC reference {elapsed_ms} ms', fill='black')
    return image


def _normalize(image: Image.Image, roi) -> Image.Image:
    if len(roi) == 4:
        x, y, width, height = roi
        if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > image.width or y + height > image.height:
            raise ValueError('optical ROI outside image')
        return image.crop((x, y, x + width, y + height)).resize((COLS * CELL, ROWS * CELL), Image.Resampling.BICUBIC).convert('L')
    if len(roi) == 8:
        # CLI order TL,TR,BR,BL; Pillow QUAD order TL,BL,BR,TR.
        points = list(zip(roi[::2], roi[1::2]))
        if any(x < 0 or y < 0 or x >= image.width or y >= image.height for x, y in points):
            raise ValueError('optical quadrilateral outside image')
        order = [*points[0], *points[3], *points[2], *points[1]]
        return image.transform((COLS * CELL, ROWS * CELL), Image.Transform.QUAD, order, Image.Resampling.BICUBIC).convert('L')
    raise ValueError('ROI must be x,y,width,height or TL,TR,BR,BL corners')


def decode(image: Image.Image, roi=MARKER_RECT) -> dict:
    marker = _normalize(image, roi)
    values = []
    for row in range(ROWS):
        for col in range(COLS):
            center_x, center_y = col * CELL + CELL // 2, row * CELL + CELL // 2
            patch = marker.crop((center_x - 2, center_y - 2, center_x + 3, center_y + 3))
            values.append(float(ImageStat.Stat(patch).median[0]))
    dark, light = min(values), max(values)
    if light - dark < 100:
        raise ValueError('optical contrast insufficient')
    normalized = [(value - dark) / (light - dark) for value in values]
    for row in range(ROWS):
        for col in range(COLS):
            if row in (0, ROWS - 1) or col in (0, COLS - 1):
                if normalized[row * COLS + col] > 0.2:
                    raise ValueError('optical border invalid')
    interior = [normalized[row * COLS + col] for row in range(1, ROWS - 1) for col in range(1, COLS - 1)]
    if any(0.2 < value < 0.8 for value in interior[:96]):
        raise ValueError('optical static identity unclear')
    header = bytes(sum(int(interior[index + bit] >= 0.5) << (7 - bit) for bit in range(8)) for index in range(0, 96, 8))
    magic, version, reserved, session = STATIC.unpack(header[:8])
    if magic != MAGIC or version != VERSION or reserved or zlib.crc32(header[:8]) != struct.unpack('!I', header[8:])[0]:
        raise ValueError('optical static identity/CRC invalid')
    counter, ambiguous = 0, []
    for bit in range(32):
        first, second = interior[96 + bit * 2:98 + bit * 2]
        if first <= 0.2 and second >= 0.8:
            value = 0
        elif first >= 0.8 and second <= 0.2:
            value = 1
        elif 0.7 <= first + second <= 1.3:
            value = 0
            ambiguous.append(31 - bit)
        else:
            raise ValueError('optical paired Gray cell invalid')
        counter = (counter << 1) | value
    if len(ambiguous) > 1:
        raise ValueError('multiple uncertain optical counter bits')
    candidates = [ungray(counter)]
    if ambiguous:
        candidates.append(ungray(counter | (1 << ambiguous[0])))
        if not any(((a - b) & MASK) == 1 for a in candidates for b in candidates):
            raise ValueError('ambiguous optical codes are not adjacent')
    return {'session': session, 'sequences': sorted(set(candidates)), 'ambiguous': bool(ambiguous),
            'contrast': light - dark, 'endpoint': 'encoded_label_only_not_a_latency_measurement'}


def nearest_rank(values, quantile):
    if not values or not 0 < quantile <= 1:
        raise ValueError('nonempty sample and quantile required')
    ordered = sorted(values)
    return ordered[max(0, math.ceil(quantile * len(ordered)) - 1)]


def summarize(values):
    if not values:
        return {'samples': 0, 'p50_ms': None, 'p95_ms': None, 'max_ms': None}
    return {'samples': len(values), 'p50_ms': nearest_rank(values, .5), 'p95_ms': nearest_rank(values, .95), 'max_ms': max(values),
            'quantile_method': 'nearest_rank_ceil_p_times_n'}


def physical_transitions(observations: list[dict], session: int, target_sequences: list[int],
                         timing_evidence: dict, minimum_samples=10) -> dict:
    """Use one external recording's PTS for both physically visible regions.

    Ambiguous, obscured, or left-censored endpoints are not accepted. Both
    endpoints must be visible in adjacent external frames. Exposure/readout
    bounds must come from capture evidence.
    """
    required = ('external_capture_verified', 'max_exposure_ms', 'max_rolling_readout_ms', 'description')
    if any(key not in timing_evidence for key in required) or timing_evidence.get('external_capture_verified') is not True:
        return {'status': 'NOT_VERIFIED', 'reason': 'external capture exposure/readout evidence missing', 'metric': 'physical_source_transition_to_received_display_transition'}
    exposure = timing_evidence['max_exposure_ms']
    rolling = timing_evidence['max_rolling_readout_ms']
    if (type(exposure) not in (int, float) or type(rolling) not in (int, float)
            or not math.isfinite(exposure) or not math.isfinite(rolling) or exposure < 0 or rolling < 0):
        raise ValueError('invalid external capture timing bounds')
    if (not observations or any(not math.isfinite(row['pts_ms']) for row in observations)
            or any(b['pts_ms'] <= a['pts_ms'] for a, b in zip(observations, observations[1:]))):
        raise ValueError('external frame PTS must strictly increase')
    if minimum_samples < 1 or len(set(target_sequences)) != len(target_sequences):
        raise ValueError('positive minimum and unique predeclared target sequences required')
    tables = {'reference': {}, 'received': {}}
    invalid = {'reference': 0, 'received': 0}
    prior = None
    prior_valid = {'reference': False, 'received': False}
    for row in observations:
        now = row['pts_ms']
        for side in tables:
            label = row.get(side)
            if not label or label.get('session') != session:
                invalid[side] += 1
                prior_valid[side] = False
                continue
            sequences = label['sequences']
            for value in sequences:
                if value not in tables[side]:
                    # Initial visible labels are left-censored, not time zero.
                    tables[side][value] = {'lower_ms': prior, 'upper_ms': now,
                        'ambiguous_first': len(sequences) != 1,
                        'preceding_frame_valid': prior_valid[side]}
            prior_valid[side] = len(sequences) == 1
        prior = now
    samples, rejected = [], []
    for sequence in target_sequences:
        source, received = tables['reference'].get(sequence), tables['received'].get(sequence)
        if source is None or received is None or source['lower_ms'] is None or received['lower_ms'] is None:
            rejected.append({'sequence': sequence, 'reason': 'unobserved_or_left_censored_transition'})
            continue
        if any(s['ambiguous_first'] or not s['preceding_frame_valid'] for s in (source, received)):
            rejected.append({'sequence': sequence, 'reason': 'ambiguous_or_obscured_transition_endpoint'})
            continue
        # Both endpoints use this same recording. Conservative additional bounds
        # cover its exposure and row-readout displacement between the two ROIs.
        extra = exposure + rolling
        lower = received['lower_ms'] - source['upper_ms'] - extra
        upper = received['upper_ms'] - source['lower_ms'] + extra
        if upper < 0:
            rejected.append({'sequence': sequence, 'reason': 'received_precedes_reference'})
            continue
        lower = max(0, lower)
        samples.append({'sequence': sequence, 'estimate_ms': (lower + upper) / 2,
                        'lower_ms': lower, 'upper_ms': upper,
                        'reference': source, 'received': received})
    complete = len(samples) >= minimum_samples and not rejected
    return {'status': 'PASS' if complete else 'NOT_VERIFIED',
        'metric': 'physical_source_transition_to_received_display_transition',
        'includes': 'source screen transition, camera acquisition wait/exposure, transport, PC decode and physical received-screen presentation',
        'not_claimed': 'exact sensor exposure-start-to-photon latency or software-submit timestamp difference',
        'same_external_pts_clock_for_both_endpoints': True,
        'estimates': summarize([s['estimate_ms'] for s in samples]),
        'lower_bounds': summarize([s['lower_ms'] for s in samples]),
        'upper_bounds': summarize([s['upper_ms'] for s in samples]),
        'samples': samples, 'rejected': rejected, 'invalid_labels': invalid,
        'target_sequences': target_sequences, 'timing_evidence': timing_evidence,
        'uncertainty_rule': 'first-visible transitions bracketed by external frame PTS; add exposure+rolling-readout to each difference bound'}
