"""Frozen capture-space geometry shared by every team in a production job."""

from math import isfinite
from statistics import median


def validate_reference(reference):
    if reference is None:
        return
    if not isinstance(reference, dict) or type(reference.get('schema_version')) is not int or reference.get('schema_version') != 1:
        raise ValueError('Invalid job sizing reference. Select a preview team and reset the job reference.')
    if any(not isinstance(reference.get(k), str) or not reference[k] for k in ('source', 'team_name')):
        raise ValueError('Invalid job sizing reference source/team name.')
    for key in ('body_width', 'body_height', 'head_width', 'head_height'):
        value = reference.get(key)
        if type(value) not in (int, float) or not isfinite(value) or value <= 0:
            raise ValueError('Invalid job sizing reference measurement: ' + key)
    canvas = reference.get('canvas')
    if not isinstance(canvas, (list, tuple)) or len(canvas) != 2 or any(type(v) is not int or v <= 0 for v in canvas):
        raise ValueError('Invalid job sizing reference canvas.')
    if 'floor_y' in reference and (type(reference['floor_y']) not in (int, float)
                                   or not isfinite(reference['floor_y']) or not 0 < reference['floor_y'] <= canvas[1]):
        raise ValueError('Invalid job sizing reference floor position.')


def reference_from_report(report, source):
    ready = [r for r in report['athletes'] if r['status'] == 'ready' and r.get('head')]
    if not ready:
        return None
    bodies = [r.get('core') or r['body'] for r in ready]
    heads = [r['head'] for r in ready]
    floor_y = median(b['bottom'] for b in bodies)
    reference = {'schema_version': 1, 'source': str(source), 'team_name': report['team_name'],
                 'canvas': list(ready[0]['image_size']), 'athletes': len(ready),
                 'body_width': median(b['right'] - b['left'] for b in bodies),
                 'body_height': median(floor_y - h['top'] for h in heads),
                 'floor_y': floor_y,
                 'head_width': median(h['right'] - h['left'] for h in heads),
                 'head_height': median(h['bottom'] - h['top'] for h in heads)}
    validate_reference(reference)
    return reference
