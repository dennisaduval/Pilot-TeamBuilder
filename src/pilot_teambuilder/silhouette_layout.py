"""Fast alpha-based formation. All source pixels receive the same team scale."""

from dataclasses import replace
from math import isfinite
from statistics import median

from .framing import choose_scale, scale_windows
from .calibration import validate_reference
from .model import ART_SIZE, PPI, Layout, Placement, Rect
from .spacing import face_obstructions, row_spacing, row_staggers


def compose_silhouettes(active, rows, counts, settings, corrections, fixed_scale, reference=None, *, _attempt=0, _requested=None):
    from .composition import transform

    area = settings.area
    original_active, original_rows = active, rows
    validate_reference(reference)
    if fixed_scale is not None and (not isfinite(fixed_scale) or fixed_scale <= 0):
        raise ValueError("Job size must be positive and finite. Reset automatic fit.")
    originals = {a.id: a.body for a in active}
    hybrid = bool(settings.hybrid_placement and (any(a.face is not None for a in active) or reference and reference.get('face_width')))
    planned = {}
    for a in active:
        core = a.core or a.body
        if not a.body.contains(core):
            raise ValueError('Placement core lies outside source bounds.')
        head = a.head
        if reference and not hybrid:
            height = min(reference['head_height'], a.body.bottom - head.top)
            half = min(reference['head_width'] / 2, a.body.width / 2)
            center = min(max(head.center_x, a.body.left + half), a.body.right - half)
            head = Rect(center - half, head.top, center + half, head.top + height)
        planned[a.id] = replace(a, body=core, head=head)
    active = [planned[a.id] for a in active]
    rows = [[planned[a.id] for a in row] for row in rows]
    adapted = row_spacing(rows, settings, reference) if hybrid else None
    spacing_info = adapted[1] if adapted else {'method': 'silhouette-reference', 'face_anchors': 0, 'fallback_anchors': len(active)}
    # The preview's source-space pitch and head band are frozen for the job.
    # Poses on another team cannot silently change the overlap/row spacing.
    width = reference['body_width'] if reference else median(a.body.width for a in active)
    pitch = width * (1 - settings.overlap_fraction)
    if settings.hybrid_placement and not adapted:
        # The main head-spacing control also works without a native detector.
        pitch *= settings.head_spacing_ratio / 1.65
    if reference is None:
        pitch = max(pitch, max(a.head.width for a in active) * 1.05)
    representative_head = reference['head_height'] if reference else median(a.head.height for a in active)
    if adapted:
        pitch = median(spacing_info['row_pitches'])
        representative_head = spacing_info['representative_face_height'] * 1.35
    staggers = row_staggers(counts, pitch)
    spacing_info['row_staggers'] = staggers
    raw = []
    for ri, row in enumerate(rows):
        center = (len(row) - 1) / 2
        max_edge = max(0, center - (0.5 if len(row) % 2 == 0 else 0))
        step = min(settings.v_step_in, settings.v_max_drop_in / max_edge) if max_edge else 0
        for slot, a in enumerate(row):
            edge = max(0, abs(slot - center) - (0.5 if len(row) % 2 == 0 else 0))
            dx, dy = corrections.offsets_in.get(a.id, (0, 0))
            if not all(isfinite(v) for v in (dx, dy)):
                raise ValueError("Individual moves must be finite inches. Reset placement.")
            ax, ay = a.anchor if hybrid and a.anchor else (a.head.center_x, a.head.top)
            position = adapted[0][ri][slot] if adapted else (slot - center) * pitch
            x = position + staggers[ri] - ax
            # Align actual alpha tops, not differently sized head boxes. Every
            # successive slot is lower, without a flat outer section at the cap.
            y = ri * representative_head * settings.row_separation_heads - ay
            raw.append((a, ri, slot, x, y, dx * PPI, (dy + edge * step) * PPI))

    def placed(scale):
        result = []
        for a, ri, slot, x, y, dx, dy in raw:
            px, py = x * scale + dx, y * scale + dy
            result.append((a, ri, slot, px, py, transform(a.body, scale, px, py), transform(a.head, scale, px, py)))
        return result

    anchor = (area.top + area.bottom) / 2 - PPI / 8
    # Each edge is linear in scale: source_coordinate * scale + inch_offset.
    # Pairwise inequalities produce the exact feasible interval, avoiding a
    # shrink-only heuristic and preserving the front-row center-line anchor.
    lower = 0.0

    def limit(upper_edges, lower_edges, available):
        nonlocal lower
        bound = float("inf")
        for upper_coord, upper_move in upper_edges:
            for lower_coord, lower_move in lower_edges:
                slope, offset = upper_coord - lower_coord, upper_move - lower_move
                if slope > 0:
                    bound = min(bound, (available - offset) / slope)
                elif slope < 0:
                    lower = max(lower, (available - offset) / slope)
                elif offset > available + 1e-7:
                    raise ValueError("Individual moves exceed the placement box. Choose Reset placement.")
        return bound

    left_edges = [(x + min(a.body.left, a.head.left), dx) for a, _, _, x, _, dx, _ in raw]
    right_edges = [(x + max(a.body.right, a.head.right), dx) for a, _, _, x, _, dx, _ in raw]
    top_edges = [(y + a.head.top, dy) for a, _, _, _, y, _, dy in raw]
    bottom_edges = [(y + a.head.bottom, dy) for a, _, _, _, y, _, dy in raw]
    front_edges = [(y + a.head.bottom, dy) for a, ri, _, _, y, _, dy in raw if ri == len(rows) - 1]
    front = [(a, y, dy) for a, ri, _, _, y, _, dy in raw if ri == len(rows) - 1]
    cover_line = settings.foreground_line_in * PPI or area.bottom
    def frame(a):
        if reference and reference.get('floor_y', 0) > a.head.top:
            return a.head.top, reference['floor_y'] - a.head.top
        return a.body.top, a.body.height
    waist = [(y + frame(a)[0] + frame(a)[1] * 0.5, dy, 1) for a, y, dy in front]
    quarter = [(y + frame(a)[0] + frame(a)[1] * 0.75, dy, -1) for a, y, dy in front]
    anchor_lines = [(-coord, anchor - move) for coord, move in front_edges]

    def lowest(lines, scale):
        return min(lines, key=lambda line: line[0] * scale + line[1])

    limits = {"width": limit(right_edges, left_edges, area.width),
              "head_envelope": limit(bottom_edges, top_edges, area.height)}
    # Single-row heads keep the established center-line anchor. Multi-row teams
    # may use the full vertical box: translation still clamps all heads inside,
    # and the exact waist window decides how far the group can grow.
    limits['head_top'] = (limit(front_edges, top_edges, anchor - area.top) if len(rows) == 1
                          else limits['head_envelope'])
    hard_cap = min(limits[k] for k in ("width", "head_top", "head_envelope"))
    if not isfinite(hard_cap) or hard_cap <= 0 or lower > hard_cap + 1e-7:
        raise ValueError("Individual moves leave no room for this formation. Choose Reset placement.")
    preferred_lines = [(m, b + settings.y_offset_in * PPI) for m, b in anchor_lines]
    top_lines = [(-coord, area.top - move) for coord, move in top_edges]
    bottom_lines = [(-coord, area.bottom - move) for coord, move in bottom_edges]

    def translation(scale):
        preferred = lowest(preferred_lines, scale)
        floor = max(top_lines, key=lambda line: line[0] * scale + line[1])
        ceiling = lowest(bottom_lines, scale)
        return lowest([max([preferred, floor], key=lambda line: line[0] * scale + line[1]), ceiling], scale)

    lines = preferred_lines + top_lines + bottom_lines
    waist_windows = scale_windows(lines, translation, waist, cover_line)
    waist_cap = max((hi for _, hi in waist_windows), default=0)
    limited_vertical_move = False
    if waist_cap <= 0 and settings.y_offset_in > 0:
        # A downward move can put even the heads on the cover line. Limit that
        # requested translation instead of holding an otherwise usable team.
        preferred_lines = anchor_lines
        lines = preferred_lines + top_lines + bottom_lines
        waist_windows = scale_windows(lines, translation, waist, cover_line)
        waist_cap = max((hi for _, hi in waist_windows), default=0)
        limited_vertical_move = True
    if not isfinite(waist_cap) or waist_cap <= 0:
        raise ValueError("Cannot fit waist-up framing. Check the foreground cover line and source silhouettes.")
    if len(rows) > 1:
        # The production rule for larger teams is the widest legal fit down to
        # the front row's waist, not a 90% single-row/reference size preference.
        # Use the exact waist/width/top interval; never resize individuals.
        windows = [(max(lo, lower), min(hi, hard_cap)) for lo, hi in waist_windows
                   if max(lo, lower) <= min(hi, hard_cap) and min(hi, hard_cap) > 0]
        if not windows:
            raise ValueError('Cannot fit all rows above the waist and inside the placement box. Adjust spacing or placement.')
        largest = max(hi for _, hi in windows)
        desired = largest * settings.group_scale
        limits['front_framing'] = min(waist_cap, desired)
    else:
        # Single-row teams retain the established job size reference. Smaller
        # athletes are not enlarged just to enforce a three-quarter minimum.
        windows = scale_windows(lines, translation, waist + quarter, cover_line, lower=lower, upper=hard_cap)
        minimum_range_scale = min((lo for lo, _ in windows), default=0)
        job_cap = waist_cap
        if reference:
            h, hh = reference['body_height'], reference['head_height']
            ref_lines = [(-hh, anchor + settings.y_offset_in * PPI), (0, area.top), (-hh, area.bottom)]
            def ref_translation(scale):
                preferred, floor, ceiling = ref_lines
                return lowest([max([preferred, floor], key=lambda line: line[0] * scale + line[1]), ceiling], scale)
            ref_windows = scale_windows(ref_lines, ref_translation, [(h * 0.5, 0, 1)], cover_line)
            candidate_cap = max((hi for _, hi in ref_windows), default=waist_cap)
            if isfinite(candidate_cap) and candidate_cap > 0:
                job_cap = min(waist_cap, candidate_cap)
        preferred_cap = job_cap * (1 if reference else settings.group_scale)
        if reference:
            windows = [(lo, min(hi, preferred_cap)) for lo, hi in windows if lo <= min(hi, preferred_cap)]
        if not windows:
            cap = min(hard_cap, preferred_cap) if reference else hard_cap
            windows = [(max(lo, lower), min(hi, cap)) for lo, hi in waist_windows
                       if max(lo, lower) <= min(hi, cap) and min(hi, cap) > 0]
        if not windows:
            raise ValueError('Placement leaves no room above the foreground cover line. Choose Reset placement or adjust the cover line.')
        desired = min(job_cap, preferred_cap) if reference else min(waist_cap, max(minimum_range_scale, preferred_cap))
        if reference:
            baseline = choose_scale(windows, desired)
            desired = min(job_cap, baseline * settings.group_scale)
            cap = min(hard_cap, job_cap)
            windows = [(max(lo, lower), min(hi, cap)) for lo, hi in waist_windows
                       if max(lo, lower) <= min(hi, cap) and min(hi, cap) > 0]
        limits['front_framing'] = desired
    scale = choose_scale(windows, desired)
    points = placed(scale)
    left, right = min(min(p[5].left, p[6].left) for p in points), max(max(p[5].right, p[6].right) for p in points)
    top, bottom = min(p[6].top for p in points), max(p[6].bottom for p in points)
    if right - left > area.width + 1 or bottom - top > area.height + 1:
        raise ValueError("Individual moves exceed the whole placement box. Choose Reset placement to restore the formation.")
    centers = [(p[3] + p[0].anchor[0] * scale) if hybrid and p[0].anchor else p[6].center_x for p in points]
    ox = area.center_x - (min(centers) + max(centers)) / 2 + settings.x_offset_in * PPI
    # Match the established design anchor; bodies extend intact behind the FG.
    front_bottom = max(p[6].bottom for p in points if p[1] == len(rows) - 1)
    oy = anchor - front_bottom + (0 if limited_vertical_move else settings.y_offset_in * PPI)
    ox = min(max(ox, area.left - left), area.right - right)
    oy = min(max(oy, area.top - top), area.bottom - bottom)
    points.sort(key=lambda p: (p[1], -abs(p[2] - (counts[p[1]] - 1) / 2), p[0].relative_height, p[0].id))
    placements = []
    for a, ri, slot, x, y, _, _ in points:
        x, y = x + ox, y + oy
        placements.append(Placement(a.id, ri, slot, scale, x, y,
                                    transform(originals[a.id], scale, x, y), transform(a.head, scale, x, y),
                                    a.image_size, originals[a.id], fitting_body=transform(a.body, scale, x, y),
                                    anchor=(x + a.anchor[0] * scale, y + a.anchor[1] * scale) if a.anchor else None,
                                    face=transform(a.face, scale, x, y) if a.face else None))
    fractions = [(cover_line - (p.y + frame(planned[p.athlete_id])[0] * p.scale)) /
                 (frame(planned[p.athlete_id])[1] * p.scale) for p in placements if p.row == len(rows) - 1]
    notes = ("The downward move was limited to retain waist-up framing.",) if limited_vertical_move else ()
    if max(fractions) > 0.75 + 1e-7:
        notes += ("The selected rows and placement limits require more than three-quarter framing for this team.",)
    layout = Layout(tuple(placements), counts, scale, (), clip=Rect(0, 0, *ART_SIZE),
                  reference_scale=waist_cap, fit_limits=limits,
                  framing={"cover_line_in": cover_line / PPI,
                           "minimum_front_fraction": min(fractions), "maximum_front_fraction": max(fractions)},
                  fit_notes=notes, source_pitch=pitch,
                  source_row_separation=representative_head * settings.row_separation_heads, spacing=spacing_info)
    if hybrid:
        obstructions = face_obstructions(layout, planned)
        layout.spacing['obscured_faces'] = len(obstructions)
        layout.spacing['face_coverage'] = {name: fraction for name, fraction, _ in obstructions}
        layout.spacing['visibility_attempts'] = _attempt
        if obstructions and _attempt < 3:
            requested = _requested or settings
            # Try at most +15% head pitch and +25% row separation. Refit the
            # whole group each time; inch offsets and source proportions stay.
            cross_row = any(o[2] for o in obstructions)
            updated = replace(settings,
                              head_spacing_ratio=requested.head_spacing_ratio if cross_row else min(4, requested.head_spacing_ratio * (1 + .05 * (_attempt + 1))),
                              overlap_fraction=requested.overlap_fraction if cross_row else max(0, requested.overlap_fraction - .05 * (_attempt + 1)),
                              row_separation_heads=requested.row_separation_heads * (1 + (.25 / 3 * (_attempt + 1) if any(o[2] for o in obstructions) else 0)))
            try:
                candidate = compose_silhouettes(original_active, original_rows, counts, updated, corrections,
                                                fixed_scale, reference, _attempt=_attempt + 1, _requested=requested)
            except ValueError:
                candidate = None
            current_score = (sum(f > .3 for _, f, _ in obstructions), sum(f for _, f, _ in obstructions))
            candidate_coverage = candidate.spacing.get('face_coverage', {}).values() if candidate else ()
            candidate_score = (sum(f > .3 for f in candidate_coverage), sum(candidate_coverage))
            if candidate and candidate_score < current_score:
                note = 'Spacing adjusted automatically to protect face visibility.'
                return replace(candidate, fit_notes=candidate.fit_notes + ((note,) if note not in candidate.fit_notes else ()))
        if obstructions:
            layout = replace(layout, fit_notes=layout.fit_notes + ('Check face visibility: automatic spacing reached its adjustment limit.',),
                             issues=tuple(f'{name}: face is substantially covered after automatic spacing. Increase head/row spacing or move this athlete.'
                                          for name, fraction, _ in obstructions if fraction > .3))
    return layout
