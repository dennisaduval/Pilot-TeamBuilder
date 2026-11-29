"""Single-worker preview/export adapter. No Tk calls and no source modification."""

from collections import OrderedDict
from dataclasses import asdict, dataclass, replace
from math import ceil, sqrt
from pathlib import Path
from queue import Empty, Queue, SimpleQueue
from threading import Thread
from time import perf_counter

from PIL import Image, ImageChops, ImageDraw, ImageOps

from .analysis import analyze_team
from .calibration import reference_from_report, validate_reference
from .composition import transform
from .detection import VisionDetector
from .detection_cache import DetectionCache
from .identification import JobProfile, draw_right_footer
from .manifests import manifest_from_data
from .measurements import MeasurementCache
from .model import ART_SIZE
from .render_sources import RenderSourceCache
from .rendering import TemplateCache, composite_subject, render
from .render_contract import request_stamp
from .review import fingerprint, requested_distribution, upgrade_job
from .rows import RowTable
from .sources import load_png
from .styles import effective_settings, large_style_applies
from .templates import select_templates


@dataclass
class PreviewAsset:
    image: Image.Image
    source_size: tuple[int, int]
    bounds: object
    sha256: str


class AssetCache:
    def __init__(self, budget=64 * 1024 * 1024):
        if budget < 4:
            raise ValueError("Preview cache budget must hold at least one RGBA pixel.")
        self.budget = budget
        self.items = OrderedDict()
        self.bytes = 0
        self.decodes = 0

    def prime(self, path, source):
        key = MeasurementCache.signature(path)
        if key in self.items:
            return
        small = source.image.convert("RGBA")
        edge = min(640, int((self.budget / 4) ** 0.5))
        small.thumbnail((edge, edge), Image.Resampling.LANCZOS, reducing_gap=3)
        size = small.width * small.height * 4
        while self.items and self.bytes + size > self.budget:
            _, old = self.items.popitem(last=False)
            self.bytes -= old.image.width * old.image.height * 4
            old.image.close()
        self.items[key] = PreviewAsset(small, source.image.size, source.body, source.sha256)
        self.bytes += size
        self.decodes += 1

    def get(self, path, expected_hash=None):
        key = MeasurementCache.signature(path)
        if key not in self.items:
            with load_png(path) as source:
                self.prime(path, source)
        self.items.move_to_end(key)
        asset = self.items[key]
        if expected_hash is not None and asset.sha256 != expected_hash:
            raise ValueError("Source changed since analysis. Analyze again.")
        return asset

    def close(self):
        for asset in self.items.values():
            asset.image.close()
        self.items.clear()
        self.bytes = 0


@dataclass
class ViewResult:
    analysis: object
    panorama: Image.Image | None
    portrait: Image.Image | None
    portrait_size: tuple[int, int] | None
    templates_ready: bool
    template_issue: str
    review_signature: str
    template_names: str = ""
    draft: bool = False
    template_versions: dict | None = None
    configuration_signature: str = ""
    composition_reference: dict | None = None
    render_request: str = ''

    def close(self):
        for image in (self.panorama, self.portrait):
            if image is not None:
                image.close()


class DesktopEngine:
    def __init__(self, cache_path: Path, detector=None):
        self.disk = DetectionCache(cache_path)
        self.detector = detector or VisionDetector()
        self.assets = AssetCache()
        self.measurements = MeasurementCache(asset_sink=self.assets.prime)
        self.templates = TemplateCache()
        self.render_sources = RenderSourceCache()

    def close(self):
        self.assets.close()
        self.templates.close()
        self.render_sources.close()
        self.disk.db.close()

    @staticmethod
    def configuration_signature(job):
        team = job["teams"][job["selected_team"]]
        row_csv = job.get("row_csv")
        return fingerprint({"team": team, "settings": job.get("job_settings"),
                            'large_team_style': job.get('large_team_style'),
                            "reference": job.get('composition_reference'),
                            "templates": [job.get(k) for k in ("templates", "background", "foreground")],
                            "csv": MeasurementCache.signature(Path(row_csv)) if row_csv else None})

    def view(self, job: dict, selected_id: str | None, refresh=False, *, preview=True):
        job = upgrade_job(job)
        team = job["teams"][job["selected_team"]]
        data = dict(team["manifest"])
        if job.get("job_settings"):
            data["settings"] = dict(job["job_settings"])
        table = RowTable.load(
            Path(job["row_csv"])
            if job["row_csv"]
            else Path(__file__).parent / "data/row_counts.csv"
        )
        data['settings'] = effective_settings(job, team, table)
        manifest = manifest_from_data(data, Path.cwd())
        count = sum(not e.excluded for e in manifest.entries)
        if team.get("requested_rows") is not None and count:
            table = RowTable({count: requested_distribution(count, team["requested_rows"], ())})
        sink = self.measurements.asset_sink
        if not preview and manifest.settings.transparency_mode:
            self.measurements.asset_sink = self.render_sources.prime
        reference_started = perf_counter()
        try:
            reference = job.get('composition_reference') if manifest.settings.transparency_mode else None
            validate_reference(reference)
            if manifest.settings.transparency_mode and (reference is None or
                    manifest.settings.hybrid_placement and reference.get('spacing_version') != 1):
                reference_source = reference.get('source') if reference else job.get('preview_team_source')
                reference_team = next((t for t in job['teams'] if t['manifest']['source_folder'] == reference_source
                                       and Path(t['manifest']['source_folder']).is_dir()), None)
                # A missing old preview must not substitute another team's head
                # measurements into the saved job reference.
                if reference_team is None and reference:
                    reference = dict(reference, spacing_version=1)
                    reference_team = None
                else:
                    reference_team = reference_team or team
                if reference_team is not None:
                    reference = self._measure_reference(job, reference_team, reference, table, data, refresh)
                if reference is None and reference_team is not team:
                    reference = self._measure_reference(job, team, None, table, data, refresh)
            reference_seconds = perf_counter() - reference_started
            result = analyze_team(
                manifest, table, self.detector, self.disk, refresh, self.measurements,
                retained_capture=job.get("retained_capture", True),
                capture_canvas=job.get("capture_canvas"), fixed_scale=job.get("base_scale"),
                min_confidence=0.5 if job.get("relaxed_detection", True) else 0.8,
                relaxed_heads=job.get("relaxed_detection", True),
                reference=reference,
            )
            result.report['timings']['reference_prepare_seconds'] = reference_seconds
            result.report['settings_scope'] = 'three-or-more-rows' if large_style_applies(job, team, table) else 'job'
        finally:
            self.measurements.asset_sink = sink
        for record in result.report["athletes"]:
            expected = team.get("review_hashes", {}).get(record["id"])
            if expected and record["status"] != "excluded" and record.get("sha256") != expected:
                record["issues"].append("Source changed after manual correction; review its head/height again.")
                record["status"] = "review"
                result.layout = None
                result.report["layout"] = None
                result.report["status"] = "review"
                result.report["issues"].append("A corrected source changed; automatic processing is held.")
        if result.layout is not None and not manifest.settings.transparency_mode:
            self._visibility(result)
        template_names = ""
        template_issue = ""
        template_ready = False
        template_versions = []
        layers = None
        template_started = perf_counter()
        try:
            bg, fg, variant = select_templates(job, team)
            template_names = f"{variant.title()} · {bg.name} + {fg.name}"
            template_versions = [
                MeasurementCache.signature(bg),
                MeasurementCache.signature(fg),
            ]
            layers = (
                self.templates.load(bg, False, (1440, 480) if preview else ART_SIZE),
                self.templates.load(fg, True, (1440, 480) if preview else ART_SIZE),
            )
            template_ready = True
        except (OSError, ValueError) as error:
            template_issue = str(error)
        result.report['timings']['template_prepare_seconds'] = perf_counter() - template_started
        panorama = None
        if result.layout is not None and preview:
            panorama = Image.new("RGBA", (1560, 480), "#0B1F3A")
            try:
                if layers:
                    panorama.paste(layers[0], (0, 0))
                for p in result.layout.placements:
                    asset = self.assets.get(
                        result.sources[p.athlete_id], result.hashes[p.athlete_id]
                    )
                    b = p.source_visible or asset.bounds
                    sx, sy = (
                        asset.image.width / asset.source_size[0],
                        asset.image.height / asset.source_size[1],
                    )
                    box = (
                        int(b.left * sx),
                        int(b.top * sy),
                        min(asset.image.width, int(b.right * sx) + 1),
                        min(asset.image.height, int(b.bottom * sy) + 1),
                    )
                    size = (
                        max(1, round(b.width * p.scale * 0.2)),
                        max(1, round(b.height * p.scale * 0.2)),
                    )
                    with (
                        asset.image.crop(box) as crop,
                        crop.resize(size, Image.Resampling.LANCZOS) as small,
                    ):
                        clip = result.layout.clip
                        if clip:
                            clip = transform(clip, 0.2, 0, 0)
                        composite_subject(panorama, small,
                            (round((p.x + b.left * p.scale) * 0.2), round((p.y + b.top * p.scale) * 0.2)), clip)
                if layers:
                    panorama.alpha_composite(layers[1])
                draw_right_footer(panorama, manifest.team_name, JobProfile())
            except Exception:
                panorama.close()
                raise
        draft = result.layout is None
        if draft and preview:
            panorama = self._source_sheet(manifest, layers)
        portrait, portrait_size = None, None
        if selected_id:
            entry = next(e for e in manifest.entries if e.id == selected_id)
            try:
                asset = self.assets.get(entry.path)
                portrait, portrait_size = asset.image.copy(), asset.source_size
            except (OSError, ValueError):
                pass  # The per-athlete report contains the failed input.
        signature = fingerprint(
            {
                "manifest": team["manifest"],
                "hashes": result.hashes,
                "layout": asdict(result.layout) if result.layout else None,
                "templates": template_versions,
            }
        )
        return ViewResult(
            result,
            panorama,
            portrait,
            portrait_size,
            template_ready,
            template_issue,
            signature,
            template_names,
            draft,
            {str(p): version for p, version in zip((bg, fg), template_versions)} if template_ready else {},
            self.configuration_signature(job),
            reference,
            request_stamp(dict(job, composition_reference=reference,
                               capture_canvas=job.get('capture_canvas') or result.report.get('capture_canvas')),
                          team, self.detector) if template_ready and result.layout else '',
        )

    def _measure_reference(self, job, team, previous, table, data, refresh):
        ref_data = dict(team['manifest'])
        ref_data['settings'] = dict(job.get('job_settings') or data.get('settings', {}))
        manifest = manifest_from_data(ref_data, Path.cwd())
        measured = analyze_team(manifest, table, self.detector, self.disk, refresh, self.measurements,
                                retained_capture=job.get('retained_capture', True),
                                capture_canvas=job.get('capture_canvas'))
        current = reference_from_report(measured.report, manifest.source_folder)
        if previous:
            # Enrich old references once; stature/floor/size calibration stays.
            return dict(previous, **{k: v for k, v in (current or {'spacing_version': 1}).items()
                                     if k in {'spacing_version', 'face_width', 'face_height', 'torso_width'}})
        return current

    def _source_sheet(self, manifest, layers):
        """Show every source during exceptional preflight instead of an empty screen."""
        canvas = Image.new("RGBA", (1560, 480), "#0B1F3A")
        if layers:
            canvas.paste(layers[0], (0, 0))
        draw = ImageDraw.Draw(canvas)
        entries = [e for e in manifest.entries if not e.excluded]
        columns = max(1, ceil(sqrt(len(entries) * 3)))
        rows = max(1, ceil(len(entries) / columns))
        cw, ch = 1440 / columns, 450 / rows
        for i, entry in enumerate(entries):
            x, y = int(i % columns * cw), int(i // columns * ch + 25)
            try:
                asset = self.assets.get(entry.path)
                with ImageOps.contain(asset.image, (max(1, int(cw) - 8), max(1, int(ch) - 18))) as small:
                    canvas.alpha_composite(small, (x + (int(cw) - small.width) // 2, y))
            except (OSError, ValueError):
                draw.text((x + 4, y + 10), "Cannot read image", fill="white")
            draw.text((x + 4, int(y + ch - 16)), entry.relative_path[:22], fill="white")
        if layers:
            canvas.alpha_composite(layers[1])
        draw.rectangle((0, 0, 1440, 23), fill="#0B1F3A")
        draw.text((12, 5), "SOURCE OVERVIEW — fix the listed source issue to build this team", fill="white")
        draw_right_footer(canvas, manifest.team_name, JobProfile())
        return canvas

    def _visibility(self, result):
        """Check anatomical face coverage against actual foreground alpha, not body boxes."""
        placements = result.layout.placements
        records = {r["id"]: r for r in result.report["athletes"]}
        issues = [i for i in result.layout.issues if "possible face obstruction by" not in i]
        for index, back in enumerate(placements):
            observed = records[back.athlete_id].get("faces", [])
            if len(observed) == 1:
                from .model import Rect
                b = observed[0]["box"]
                face = transform(Rect(**b), back.scale, back.x, back.y)
            else:
                face = back.head
            mask = Image.new("L", (64, 64))
            try:
                for front in placements[index + 1:]:
                    if not face.overlaps(front.body):
                        continue
                    asset = self.assets.get(result.sources[front.athlete_id])
                    sx = asset.image.width / asset.source_size[0] / front.scale
                    sy = asset.image.height / asset.source_size[1] / front.scale
                    with asset.image.getchannel("A") as alpha:
                        with alpha.transform((64, 64), Image.Transform.AFFINE,
                            (face.width / 64 * sx, 0, (face.left - front.x) * sx,
                             0, face.height / 64 * sy, (face.top - front.y) * sy),
                            resample=Image.Resampling.BILINEAR) as covered:
                            combined = ImageChops.lighter(mask, covered)
                    mask.close()
                    mask = combined
                histogram = mask.histogram()
                if sum(histogram[32:]) / 4096 > 0.12:
                    issues.append(f"{back.athlete_id}: face is obscured; increase row separation or adjust placement.")
            finally:
                mask.close()
        result.layout = replace(result.layout, issues=tuple(issues))
        result.report["issues"] = issues
        result.report["layout"] = asdict(result.layout)
        result.report["status"] = "review" if issues else "ready"

    def export(self, job: dict, expected_signature: str, destination: Path, before_publish=None, prepared_view=None):
        # Fresh source preflight and final source hash verification happen on this
        # worker. UI edits are locked until this deliberate export finishes.
        view = prepared_view or self.view(job, None)
        try:
            if prepared_view is not None and self.configuration_signature(upgrade_job(job)) != view.configuration_signature:
                raise ValueError("Job settings changed after placement; rebuild before exporting.")
            if view.analysis.layout is None or not view.templates_ready:
                raise ValueError(
                    "Resolve source review issues and choose valid templates before exporting."
                )
            if any(
                "outside athlete placement area" in issue
                for issue in view.analysis.layout.issues
            ):
                raise ValueError(
                    "Move athletes inside the placement area before exporting."
                )
            if view.review_signature != expected_signature:
                raise ValueError(
                    "Sources, templates or layout changed after preview. Analyze and review them again."
                )
            team = job["teams"][job["selected_team"]]
            bg, fg, variant = select_templates(job, team)
            return render(
                view.analysis.layout,
                view.analysis.sources,
                bg,
                fg,
                team["manifest"]["team_name"],
                destination,
                cache=self.templates,
                source_cache=self.render_sources,
                before_publish=before_publish,
                expected_hashes=view.analysis.hashes,
                expected_templates=view.template_versions,
            )
        finally:
            if prepared_view is None:
                view.close()


class LatestWorker:
    """One running task plus one latest pending task. Never touches Tk objects."""

    def __init__(self, factory):
        self.factory = factory
        self.tasks = Queue(maxsize=1)
        self.results = SimpleQueue()
        self.stopped = False
        self.thread = Thread(target=self._run, name="teambuilder-preview", daemon=True)
        self.thread.start()

    def submit(self, token, operation):
        try:
            self.tasks.get_nowait()
        except Empty:
            pass
        self.tasks.put_nowait((token, operation))

    def _run(self):
        engine = None
        try:
            while True:
                item = self.tasks.get()
                if item is None:
                    break
                token, operation = item
                try:
                    if engine is None:
                        engine = self.factory()
                    value = operation(engine)
                    if self.stopped and hasattr(value, "close"):
                        value.close()
                    else:
                        self.results.put((token, value, None))
                except Exception as error:
                    self.results.put((token, None, str(error)))
        finally:
            if engine is not None:
                engine.close()

    def close(self):
        self.stopped = True
        try:
            self.tasks.get_nowait()
        except Empty:
            pass
        self.tasks.put_nowait(None)
        while not self.results.empty():
            _, value, _ = self.results.get()
            if hasattr(value, "close"):
                value.close()
