"""Regression: finished teams must receive newly configured or released copies."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from test_fast_placement import NoDetector

from pilot_teambuilder.production import ProductionEngine, file_hash
from pilot_teambuilder.review import JobStore, new_job, prepare_completed_delivery, prepare_export_rebuild
from pilot_teambuilder.review import fingerprint
from pilot_teambuilder.synthetic import athletes, write_sources


class CompletedDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.incoming = self.root / 'Incoming'
        write_sources(self.incoming / 'A Team', athletes(2))
        self.job = new_job(self.incoming)
        self.job['settle_seconds'] = 0
        templates = Path(self.job['templates'])
        templates.mkdir(parents=True)
        with Image.new('RGB', (900, 300), 'navy') as image:
            image.save(templates / 'Team Background_default.jpg')
        with Image.new('RGBA', (900, 300)) as image:
            image.save(templates / 'Team Foreground_default.png')
        self.engine = ProductionEngine(self.root / 'state', NoDetector())
        self.addCleanup(self.engine.close)
        self.upload, self.prints = self.root / 'Upload', self.root / 'Samples'

    def run_job(self, job, ticks=4):
        for now in range(ticks):
            result = self.engine.tick(job, now=now)
            job = result['job']
            for team in job['teams']:
                team['production'] = result['statuses'].get(team['manifest']['source_folder'], {})
        return job, result

    def test_adding_upload_and_samples_to_completed_team_copies_existing_jpeg(self):
        job, _ = self.run_job(self.job)
        master = Path(job['teams'][0]['production']['master'])
        digest = file_hash(master)
        job['routes'] = [str(self.upload), str(self.prints)]
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('Delivery must not analyze/render again')):
            job, result = self.run_job(job)
        for folder in (self.upload, self.prints):
            self.assertEqual(file_hash(folder / master.name), digest)
        self.assertEqual(result['statuses'][str(self.incoming / 'A Team')]['state'], 'Completed')

    def test_consumed_print_is_not_resent_when_upload_is_added_later(self):
        self.job['routes'] = [str(self.prints)]
        job, _ = self.run_job(self.job)
        printed = next(self.prints.glob('*.jpg'))
        name = printed.name
        printed.unlink()
        job['routes'].append(str(self.upload))
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('No new render')):
            self.run_job(job)
        self.assertFalse((self.prints / name).exists())
        self.assertTrue((self.upload / name).exists())

    def test_export_only_stays_local_until_explicit_send_then_delivers_once(self):
        self.job['routes'] = [str(self.upload), str(self.prints)]
        job, _ = self.run_job(prepare_export_rebuild(self.job))
        self.assertFalse(self.upload.exists())
        self.assertFalse(self.prints.exists())
        job = prepare_completed_delivery(job)
        saved = self.root / 'job.json'
        JobStore().save(job, saved)
        job = JobStore().load(saved)
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('Finished JPEG must be reused')):
            job, _ = self.run_job(job)
        self.assertEqual(len(list(self.upload.glob('*.jpg'))), 1)
        self.assertEqual(len(list(self.prints.glob('*.jpg'))), 1)
        next(self.prints.glob('*.jpg')).unlink()
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('No new render')):
            self.run_job(prepare_completed_delivery(job))
        self.assertFalse(list(self.prints.glob('*.jpg')), 'Even explicit send only releases unsent deliveries')

    def test_unavailable_destination_keeps_archive_and_does_not_block_another_team(self):
        job, _ = self.run_job(self.job)
        bad = self.root / 'Disconnected'
        bad.write_text('not a mounted folder')
        job['routes'] = [str(bad)]
        with patch('pilot_teambuilder.production.monotonic', return_value=0):
            job, result = self.run_job(job, 1)
        self.assertEqual(result['statuses'][str(self.incoming / 'A Team')]['state'], 'Delivery pending')
        self.assertTrue(next(Path(job['output']).glob('*.jpg')).is_file())
        write_sources(self.incoming / 'B Team', athletes(1))
        job['routes'] = [str(self.upload)]
        self.engine.retries.clear()
        job, result = self.run_job(job)
        self.assertTrue(all(s['state'] == 'Completed' for s in result['statuses'].values()), result['statuses'])
        self.assertEqual(len(list(self.upload.glob('*.jpg'))), 2)

    def test_interrupted_or_untracked_delivery_is_not_overwritten_or_reprinted(self):
        job, _ = self.run_job(self.job)
        production = job['teams'][0]['production']
        master = Path(production['master'])
        job['routes'] = [str(self.prints)]
        target = self.prints / master.name
        self.prints.mkdir()
        target.write_bytes(b'operator file')
        job, result = self.run_job(job)
        self.assertEqual(target.read_bytes(), b'operator file')
        self.assertEqual(result['statuses'][str(self.incoming / 'A Team')]['state'], 'Delivery pending')
        target.unlink()
        self.engine.db.execute('INSERT OR REPLACE INTO routes VALUES (?,?,?)', (production['key'], str(target), 'sending'))
        self.engine.db.commit()
        self.engine.retries.clear()
        job['teams'][0]['production']['state'] = 'Completed'
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('No new render')):
            job, result = self.run_job(prepare_completed_delivery(job))
        self.assertFalse(target.exists())
        self.assertIn('may already have printed', result['statuses'][str(self.incoming / 'A Team')]['message'])

    def test_send_requires_configured_folders_and_a_completed_version(self):
        with self.assertRaisesRegex(ValueError, 'folder'):
            prepare_completed_delivery(self.job)
        job = deepcopy(self.job)
        job['routes'] = [str(self.prints)]
        with self.assertRaisesRegex(ValueError, 'No completed'):
            prepare_completed_delivery(job)

    def test_two_running_apps_cannot_deliver_the_same_print_concurrently(self):
        job, _ = self.run_job(self.job)
        production = job['teams'][0]['production']
        master = Path(production['master'])
        target = self.prints / master.name
        lock = fingerprint(('destination', str(target.resolve())))
        self.assertTrue(self.engine._claim_delivery(lock))
        other = ProductionEngine(self.root / 'state', NoDetector())
        try:
            with self.assertRaisesRegex(OSError, 'Another running app'):
                other._deliver(production['key'], master, self.prints, file_hash(master))
            self.assertFalse(target.exists())
            self.engine.db.execute('DELETE FROM delivery_locks WHERE key=?', (lock,))
            self.engine.db.commit()
            other._deliver(production['key'], master, self.prints, file_hash(master))
            self.assertTrue(target.exists())
            target.unlink()
            self.engine._deliver(production['key'], master, self.prints, file_hash(master))
            self.assertFalse(target.exists(), 'The second process must use the done receipt after the printer consumes it')
        finally:
            other.close()


if __name__ == '__main__':
    unittest.main()
