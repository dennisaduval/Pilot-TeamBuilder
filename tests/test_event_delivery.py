"""Production must leave visible exports, including resumed event batches."""

import errno
import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from test_fast_placement import NoDetector

from pilot_teambuilder.inventory_watch import InventoryScanner, apply_inventory, merge_processing_result, snapshot
from pilot_teambuilder.production import ProductionEngine, file_hash
from pilot_teambuilder.review import JobStore, new_job, prepare_export_rebuild, select_preview_folder, validate_job
from pilot_teambuilder.synthetic import athletes, write_sources


class EventDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.incoming = self.root / 'Incoming'
        write_sources(self.incoming / 'Existing team', athletes(2))
        write_sources(self.incoming / 'New team', athletes(1))
        self.job = new_job(self.incoming)
        self.job['settle_seconds'] = 0
        self.job['routes'] = [str(self.root / 'Print')]
        templates = Path(self.job['templates'])
        templates.mkdir(parents=True)
        with Image.new('RGB', (900, 300), 'navy') as image:
            image.save(templates / 'Team Background_default.jpg')
        with Image.new('RGBA', (900, 300)) as image:
            image.save(templates / 'Team Foreground_default.png')
        self.engine = ProductionEngine(self.root / 'state', NoDetector())
        self.addCleanup(self.engine.close)

    def test_existing_receipts_and_one_new_team_restore_every_visible_export(self):
        existing = next(t for t in self.job['teams'] if t['manifest']['team_name'] == 'Existing team')
        folder = Path(existing['manifest']['source_folder'])
        key, _ = self.engine._identity(self.job, folder, snapshot(folder), existing)
        master = self.engine.root / 'Masters' / f'Existing team_team_{key[:16]}.jpg'
        master.parent.mkdir()
        with Image.new('RGB', (7800, 2400), 'navy') as image:
            image.save(master, dpi=(300, 300))
        published = Path(self.job['output']) / master.name
        self.engine._state(key, 'completed', master,
                           {'sha256': file_hash(master), 'master': str(master), 'published_output': str(published)})
        print_target = Path(self.job['routes'][0]) / master.name
        self.engine.db.execute('INSERT INTO routes VALUES (?,?,?)', (key, str(print_target), 'done'))
        self.engine.db.commit()
        job = self.job
        for tick in range(4):
            result = self.engine.tick(job, now=tick)
            job = result['job']
        self.assertTrue(published.is_file(), 'Completed may not mean that only a hidden master exists')
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 2)
        self.assertFalse(print_target.exists(), 'Restoring the archive must not resend consumed printing')

    def test_legacy_shared_destination_job_can_open_but_requires_separate_archive_before_start(self):
        self.job['routes'] = [self.job['output']]
        path = self.root / 'legacy-job.json'
        JobStore().save(self.job, path)
        loaded = JobStore().load(path)
        self.assertEqual(loaded['routes'], [self.job['output']])
        with self.assertRaisesRegex(ValueError, 'separate'):
            validate_job(loaded, self.root, for_production=True)

    def test_destinations_without_hardlinks_still_receive_verified_atomic_exports(self):
        output = Path(self.job['output'])
        printer = Path(self.job['routes'][0])
        link = os.link
        def unsupported(source, destination, *args, **kwargs):
            if Path(destination).is_relative_to(output) or Path(destination).is_relative_to(printer):
                raise OSError(errno.ENOTSUP, 'Hard links are not supported by this volume')
            return link(source, destination, *args, **kwargs)
        job = self.job
        with patch('os.link', side_effect=unsupported):
            for tick in range(4):
                result = self.engine.tick(job, now=tick)
                job = result['job']
        self.assertEqual(len(list(output.glob('*.jpg'))), 2)
        self.assertEqual(len(list(printer.glob('*.jpg'))), 2)
        self.assertTrue(all(s['state'] == 'Completed' for s in result['statuses'].values()), result['statuses'])

    def test_production_reuses_decoded_templates_across_teams(self):
        templates = Path(self.job['templates'])
        expected = {templates / 'Team Background_default.jpg', templates / 'Team Foreground_default.png'}
        opened = []
        original = Image.open
        def count(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and Path(path) in expected:
                opened.append(Path(path))
            return original(path, *args, **kwargs)
        job = self.job
        with patch('PIL.Image.open', side_effect=count):
            for tick in range(4):
                job = self.engine.tick(job, now=tick)['job']
        self.assertEqual(len(opened), 2, 'Each template should decode once for the batch, not twice per team')
        self.assertEqual(set(opened), expected)

    def test_deliberate_batch_rebuild_exports_to_a_new_folder_without_upload_or_printing(self):
        job = self.job
        for tick in range(4):
            job = self.engine.tick(job, now=tick)['job']
        original = Path(job['output'])
        for path in (self.root / 'Print').glob('*.jpg'):
            path.unlink()
        job = prepare_export_rebuild(job)
        target = Path(job['output'])
        self.assertNotEqual(target, original)
        for tick in range(4, 8):
            result = self.engine.tick(job, now=tick)
            job = result['job']
        self.assertEqual(len(list(target.glob('*.jpg'))), 2)
        self.assertEqual(len(list(original.glob('*.jpg'))), 2)
        self.assertFalse(list((self.root / 'Print').glob('*.jpg')))
        self.assertTrue(all(s['state'] == 'Completed' for s in result['statuses'].values()))
        self.assertTrue(all('Export-only' in s['notice'] for s in result['statuses'].values()))

    def test_rebuilding_a_stale_saved_job_renders_new_settings_instead_of_reusing_an_old_nonce(self):
        first = prepare_export_rebuild(self.job)
        for tick in range(4):
            first = self.engine.tick(first, now=tick)['job']
        stale = deepcopy(self.job)
        stale['job_settings']['group_scale'] = .75
        second = prepare_export_rebuild(stale)
        with patch.object(self.engine.engine, 'export', wraps=self.engine.engine.export) as render:
            for tick in range(4, 8):
                result = self.engine.tick(second, now=tick)
                second = result['job']
            self.assertEqual(render.call_count, 2)
        self.assertNotEqual({file_hash(p) for p in Path(first['output']).glob('*.jpg')},
                            {file_hash(p) for p in Path(second['output']).glob('*.jpg')})
        self.assertFalse(list((self.root / 'Print').glob('*.jpg')))


class FiftyTeamBatchTests(unittest.TestCase):
    def test_fifty_real_renders_deliver_and_resume_with_face_centered_job_style(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            incoming = root / 'Incoming'
            for index in range(50):
                count = (1, 3, 5, 7, 9, 11, 16, 17, 27, 42)[index % 10]
                write_sources(incoming / f'Team {index:03}', athletes(count))
            preview = root / 'Preview/Job reference'
            write_sources(preview, athletes(7))
            job = select_preview_folder(new_job(incoming), preview)
            job['settle_seconds'] = 0
            job['routes'] = [str(root / 'Print')]
            templates = Path(job['templates'])
            templates.mkdir(parents=True)
            with Image.new('RGB', (900, 300), 'navy') as image:
                image.save(templates / 'Team Background_default.jpg')
            with Image.new('RGBA', (900, 300)) as image:
                image.save(templates / 'Team Foreground_default.png')
            before = {str(p): file_hash(p) for p in incoming.rglob('*.png')}
            from test_hybrid_placement import FaceDetector
            engine = ProductionEngine(root / 'state', FaceDetector())
            scanner = InventoryScanner()
            output = Path(job['output'])
            link = os.link
            def unsupported(source, destination, *args, **kwargs):
                if Path(destination).is_relative_to(output) or Path(destination).is_relative_to(root / 'Print'):
                    raise OSError(errno.ENOTSUP, 'Simulated removable/network volume')
                return link(source, destination, *args, **kwargs)
            try:
                with patch('os.link', side_effect=unsupported):
                    for tick in range(55):
                        submitted = deepcopy(job)
                        remote = engine.tick(submitted, now=tick)
                        # The independent UI scanner can finish during a render.
                        local = apply_inventory(job, scanner.scan(incoming, (preview,))) if tick % 4 == 0 else job
                        job = merge_processing_result(local, remote, submitted)
                        completed = sum(t.get('production', {}).get('state') == 'Completed' for t in job['teams'])
                        if completed == 50:
                            break
                    self.assertEqual(completed, 50, [(t['manifest']['team_name'], t.get('production')) for t in job['teams']])
                    self.assertEqual(len(list(output.glob('*.jpg'))), 50)
                    self.assertEqual(len(list((root / 'Print').glob('*.jpg'))), 50)
                    summaries = [json.loads(r[0])['layout_summary'] for r in engine.db.execute("SELECT receipt FROM teams WHERE state='completed'")]
                    self.assertTrue(all(s['spacing']['face_anchors'] > 0 for s in summaries))
                    self.assertTrue(all(s['spacing']['method'] == 'job-head-grid-v2' for s in summaries))
                    self.assertTrue(all(len(set(s['spacing']['row_pitches'])) == 1 for s in summaries))
                    self.assertTrue(all(s['spacing']['job_reference'] for s in summaries))
                    for large in (False, True):
                        group = [s for s in summaries if (len(s['rows']) >= 3) == large]
                        self.assertEqual(len({s['source_pitch'] for s in group}), 1, 'One pitch per saved style across all 50 teams')
                        self.assertEqual(len({s['source_row_separation'] for s in group}), 1)
                    self.assertTrue(all(.8 * s['spacing']['base_pitch'] - 1e-7 <= s['source_pitch'] <= 1.2 * s['spacing']['base_pitch'] + 1e-7
                                        for s in summaries))
                    self.assertEqual(job['composition_reference']['source'], str(preview))
                    for path in sorted(output.glob('*.jpg'))[1:]:
                        path.unlink()
                    for path in (root / 'Print').glob('*.jpg'):
                        path.unlink()
                    with patch.object(engine.engine, 'export', side_effect=AssertionError('Archive recovery must reuse masters')):
                        for tick in range(55, 107):
                            remote = engine.tick(job, now=tick)
                            job = remote['job']
                            if len(list(output.glob('*.jpg'))) == 50:
                                break
                    self.assertEqual(len(list(output.glob('*.jpg'))), 50)
                    self.assertFalse(list((root / 'Print').glob('*.jpg')))
                    write_sources(incoming / 'Later valid team', athletes(2))
                    bad = incoming / 'Invalid source team'
                    bad.mkdir()
                    with Image.new('RGB', (400, 1000), 'navy') as image:
                        image.save(bad / 'not-extracted.png')
                    for tick in range(108, 112):
                        remote = engine.tick(job, now=tick)
                        job = remote['job']
                    self.assertEqual(remote['statuses'][str(bad)]['state'], 'Needs attention')
                    self.assertEqual(remote['statuses'][str(incoming / 'Later valid team')]['state'], 'Completed')
                    self.assertEqual(len(list(output.glob('*.jpg'))), 51)
                self.assertEqual(before, {str(p): file_hash(p) for p in incoming.rglob('*.png') if str(p) in before})
            finally:
                engine.close()
