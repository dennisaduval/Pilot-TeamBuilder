# Live inventory and finished-image recovery

Folder discovery runs on its own metadata-only worker every **10 seconds**. It runs
while setup is paused and while rendering is busy; it never starts exports by itself.
Copy-settle/ready-marker checks still decide when production may safely render.

Additions appear automatically. Deleting a PNG removes its inventory entry and stale
corrections. Renaming a file preserves annotations when a stable filesystem identity
is available. The content-based production identity prevents a rename from causing
another render/print. Exact duplicate image bytes are rejected regardless of filename:
remove or exclude the copy to resolve that error. Adding a genuinely different athlete
creates a new composition version.

Exclude/restore can be used even when an invalid PNG prevents a layout. During a busy
automatic tick the app briefly pauses/cancels safely, applies the saved exclusion and
resumes the watcher. Preview-only setup remains paused. Manual edits to a completed
team use deliberate Rebuild before a new delivery, preserving duplicate-print safety.

The authoritative JPEG is stored locally in the job's application-support state,
under `Production/<job-id>/Masters`. These durable masters are separate from the
bounded disposable raw render cache. The Completed folder is a durable visible
archive, separate from once-only Upload/Samples consumer deliveries. JPEGs sit
directly inside Completed, with no per-team subfolders. A Completed status requires
that its archive JPEG exists and matches the retained master. Missing archive
copies restore automatically; consumed print/upload copies are not resent.
The Completed folder must be outside consumer folders for safe restoration.
Use **Job → Open completed folder** for the archive or **Open finished image**
for the protected master. A changed archive file produces Export blocked without
overwriting it or preventing other teams from processing.

For older receipts or a missing/corrupted protected master:

1. Look for an unchanged, byte-verified copy at its completed or recorded destinations.
2. Restore that copy into the protected local master store.
3. If no copy remains, rebuild a local image from available original sources and
   current settings. A notice identifies changed-settings recovery.
4. Keep existing completed delivery receipts; do not resend old printing copies.

Recovery retains changed local files separately and never overwrites untracked
external files. Network writes retry while the local master remains available.
A publication interrupted after a print destination may have consumed its file is
still ambiguous and requires operator review; it is never automatically resent.

Version 0.10 adds a frozen preview geometry reference, preventing each team from
independently redefining overlap, row spacing and athlete size. Existing delivered
images are retained. **Rebuild all exports (no printing)** deliberately creates a
new Rebuilt batch folder and queues all production teams with current settings.
Explicit Start is still required. The previous batch is kept; upload/sample copies
are omitted, not resent. **Rebuild selected team** remains an intentional new
delivery and can print again. New incoming teams use ordinary configured routing.

Atomic publication first uses hard links, then platform exclusive rename:
Darwin renamex_np(RENAME_EXCL), Linux renameat2(RENAME_NOREPLACE), Windows
non-replacing rename. Staging is beside the destination. No partially written JPEG
is exposed and existing targets are never replaced. Filesystems supporting neither
operation fail explicitly; normal removable/network volumes no longer require
hard links.

**Save production report…** packages exact team states/errors, visible export and
master existence, source pitch/row separation/scale, job settings and recent logs.
No image files, thumbnails or image caches are included. This evidence is needed
to diagnose a specific field run; passing synthetic tests does not establish which
error occurred on an operator's machine.
