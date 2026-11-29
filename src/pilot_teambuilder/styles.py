"""Job-scoped spacing for large teams without changing smaller team defaults."""

from dataclasses import fields
from math import isfinite
from pathlib import Path

from .model import CompositionSettings
from .rows import RowTable

# Initial production look approved from the operator's adjusted three-row preview.
# These are style preferences; the normal proportional width/top/waist fit remains.
LARGE_DEFAULTS = {'head_spacing_ratio': 3.85, 'row_separation_heads': 1.25,
                  'overlap_fraction': .09, 'y_offset_in': .25, 'x_offset_in': 0,
                  'v_step_in': .125, 'v_max_drop_in': .5}


def default_large_style():
    return {'enabled': True, 'settings': dict(LARGE_DEFAULTS)}


def validate_large_style(style):
    if style is None:
        return
    if (not isinstance(style, dict) or set(style) != {'enabled', 'settings'}
            or type(style['enabled']) is not bool or not isinstance(style['settings'], dict)
            or set(style['settings']) - set(LARGE_DEFAULTS)
            or any(type(v) not in (int, float) for v in style['settings'].values())):
        raise ValueError('Invalid large-team spacing style.')
    CompositionSettings(**style['settings']).validate()


def row_counts(job, team, table=None):
    active = sum(not a.get('excluded', False) for a in team['manifest']['athletes'])
    if not active:
        return ()
    manual = team['manifest'].get('corrections', {}).get('rows')
    if manual:
        return tuple(len(row) for row in manual)
    if team.get('requested_rows') is not None:
        from .review import requested_distribution
        return requested_distribution(active, team['requested_rows'], ())
    table = table or RowTable.load(Path(job['row_csv']) if job.get('row_csv')
                                   else Path(__file__).parent / 'data/row_counts.csv')
    return table.for_count(active)


def large_style_applies(job, team, table=None):
    settings = job.get('job_settings') or team['manifest'].get('settings', {})
    style = job.get('large_team_style')
    validate_large_style(style)
    return bool(style and style.get('enabled') and settings.get('transparency_mode') and settings.get('hybrid_placement')
                and len(row_counts(job, team, table)) >= 3)


def validate_team_overrides(overrides):
    if (not isinstance(overrides, dict) or set(overrides) - {f.name for f in fields(CompositionSettings)}
            or any(type(v) not in (int, float) for v in overrides.values())):
        raise ValueError('Invalid team layout overrides.')
    if any(not isfinite(v) for v in overrides.values()):
        raise ValueError('Team layout overrides must be finite.')


def effective_settings(job, team, table=None):
    settings = dict(job.get('job_settings') or team['manifest'].get('settings', {}))
    if large_style_applies(job, team, table):
        settings.update(LARGE_DEFAULTS | job['large_team_style']['settings'])
    overrides = team.get('settings_override', {})
    validate_team_overrides(overrides)
    settings.update(overrides)
    CompositionSettings(**settings).validate()
    return settings
