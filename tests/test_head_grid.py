"""Uniform job spacing, half-gap row phases and maximal waist-safe group fit."""

from copy import deepcopy
from dataclasses import replace
from importlib.resources import files
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from test_adaptive_framing import uniform
from test_hybrid_placement import FaceDetector, anchored

from pilot_teambuilder.calibration import validate_reference
from pilot_teambuilder.composition import compose
from pilot_teambuilder.desktop_engine import DesktopEngine
from pilot_teambuilder.model import CompositionSettings, Corrections, Rect
from pilot_teambuilder.review import JobStore, new_job, select_preview_folder
from pilot_teambuilder.rows import RowTable
from pilot_teambuilder.spacing import row_spacing, row_staggers
from pilot_teambuilder.synthetic import athletes, write_sources


class HeadGridTests(unittest.TestCase):
    def setUp(self):
        self.settings = CompositionSettings(transparency_mode=1, hybrid_placement=1, foreground_framing=1,
                                            v_step_in=.125, v_max_drop_in=.5, head_spacing_ratio=2.5)
        self.reference = {'schema_version': 1, 'source': 'preview', 'team_name': 'Preview',
                          'canvas': [400, 1000], 'body_width': 160, 'body_height': 700,
                          'head_width': 80, 'head_height': 80, 'spacing_version': 1,
                          'face_width': 56, 'face_height': 50, 'torso_width': 120}

    def test_every_neighbor_and_row_uses_the_same_pitch_despite_different_torsos(self):
        people = anchored(21)
        people = [replace(a, torso=Rect(200 - (70 + i * 5) / 2, 400, 200 + (70 + i * 5) / 2, 500))
                  for i, a in enumerate(people)]
        layout = compose(people, RowTable({21: (11, 10)}), self.settings, reference=self.reference)
        pitch = layout.source_pitch * layout.global_scale
        for row in range(2):
            points = sorted(p.anchor[0] for p in layout.placements if p.row == row)
            for left, right in zip(points, points[1:]):
                self.assertAlmostEqual(right - left, pitch)
        self.assertEqual(len(set(layout.spacing['row_pitches'])), 1)

    def test_adjacent_rows_share_half_gap_phases_for_all_csv_sizes_and_large_teams(self):
        table = RowTable.load(files('pilot_teambuilder').joinpath('data/row_counts.csv'))
        for count in (*range(1, 46), 64, 100):
            with self.subTest(count=count):
                layout = compose(anchored(count), table, self.settings, reference=self.reference)
                pitch = layout.source_pitch * layout.global_scale
                for row in range(1, len(layout.row_counts)):
                    back = next(p.anchor[0] for p in layout.placements if p.row == row - 1)
                    front = next(p.anchor[0] for p in layout.placements if p.row == row)
                    self.assertAlmostEqual(abs((front - back) / pitch - round((front - back) / pitch)), .5)
                self.assertEqual(len({p.scale for p in layout.placements}), 1)
                self.assertTrue(all(self.settings.area.contains(p.head) for p in layout.placements))

    def test_same_parity_unequal_rows_stagger_and_odd_even_rows_stay_centered(self):
        for counts in ((9, 7), (10, 8), (9, 7, 5), (8, 8, 8), (9, 8, 9), (8, 9, 8), (9, 7, 8, 6)):
            with self.subTest(counts=counts):
                offsets = row_staggers(counts, 100)
                if all(a % 2 != b % 2 for a, b in zip(counts, counts[1:])):
                    self.assertEqual(offsets, [0] * len(counts))
                for i in range(1, len(counts)):
                    a = offsets[i - 1] / 100 - (counts[i - 1] - 1) / 2
                    b = offsets[i] / 100 - (counts[i] - 1) / 2
                    self.assertAlmostEqual(abs((a - b) - round(a - b)), .5)
                self.assertLessEqual(max(map(abs, offsets)), 50)

    def test_frozen_reference_prevents_a_different_teams_faces_or_torsos_redefining_spacing(self):
        first = anchored(9, 90)
        second = [replace(a, face=Rect(a.face.center_x - 35, a.face.top, a.face.center_x + 35, a.face.top + 60))
                  for a in anchored(9, 180)]
        one = compose(first, RowTable({9: (9,)}), self.settings, reference=self.reference)
        two = compose(second, RowTable({9: (9,)}), self.settings, reference=self.reference)
        self.assertEqual(one.source_pitch, two.source_pitch)
        self.assertEqual(one.source_row_separation, two.source_row_separation)
        self.assertTrue(two.spacing['job_reference'])

    def test_all_fallback_team_keeps_the_jobs_measured_grid(self):
        people = anchored(17)
        reference = row_spacing([people[:9], people[9:]], self.settings, self.reference)
        fallback = [replace(a, face=None, torso=None) for a in people]
        result = row_spacing([fallback[:9], fallback[9:]], self.settings, self.reference)
        self.assertEqual(reference[0], result[0])
        self.assertEqual(reference[1]['row_pitches'], result[1]['row_pitches'])
        self.assertEqual(result[1]['fallback_anchors'], 17)

    def test_manual_moves_and_manual_row_order_are_preserved_on_the_grid(self):
        people = anchored(17)
        rows = (tuple(a.id for a in people[:9]), tuple(a.id for a in people[9:]))
        base = compose(people, RowTable({17: (9, 8)}), self.settings, Corrections(rows=rows), reference=self.reference)
        changed = compose(people, RowTable({17: (9, 8)}), self.settings,
                          Corrections(rows=rows, offsets_in={people[4].id: (.125, 0)}), reference=self.reference)
        old = next(p for p in base.placements if p.athlete_id == people[4].id)
        new = next(p for p in changed.placements if p.athlete_id == people[4].id)
        self.assertAlmostEqual(old.scale, new.scale)
        self.assertAlmostEqual(new.anchor[0] - old.anchor[0], .125 * 300)
        self.assertEqual(sorted((p.row, p.slot, p.athlete_id) for p in base.placements),
                         sorted((p.row, p.slot, p.athlete_id) for p in changed.placements))

    def test_multi_row_fit_reaches_a_real_width_head_or_waist_boundary(self):
        table = RowTable.load(files('pilot_teambuilder').joinpath('data/row_counts.csv'))
        for count in (8, 17, 18, 21, 23, 27, 42, 64, 100):
            counts = (4, 4) if count == 8 else table.for_count(count)
            for y in (-.25, 0, .25):
                with self.subTest(count=count, y=y):
                    settings = replace(self.settings, hybrid_placement=0, y_offset_in=y)
                    layout = compose(uniform(count), RowTable({count: counts}), settings)
                    front = [p for p in layout.placements if p.row == len(counts) - 1]
                    fractions = [(settings.area.bottom - p.body.top) / p.body.height for p in front]
                    self.assertGreaterEqual(min(fractions), .5 - 1e-7)
                    width = max(p.body.right for p in layout.placements) - min(p.body.left for p in layout.placements)
                    head_span = max(p.head.bottom for p in layout.placements) - min(p.head.top for p in layout.placements)
                    self.assertTrue(abs(width - settings.area.width) < 1e-6 or
                                    abs(head_span - settings.area.height) < 1e-6 or abs(min(fractions) - .5) < 1e-6,
                                    (width, head_span, min(fractions)))
                    self.assertTrue(all(settings.area.contains(p.head) for p in layout.placements))
                    self.assertEqual(len({p.scale for p in layout.placements}), 1)

    def test_multi_row_fit_is_not_capped_by_a_taller_single_row_reference(self):
        settings = replace(self.settings, hybrid_placement=0)
        people = uniform(21)
        reference = dict(self.reference, canvas=[600, 1400], body_width=300, body_height=1800,
                         head_width=140, head_height=140, floor_y=1200)
        expected = compose(people, RowTable({21: (11, 10)}), settings)
        actual = compose(people, RowTable({21: (11, 10)}), settings, reference=reference)
        self.assertAlmostEqual(actual.global_scale, expected.global_scale)
        reduced = compose(people, RowTable({21: (11, 10)}), replace(settings, group_scale=.92), reference=reference)
        self.assertAlmostEqual(reduced.global_scale, actual.global_scale * .92)

    def test_optional_reference_fields_reject_invalid_measurements(self):
        for field in ('face_width', 'face_height', 'torso_width'):
            for bad in (0, -1, None, float('nan')):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(ValueError, 'sizing reference'):
                    validate_reference(dict(self.reference, **{field: bad}))


class ReferenceUpgradeTests(unittest.TestCase):
    def test_old_reference_is_enriched_from_its_own_team_once_without_losing_size_or_manual_edits(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            write_sources(root / 'Incoming/Other', athletes(9))
            reference_folder = root / 'Preview/Reference'
            write_sources(reference_folder, athletes(5))
            job = select_preview_folder(new_job(root / 'Incoming'), reference_folder)
            job['selected_team'] = next(i for i, t in enumerate(job['teams']) if t['manifest']['team_name'] == 'Other')
            templates = Path(job['templates']);templates.mkdir(parents=True)
            with Image.new('RGB', (900, 300), 'navy') as bg: bg.save(templates / 'Team Background_default.jpg')
            with Image.new('RGBA', (900, 300)) as fg: fg.save(templates / 'Team Foreground_default.png')
            detector = FaceDetector()
            engine = DesktopEngine(root / 'detections.sqlite3', detector)
            try:
                first = engine.view(job, None)
                reference = deepcopy(first.composition_reference)
                first.close()
                self.assertEqual(reference['source'], str(reference_folder))
                self.assertEqual(reference['face_width'], 50)
                self.assertEqual(reference['face_height'], 48)
                legacy = {k: v for k, v in reference.items() if k not in ('spacing_version', 'face_width', 'face_height', 'torso_width')}
                job['composition_reference'] = legacy
                calls = detector.calls
                with patch('pilot_teambuilder.measurements.load_png', side_effect=AssertionError('Upgrade must reuse cached measurements')):
                    upgraded = engine.view(job, None)
                self.assertEqual(upgraded.composition_reference, reference)
                self.assertEqual(detector.calls, calls)
                upgraded.close()
                job['composition_reference'] = reference
                path = root / 'Saved.json';JobStore().save(job, path)
                self.assertEqual(JobStore().load(path)['composition_reference'], reference)
                with patch.object(engine, '_measure_reference', side_effect=AssertionError('Frozen reference must not remeasure')):
                    again = engine.view(job, None)
                again.close()
            finally:
                engine.close()


if __name__ == '__main__':
    unittest.main()
