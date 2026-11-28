"""Optional face anchors and cheap central-torso profiles; failures stay usable.

Profiles describe the visible upper body, not anatomical shoulder landmarks.
The caller already owns the decoded PNG, so this never reloads a source.
"""

from dataclasses import dataclass, replace
from statistics import median
from time import perf_counter

from PIL import Image

from .detection import Face, measure_head
from .model import Rect


@dataclass(frozen=True)
class AlphaMask:
    bounds: Rect
    pixels: bytes
    width: int = 96
    height: int = 192

    def at(self, x, y):
        b = self.bounds
        if not b.left <= x < b.right or not b.top <= y < b.bottom:
            return 0
        return self.pixels[int((y - b.top) / b.height * self.height) * self.width
                           + int((x - b.left) / b.width * self.width)]


def alpha_mask(image, body):
    box = (int(body.left), int(body.top), int(body.right), int(body.bottom))
    with image.getchannel('A') as alpha, alpha.crop(box) as crop, crop.resize((96, 192), Image.Resampling.BOX) as small:
        return AlphaMask(Rect(*box), small.tobytes())


def torso_profile(image, face, body):
    """Median central opaque run below the chin; detached elbows are ignored."""
    top = max(body.top, face.bottom + face.height * 0.55)
    bottom = min(body.bottom, face.bottom + face.height * 2.2)
    if bottom <= top + 1:
        return None
    band = (int(body.left), int(top), int(body.right + 0.999), int(bottom + 0.999))
    width, height = band[2] - band[0], band[3] - band[1]
    with image.getchannel('A') as alpha, alpha.crop(band) as crop, crop.resize((256, 48), Image.Resampling.BOX) as small:
        pixels = small.load()
        center = min(255, max(0, round((face.center_x - band[0]) / width * 256)))
        radius = max(1, min(50, round(face.width * 0.5 / width * 256)))
        runs = []
        for y in range(48):
            candidates = [x for x in range(max(0, center - radius), min(255, center + radius) + 1) if pixels[x, y] >= 128]
            if not candidates:
                continue
            x = min(candidates, key=lambda x: (abs(x - center), x))
            left = right = x
            while left > 0 and pixels[left - 1, y] >= 128:
                left -= 1
            while right < 255 and pixels[right + 1, y] >= 128:
                right += 1
            runs.append((left, right + 1))
    if len(runs) < 12:
        return None
    # Lower half of widths resists joined arms, props and an isolated wide row.
    ordered = sorted(runs, key=lambda r: r[1] - r[0])
    central = ordered[len(ordered) // 4: max(len(ordered) // 4 + 1, len(ordered) * 3 // 4)]
    left = band[0] + median(r[0] for r in central) * width / 256
    right = band[0] + median(r[1] for r in central) * width / 256
    if right - left < face.width * 0.6:
        return None
    return Rect(left, band[1], right, band[1] + height)


def enhance(source, base, entry, detector, disk_cache, identity, identity_error, refresh):
    """Use one plausible face, otherwise record an explicit alpha fallback."""
    warnings = []
    faces, selected = (), None
    seconds = 0.0
    hit = False
    manual = entry.manual_head
    if manual is not None:
        if not base.body.contains(manual):
            return replace(base, issues=('Corrected head lies outside this athlete. Reset or redraw the head box.',))
        selected = Face(manual, 1.0)
    elif identity_error:
        warnings.append('Silhouette fallback: face detector unavailable on this computer.')
    else:
        key = disk_cache.key(source.sha256, identity)
        faces = None if refresh else disk_cache.get(key, source.image.size)
        hit = faces is not None
        if faces is None:
            started = perf_counter()
            try:
                faces = detector.detect(source.image)
                disk_cache.put(key, source.image.size, faces)
            except (OSError, ValueError, RuntimeError) as error:
                faces = ()
                warnings.append('Silhouette fallback: face analysis failed (' + type(error).__name__ + ').')
            seconds = perf_counter() - started
        if len(faces) == 1:
            candidate = faces[0]
            box = candidate.box
            if (candidate.confidence >= 0.35 and base.body.contains(box)
                    and box.top <= base.core.top + base.core.height * 0.35
                    and box.width <= base.core.width * 0.85):
                selected = candidate
            else:
                warnings.append('Silhouette fallback: face estimate was uncertain or outside the upper body.')
        elif not warnings:
            warnings.append(f'Silhouette fallback: {len(faces)} faces detected; no face was chosen arbitrarily.')
    head = base.head
    if selected is not None:
        if manual is not None:
            head = manual
        else:
            try:
                detected, _ = measure_head(source.image, selected)
                head = Rect(max(base.body.left, detected.left), max(base.body.top, detected.top),
                            min(base.body.right, detected.right), min(base.body.bottom, detected.bottom))
            except ValueError:
                selected = None
                warnings.append('Silhouette fallback: detected face has no usable transparency.')
    if selected is not None:
        anchor = selected.eyes or (selected.box.center_x, selected.box.top + selected.box.height * 0.4)
        torso = torso_profile(source.image, selected.box, base.core)
        method = 'hybrid-manual-v1' if manual is not None else 'hybrid-face-v1'
    else:
        anchor = (head.center_x, head.top + head.height * 0.4)
        torso = None
        method = 'hybrid-alpha-v1'
    return replace(base, head=head, anchor=anchor, face=selected.box if selected else None,
                   torso=torso, faces=tuple(faces), method=method, warnings=tuple(warnings),
                   cache_hit=hit, detector_seconds=seconds, alpha_mask=alpha_mask(source.image, base.body))
