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
resumes the watcher. Preview-only setup remains paused. **Start / apply settings**
explicitly applies saved edits to outdated completed teams. Changed JPEGs receive
new delivery receipts; unchanged versions are never automatically sent twice.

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
is exposed. New targets are never overwritten. An intentional settings update may
atomically replace only a tracked derivative whose previous digest still matches
the app's receipt. Old protected masters are kept; externally modified files are
blocked. Filesystems supporting neither
operation fail explicitly; normal removable/network volumes no longer require
hard links.

**Save production report…** packages exact team states/errors, visible export and
master existence, source pitch/row separation/scale, job settings and recent logs.
No image files, thumbnails or image caches are included. This evidence is needed
to diagnose a specific field run; passing synthetic tests does not establish which
error occurred on an operator's machine.

## Preview/export parity in 0.13

Earlier Completed receipts were keyed only by source content, so current previews
could silently reuse an older layout JPEG. Receipts now include a content-aware
render request and exact layout plan. Settings, the active large-team style,
reference geometry, manual corrections, selected template bytes, row CSV and
detector identity invalidate the render; routes and source renames do not.
Maintainers must bump `render_contract.LAYOUT_REVISION` when layout rules change.

Explicit Start applies pending requests. Each changed render is stored in a
protected revision directory with the same basename. An `updating` receipt is
committed before publication; a restart finishes tracked copies without rendering
again. Per-team and per-destination leases serialize updates. Stable Completed,
Upload and Samples filenames now contain the current image. An unchanged JPEG
keeps its original delivery receipt even if nonvisual settings changed. A genuinely
changed version is a new delivery, and can print once. Ambiguous sending receipts
still hold for review. Export-only comparison batches remain export-only until an
explicit Send; Send itself never applies an edited preview.

## Live editing and stable team filenames in 0.15

The ledger now separates a team's stable output identity from the current input
content. Its output scope uses the incoming root, relative team folder and saved
output-set identity. The first upgrade adopts the existing receipt's basename,
including earlier deliberate rebuilds. Later exclusions, additions, deletions or
rebuild nonces update that same JPEG. A separate explicit comparison batch creates
a new output set. Moving the Completed directory keeps the saved identity.

Receipts record `input_content` separately from `render_request`. A changed input
or explicitly exported review signature must render again even when global Apply
is disabled. Private revision paths include content and settings; older masters
remain intact. Legacy receipts are adopted without rendering or printing when
the current content can be matched to their old identity. Source hashes, tracked
destination digests, atomic copy publication and ambiguous-print protection remain.

`ProductionControl` holds a selected team with an editing token and generation.
Editing invalidates in-flight generations, even if a hold is subsequently released.
Private rendering and source checks run outside its lock; only final public
renames/receipts run inside. An edit cannot interrupt that short final transaction.
Other teams continue, and late automatic results cannot overwrite the held draft.
Holds and layout overrides persist in the saved job; the UI rebinds them on reopen.

Manual Export uses the same worker, stable identity, master history and delivery
receipts as the watcher. It validates the reviewed signature against current
sources and geometry. It queues after the active render, releases the hold only
after a verified visible export, and retains the draft on failure. An unchanged
JPEG retains its once-only print receipt. Earlier untracked duplicate files are
not deleted; externally edited files still cannot be silently replaced.
