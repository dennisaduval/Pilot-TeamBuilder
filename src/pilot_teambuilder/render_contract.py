"""Content-aware render requests, independent of routing and UI metadata."""

from dataclasses import asdict
from functools import lru_cache
import hashlib
from pathlib import Path

from .model import CompositionSettings
from .review import fingerprint
from .styles import effective_settings
from .templates import select_templates

LAYOUT_REVISION = 'uniform-head-grid-waist-fit-2'


@lru_cache(maxsize=128)
def _file_digest(path, size, modified, changed):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    stat = Path(path).stat()
    if (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) != (size, modified, changed):
        raise ValueError('A template or row CSV changed while reading it; waiting for copying to finish.')
    return digest.hexdigest()


def content_digest(path):
    path = Path(path).resolve()
    stat = path.stat()
    return _file_digest(str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def request_stamp(job, team, detector):
    """Only input versions and settings that can change rendered pixels.

    Source content already has a durable team identity. Inode-preserving renames,
    output destinations, UI selection and delivery requests cannot invalidate it.
    """
    settings = CompositionSettings(**effective_settings(job, team))
    settings.validate()
    bg, fg, _ = select_templates(job, team)
    table = Path(job['row_csv']) if job.get('row_csv') else Path(__file__).parent / 'data/row_counts.csv'
    people = []
    for raw in team['manifest']['athletes']:
        if raw.get('excluded'):
            continue
        capture = raw.get('capture', {})
        if raw.get('manual_head') is not None or any(capture.get(k) is not None for k in ('relative_height', 'source_scale')):
            people.append({'id': raw['id'], 'head': raw.get('manual_head'),
                           'height': capture.get('relative_height'), 'scale': capture.get('source_scale')})
    model = 'silhouette'
    if not settings.transparency_mode or settings.hybrid_placement:
        try:
            model = detector.identity
        except RuntimeError:
            model = 'silhouette-fallback'
    reference = job.get('composition_reference') or {}
    geometry = {k: reference[k] for k in ('body_width', 'body_height', 'head_width', 'head_height', 'floor_y', 'canvas',
                                        'spacing_version', 'face_width', 'face_height', 'torso_width') if k in reference}
    return fingerprint({'revision': LAYOUT_REVISION, 'settings': asdict(settings),
                        'name': team['manifest']['team_name'], 'people': sorted(people, key=lambda p: p['id']),
                        'corrections': team['manifest'].get('corrections', {}),
                        'requested_rows': team.get('requested_rows'), 'reference': geometry,
                        'retained': job.get('retained_capture', True), 'relaxed': job.get('relaxed_detection', True),
                        'capture_canvas': job.get('capture_canvas') or reference.get('canvas'),
                        'base_scale': job.get('base_scale') if not settings.transparency_mode else None,
                        'background': content_digest(bg), 'foreground': content_digest(fg),
                        'rows': content_digest(table), 'detector': model})
