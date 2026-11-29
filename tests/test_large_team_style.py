"""The approved three-row look must not change smaller team spacing."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from test_hybrid_placement import anchored

from pilot_teambuilder.composition import compose
from pilot_teambuilder.model import CompositionSettings
from pilot_teambuilder.review import JobStore, ReviewSession, new_job, upgrade_job
from pilot_teambuilder.rows import RowTable
from pilot_teambuilder.styles import LARGE_DEFAULTS, effective_settings, large_style_applies
from pilot_teambuilder.synthetic import athletes, write_sources


class LargeTeamStyleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for name, count in (('Small', 9), ('Two', 17), ('Large', 42)):
            write_sources(self.root / 'Incoming' / name, athletes(count))
        self.job = new_job(self.root / 'Incoming')

    def team(self, name):
        return next(t for t in self.job['teams'] if t['manifest']['team_name'] == name)

    def test_only_three_or_more_rows_receive_approved_spacing(self):
        for name, expected in (('Small', False), ('Two', False), ('Large', True)):
            with self.subTest(name=name):
                team = self.team(name)
                self.assertEqual(large_style_applies(self.job, team), expected)
                values = effective_settings(self.job, team)
                if expected:
                    self.assertTrue(all(values[k] == v for k, v in LARGE_DEFAULTS.items()))
                else:
                    self.assertEqual(values, self.job['job_settings'])

    def test_editing_large_team_spacing_does_not_change_small_defaults(self):
        self.job['selected_team'] = self.job['teams'].index(self.team('Large'))
        session = ReviewSession(self.job)
        small_before = effective_settings(session.job, self.team('Small'))
        session.settings({'head_spacing_ratio': 3.6, 'row_separation_heads': 1.375, 'group_scale': .92})
        self.assertEqual(session.job['large_team_style']['settings']['head_spacing_ratio'], 3.6)
        self.assertEqual(session.job['large_team_style']['settings']['row_separation_heads'], 1.375)
        small_after = effective_settings(session.job, self.team('Small'))
        for key in LARGE_DEFAULTS:
            self.assertEqual(small_after.get(key), small_before.get(key))
        self.assertEqual(small_after['group_scale'], .92, 'Overall size remains job-wide')

    def test_manual_requested_rows_and_exclusions_choose_the_correct_style(self):
        team = self.team('Two')
        team['requested_rows'] = 3
        self.assertTrue(large_style_applies(self.job, team))
        team.pop('requested_rows')
        team['manifest']['corrections'] = {'rows': [[a['id']] for a in team['manifest']['athletes']]}
        self.assertTrue(large_style_applies(self.job, team))
        team['manifest'].pop('corrections')
        for athlete in self.team('Large')['manifest']['athletes'][16:]:
            athlete.update(excluded=True, exclusion_reason='Operator choice')
        self.assertFalse(large_style_applies(self.job, self.team('Large')))

    def test_preferences_persist_and_opt_out_is_not_reenabled(self):
        self.job['large_team_style']['enabled'] = False
        path = self.root / 'job.json'
        JobStore().save(self.job, path)
        restored = upgrade_job(JobStore().load(path))
        self.assertFalse(restored['large_team_style']['enabled'])
        self.assertEqual(effective_settings(restored, self.team('Large')), self.job['job_settings'])
        old = deepcopy(self.job)
        old.pop('large_team_style')
        old['framing_version'] = 7
        migrated = upgrade_job(old)
        self.assertEqual(migrated['large_team_style']['settings'], LARGE_DEFAULTS)
        self.assertEqual(migrated['teams'], old['teams'])
        self.assertEqual(migrated['job_settings'], old['job_settings'])

    def test_42_and_extended_teams_fit_with_one_scale_and_intact_sources(self):
        table = RowTable.load(Path(__file__).parents[1] / 'src/pilot_teambuilder/data/row_counts.csv')
        settings = CompositionSettings(transparency_mode=1, hybrid_placement=1, foreground_framing=1, **LARGE_DEFAULTS)
        for count in (27, 42, 45, 64, 100):
            with self.subTest(count=count):
                people = anchored(count)
                layout = compose(people, table, settings)
                self.assertEqual(len(layout.placements), count)
                self.assertEqual(layout.issues, ())
                self.assertEqual(len({p.scale for p in layout.placements}), 1)
                self.assertTrue(all(settings.area.contains(p.head) for p in layout.placements))
                self.assertTrue(all(p.source_visible is None for p in layout.placements))
                self.assertEqual(layout, compose(list(reversed(people)), table, settings))
        regular = compose(anchored(42), table, replace(settings, **{'head_spacing_ratio': 1.65, 'row_separation_heads': 1.5}))
        large = compose(anchored(42), table, settings)
        self.assertGreater(large.source_pitch, regular.source_pitch)
        width = max(p.fitting_body.right for p in large.placements) - min(p.fitting_body.left for p in large.placements)
        self.assertAlmostEqual(width, settings.area.width)


if __name__ == '__main__':
    unittest.main()
