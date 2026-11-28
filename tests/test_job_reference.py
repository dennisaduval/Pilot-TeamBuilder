"""A preview defines capture-space spacing once; other teams cannot renormalize it."""

import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from PIL import Image, ImageDraw
from test_adaptive_framing import uniform
from test_fast_placement import NoDetector

from pilot_teambuilder.calibration import validate_reference
from pilot_teambuilder.composition import compose
from pilot_teambuilder.desktop_engine import DesktopEngine
from pilot_teambuilder.model import CompositionSettings, Rect
from pilot_teambuilder.review import JobStore, new_job, select_preview_folder
from pilot_teambuilder.rows import RowTable
from pilot_teambuilder.synthetic import athletes, write_sources


class JobReferenceTests(unittest.TestCase):
    def setUp(self):
        self.settings = CompositionSettings(transparency_mode=1, foreground_framing=1, v_step_in=.125, v_max_drop_in=.5)
        self.reference = {'schema_version': 1, 'source': 'preview', 'team_name': 'Reference', 'canvas': [600, 1400],
                          'body_width': 300, 'body_height': 1000, 'head_width': 140, 'head_height': 140}

    def test_pose_widths_do_not_recompute_overlap_or_row_spacing(self):
        narrow = uniform(4)
        wide = [replace(a, body=Rect(20, 200, 580, 1200)) for a in narrow]
        first = compose(narrow, RowTable({4: (4,)}), self.settings, reference=self.reference)
        second = compose(wide, RowTable({4: (4,)}), self.settings, reference=self.reference)
        self.assertEqual(first.source_pitch, 255)
        self.assertEqual(first.source_pitch, second.source_pitch)
        self.assertEqual(first.source_row_separation, second.source_row_separation)
        self.assertEqual(first.global_scale, second.global_scale)
        for a, b in zip(first.placements, second.placements):
            self.assertEqual(a.head.center_x, b.head.center_x)

    def test_shorter_teams_retain_natural_capture_scale(self):
        standard = uniform(3)
        short = [replace(a, body=Rect(100, 400, 400, 1200), head=Rect(180, 400, 320, 512), relative_height=800) for a in standard]
        before = compose(standard, RowTable({3: (3,)}), self.settings, reference=self.reference)
        after = compose(short, RowTable({3: (3,)}), self.settings, reference=self.reference)
        self.assertAlmostEqual(before.global_scale, after.global_scale)
        self.assertAlmostEqual(after.placements[0].body.height, before.placements[0].body.height * .8)

    def test_preview_overlap_is_not_silently_overridden_by_proxy_head_width(self):
        reference = dict(self.reference, body_width=200)
        settings = replace(self.settings, overlap_fraction=.5)
        layout = compose(uniform(3), RowTable({3: (3,)}), settings, reference=reference)
        self.assertEqual(layout.source_pitch, 100)
        centers = sorted(p.head.center_x for p in layout.placements)
        self.assertAlmostEqual(centers[1] - centers[0], 100 * layout.global_scale)

    def test_width_and_top_safety_can_reduce_the_shared_baseline(self):
        small = compose(uniform(3), RowTable({3: (3,)}), self.settings, reference=self.reference)
        wide = compose(uniform(16), RowTable({16: (16,)}), self.settings, reference=self.reference)
        multiple = compose(uniform(27), RowTable({27: (9, 9, 9)}), self.settings, reference=self.reference)
        self.assertLess(wide.global_scale, small.global_scale)
        self.assertLess(multiple.global_scale, small.global_scale)
        for layout in (small, wide, multiple):
            self.assertEqual(layout.source_pitch, 255)
            self.assertTrue(all(self.settings.area.contains(p.head) for p in layout.placements))
            self.assertEqual(len({p.scale for p in layout.placements}), 1)

    def test_job_size_reduction_applies_equally_to_wide_and_small_teams(self):
        for count in (3, 16):
            with self.subTest(count=count):
                people = uniform(count)
                table = RowTable({count: (count,)})
                original = compose(people, table, self.settings, reference=self.reference)
                reduced = compose(people, table, replace(self.settings, group_scale=.92), reference=self.reference)
                self.assertAlmostEqual(reduced.global_scale, original.global_scale * .92)

    def test_explicit_preview_reference_survives_selection_and_saved_job(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            actual = root / 'Incoming/Actual'
            preview = root / 'Preview/Reference'
            write_sources(actual, athletes(4))
            write_sources(preview, athletes(3))
            job = select_preview_folder(new_job(actual.parent), preview)
            job['selected_team'] = next(i for i, t in enumerate(job['teams']) if t['manifest']['team_name'] == 'Actual')
            engine = DesktopEngine(root / 'cache.sqlite3', NoDetector())
            try:
                first = engine.view(job, None)
                self.assertEqual(first.composition_reference['source'], str(preview))
                job['composition_reference'] = deepcopy(first.composition_reference)
                first.close()
                path = root / 'saved.json'
                JobStore().save(job, path)
                restored = JobStore().load(path)
                self.assertEqual(restored['composition_reference'], job['composition_reference'])
                restored['selected_team'] = 1 - restored['selected_team']
                second = engine.view(restored, None)
                self.assertEqual(second.composition_reference, job['composition_reference'])
                second.close()
            finally:
                engine.close()

    def test_faint_reflection_and_edges_do_not_change_fit_but_pixels_are_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            clean = root / 'Incoming/Clean'
            noise = root / 'Incoming/Faint reflection'
            write_sources(clean, athletes(3))
            write_sources(noise, athletes(3))
            for path in noise.glob('*.png'):
                with Image.open(path) as original:
                    image = original.copy()
                draw = ImageDraw.Draw(image)
                draw.rectangle((0, 972, 399, 999), fill=(30, 80, 120, 8))
                draw.rectangle((0, 500, 10, 800), fill=(30, 80, 120, 8))
                image.save(path)
                image.close()
            engine = DesktopEngine(root / 'cache.sqlite3', NoDetector())
            try:
                job = new_job(clean.parent)
                views = []
                for index in range(2):
                    job['selected_team'] = index
                    view = engine.view(job, None)
                    views.append(view)
                    job['composition_reference'] = view.composition_reference
                self.assertEqual(views[0].analysis.layout.source_pitch, views[1].analysis.layout.source_pitch)
                self.assertAlmostEqual(views[0].analysis.layout.global_scale, views[1].analysis.layout.global_scale)
                noisy = views[1].analysis.layout
                self.assertTrue(any(p.source_body.width > p.fitting_body.width / p.scale for p in noisy.placements))
                self.assertTrue(all(p.source_visible is None for p in noisy.placements))
                for view in views:
                    view.close()
            finally:
                engine.close()

    def test_invalid_reference_measurements_have_a_specific_remedy(self):
        for value in (-1, float('nan'), None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'sizing reference'):
                validate_reference(dict(self.reference, body_width=value))
