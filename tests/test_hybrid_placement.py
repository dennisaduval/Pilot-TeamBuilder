"""Placement regressions based on pose/age variation seen in event batches."""

from copy import deepcopy
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from pilot_teambuilder.composition import compose
from pilot_teambuilder.desktop_engine import DesktopEngine
from pilot_teambuilder.detection import DetectionUnavailable, Face
from pilot_teambuilder.detection_cache import DetectionCache
from pilot_teambuilder.hybrid_measurements import alpha_mask, torso_profile
from pilot_teambuilder.manifests import manifest_from_data
from pilot_teambuilder.measurements import MeasurementCache
from pilot_teambuilder.model import CompositionSettings, Corrections, Rect
from pilot_teambuilder.production import ProductionEngine
from pilot_teambuilder.review import JobStore, new_job, upgrade_job
from pilot_teambuilder.rows import RowTable
from pilot_teambuilder.spacing import face_obstructions
from pilot_teambuilder.synthetic import athletes, write_sources


class FaceDetector:
    identity = 'hybrid-synthetic-face-and-eye-v1'

    def __init__(self, confidence=0.65, failure=None):
        self.calls = 0
        self.confidence = confidence
        self.failure = failure

    def detect(self, image):
        self.calls += 1
        if self.failure:
            raise self.failure
        top = image.getbbox()[1]
        return (Face(Rect(175, top + 22, 225, top + 70), self.confidence),)


def anchored(count, torso_width=150):
    result = []
    for a in athletes(count):
        h = a.head
        face = Rect(h.center_x - 28, h.top + 20, h.center_x + 28, h.top + 70)
        result.append(replace(a, face=face, anchor=(h.center_x, h.top + 40),
                              torso=Rect(h.center_x - torso_width / 2, h.bottom + 20,
                                         h.center_x + torso_width / 2, h.bottom + 120)))
    return result


class HybridGeometryTests(unittest.TestCase):
    def setUp(self):
        self.settings = CompositionSettings(transparency_mode=1, hybrid_placement=1, foreground_framing=1,
                                            v_step_in=.125, v_max_drop_in=.5)

    def test_tilt_and_bows_do_not_move_the_face_anchor_or_hero_line(self):
        people = anchored(7)
        people[2] = replace(people[2], head=Rect(130, people[2].head.top - 100, 270, people[2].head.bottom),
                            body=Rect(50, people[2].body.top - 100, 350, people[2].body.bottom))
        layout = compose(people, RowTable({7: (7,)}), self.settings)
        slots = sorted(layout.placements, key=lambda p: p.slot)
        hero = slots[3]
        for p in slots:
            self.assertAlmostEqual(p.anchor[1] - hero.anchor[1], abs(p.slot - 3) * .125 * 300)
        self.assertAlmostEqual((slots[0].anchor[0] + slots[-1].anchor[0]) / 2, 3600)
        self.assertTrue(all(self.settings.area.contains(p.head) for p in slots))

    def test_wide_elbows_and_props_do_not_set_spacing(self):
        people = anchored(8)
        wider = [replace(a, image_size=(900, 1000), body=Rect(1, a.body.top, 800, 990)) for a in people]
        before = compose(people, RowTable({8: (8,)}), self.settings)
        after = compose(wider, RowTable({8: (8,)}), self.settings)
        self.assertEqual(before.spacing, after.spacing)
        self.assertEqual(before.source_pitch, after.source_pitch)

    def test_narrow_and_wide_upper_bodies_receive_bounded_different_spacing(self):
        narrow = compose(anchored(7, 80), RowTable({7: (7,)}), self.settings)
        wide = compose(anchored(7, 160), RowTable({7: (7,)}), self.settings)
        self.assertLess(narrow.source_pitch, wide.source_pitch)
        for layout in (narrow, wide):
            self.assertGreaterEqual(layout.source_pitch, layout.spacing['base_pitch'] * .8 - 1e-7)
            self.assertLessEqual(layout.source_pitch, layout.spacing['base_pitch'] * 1.2 + 1e-7)

    def test_spacing_and_overlap_controls_have_separate_effects(self):
        people, table = anchored(5, 105), RowTable({5: (5,)})
        base = compose(people, table, self.settings)
        spaced = compose(people, table, replace(self.settings, head_spacing_ratio=2.5))
        small_step = compose(people, table, replace(self.settings, head_spacing_ratio=1.7))
        overlapped = compose(people, table, replace(self.settings, overlap_fraction=.5))
        self.assertGreater(spaced.source_pitch, base.source_pitch)
        self.assertGreater(small_step.source_pitch, base.source_pitch)
        self.assertLess(overlapped.source_pitch, base.source_pitch)

    def test_face_clearance_overrides_excessive_requested_overlap(self):
        people = anchored(16, 60)
        layout = compose(people, RowTable({16: (16,)}), replace(self.settings, overlap_fraction=.6, head_spacing_ratio=.8))
        row = sorted(layout.placements, key=lambda p: p.slot)
        for left, right in zip(row, row[1:]):
            self.assertGreaterEqual(right.face.left, left.face.right)
        self.assertEqual(len({p.scale for p in row}), 1)

    def test_all_csv_sizes_large_teams_manual_rows_and_moves_are_deterministic(self):
        table = RowTable.load(files('pilot_teambuilder').joinpath('data/row_counts.csv'))
        for count in (*range(1, 46), 64, 100):
            with self.subTest(count=count):
                people = anchored(count)
                first = compose(people, table, self.settings)
                self.assertEqual(first, compose(list(reversed(people)), table, self.settings))
                self.assertEqual(len(first.placements), count)
                self.assertEqual(len({p.scale for p in first.placements}), 1)
                self.assertLessEqual(max(first.row_counts), 16)
                self.assertTrue(all(self.settings.area.contains(p.head) for p in first.placements))
                self.assertTrue(all(p.source_visible is None for p in first.placements))
                for p in first.placements:
                    self.assertAlmostEqual(p.body.width / p.source_body.width, p.body.height / p.source_body.height)
        people = anchored(9)
        corrections = Corrections(rows=(tuple(a.id for a in people[:5]), tuple(a.id for a in people[5:])),
                                  offsets_in={people[0].id: (.125, -.125)})
        edited = compose(people, table, self.settings, corrections)
        self.assertEqual(edited.row_counts, (5, 4))
        self.assertTrue(all(self.settings.area.contains(p.head) for p in edited.placements))

    def test_equal_rows_stagger_and_alternating_rows_center_by_anchors(self):
        for counts in ((4, 4), (5, 4), (4, 5, 4)):
            layout = compose(anchored(sum(counts), 100), RowTable({sum(counts): counts}), self.settings)
            centers = []
            for row in range(len(counts)):
                xs = [p.anchor[0] for p in layout.placements if p.row == row]
                centers.append((min(xs) + max(xs)) / 2)
            if len(set(counts)) == 1:
                self.assertAlmostEqual(centers[1] - centers[0], layout.source_pitch * layout.global_scale / 2)
            else:
                self.assertTrue(all(abs(x - centers[0]) < 1e-6 for x in centers))

    def test_central_torso_profile_ignores_detached_elbows_and_low_opacity_edges(self):
        with Image.new('RGBA', (400, 1000)) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((140, 230, 260, 450), fill='blue')
            draw.rectangle((10, 240, 80, 450), fill='blue')
            draw.rectangle((320, 240, 390, 450), fill='blue')
            draw.rectangle((0, 450, 399, 980), fill=(20, 30, 80, 8))
            profile = torso_profile(image, Rect(175, 170, 225, 220), Rect(10, 100, 391, 981))
            self.assertAlmostEqual(profile.width, 120, delta=4)
            self.assertAlmostEqual(profile.center_x, 200, delta=2)

    def test_actual_alpha_coverage_triggers_bounded_correction_and_preserves_raw_bounds(self):
        people = anchored(2, 105)
        prepared = []
        for i, a in enumerate(people):
            with Image.new('RGBA', a.image_size) as image:
                draw = ImageDraw.Draw(image)
                draw.rectangle(tuple(vars(a.face).values()), fill='white')
                draw.rectangle((150, a.head.bottom + 20, 250, a.body.bottom), fill='blue')
                if i == 1:
                    draw.rectangle((110, a.face.top, 145, a.face.bottom), fill='blue')
                prepared.append(replace(a, alpha_mask=alpha_mask(image, a.body), core=Rect(105, a.body.top, 280, a.body.bottom)))
        table = RowTable({2: (2,)})
        corrections = Corrections(rows=((people[0].id, people[1].id),))
        uncorrected = compose(people, table, self.settings, corrections)
        initial = face_obstructions(uncorrected, {a.id: a for a in prepared})
        self.assertTrue(initial)
        corrected = compose(prepared, table, self.settings, corrections)
        self.assertGreater(corrected.spacing['visibility_attempts'], 0)
        self.assertLess(sum(corrected.spacing['face_coverage'].values()), sum(o[1] for o in initial))
        self.assertEqual(corrected.issues, ())
        for p in corrected.placements:
            original = next(a for a in prepared if a.id == p.athlete_id)
            self.assertEqual(p.source_body, original.body)
            self.assertAlmostEqual(p.body.width, original.body.width * p.scale)


class HybridWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.folder = self.root / 'Incoming/Team'
        write_sources(self.folder, athletes(3))
        self.job = new_job(self.folder.parent)
        self.job['settle_seconds'] = 0
        templates = Path(self.job['templates'])
        templates.mkdir(parents=True)
        with Image.new('RGB', (900, 300), 'navy') as image:
            image.save(templates / 'Team Background_default.jpg')
        with Image.new('RGBA', (900, 300)) as image:
            image.save(templates / 'Team Foreground_default.png')

    def test_detector_runs_once_per_source_and_warm_edits_do_not_decode(self):
        detector = FaceDetector()
        engine = DesktopEngine(self.root / 'cache.sqlite3', detector)
        self.addCleanup(engine.close)
        view = engine.view(self.job, None)
        self.addCleanup(view.close)
        self.assertIsNotNone(view.analysis.layout, view.analysis.report)
        self.assertEqual(view.analysis.layout.spacing['face_anchors'], 3)
        self.assertEqual(detector.calls, 3)
        changed = deepcopy(self.job)
        changed['job_settings']['head_spacing_ratio'] = 2.0
        with patch('pilot_teambuilder.measurements.load_png', side_effect=AssertionError('Second PNG decode')):
            updated = engine.view(changed, None)
            self.addCleanup(updated.close)
        self.assertNotEqual(updated.analysis.layout.source_pitch, view.analysis.layout.source_pitch)
        self.assertEqual(detector.calls, 3)
        self.assertEqual(updated.analysis.report['timings']['face_detection_seconds'], 0)

    def test_disk_cache_survives_restart_and_manual_correction_never_runs_detector(self):
        detector = FaceDetector()
        for attempt in range(2):
            engine = DesktopEngine(self.root / 'cache.sqlite3', detector)
            view = engine.view(self.job, None)
            self.assertIsNotNone(view.analysis.layout)
            view.close()
            engine.close()
        self.assertEqual(detector.calls, 3)
        self.job['teams'][0]['manifest']['athletes'][0]['manual_head'] = [165, 390, 235, 455]
        engine = DesktopEngine(self.root / 'cache.sqlite3', detector)
        self.addCleanup(engine.close)
        view = engine.view(self.job, None)
        self.addCleanup(view.close)
        self.assertEqual(detector.calls, 3)
        record = view.analysis.report['athletes'][0]
        self.assertEqual(record['detection_method'], 'hybrid-manual-v1')
        self.assertEqual(record['anchor'], (200, 416))

    def test_no_face_uncertain_face_and_native_failure_fall_back_without_review(self):
        cases = (FaceDetector(.1), FaceDetector(failure=DetectionUnavailable('CPU failed')))
        class Empty(FaceDetector):
            def detect(self, image):
                self.calls += 1
                return ()
        class Multiple(FaceDetector):
            def detect(self, image):
                return super().detect(image) * 2
        for index, detector in enumerate((*cases, Empty(), Multiple())):
            with self.subTest(index=index):
                engine = DesktopEngine(self.root / f'cache-{index}.sqlite3', detector)
                try:
                    view = engine.view(self.job, None)
                    try:
                        self.assertIsNotNone(view.analysis.layout, view.analysis.report)
                        self.assertEqual(view.analysis.report['status'], 'ready')
                        self.assertEqual(len(view.analysis.layout.placements), 3)
                        self.assertTrue(all(r['warnings'] for r in view.analysis.report['athletes']))
                    finally:
                        view.close()
                finally:
                    engine.close()

    def test_refresh_and_source_changes_invalidate_cached_face_geometry(self):
        detector = FaceDetector()
        with DetectionCache(self.root / 'cache.sqlite3') as disk:
            cache = MeasurementCache()
            entry = manifest_from_data(self.job['teams'][0]['manifest'], self.root).entries[0]
            first = cache.measure(entry, detector, disk, transparency=True, hybrid=True)
            cache.measure(entry, detector, disk, refresh=True, transparency=True, hybrid=True)
            self.assertEqual(detector.calls, 2)
            with Image.open(entry.path) as source:
                image = source.copy()
            image.putpixel((200, 600), (255, 20, 10, 255))
            image.save(entry.path)
            image.close()
            changed = cache.measure(entry, detector, disk, transparency=True, hybrid=True)
            self.assertEqual(detector.calls, 3)
            self.assertNotEqual(first.sha256, changed.sha256)

    def test_hybrid_team_auto_exports_and_restart_does_not_reprint(self):
        self.job['routes'] = [str(self.root / 'Print')]
        detector = FaceDetector()
        engine = ProductionEngine(self.root / 'state', detector)
        result = engine.tick(self.job, now=0)
        result = engine.tick(result['job'], now=1)
        self.assertTrue(all(s['state'] == 'Completed' for s in result['statuses'].values()), result)
        exports = list(Path(self.job['output']).glob('*.jpg'))
        self.assertEqual(len(exports), 1)
        self.assertEqual(len(list((self.root / 'Print').glob('*.jpg'))), 1)
        with Image.open(exports[0]) as image:
            self.assertEqual(image.size, (7800, 2400))
        engine.close()
        engine = ProductionEngine(self.root / 'state', detector)
        try:
            with patch.object(engine.engine, 'view', side_effect=AssertionError('Completed team rendered again')):
                again = engine.tick(result['job'], now=10)
            self.assertTrue(all(s['state'] == 'Completed' for s in again['statuses'].values()))
            self.assertEqual(list(Path(self.job['output']).glob('*.jpg')), exports)
        finally:
            engine.close()

    def test_job_migration_retains_manual_edits_reference_and_explicit_fallback(self):
        old = deepcopy(self.job)
        old['framing_version'] = 6
        old['job_settings'].pop('hybrid_placement')
        old['job_settings']['group_scale'] = 1.12
        old['teams'][0]['manifest']['corrections'] = {'offsets_in': {'athlete-0001': [.125, 0]}}
        updated = upgrade_job(old)
        self.assertEqual(updated['job_settings']['hybrid_placement'], 1)
        self.assertEqual(updated['teams'], old['teams'])
        self.assertEqual(updated['job_settings']['group_scale'], 1.12)
        self.assertEqual(upgrade_job(updated), updated)
        updated['job_settings']['hybrid_placement'] = 0
        self.assertEqual(upgrade_job(updated)['job_settings']['hybrid_placement'], 0)
        path = self.root / 'job.json'
        JobStore().save(updated, path)
        self.assertEqual(JobStore().load(path)['job_settings'], updated['job_settings'])


if __name__ == '__main__':
    unittest.main()
