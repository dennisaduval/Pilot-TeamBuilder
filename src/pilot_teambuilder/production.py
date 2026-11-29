"""Offline hotfolder coordinator; bounded work, durable receipts and safe delivery."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections import OrderedDict
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from time import monotonic, time
from uuid import uuid4

from . import __version__
from .desktop_engine import DesktopEngine
from .discovery import team_folders
from .inventory_watch import merge_inventory, snapshot
from .master_store import install_copy, install_tracked_copy, verify_jpeg
from .publication import publish_exclusive
from .production_control import TeamHeld
from .render_contract import request_stamp
from .review import fingerprint, upgrade_job, validate_job


class SourceNotSettled(ValueError):
    pass


def process_alive(pid):
    if os.name == "nt":
        # Windows os.kill(pid, 0) is not a portable liveness probe. Query only.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        kernel.GetExitCodeProcess.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.CloseHandle.restype = wintypes.BOOL
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() != 87  # Invalid PID is dead; access failures hold.
        try:
            code = wintypes.DWORD()
            return not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class StableFolders:
    def __init__(self):
        self.seen = {}

    def scan(self, root, quiet=20, require_ready=False, now=None):
        now = monotonic() if now is None else now
        if not root.is_dir():
            raise OSError("Incoming hotfolder is unavailable; reconnect it before resuming.")
        folders = team_folders(root)
        result = []
        for folder in folders:
            try:
                version = snapshot(folder)
                if not any(Path(p[0]).suffix.lower() == ".png" for p in version):
                    continue
                key = str(folder.resolve())
                previous = self.seen.get(key)
                if previous is None or previous[0] != version:
                    self.seen[key] = (version, now)
                ready = (not require_ready or (folder / "team.ready").is_file())
                stable = ready and now - self.seen[key][1] >= quiet
                message = "Waiting for team.ready" if not ready else "Waiting for copying to finish"
                result.append((folder, version, stable, "Queued" if stable else message))
            except (OSError, ValueError) as error:
                self.seen.pop(str(folder.resolve()), None)
                result.append((folder, (), False, str(error)))
        live = {str(f.resolve()) for f, *_ in result}
        self.seen = {k: v for k, v in self.seen.items() if k in live}
        return result


class ProductionEngine:
    def __init__(self, state_dir, detector=None):
        state_dir = Path(state_dir).resolve()
        state_dir.mkdir(parents=True, exist_ok=True)
        self.root = state_dir
        self.engine = DesktopEngine(state_dir / "detections.sqlite3", detector)
        self.db = sqlite3.connect(state_dir / "production.sqlite3", timeout=5)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS teams (key TEXT PRIMARY KEY, state TEXT, output TEXT, receipt TEXT, message TEXT, owner TEXT, pid INTEGER)")
        self.db.execute("CREATE TABLE IF NOT EXISTS routes (key TEXT, destination TEXT, state TEXT, PRIMARY KEY(key,destination))")
        self.db.execute("CREATE TABLE IF NOT EXISTS identities (content_key TEXT PRIMARY KEY, ledger_key TEXT NOT NULL)")
        self.db.execute('CREATE TABLE IF NOT EXISTS delivery_locks (key TEXT PRIMARY KEY, owner TEXT, pid INTEGER)')
        self.db.execute('CREATE TABLE IF NOT EXISTS outputs (scope TEXT PRIMARY KEY, key TEXT, name TEXT)')
        self.db.commit()
        self.owner = uuid4().hex
        self.scanner = StableFolders()
        self.hashes = OrderedDict()
        self.retries = {}
        self.control = None
        self.active_source = None
        self.active_epoch = 0
        self.editor = None
        self.expected_signature = None

    def _publication(self):
        if self.control is None or self.active_source is None:
            return nullcontext()
        return self.control.publication(self.active_source, self.active_epoch, self.editor)

    def close(self):
        self.db.execute("UPDATE teams SET state='interrupted' WHERE owner=? AND state='processing'", (self.owner,))
        self.db.commit()
        self.db.execute('DELETE FROM delivery_locks WHERE owner=?', (self.owner,))
        self.db.commit()
        self.engine.close()
        self.db.close()

    def _log(self, event, **details):
        with (self.root / "production.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"time": time(), "event": event, **details}) + "\n")

    def _state(self, key, state, output, receipt=None, message=""):
        self.db.execute("INSERT INTO teams VALUES (?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET state=excluded.state, output=excluded.output, receipt=excluded.receipt, message=excluded.message, owner=excluded.owner, pid=excluded.pid",
                        (key, state, str(output), json.dumps(receipt) if receipt else None,
                         message, self.owner, os.getpid()))
        self.db.commit()

    def _claim(self, key, output):
        self.db.execute("BEGIN IMMEDIATE")
        row = self.db.execute("SELECT state,output,receipt,message,owner,pid FROM teams WHERE key=?", (key,)).fetchone()
        if row and row[0] == "processing" and row[4] != self.owner:
            if process_alive(row[5]):
                self.db.rollback()
                return ("busy", row[1], None, "Another running app is processing this team.")
        if not row:
            if output.exists():
                self.db.rollback()
                raise ValueError("An untracked output already exists; choose a new completed folder.")
            self.db.execute("INSERT INTO teams VALUES (?,?,?,?,?,?,?)", (key, "processing", str(output), None, "", self.owner, os.getpid()))
        elif row[0] not in {"completed", "review", "routing", "busy"}:
            self.db.execute("UPDATE teams SET owner=?,pid=?,state='processing' WHERE key=?", (self.owner, os.getpid(), key))
        self.db.commit()
        return row

    def _claim_delivery(self, lock):
        self.db.execute('BEGIN IMMEDIATE')
        row = self.db.execute('SELECT owner,pid FROM delivery_locks WHERE key=?', (lock,)).fetchone()
        if row and row[0] != self.owner and process_alive(row[1]):
            self.db.rollback()
            return False
        self.db.execute('INSERT OR REPLACE INTO delivery_locks VALUES (?,?,?)', (lock, self.owner, os.getpid()))
        self.db.commit()
        return True

    def _deliver(self, key, output, destination, digest, *, release_omitted=False, previous=()):
        lock = fingerprint(('destination', str((Path(destination) / output.name).resolve())))
        if not self._claim_delivery(lock):
            raise OSError('Another running app is delivering this image; waiting for its receipt.')
        try:
            self._deliver_once(key, output, destination, digest, release_omitted=release_omitted, previous=previous)
        finally:
            self.db.execute('DELETE FROM delivery_locks WHERE key=? AND owner=?', (lock, self.owner))
            self.db.commit()

    def _deliver_once(self, key, output, destination, digest, *, release_omitted=False, previous=()):
        target = Path(destination) / output.name
        record = self.db.execute("SELECT state FROM routes WHERE key=? AND destination=?", (key, str(target))).fetchone()
        if record and (record[0] == 'done' or (record[0] == 'omitted' and not release_omitted)):
            return  # A printer may already have consumed it. Never send twice.
        if record and record[0] == "sending":
            if target.is_file() and file_hash(target) == digest:
                self.db.execute("UPDATE routes SET state='done' WHERE key=? AND destination=?", (key, str(target)))
                self.db.commit()
                return
            raise ValueError("Delivery was interrupted and may already have printed. Check the destination before deliberately rebuilding; automatic resend is blocked.")
        target.parent.mkdir(parents=True, exist_ok=True)
        allowed = []
        for old in previous:
            sent = self.db.execute('SELECT state FROM routes WHERE key=? AND destination=?',
                                   (old['delivery_key'], str(target))).fetchone()
            if sent and sent[0] in {'done', 'sending'}:
                allowed.append(old['sha256'])
        if target.exists():
            if not allowed or file_hash(target) not in allowed:
                raise ValueError("Destination contains an untracked or changed file with this name; no overwrite or duplicate print was attempted.")
        temporary = None
        published = False
        try:
            fd, temporary = tempfile.mkstemp(prefix=".pilot-stage-", suffix=".tmp", dir=target.parent)
            with os.fdopen(fd, "wb") as writer, output.open("rb") as reader:
                for block in iter(lambda: reader.read(1024 * 1024), b""):
                    writer.write(block)
                writer.flush()
                os.fsync(writer.fileno())
            if file_hash(temporary) != digest:
                raise OSError("Destination copy verification failed.")
            with self._publication():
                self.db.execute("INSERT OR REPLACE INTO routes VALUES (?,?,?)", (key, str(target), "sending"))
                self.db.commit()
                if target.exists() and allowed:
                    if file_hash(target) not in allowed:
                        raise ValueError('The destination changed during export; it was not overwritten.')
                    os.replace(temporary, target)
                else:
                    publish_exclusive(temporary, target)
                published = True
                self.db.execute("UPDATE routes SET state='done' WHERE key=? AND destination=?", (key, str(target)))
                self.db.commit()
        except Exception:
            if not published:
                self.db.execute("DELETE FROM routes WHERE key=? AND destination=?", (key, str(target)))
                self.db.commit()
            raise
        finally:
            if temporary:
                Path(temporary).unlink(missing_ok=True)

    def _delivery_plan(self, job, team, key, master, receipt):
        request = team.get('delivery_request', {})
        requested = (request.get('rebuild_nonce') == team.get('rebuild_nonce', 0)
                     and bool(request.get('token')) and request.get('token') != receipt.get('delivery_request'))
        if receipt.get('archive_only') and not requested:
            return [], False
        pending = []
        for destination in dict.fromkeys(job.get('routes', [])):
            target = str(Path(destination) / master.name)
            row = self.db.execute('SELECT state FROM routes WHERE key=? AND destination=?', (key, target)).fetchone()
            if row is None or row[0] not in {'done', 'omitted'} or (row[0] == 'omitted' and requested):
                pending.append(destination)
        return pending, requested

    @staticmethod
    def _delivery_notice(job, receipt):
        if receipt.get('archive_only'):
            return 'Export-only rebuild: upload and printing were not resent. Use Job → Send completed teams to deliver unsent copies.'
        if not job.get('routes'):
            return 'Completed JPEG ready. No upload or sample-print folders are configured.'
        return f"Finished JPEG delivered to {len(set(job['routes']))} configured folder(s). Previously consumed printing is not resent."

    def _source_hash(self, path):
        from .measurements import MeasurementCache
        version = MeasurementCache.signature(path)
        if version not in self.hashes:
            self.hashes[version] = file_hash(path)
            while len(self.hashes) > 4096:
                self.hashes.popitem(last=False)
        self.hashes.move_to_end(version)
        return self.hashes[version]

    def _archive_ready(self, published, expected):
        return published.is_file() and self._source_hash(published) == expected

    def _ensure_archive(self, key, master, published, receipt):
        """Completed is an archive, never a once-only printer destination."""
        if not self._archive_ready(published, receipt['sha256']):
            allowed = [r['sha256'] for r in receipt.get('revisions', [])
                       if r.get('published_output') == str(published)]
            if published.exists() and not allowed:
                raise ValueError('The completed JPEG was changed by another program. Choose a different Completed folder; it was not overwritten.')
            install_tracked_copy(master, published, receipt['sha256'], allowed, self._publication)
            self._log('export_restored', key=key, output=str(published), printing_resent=False)
        receipt['published_output'] = str(published)

    def _configuration(self, job, team):
        def version(path):
            try:
                return snapshot(path) if path.is_dir() else (path.stat().st_size, path.stat().st_mtime_ns, path.stat().st_ctime_ns)
            except (OSError, ValueError):
                return "unavailable"
        template_root = Path(team.get("templates") or job["templates"])
        files = {str(template_root): version(template_root)}
        for key in ("background", "foreground", "row_csv"):
            if job.get(key):
                files[job[key]] = version(Path(job[key]))
        return fingerprint({
            "version": __version__, "files": files, "manifest": team["manifest"],
            "rows": team.get("requested_rows"), "review_hashes": team.get("review_hashes"),
            'settings_override': team.get('settings_override'),
            "settings": job.get("job_settings"), "scale": job.get("base_scale"),
            'large_team_style': job.get('large_team_style'),
            'composition_reference': job.get('composition_reference'),
            "canvas": job.get("capture_canvas"), "retained": job.get("retained_capture", True), "relaxed": job.get("relaxed_detection", True),
            "output": job["output"], "routes": job.get("routes", []),
        })

    def _identity(self, job, folder, version, team):
        included = {e["file"] for e in team["manifest"]["athletes"] if not e.get("excluded", False)}
        image_versions = [p for p in version if p[0] in included]
        version_key = fingerprint((image_versions, team.get("rebuild_nonce", 0)))
        saved = team.get("content_identity", {})
        root = str(Path(job['incoming']).resolve())
        try:
            relative = folder.resolve().relative_to(Path(root)).as_posix()
        except ValueError:
            relative = '@preview/' + folder.resolve().as_posix()
        scope = fingerprint((root, relative, job['output_set']))
        if saved.get("version") == version_key and saved.get('content') and team.get('output_identity', {}).get('scope') == scope:
            return saved["key"], False
        hashes = [(p[0], self._source_hash(folder / p[0])) for p in image_versions]
        content = fingerprint((root, relative,
                               sorted(h for _, h in hashes), team.get("rebuild_nonce", 0)))
        found = self.db.execute("SELECT ledger_key FROM identities WHERE content_key=?", (content,)).fetchone()
        legacy = fingerprint((root, folder.name, hashes, team.get('rebuild_nonce', 0)))
        legacy_found = self.db.execute('SELECT 1 FROM teams WHERE key=?', (legacy,)).fetchone()
        candidate = found[0] if found else legacy if legacy_found else content
        known = saved.get('key') or team.get('production', {}).get('key')
        # Preserve the team's existing published filename on the first upgrade,
        # including a prior deliberate rebuild or a relocated Completed folder.
        if known and self.db.execute('SELECT 1 FROM teams WHERE key=?', (known,)).fetchone():
            candidate = known
        row = self.db.execute('SELECT receipt FROM teams WHERE key=?', (candidate,)).fetchone()
        receipt = json.loads(row[0]) if row and row[0] else {}
        safe_name = re.sub(r'[^\w .-]+', '_', folder.name).strip(' .') or 'Team'
        name = Path(receipt['published_output']).name if receipt.get('published_output') else f'{safe_name}_team_{candidate[:16]}.jpg'
        self.db.execute('INSERT OR IGNORE INTO outputs VALUES (?,?,?)', (scope, candidate, name))
        key, name = self.db.execute('SELECT key,name FROM outputs WHERE scope=?', (scope,)).fetchone()
        self.db.execute('INSERT OR REPLACE INTO identities VALUES (?,?)', (content, key))
        self.db.commit()
        team['output_identity'] = {'scope': scope, 'key': key, 'name': name}
        team["content_identity"] = {"version": version_key, "key": key, 'content': content,
                                    'legacy_changed': not (found and found[0] == key or legacy_found and legacy == key)}
        return key, True

    def _render_master(self, job, team, folder, version, output, cancel):
        current = deepcopy(job)
        current["selected_team"] = job["teams"].index(team)
        view = self.engine.view(current, None, preview=False)
        try:
            if self.expected_signature and view.review_signature != self.expected_signature:
                raise ValueError('Sources or placement changed after the preview. Refresh the preview before exporting.')
            if view.composition_reference and job.get('composition_reference') != view.composition_reference:
                job['composition_reference'] = deepcopy(view.composition_reference)
                current['composition_reference'] = deepcopy(view.composition_reference)
                view.configuration_signature = self.engine.configuration_signature(current)
                self._log('job_reference_created', reference=view.composition_reference)
            if view.analysis.layout is None or not view.templates_ready:
                problems = ([view.template_issue] if view.template_issue else []) + view.analysis.report["issues"]
                problems += [f"{r['file']}: {issue}" for r in view.analysis.report["athletes"] for issue in r["issues"]]
                raise ValueError("; ".join(problems[:4]) or "This team requires attention.")
            if not job.get("capture_canvas"):
                job["capture_canvas"] = view.analysis.report.get("capture_canvas")
            if job.get("base_scale") is None and not job.get("job_settings", {}).get("foreground_framing") and not job.get("job_settings", {}).get("transparency_mode"):
                factor = current.get("job_settings", {}).get("group_scale", 1.0)
                job["base_scale"] = view.analysis.layout.global_scale / factor * 0.85
                current["base_scale"] = job["base_scale"]
                current["capture_canvas"] = job.get("capture_canvas")
                view.close()
                view = self.engine.view(current, None, preview=False)
            if view.analysis.report["issues"] and not self.expected_signature:
                raise ValueError("; ".join(view.analysis.report["issues"][:4]))
            def guard_publication():
                if snapshot(folder) != version or (cancel and cancel.is_set()):
                    raise SourceNotSettled("Team changed or monitoring paused. Waiting before retrying; no output was published.")
                if view.render_request != request_stamp(job, team, self.engine.detector):
                    raise SourceNotSettled('Templates, rows or placement settings changed while rendering; waiting before publishing.')
            guard_publication()
            if output.exists():
                recovery = self.root / "recovery" / (uuid4().hex + ".jpg")
                try:
                    rendered = self.engine.export(current, view.review_signature, recovery, before_publish=guard_publication, prepared_view=view)
                    if file_hash(recovery) != file_hash(output):
                        # Preserve the interrupted private version, while allowing
                        # a corrected render to replace the public team JPEG.
                        retained = self.root / 'Masters' / 'Revisions' / uuid4().hex[:24] / output.name
                        install_copy(recovery, retained, file_hash(recovery))
                        output = retained
                finally:
                    recovery.unlink(missing_ok=True)
            else:
                rendered = self.engine.export(current, view.review_signature, output, before_publish=guard_publication, prepared_view=view)
            guard_publication()
            return {"sha256": file_hash(output), "master": str(output),
                    'input_content': team.get('content_identity', {}).get('content'),
                    'source_folder': str(folder), 'output_set': job['output_set'],
                    'render_request': view.render_request,
                    'render_plan': asdict(view.analysis.layout),
                    'composition_reference': job.get('composition_reference'),
                    'layout_summary': {'scale': view.analysis.layout.global_scale,
                                       'source_pitch': view.analysis.layout.source_pitch,
                                       'source_row_separation': view.analysis.layout.source_row_separation,
                                       'spacing': view.analysis.layout.spacing,
                                       'rows': view.analysis.layout.row_counts, 'framing': view.analysis.layout.framing},
                    "base_scale": job.get("base_scale"), "capture_canvas": job.get("capture_canvas"),
                    "signature": view.review_signature, "measurement_timings": view.analysis.report["timings"],
                    "render_timings": rendered["timings"], "source_cache_hits": rendered.get("source_cache_hits", 0)}
        finally:
            view.close()

    def _recover_master(self, key, previous, job, team, folder, version, master, published, cancel):
        receipt = json.loads(previous[2]) if previous[2] else {}
        old_hash = receipt.get("sha256")
        if master.exists() and not verify_jpeg(master, old_hash):
            quarantine = self.root / "recovery" / (master.stem + "-retained-" + uuid4().hex + ".jpg")
            quarantine.parent.mkdir(parents=True, exist_ok=True)
            os.replace(master, quarantine)
        public = receipt.get("published_output")
        if not public:
            old = Path(previous[1])
            public = str(old if not old.is_relative_to(self.root / "Masters") else published)
        candidates = [Path(previous[1]), Path(public), published]
        candidates += [Path(r[0]) for r in self.db.execute("SELECT destination FROM routes WHERE key=? AND state='done'", (receipt.get('delivery_key', key),))]
        recovered = False
        for candidate in dict.fromkeys(candidates):
            if candidate != master and verify_jpeg(candidate, old_hash):
                install_copy(candidate, master, old_hash)
                recovered = True
                break
        if not recovered:
            fresh = self._render_master(job, team, folder, version, master, cancel)
            receipt["delivered_sha256"] = receipt.get("delivered_sha256", old_hash)
            receipt.update(fresh)
            receipt["recovered_from_current_settings"] = True
        receipt.update(master=str(master), published_output=public)
        receipt["sha256"] = file_hash(master)
        self._state(key, "completed", master, receipt)
        self._log("master_recovered", team=folder.name, method="verified_copy" if recovered else "local_rebuild", deliveries_resent=False)
        return receipt

    def _update_render(self, key, receipt, job, team, folder, version, name, cancel):
        """Keep old masters; journal a new render before replacing tracked copies."""
        stamp = request_stamp(job, team, self.engine.detector)
        revision = fingerprint((stamp, team['content_identity']['content']))
        target = self.root / 'Masters' / 'Revisions' / key[:24] / revision[:24] / name
        fresh = self._render_master(job, team, folder, version, target, cancel)
        history = list(receipt.get('revisions', []))
        old = {k: receipt[k] for k in ('sha256', 'master', 'published_output') if k in receipt}
        old['delivery_key'] = receipt.get('delivery_key', key)
        if old not in history:
            history.append(old)
        changed = fresh['sha256'] != receipt['sha256']
        fresh.update(revisions=history, delivery_key=fingerprint((key, fresh['render_request'], len(history))) if changed else old['delivery_key'],
                     archive_only=receipt.get('archive_only', False), delivery_request=receipt.get('delivery_request'))
        target = Path(fresh['master'])
        self._state(key, 'updating', target, fresh)
        self.retries.pop(key, None)
        self._log('layout_updated', team=folder.name, key=key, pixels_changed=changed,
                  previous_master=receipt.get('master'), master=str(target), layout_summary=fresh['layout_summary'])
        return fresh

    def _finish_completed(self, key, previous, job, team, folder, version, master, published, cancel, worked):
        """One leased render/archive/delivery transaction with restartable receipts."""
        receipt = json.loads(previous[2])
        receipt.setdefault('published_output', str(published))
        active_here = False
        # Restore frozen capture geometry before comparing a reopened job's stamp.
        for field in ('composition_reference', 'capture_canvas', 'base_scale'):
            if job.get(field) is None and receipt.get(field) is not None:
                job[field] = deepcopy(receipt[field])
        try:
            content = team['content_identity']['content']
            if receipt.get('input_content') is None and (key == content or not team['content_identity'].get('legacy_changed')):
                receipt['input_content'] = content
                self._state(key, previous[0], Path(receipt.get('master', str(master))), receipt)
            needs_render = receipt.get('input_content') != content or (self.expected_signature and receipt.get('signature') != self.expected_signature)
            if needs_render or (job.get('apply_current_settings') or team.get('apply_team_settings')) and receipt.get('render_request') != request_stamp(job, team, self.engine.detector):
                if worked:
                    return worked, {'state': 'Update queued', 'key': key, 'message': 'Current preview settings are queued for export.'}
                worked = active_here = True
                receipt = self._update_render(key, receipt, job, team, folder, version, published.name, cancel)
            protected = Path(receipt.get('master', str(master)))
            healthy = protected.is_file() and self._source_hash(protected) == receipt['sha256']
            if not healthy or not receipt.get('master'):
                if worked and not active_here:
                    return worked, {'state': 'Recovering finished master', 'key': key}
                worked = active_here = True
                receipt = self._recover_master(key, previous, job, team, folder, version, protected, published, cancel)
            ready = self._archive_ready(published, receipt['sha256'])
            if not ready and worked and not active_here:
                return worked, {'state': 'Updating export', 'master': str(protected), 'key': key}
            old_public = receipt.get('published_output')
            if not ready:
                worked = active_here = True
            self._ensure_archive(key, protected, published, receipt)
            if not ready or old_public != str(published) or previous[0] == 'updating':
                self._state(key, 'completed', protected, receipt)
        except TeamHeld as error:
            return worked, {'state': 'Editing', 'message': str(error), 'key': key}
        except SourceNotSettled as error:
            return worked, {'state': 'Waiting for copying to finish', 'message': str(error), 'key': key}
        except (OSError, ValueError, RuntimeError) as error:
            self._log('export_blocked', team=folder.name, message=str(error))
            return worked, {'state': 'Export blocked', 'key': key, 'message': str(error), 'master': receipt.get('master')}
        status = {'state': 'Completed', 'master': str(protected), 'output': str(protected),
                  'sha256': receipt['sha256'],
                  'published_output': str(published), 'key': key, 'message': '',
                  'render_request': receipt.get('render_request'), 'render_signature': receipt.get('signature'),
                  'layout_summary': receipt.get('layout_summary', {})}
        delivery_key = receipt.get('delivery_key', key)
        pending, requested = self._delivery_plan(job, team, delivery_key, protected, receipt)
        if pending:
            if key in self.retries and monotonic() < self.retries[key]:
                return worked, dict(status, state='Delivery pending', message=previous[3] or 'Waiting to retry the delivery folder.')
            if worked and not active_here:
                return worked, dict(status, state='Delivery queued')
            worked = True
            try:
                for destination in pending:
                    self._deliver(delivery_key, protected, destination, receipt['sha256'],
                                  release_omitted=requested, previous=receipt.get('revisions', []))
                if requested:
                    receipt['archive_only'] = False
                    receipt['delivery_request'] = team['delivery_request']['token']
                self._state(key, 'completed', protected, receipt)
                self.retries.pop(key, None)
                self._log('completed_delivered', team=folder.name, destinations=pending, rendered_again=active_here)
            except TeamHeld as error:
                return worked, dict(status, state='Editing', message=str(error))
            except (OSError, ValueError) as error:
                self._state(key, 'completed', protected, receipt, str(error))
                self.retries[key] = monotonic() + 30
                self._log('delivery_pending', team=folder.name, message=str(error))
                return worked, dict(status, state='Delivery pending', message=str(error))
        elif requested:
            receipt['archive_only'] = False
            receipt['delivery_request'] = team['delivery_request']['token']
            self._state(key, 'completed', protected, receipt)
        status['notice'] = self._delivery_notice(job, receipt)
        if receipt.get('recovered_from_current_settings') and receipt.get('delivered_sha256') != receipt['sha256']:
            status['notice'] = 'Recovered local image uses current settings. Previous deliveries were not resent. ' + status['notice']
        team.pop('edited_completed', None)
        team.pop('apply_team_settings', None)
        return worked, status

    def export_selected(self, original, expected_signature, *, control=None, editor=None):
        job = deepcopy(original)
        team = job['teams'][job['selected_team']]
        team.pop('archive_only_nonce', None)
        team.pop('edited_completed', None)
        team['delivery_request'] = {'token': uuid4().hex, 'rebuild_nonce': team.get('rebuild_nonce', 0)}
        job['apply_current_settings'] = True
        return self.tick(job, control=control, only_source=team['manifest']['source_folder'],
                         expected_signature=expected_signature, editor=editor or team.get('edit_hold'))

    def tick(self, original, cancel=None, now=None, *, control=None, only_source=None, expected_signature=None, editor=None):
        """One render/recovery per tick. Discovery and previews have their own worker."""
        job = upgrade_job(original)
        self.control, self.editor, self.expected_signature = control, editor, expected_signature
        self.active_source = None
        if not Path(job["incoming"]).is_dir():
            return {"job": job, "statuses": {t["manifest"]["source_folder"]: {"state": "Retry needed", "message": "Incoming hotfolder is unavailable; waiting for reconnection."} for t in job["teams"]}}
        if not only_source and Path(job["incoming"]).is_dir():
            job["teams"] = [t for t in job["teams"] if t.get("preview_only") or Path(t["manifest"]["source_folder"]).is_dir()]
            job["selected_team"] = min(job["selected_team"], max(0, len(job["teams"]) - 1))
        validate_job(job, Path.cwd(), for_production=True)
        statuses, candidates = {}, []
        if only_source:
            folder = Path(only_source).resolve()
            team = merge_inventory(job, folder)
            candidates.append((folder, snapshot(folder), team))
            scanned = []
        else:
            scanned = self.scanner.scan(Path(job["incoming"]), job.get("settle_seconds", 20), job.get("require_ready", False), now)
        for folder, version, stable, message in scanned:
            statuses[str(folder.resolve())] = {"state": message}
            if stable:
                team = merge_inventory(job, folder)
                team.pop("preview_only", None)
                candidates.append((folder, version, team))
        candidates.sort(key=lambda item: (-len(item[2]["manifest"]["athletes"]), item[0].name))
        sources = {folder.resolve() for folder, *_ in candidates}
        if not only_source:
            job["teams"] = [t for t in job["teams"] if t.get("preview_only") or not any(
                source != Path(t["manifest"]["source_folder"]).resolve() and source.is_relative_to(Path(t["manifest"]["source_folder"]).resolve()) for source in sources)]
        if job["teams"]:
            job["selected_team"] = min(job["selected_team"], len(job["teams"]) - 1)
        worked, hashed = False, False
        for folder, version, team in candidates:
            source = str(folder.resolve())
            if cancel and cancel.is_set():
                break
            epoch, live_hold = control.state(source) if control else (0, None)
            if (team.get('edit_hold') and team['edit_hold'] != editor) or (live_hold and live_hold != editor):
                statuses[source] = {'state': 'Editing', 'message': 'Held for editing; other teams continue.'}
                continue
            self.active_source, self.active_epoch = source, epoch
            if team.get("edited_completed") and not (job.get('apply_current_settings') or team.get('apply_team_settings')):
                statuses[source] = {"state": "Ready to rebuild", "message": "The completed layout was edited. Rebuild or export the selected team to replace its JPEG."}
                continue
            # A startup may contain thousands of PNGs. Do not hash every future
            # team's bytes before returning the first visible queue update.
            active = {e["file"] for e in team["manifest"]["athletes"] if not e.get("excluded", False)}
            identity_version = fingerprint(([p for p in version if p[0] in active], team.get("rebuild_nonce", 0)))
            identity = team.get('content_identity', {})
            if (worked or hashed) and (identity.get("version") != identity_version or not identity.get('content')):
                continue
            try:
                key, newly_hashed = self._identity(job, folder, version, team)
            except OSError:
                hashed = True
                statuses[source] = {"state": "Waiting for copying to finish", "message": "A source changed during the check; inventory will refresh automatically."}
                continue
            hashed |= newly_hashed
            name = team['output_identity']['name']
            master = self.root / "Masters" / name
            published = Path(job["output"]) / name
            previous = self.db.execute("SELECT state,output,receipt,message FROM teams WHERE key=?", (key,)).fetchone()
            if previous and previous[0] == "review":
                reviewed = json.loads(previous[2]) if previous[2] else {}
                if expected_signature or reviewed.get("configuration") != self._configuration(job, team):
                    self._state(key, "interrupted", master, message="Sources or corrections changed; retrying.")
                    previous = None
            if previous and previous[0] == "review":
                statuses[source] = {"state": "Needs attention", "message": previous[3], "key": key}
                continue
            if previous and (previous[0] in {'completed', 'updating'} or
                             (previous[0] == 'routing' and job.get('apply_current_settings'))):
                lock = fingerprint(('render', key))
                if not self._claim_delivery(lock):
                    statuses[source] = {'state': 'Processing', 'key': key, 'message': 'Another app is updating this team.'}
                    continue
                try:
                    previous = self.db.execute('SELECT state,output,receipt,message FROM teams WHERE key=?', (key,)).fetchone()
                    worked, statuses[source] = self._finish_completed(key, previous, job, team, folder, version, master, published, cancel, worked)
                finally:
                    self.db.execute('DELETE FROM delivery_locks WHERE key=? AND owner=?', (lock, self.owner))
                    self.db.commit()
                continue
            if key in self.retries and monotonic() < self.retries[key]:
                statuses[source] = {"state": "Retry pending", "message": "Waiting before retrying an unavailable destination.", "key": key}
                continue
            if worked:
                continue
            worked = True
            receipt = None
            lock = fingerprint(('render', key))
            if not self._claim_delivery(lock):
                statuses[source] = {'state': 'Processing', 'key': key, 'message': 'Another app is updating this team.'}
                continue
            try:
                claimed = self._claim(key, master)
                if claimed and claimed[0] == "busy":
                    statuses[source] = {"state": "Processing", "message": claimed[3], "key": key}
                    continue
                self._log("processing", team=folder.name, key=key)
                if claimed and claimed[0] == "routing":
                    receipt = json.loads(claimed[2])
                    existing = Path(receipt.get("master", claimed[1]))
                    if not verify_jpeg(existing, receipt["sha256"]):
                        raise ValueError("The local finished image needs recovery before delivery.")
                    if existing != master:
                        install_copy(existing, master, receipt["sha256"])
                else:
                    receipt = self._render_master(job, team, folder, version, master, cancel)
                    master = Path(receipt['master'])
                receipt.update(master=str(master), published_output=str(published))
                self._state(key, "routing", master, receipt)
                self._ensure_archive(key, master, published, receipt)
                archive_only = team.get('archive_only_nonce') == team.get('rebuild_nonce', 0)
                receipt['archive_only'] = archive_only
                for destination in job.get("routes", []):
                    if archive_only:
                        target = str(Path(destination) / master.name)
                        self.db.execute('INSERT OR IGNORE INTO routes VALUES (?,?,?)', (key, target, 'omitted'))
                        self.db.commit()
                    else:
                        self._deliver(key, master, destination, receipt["sha256"])
                self._state(key, "completed", master, receipt)
                team.pop('apply_team_settings', None)
                statuses[source] = {"state": "Completed", "output": str(master), "published_output": receipt["published_output"], "master": str(master), "key": key, "message": "",
                                    'sha256': receipt['sha256'],
                                    'layout_summary': receipt.get('layout_summary', {}),
                                    'render_request': receipt.get('render_request'),
                                    'render_signature': receipt.get('signature'),
                                    'notice': self._delivery_notice(job, receipt)}
                self._log("completed", team=folder.name, output=str(master), published_output=str(published),
                          layout_summary=receipt.get('layout_summary'), archive_only=archive_only,
                          measurement_timings=receipt.get("measurement_timings"), render_timings=receipt.get("render_timings"), source_cache_hits=receipt.get("source_cache_hits", 0))
            except TeamHeld as error:
                statuses[source] = {'state': 'Editing', 'message': str(error), 'key': key}
            except SourceNotSettled as error:
                self._state(key, "interrupted", master, message=str(error))
                statuses[source] = {"state": "Waiting for copying to finish", "message": str(error), "key": key}
            except OSError as error:
                self.retries[key] = monotonic() + 30
                if receipt:
                    self._state(key, "routing", master, receipt, str(error))
                else:
                    self._state(key, "interrupted", master, message=str(error))
                statuses[source] = {"state": "Retry needed", "message": str(error), "key": key}
                self._log("retry", team=folder.name, message=str(error))
            except (ValueError, RuntimeError) as error:
                if receipt:
                    self._state(key, "routing", master, receipt, str(error))
                else:
                    self._state(key, "review", master, receipt={"configuration": self._configuration(job, team)}, message=str(error))
                statuses[source] = {"state": "Needs attention", "message": str(error), "key": key}
                self._log("review", team=folder.name, message=str(error))
            finally:
                self.db.execute('DELETE FROM delivery_locks WHERE key=? AND owner=?', (lock, self.owner))
                self.db.commit()
        if cancel and cancel.is_set():
            for team in job["teams"]:
                source = str(Path(team["manifest"]["source_folder"]).resolve())
                if statuses.get(source, {}).get("state") == "Queued" and team.get("production"):
                    statuses[source] = deepcopy(team["production"])
        result = {"job": job, "statuses": statuses}
        if only_source:
            result['only_source'] = str(Path(only_source).resolve())
        return result
