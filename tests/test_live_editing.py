"""Editing isolates one team, and every corrected version replaces its JPEG."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from threading import Event, Thread
import unittest
from unittest.mock import patch

from PIL import Image
from test_hybrid_placement import FaceDetector

from pilot_teambuilder.inventory_watch import merge_processing_result
from pilot_teambuilder.production import ProductionEngine, file_hash
from pilot_teambuilder.production_control import ProductionControl, TeamHeld
from pilot_teambuilder.review import JobStore, ReviewSession, new_job, prepare_export_rebuild, select_preview_folder
from pilot_teambuilder.styles import effective_settings
from pilot_teambuilder.synthetic import athletes, write_sources


class LiveEditingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.incoming = self.root / 'Incoming'
        self.folder = self.incoming / 'A Team'
        write_sources(self.folder, athletes(5))
        write_sources(self.incoming / 'B Team', athletes(3))
        self.job = new_job(self.incoming)
        self.job.update(settle_seconds=0, apply_current_settings=True,
                        routes=[str(self.root / 'Upload'), str(self.root / 'Samples')])
        templates = Path(self.job['templates']);templates.mkdir(parents=True)
        with Image.new('RGB', (900, 300), 'navy') as bg: bg.save(templates / 'Team Background_default.jpg')
        with Image.new('RGBA', (900, 300)) as fg: fg.save(templates / 'Team Foreground_default.png')
        self.control = ProductionControl()
        self.engine = ProductionEngine(self.root / 'state', FaceDetector());self.addCleanup(self.engine.close)

    def run_job(self, job, ticks=4):
        for now in range(ticks):
            result = self.engine.tick(job, now=now, control=self.control)
            job = merge_processing_result(job, result, deepcopy(job))
        return job

    def hold(self, job):
        token = self.control.hold(self.folder)
        team = next(t for t in job['teams'] if t['manifest']['source_folder'] == str(self.folder))
        team['edit_hold'] = token
        job['selected_team'] = job['teams'].index(team)
        return token

    def export(self, job, token):
        view = self.engine.engine.view(job, None)
        try:
            signature = view.review_signature
        finally:
            view.close()
        result = self.engine.export_selected(job, signature, control=self.control, editor=token)
        self.assertEqual(result['statuses'][str(self.folder)]['state'], 'Completed', result['statuses'])
        merged = merge_processing_result(job, result, job, editor_source=str(self.folder), editor_token=token)
        return merged, result['statuses'][str(self.folder)]

    def test_held_team_is_skipped_while_other_teams_complete(self):
        token = self.hold(self.job)
        job = self.run_job(self.job)
        held = next(t for t in job['teams'] if t['manifest']['source_folder'] == str(self.folder))
        other = next(t for t in job['teams'] if t is not held)
        self.assertEqual(held['edit_hold'], token)
        self.assertEqual(other['production']['state'], 'Completed')
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 1)
        path = self.root / 'Saved.json';JobStore().save(job, path)
        self.assertEqual(JobStore().load(path)['teams'][job['selected_team']]['edit_hold'], token)

    def test_team_settings_do_not_change_job_defaults_or_another_team(self):
        token = self.hold(self.job)
        before = deepcopy(self.job['job_settings'])
        session = ReviewSession(self.job)
        session.settings({'head_spacing_ratio': 2.5, 'group_scale': .92, 'y_offset_in': .125})
        self.assertEqual(session.job['job_settings'], before)
        other = next(t for t in session.job['teams'] if t['manifest']['source_folder'] != str(self.folder))
        self.assertEqual(effective_settings(session.job, other), before)
        self.assertEqual(effective_settings(session.job, session.team)['head_spacing_ratio'], 2.5)
        self.assertEqual(session.team['edit_hold'], token)

    def test_late_worker_cannot_erase_editing_hold_overrides_or_rebuild(self):
        submitted = deepcopy(self.job)
        token = self.hold(self.job)
        self.job['teams'][0]['settings_override'] = {'y_offset_in': .125}
        self.job['teams'][0]['rebuild_nonce'] = 'edited'
        result = {'job': submitted, 'statuses': {str(self.folder): {'state': 'Completed', 'message': 'stale'}}}
        merged = merge_processing_result(self.job, result, submitted)
        team = merged['teams'][0]
        self.assertEqual(team['edit_hold'], token)
        self.assertEqual(team['settings_override'], {'y_offset_in': .125})
        self.assertNotEqual(team.get('production', {}).get('message'), 'stale')

    def test_hold_started_during_render_blocks_public_delivery_but_not_other_teams(self):
        original = self.engine.engine.export
        def render_then_edit(*args, **kwargs):
            result = original(*args, **kwargs)
            self.control.hold(self.folder)
            return result
        with patch.object(self.engine.engine, 'export', side_effect=render_then_edit):
            result = self.engine.tick(self.job, control=self.control, now=0)
        self.assertEqual(result['statuses'][str(self.folder)]['state'], 'Editing')
        self.assertFalse(list(Path(self.job['output']).glob('*.jpg')))
        self.assertFalse(list((self.root / 'Samples').glob('*.jpg')))
        job = self.run_job(result['job'])
        other = next(t for t in job['teams'] if t['manifest']['source_folder'] != str(self.folder))
        self.assertEqual(other['production']['state'], 'Completed')

    def test_hold_entered_and_released_during_render_still_rejects_stale_delivery(self):
        original = self.engine.engine.export
        def render_then_edit(*args, **kwargs):
            result = original(*args, **kwargs)
            token = self.control.hold(self.folder);self.control.release(self.folder, token)
            return result
        with patch.object(self.engine.engine, 'export', side_effect=render_then_edit):
            result = self.engine.tick(self.job, control=self.control, now=0)
        self.assertEqual(result['statuses'][str(self.folder)]['state'], 'Editing')
        self.assertFalse(list(Path(self.job['output']).glob('*.jpg')))

    def test_corrected_rebuild_and_repeated_export_keep_one_original_filename_and_render_once(self):
        job = self.run_job(self.job)
        team = next(t for t in job['teams'] if t['manifest']['source_folder'] == str(self.folder))
        original = Path(team['production']['published_output'])
        old_hash, old_master = file_hash(original), Path(team['production']['master'])
        inputs = {p: file_hash(p) for p in self.folder.glob('*.png')}
        token = self.hold(job)
        session = ReviewSession(job);session.settings({'head_spacing_ratio': 2.7})
        session.team['rebuild_nonce'] = 'corrected-rebuild'
        job, status = self.export(session.job, token)
        self.assertEqual(Path(status['published_output']), original)
        self.assertNotEqual(file_hash(original), old_hash)
        self.assertEqual(file_hash(old_master), old_hash)
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 2)
        for route in job['routes']:
            self.assertEqual(file_hash(Path(route) / original.name), file_hash(original))
        (self.root / 'Samples' / original.name).unlink()
        with patch.object(self.engine.engine, 'export', side_effect=AssertionError('Same corrected version should reuse its master')):
            job, again = self.export(job, token)
        self.assertEqual(again['published_output'], str(original))
        self.assertFalse((self.root / 'Samples' / original.name).exists())
        self.assertFalse(list(Path(job['output']).glob('*/*_0001.jpg')))
        self.assertEqual(inputs, {p: file_hash(p) for p in inputs})

    def test_added_removed_and_excluded_sources_replace_the_same_team_jpeg(self):
        job = self.run_job(self.job)
        source = next(t for t in job['teams'] if t['manifest']['source_folder'] == str(self.folder))
        name = source['production']['published_output']
        extra = self.folder / 'New.png'
        with Image.open(next(self.folder.glob('*.png'))) as opened:
            image = opened.copy();image.putpixel((200, 700), (100, 200, 255, 255));image.save(extra);image.close()
        job = self.run_job(job)
        source = next(t for t in job['teams'] if t['manifest']['source_folder'] == str(self.folder))
        self.assertEqual(source['production']['published_output'], name)
        self.assertEqual(source['production']['state'], 'Completed')
        extra.unlink();job = self.run_job(job)
        source = next(t for t in job['teams'] if t['manifest']['source_folder'] == str(self.folder))
        self.assertEqual(source['production']['published_output'], name)
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 2)

    def test_old_completed_receipt_adopts_existing_filename_without_render_or_reprint(self):
        job = self.run_job(self.job)
        self.engine.db.execute('DELETE FROM outputs')
        for team in job['teams']:
            key = team['production']['key']
            receipt = json.loads(self.engine.db.execute('SELECT receipt FROM teams WHERE key=?', (key,)).fetchone()[0])
            receipt.pop('input_content', None)
            self.engine._state(key, 'completed', Path(receipt['master']), receipt)
            team.pop('output_identity');team['content_identity'].pop('content')
        for path in (self.root / 'Samples').glob('*.jpg'): path.unlink()
        with patch.object(self.engine.engine, 'export', side_effect=AssertionError('Upgrade must not render again')):
            self.run_job(job)
        self.assertFalse(list((self.root / 'Samples').glob('*.jpg')))

    def test_explicit_comparison_batch_remains_separate_while_normal_rebuilds_replace(self):
        job = self.run_job(self.job)
        old = Path(job['output'])
        rebuilt = self.run_job(prepare_export_rebuild(job))
        self.assertNotEqual(rebuilt['output_set'], job['output_set'])
        self.assertEqual(len(list(old.glob('*.jpg'))), 2)
        self.assertEqual(len(list(Path(rebuilt['output']).glob('*.jpg'))), 2)
        self.assertEqual(len(list((self.root / 'Samples').glob('*.jpg'))), 2)

    def test_finish_editing_applies_that_team_even_after_send_existing_mode(self):
        job = self.run_job(self.job)
        token = self.hold(job)
        team = job['teams'][job['selected_team']]
        target = Path(team['production']['published_output'])
        original = file_hash(target)
        session = ReviewSession(job);session.settings({'y_offset_in': .25})
        session.team.pop('edit_hold')
        session.team['apply_team_settings'] = True
        session.job['apply_current_settings'] = False
        self.control.release(self.folder, token)
        job = self.run_job(session.job)
        self.assertNotEqual(file_hash(target), original)
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 2)
        self.assertFalse(job['teams'][job['selected_team']].get('apply_team_settings'))
        applied = file_hash(target)
        job['job_settings']['head_spacing_ratio'] = 3.2
        with patch.object(self.engine.engine, 'export', side_effect=AssertionError('A later Send must retain pending previews')):
            self.run_job(job)
        self.assertEqual(file_hash(target), applied)

    def test_stage_copy_cannot_deliver_after_an_edit_begins(self):
        publication = self.engine._publication
        calls = []
        def boundary():
            calls.append(True)
            if len(calls) == 2:  # Archive succeeded; a route's verified stage is ready.
                self.control.hold(self.folder)
            return publication()
        with patch.object(self.engine, '_publication', side_effect=boundary):
            result = self.engine.tick(self.job, now=0, control=self.control)
        self.assertEqual(result['statuses'][str(self.folder)]['state'], 'Editing')
        self.assertEqual(len(list(Path(self.job['output']).glob('*.jpg'))), 1)
        self.assertFalse(list((self.root / 'Upload').glob('*.jpg')))
        self.assertFalse(list((self.root / 'Upload').glob('.pilot-stage-*')))
        self.assertFalse(self.engine.db.execute("SELECT 1 FROM routes WHERE state='sending'").fetchone())

    def test_external_preview_exports_explicitly_and_reuses_its_filename(self):
        preview = self.root / 'Preview' / 'Setup'
        write_sources(preview, athletes(2))
        job = select_preview_folder(self.job, preview)
        token = self.control.hold(preview);job['teams'][job['selected_team']]['edit_hold'] = token
        view = self.engine.engine.view(job, None)
        try:
            result = self.engine.export_selected(job, view.review_signature, control=self.control, editor=token)
        finally:
            view.close()
        status = result['statuses'][str(preview)]
        self.assertEqual(status['state'], 'Completed', status)
        target = Path(status['published_output'])
        view = self.engine.engine.view(result['job'], None)
        try:
            again = self.engine.export_selected(result['job'], view.review_signature, control=self.control, editor=token)
        finally:
            view.close()
        self.assertEqual(again['statuses'][str(preview)]['published_output'], str(target))
        self.assertEqual(len(list(Path(job['output']).glob('*.jpg'))), 1)

    def test_changed_sources_cannot_replace_a_preview_that_was_already_reviewed(self):
        job = self.run_job(self.job)
        token = self.hold(job)
        team = job['teams'][job['selected_team']]
        target = Path(team['production']['published_output'])
        original = file_hash(target)
        view = self.engine.engine.view(job, None)
        try:
            signature = view.review_signature
        finally:
            view.close()
        write_sources(self.folder, athletes(6))
        result = self.engine.export_selected(job, signature, control=self.control, editor=token)
        self.assertNotEqual(result['statuses'][str(self.folder)]['state'], 'Completed')
        self.assertIn('Refresh the preview', result['statuses'][str(self.folder)]['message'])
        self.assertEqual(file_hash(target), original)

    def test_unknown_override_names_are_rejected_as_job_errors(self):
        self.job['teams'][0]['settings_override'] = {'unknown': 1}
        with self.assertRaisesRegex(ValueError, 'overrides'):
            JobStore().save(self.job, self.root / 'Bad.json')

    def test_reviewed_warning_can_be_exported_without_an_automatic_review_loop(self):
        self.engine.engine.view(self.job, None).close()  # Warm measurements/reference first.
        original = self.engine.engine.view
        def warning(*args, **kwargs):
            result = original(*args, **kwargs)
            result.analysis.report['issues'].append('Review simulated face visibility warning')
            return result
        with patch.object(self.engine.engine, 'view', side_effect=warning):
            held = self.engine.tick(self.job, now=0, control=self.control)
            self.assertEqual(held['statuses'][str(self.folder)]['state'], 'Needs attention')
            token = self.hold(held['job'])
            # The UI asks for warning approval before supplying this reviewed signature.
            self.export(held['job'], token)


class PublicationControlTests(unittest.TestCase):
    def test_hold_serializes_with_publication_and_changed_epochs_cannot_publish(self):
        control = ProductionControl();source = Path('/tmp/team')
        entered, released = Event(), Event()
        tokens = []
        def hold():
            entered.set();tokens.append(control.hold(source));released.set()
        with control.publication(source, 0):
            thread = Thread(target=hold);thread.start();self.assertTrue(entered.wait(2))
            self.assertFalse(released.wait(.02))
        thread.join(2);self.assertTrue(released.is_set())
        with self.assertRaises(TeamHeld), control.publication(source, 0): pass
        epoch, token = control.state(source)
        with control.publication(source, epoch, token): pass
        control.release(source, token)
        with self.assertRaises(TeamHeld), control.publication(source, epoch, token): pass


if __name__ == '__main__':
    unittest.main()
