"""Face-centered row rhythm with bounded upper-body overlap adjustments."""

from statistics import median


def row_spacing(rows, settings):
    """Return centered source-space positions; never rescale an individual.

    A typical face establishes the job's spacing style. Torso profiles may
    adjust a row's pitch by 20%, then neighbors by 10%. Face clearance wins
    over requested overlap. A single wide elbow/prop cannot set row pitch.
    """
    faces = [a.face for row in rows for a in row if a.face is not None]
    if not faces:
        return None
    face_width = median(f.width for f in faces)
    face_height = median(f.height for f in faces)
    base = face_width * settings.head_spacing_ratio
    positions, pitches, actual = [], [], []
    for row in rows:
        widths = [a.torso.width for a in row if a.torso is not None]
        target = median(widths) * (1 - settings.overlap_fraction) if widths else base
        # Blend toward torso overlap instead of replacing the head preference.
        # Otherwise small slider edits can be exactly cancelled by adaptation.
        pitch = base + min(base * .2, max(-base * .2, (target - base) * .5))
        distances = []
        for left, right in zip(row, row[1:]):
            desired = pitch
            if left.torso is not None and right.torso is not None:
                span = left.torso.right - left.anchor[0] + right.anchor[0] - right.torso.left
                desired = max(face_width, span) * (1 - settings.overlap_fraction)
            distance = pitch + min(pitch * .1, max(-pitch * .1, (desired - pitch) * .35))
            if left.face is not None and right.face is not None:
                clearance = left.face.right - left.anchor[0] + right.anchor[0] - right.face.left + face_width * 0.15
                distance = max(distance, clearance)
            distances.append(distance)
        xs = [0.0]
        for distance in distances:
            xs.append(xs[-1] + distance)
        center = (xs[0] + xs[-1]) / 2
        positions.append([x - center for x in xs])
        pitches.append(pitch)
        actual.extend(distances)
    return positions, {
        'method': 'face-and-upper-body-v1',
        'face_anchors': len(faces),
        'fallback_anchors': sum(len(row) for row in rows) - len(faces),
        'base_pitch': base,
        'row_pitches': pitches,
        'minimum_pitch': min(actual, default=base),
        'maximum_pitch': max(actual, default=base),
        'representative_face_height': face_height,
    }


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
