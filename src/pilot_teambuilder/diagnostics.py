"""Image-free, operator-readable production evidence for an entire job."""

import csv
import io
import json
import platform
import tempfile
import zipfile
from pathlib import Path

from . import __version__
from .publication import publish_exclusive
from .review import fingerprint


def save_report(job, data_dir, destination, *, runtime=None):
    rows = []
    for team in job['teams']:
        status = team.get('production', {})
        archive = status.get('published_output', '')
        master = status.get('master', '')
        layout = status.get('layout_summary', {})
        spacing = layout.get('spacing', {})
        rows.append({'team': team['manifest']['team_name'],
                     'athletes': sum(not e.get('excluded', False) for e in team['manifest']['athletes']),
                     'state': status.get('state', 'Preview only' if team.get('preview_only') else 'Queued'),
                     'message': status.get('message', ''), 'notice': status.get('notice', ''),
                     'export': archive, 'export_exists': bool(archive and Path(archive).is_file()),
                     'master': master, 'master_exists': bool(master and Path(master).is_file()),
                     'scale': layout.get('scale', ''), 'source_pitch': layout.get('source_pitch', ''),
                     'source_row_separation': layout.get('source_row_separation', ''),
                     'face_anchors': spacing.get('face_anchors', ''),
                     'fallback_anchors': spacing.get('fallback_anchors', ''),
                     'obscured_faces': spacing.get('obscured_faces', ''),
                     'source': team['manifest']['source_folder']})
    summary = io.StringIO(newline='')
    fields = ('team', 'athletes', 'state', 'message', 'notice', 'export', 'export_exists', 'master', 'master_exists',
              'scale', 'source_pitch', 'source_row_separation', 'face_anchors', 'fallback_anchors', 'obscured_faces', 'source')
    writer = csv.DictWriter(summary, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    report = {'version': __version__, 'platform': platform.platform(), 'job': job['name'],
              'runtime': runtime or {},
              'incoming': job['incoming'], 'completed': job['output'], 'routes': job.get('routes', []),
              'composition_reference': job.get('composition_reference'), 'teams': rows}
    identity = fingerprint(str(Path(job['incoming']).resolve()))[:24]
    log = Path(data_dir) / 'Production' / identity / 'production.jsonl'
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix='.report-', suffix='.zip', dir=destination.parent, delete=False) as staged:
        temporary = Path(staged.name)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('summary.csv', summary.getvalue())
            archive.writestr('report.json', json.dumps(report, indent=2, allow_nan=False))
            archive.writestr('saved-job.json', json.dumps(job, indent=2, allow_nan=False))
            if log.is_file():
                # Bounded recent log tail. No original photos, caches or JPEGs.
                with log.open('rb') as handle:
                    size = handle.seek(0, 2)
                    handle.seek(max(0, size - 2 * 1024 * 1024))
                    tail = handle.read()
                if size > len(tail):
                    tail = tail.partition(b'\n')[2]
                archive.writestr('production.jsonl', tail)
        publish_exclusive(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return report
