"""Face-centered row rhythm with bounded upper-body overlap adjustments."""

from statistics import median


def row_spacing(rows, settings, reference=None):
    """Return centered source-space positions; never rescale an individual.

    Frozen job measurements establish one pitch for every row. Upper-body
    overlap can adjust that pitch by 20%; individual neighbors cannot change
    the grid. Face clearance wins without changing incoming proportions.
    """
    faces = [a.face for row in rows for a in row if a.face is not None]
    reference = reference or {}
    if not faces and not reference.get('face_width'):
        return None
    face_width = reference.get('face_width') or median(f.width for f in faces)
    face_height = reference.get('face_height') or median(f.height for f in faces)
    base = face_width * settings.head_spacing_ratio
    widths = [a.torso.width for row in rows for a in row if a.torso is not None]
    width = reference.get('torso_width') or (median(widths) if widths else None)
    target = width * (1 - settings.overlap_fraction) if width else base
    pitch = base + min(base * .2, max(-base * .2, (target - base) * .5))
    for row in rows:
        for left, right in zip(row, row[1:]):
            if left.face is not None and right.face is not None:
                clearance = left.face.right - left.anchor[0] + right.anchor[0] - right.face.left + face_width * 0.15
                pitch = max(pitch, clearance)
    positions = [[(slot - (len(row) - 1) / 2) * pitch for slot in range(len(row))] for row in rows]
    return positions, {
        'method': 'job-head-grid-v2',
        'face_anchors': len(faces),
        'fallback_anchors': sum(len(row) for row in rows) - len(faces),
        'base_pitch': base,
        'row_pitches': [pitch] * len(rows),
        'minimum_pitch': pitch,
        'maximum_pitch': pitch,
        'representative_face_height': face_height,
        'job_reference': bool(reference.get('face_width')),
    }


def row_staggers(counts, pitch):
    """Half-pitch phases put adjacent rows in each other's head gaps.

    Odd/even rows naturally alternate phases and stay centered. Same-parity
    rows need an explicit half-step, even when their counts are unequal.
    Alternating signs avoid a cumulative sideways drift in longer formations.
    """
    offsets, previous = [], None
    for row, count in enumerate(counts):
        phase = ((count - 1) / 2) % 1
        offset = 0.0
        if previous is not None and phase == previous:
            offset = pitch / 2 * (1 if row % 2 else -1)
            phase = (phase + .5) % 1
        offsets.append(offset)
        previous = phase
    return offsets


def face_obstructions(layout, athletes):
    """Approximate actual alpha coverage of central faces in final paint order.

    Small cached grids avoid decoding PNGs during repeated geometry attempts.
    Body rectangles only cull work; they never establish face obstruction.
    """
    found = []
    for index, back in enumerate(layout.placements):
        if back.face is None:
            continue
        face = back.face
        candidates = [(front, athletes[front.athlete_id].alpha_mask)
                      for front in layout.placements[index + 1:]
                      if front.body.overlaps(face) and athletes[front.athlete_id].alpha_mask is not None]
        if not candidates:
            continue
        covered, rows = 0, set()
        for iy in range(9):
            y = face.top + face.height * (0.12 + (iy + .5) / 9 * .76)
            for ix in range(9):
                x = face.left + face.width * (0.12 + (ix + .5) / 9 * .76)
                for front, mask in candidates:
                    if mask.at((x - front.x) / front.scale, (y - front.y) / front.scale) >= 96:
                        covered += 1
                        rows.add(front.row)
                        break
        if covered / 81 > .12:
            found.append((back.athlete_id, covered / 81, any(row != back.row for row in rows)))
    return found
