"""A current preview must never silently reuse an older completed layout."""

from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageChops, ImageStat
from test_hybrid_placement import FaceDetector

from pilot_teambuilder.production import ProductionEngine, file_hash
from pilot_teambuilder.render_contract import request_stamp
from pilot_teambuilder.review import new_job, prepare_completed_delivery
from pilot_teambuilder.synthetic import athletes, write_sources


class RenderParityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.incoming = self.root / 'Incoming'
        write_sources(self.incoming / 'A Team', athletes(11))
        self.job = new_job(self.incoming)
        self.job.update(settle_seconds=0, apply_current_settings=True,
                        routes=[str(self.root / 'Upload'), str(self.root / 'Samples')])
        templates = Path(self.job['templates'])
        templates.mkdir(parents=True)
        with Image.new('RGB', (900, 300), 'navy') as bg:
            bg.save(templates / 'Team Background_default.jpg')
        with Image.new('RGBA', (900, 300)) as fg:
            fg.save(templates / 'Team Foreground_default.png')
        self.engine = ProductionEngine(self.root / 'state', FaceDetector())
        self.addCleanup(self.engine.close)

    def run_job(self, job, ticks=5):
        for now in range(ticks):
            result = self.engine.tick(job, now=now)
            job = result['job']
            for team in job['teams']:
                team['production'] = result['statuses'].get(team['manifest']['source_folder'], {})
        return job

    def receipt(self, team):
        row = self.engine.db.execute('SELECT receipt FROM teams WHERE key=?', (team['production']['key'],)).fetchone()
        return json.loads(row[0])

    def assert_current(self, job):
        for index, team in enumerate(job['teams']):
            self.assertEqual(team['production']['state'], 'Completed', team['production'])
            current = deepcopy(job)
            current['selected_team'] = index
            view = self.engine.engine.view(current, None)
            try:
                receipt = self.receipt(team)
                self.assertEqual(receipt['signature'], view.review_signature)
                self.assertEqual(receipt['render_request'], view.render_request)
                self.assertEqual(receipt['render_plan'], json.loads(json.dumps(asdict(view.analysis.layout))))
                for path in [team['production']['published_output'],
                             *(str(Path(d) / Path(receipt['master']).name) for d in job['routes'])]:
                    self.assertEqual(file_hash(path), receipt['sha256'])
                # Preview resolution can change antialiasing, never composition.
                with Image.open(receipt['master']) as final:
                    self.assertEqual(final.size, (7800, 2400))
                    with final.resize(view.panorama.size).convert('RGB') as small, view.panorama.convert('RGB') as preview:
                        # The artwork excludes footer font rendering at different sizes.
                        with small.crop((0, 0, 1440, 480)) as a, preview.crop((0, 0, 1440, 480)) as b:
                            with ImageChops.difference(a, b) as difference:
                                self.assertLess(sum(ImageStat.Stat(difference).mean) / 3, 5)
            finally:
                view.close()

    def test_same_batch_11_15_42_apply_current_preview_to_completed_upload_and_sample(self):
        for count in (15, 42):
            write_sources(self.incoming / f'Team {count}', athletes(count))
        self.job['large_team_style']['enabled'] = False
        self.job['job_settings']['head_spacing_ratio'] = 3.85
        job = self.run_job(self.job, 8)
        before = {t['manifest']['team_name']: self.receipt(t) for t in job['teams']}
        source_hashes = {p: file_hash(p) for p in self.incoming.rglob('*.png')}
        job['job_settings']['head_spacing_ratio'] = 1.65
        job['large_team_style']['enabled'] = True
        job = self.run_job(job, 8)
        self.assert_current(job)
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 3)
        for team in job['teams']:
            old, new = before[team['manifest']['team_name']], self.receipt(team)
            self.assertNotEqual(old['sha256'], new['sha256'])
            self.assertEqual(file_hash(old['master']), old['sha256'], 'Old protected masters are retained')
            self.assertEqual(Path(old['master']).name, Path(new['master']).name)
        self.assertEqual(source_hashes, {p: file_hash(p) for p in source_hashes})
        for path in (self.root / 'Samples').glob('*.jpg'):
            path.unlink()  # Printer consumed the newly delivered version.
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('Unchanged teams must not render')):
            self.run_job(job)
        self.assertFalse(list((self.root / 'Samples').glob('*.jpg')))

    def test_fresh_render_matches_preview_layout_and_pixels(self):
        self.assert_current(self.run_job(self.job))

    def test_revisiting_an_older_spacing_updates_all_destinations_to_that_version(self):
        job = self.run_job(self.job)
        for pitch in (3, 2, 3):
            job['job_settings']['head_spacing_ratio'] = pitch
            job = self.run_job(job, 2)
            receipt = self.receipt(job['teams'][0])
            for folder in (self.root / 'Upload', self.root / 'Samples'):
                self.assertEqual(file_hash(folder / Path(receipt['master']).name), receipt['sha256'])

    def test_template_and_csv_content_changes_invalidate_the_request(self):
        job = self.run_job(self.job)
        team = job['teams'][0]
        before = request_stamp(job, team, self.engine.engine.detector)
        with Image.new('RGB', (900, 300), 'darkblue') as bg:
            bg.save(Path(job['templates']) / 'Team Background_default.jpg')
        after = request_stamp(job, team, self.engine.engine.detector)
        self.assertNotEqual(before, after)
        table = self.root / 'Rows.csv'
        from importlib.resources import files
        table.write_bytes(files('pilot_teambuilder').joinpath('data/row_counts.csv').read_bytes())
        job['row_csv'] = str(table)
        self.assertEqual(after, request_stamp(job, team, self.engine.engine.detector), 'Same row content at a new path is identical')
        table.write_text(table.read_text() + '\n')
        self.assertNotEqual(after, request_stamp(job, team, self.engine.engine.detector))

    def test_settings_only_preview_does_not_replace_finished_image_before_start(self):
        job = self.run_job(self.job)
        old = self.receipt(job['teams'][0])
        job['job_settings']['head_spacing_ratio'] = 3
        job['apply_current_settings'] = False
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('Preview-only settings are not applied')):
            job = self.run_job(job)
        self.assertEqual(self.receipt(job['teams'][0])['sha256'], old['sha256'])
        job['apply_current_settings'] = True
        self.assert_current(self.run_job(job))

    def test_renaming_a_source_with_identical_template_selection_does_not_resend(self):
        job = self.run_job(self.job)
        source = next(self.incoming.rglob('*.png'))
        source.rename(source.with_name('Renamed.png'))
        for path in (self.root / 'Samples').glob('*.jpg'):
            path.unlink()
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('Rename must keep its render receipt')):
            job = self.run_job(job)
        self.assertEqual(job['teams'][0]['production']['state'], 'Completed')
        self.assertFalse(list((self.root / 'Samples').glob('*.jpg')))

    def test_running_instance_holds_the_whole_revision_not_only_delivery(self):
        from pilot_teambuilder.review import fingerprint
        job = self.run_job(self.job)
        team = job['teams'][0]
        lock = fingerprint(('render', team['production']['key']))
        self.engine._claim_delivery(lock)
        job['job_settings']['head_spacing_ratio'] = 3
        other = ProductionEngine(self.root / 'state', FaceDetector())
        try:
            with patch.object(other.engine, 'view', side_effect=AssertionError('Concurrent update must wait')):
                result = other.tick(job, now=10)
            self.assertEqual(result['statuses'][team['manifest']['source_folder']]['state'], 'Processing')
        finally:
            other.close()

    def test_legacy_unstamped_receipt_adopts_current_settings_without_resending_identical_pixels(self):
        job = self.run_job(self.job)
        team = job['teams'][0]
        receipt = self.receipt(team)
        receipt.pop('render_request')
        self.engine._state(team['production']['key'], 'completed', Path(receipt['master']), receipt)
        for path in (self.root / 'Samples').glob('*.jpg'):
            path.unlink()
        job = self.run_job(job)
        self.assertEqual(self.receipt(job['teams'][0])['sha256'], receipt['sha256'])
        self.assertFalse(list((self.root / 'Samples').glob('*.jpg')))

    def test_revision_archive_crash_recovers_journal_without_second_render_or_print(self):
        job = self.run_job(self.job)
        job['job_settings']['head_spacing_ratio'] = 3
        with patch.object(self.engine, '_ensure_archive', side_effect=OSError('Disconnected archive')):
            held = self.run_job(job, 1)
        team = held['teams'][0]
        self.assertEqual(team['production']['state'], 'Export blocked')
        row = self.engine.db.execute('SELECT state FROM teams WHERE key=?', (team['production']['key'],)).fetchone()
        self.assertEqual(row[0], 'updating')
        other = ProductionEngine(self.root / 'state', FaceDetector())
        try:
            with patch.object(other.engine, 'view', side_effect=AssertionError('Journaled update must not render again')):
                result = other.tick(held, now=10)
            self.assertEqual(result['statuses'][str(self.incoming / 'A Team')]['state'], 'Completed')
            new = self.receipt(team)
            self.assertEqual(file_hash(Path(held['output']) / Path(new['master']).name), new['sha256'])
        finally:
            other.close()

    def test_external_output_edit_is_never_overwritten_by_apply(self):
        job = self.run_job(self.job)
        output = Path(job['teams'][0]['production']['published_output'])
        output.write_bytes(b'operator edit')
        job['job_settings']['head_spacing_ratio'] = 3
        job = self.run_job(job, 2)
        self.assertEqual(job['teams'][0]['production']['state'], 'Export blocked')
        self.assertEqual(output.read_bytes(), b'operator edit')

    def test_untracked_destination_is_not_replaced_by_new_revision(self):
        job = self.run_job(self.job)
        receipt = self.receipt(job['teams'][0])
        target = self.root / 'Upload' / Path(receipt['master']).name
        target.write_bytes(b'operator file')
        job['job_settings']['head_spacing_ratio'] = 3
        job = self.run_job(job, 2)
        self.assertEqual(job['teams'][0]['production']['state'], 'Delivery pending')
        self.assertEqual(target.read_bytes(), b'operator file')

    def test_ambiguous_delivery_uses_the_updated_versions_receipt_and_holds(self):
        job = self.run_job(self.job)
        job['job_settings']['head_spacing_ratio'] = 3
        job = self.run_job(job, 2)
        receipt = self.receipt(job['teams'][0])
        target = self.root / 'Samples' / Path(receipt['master']).name
        target.unlink()  # Simulate consumed publication before a done receipt.
        self.engine.db.execute('UPDATE routes SET state=? WHERE key=? AND destination=?',
                               ('sending', receipt['delivery_key'], str(target)))
        self.engine.db.commit()
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('No new render')):
            job = self.run_job(job, 1)
        self.assertEqual(job['teams'][0]['production']['state'], 'Delivery pending')
        self.assertIn('may already have printed', job['teams'][0]['production']['message'])
        self.assertFalse(target.exists())

    def test_send_completed_action_keeps_the_existing_version_even_with_pending_preview(self):
        job = self.run_job(self.job)
        expected = self.receipt(job['teams'][0])['sha256']
        job['routes'].append(str(self.root / 'Late upload'))
        job['job_settings']['head_spacing_ratio'] = 3
        job = prepare_completed_delivery(job)
        self.assertTrue(job.pop('delivery_only_start'))
        job['apply_current_settings'] = False  # Explicit Send then Start in the app.
        with patch.object(self.engine.engine, 'view', side_effect=AssertionError('Sending an existing JPEG must not render')):
            job = self.run_job(job)
        self.assertEqual(file_hash(next((self.root / 'Late upload').glob('*.jpg'))), expected)

    def test_request_ignores_routes_paths_and_reference_labels_but_tracks_real_render_inputs(self):
        job = self.run_job(self.job)
        team = job['teams'][0]
        stamp = request_stamp(job, team, self.engine.engine.detector)
        for change in ('routes', 'output', 'label', 'unused_style', 'rename'):
            changed = deepcopy(job)
            if change == 'routes': changed['routes'].append('Another upload')
            if change == 'output': changed['output'] = str(self.root / 'Another completed')
            if change == 'label': changed['composition_reference']['team_name'] = 'Renamed reference'
            if change == 'unused_style': changed['large_team_style']['settings']['row_separation_heads'] = 2
            if change == 'rename': changed['teams'][0]['manifest']['athletes'][0]['file'] = 'Renamed.png'
            self.assertEqual(request_stamp(changed, changed['teams'][0], self.engine.engine.detector), stamp, change)
        for change in ('pitch', 'offset', 'manual', 'rows', 'reference'):
            changed = deepcopy(job)
            if change == 'pitch': changed['job_settings']['head_spacing_ratio'] = 3
            if change == 'offset': changed['job_settings']['y_offset_in'] = .125
            if change == 'manual': changed['teams'][0]['manifest']['corrections'] = {'offsets_in': {'athlete-0001': [.125, 0]}}
            if change == 'rows': changed['teams'][0]['requested_rows'] = 2
            if change == 'reference': changed['composition_reference']['body_width'] += 3
            self.assertNotEqual(request_stamp(changed, changed['teams'][0], self.engine.engine.detector), stamp, change)


if __name__ == '__main__':
    unittest.main()
