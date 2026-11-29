import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from pilot_teambuilder.diagnostics import save_report
from pilot_teambuilder.review import new_job
from pilot_teambuilder.synthetic import athletes, write_sources


class DiagnosticsTests(unittest.TestCase):
    def test_report_exposes_missing_exports_and_exact_errors_without_images(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            write_sources(root / 'Incoming/Team', athletes(1))
            job = new_job(root / 'Incoming')
            job['teams'][0]['production'] = {'state': 'Export blocked', 'message': 'Volume is offline',
                                            'published_output': str(root / 'Missing.jpg')}
            target = root / 'report.zip'
            save_report(job, root / 'state', target)
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(set(archive.namelist()), {'summary.csv', 'report.json', 'saved-job.json'})
                report = json.loads(archive.read('report.json'))
                self.assertFalse(report['teams'][0]['export_exists'])
                self.assertEqual(report['teams'][0]['message'], 'Volume is offline')
                self.assertIn('Volume is offline', archive.read('summary.csv').decode())
