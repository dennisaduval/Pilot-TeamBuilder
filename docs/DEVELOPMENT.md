# Pilot TeamBuilder ongoing development record

## 2026-11-26 — TB-001 / 0.1.0.dev0

### Goal and production contract

Build a separate offline production module for hundreds of composite teams.
The final panorama is landscape 26 × 8 inches / 7800 × 2400 at 300 PPI. Left
24 × 8 inches is artwork, right 2 × 8 is a rotated team identification strip.
Only one JPEG is rendered for later upload/sample routing. Athlete placement is
22 × 6 inches, initially x=1–23, y=0.75–6.75 inches (center 12,3.75).
All source photography must remain unchanged. Production defaults should be
easy to use with large previews and saved job/template settings.

### Repository review and provenance

- Reviewed `dennisaduval/VolumePilot` main at
  `01891a60e2417a7e72d8cebdd5b9c51770ea2092`: root README and architecture
  decisions 0001 and 0006. Capture uses .NET/Avalonia, local SQLite, ULIDs;
  HQ integration uses versioned contracts and offline idempotent operations.
- Reviewed `dennisaduval/Pilot-PanoBuilder` main at
  `58da7ef9f18deab9b4b2f79167eb6e313a09ef5e`: pyproject, contribution workflow,
  template catalog, face geometry, image engine, print layouts, model, workflow.
  Its current Python/Pillow baseline is a practical fit for the image engine.
- Reused/adapted PanoBuilder's font fitting and rotated right strip drawing in
  `identification.py`. JPEG encoding retains quality 95, no chroma subsampling,
  and 300-PPI metadata. Its decode cache design informs the two-layer cache.
- PanoBuilder's portrait head normalization and single-best-face detector are
  deliberately not used for team scaling or detection: both conflict with
  preserving physical proportions or identifying multiple heads for review.
- Reviewed local Pilot Hotfolder config, files, samples, and engine conventions:
  per-job folders, staged publication, stable snapshots, SQLite history. These
  are future workflow adapter candidates, not dependencies of the pure engine.
- Repository access uses the connected GitHub interface; direct shell Git/network
  access cannot resolve DNS in this environment. Local files are an additive
  module staged for a feature branch, not a full checked-out VolumePilot tree.
- The recovery ZIP could not be downloaded because of shell DNS restrictions;
  current PanoBuilder source was reviewed directly through GitHub instead.
- The supplied row CSV was read in full from its current source. The packaged
  table preserves all 45 records, including 17=(8,9), 33=(12,11,10),
  39=(14,13,12), 42=(15,14,13), and 45=(15,15,15).

### Architectural decisions

Separate Python package at the root of `dennisaduval/Pilot-TeamBuilder`, with pure serializable
domain geometry, a pure composition module, filesystem/template/render adapters,
and a development CLI. No changes to existing applications or shared runtime
dependencies. Keep future UI, detection, persistence, and routing behind adapters.
No cloud calls or model downloads are required by this milestone.

`source_scale` means extraction pixels per original common capture pixel.
Crop translation alone does not change that scale. A different resize requires
explicit metadata; unknown values block composition. `relative_height` is a
validated ranking measurement supplied by the caller, not inferred from canvas
or alpha height. The detection/metadata adapter must establish both later.

Source coordinates must be EXIF-oriented pixels. Body bounds contain the full
visible silhouette; head bounds include hair. Current head rectangles also serve
as conservative face-protection regions; a later adapter must distinguish
anatomical faces from hair, eyes, shoulders, feet, and reflection boundaries.
Inputs with multiple heads are held for correction, never silently reduced to
the largest face. The renderer verifies source dimensions and alpha bounds.

Normalize source resizing back to capture coordinates, then apply exactly one
team scale to every normalized athlete. Global scale is limited by both full
body bounds and configured placement bounds. Natural starting size uses median
body height only to choose a common group size; it does not rank or individually
resize athletes. Smaller teams remain centered. Group scale is a fit fraction
in (0,1]. Offsets reserve space within the area; manual offsets that escape it
produce explicit review issues. UI controls should use 1/8-inch steps; subtle
V step remains finer (0.025 inch default, 0.25-inch edge cap).

Head spacing is a requested minimum with a safety floor of 1.1 × the widest
normalized head. Vertical row separation is 1.5 × median normalized head height.
Equal-count rows alternate by half a head-spacing step; otherwise rows center.
The whole visible group, including staggering and wide poses, is centered and
scaled together. Exact final head spacing can shrink when the group must fit.

CSV extension above 45: start with the last defined distribution. Add one
athlete to the shortest row, with ties favoring the backmost row. When every row
reaches 16, add a row and evenly redistribute the new total, assigning remainders
back-to-front. Thus 46=(16,15,15), 48=(16,16,16), 49=(13,12,12,12),
65=(13,13,13,13,13). This is a deterministic extrapolation; exact CSV entries
always win. Missing entries below the largest defined count are errors.

Rendering decodes one athlete at a time and caches at most two artwork layers.
Cache ownership is single-worker; parallel team jobs need separate caches and
a bounded queue. Template ratio must be exactly 3:1; lower-resolution templates
are resized for synthetic use. Production preflight should flag upsampling.
Publication stages and fsyncs the JPEG, verifies decoding, then atomically links
it into place without replacement. Filesystems without hard links fail visibly;
network-safe delivery is a future routing concern. Existing files always block
publication, including deliberate rebuilds until versioned destinations exist.

### Validation

- 23 unit/integration/regression tests pass on the current host, Python 3.13.1,
  Pillow 11.3.0. All CSV team sizes plus 46,47,48,49,64,65,100,257 are exercised.
- Mathematical checks: all source-body transforms fit the area, per-athlete
  source normalization followed by common scale, exact row totals/capacity,
  deterministic assignment/order, centering, staggering, V and row separation.
- Regression fixture records the exact nine-athlete rank order and geometry.
- Integration verifies 7800 × 2400 RGB JPEG, 300 PPI, nonblank identification
  strip, foreground layering, unchanged source hashes, no overwrite, cleanup,
  source geometry mismatch rejection, template cache, invalid templates.
- Existing local Pilot Hotfolder suite: 13 tests pass; no source changes there.
- Synthetic 42-athlete full render succeeds with stage timings. This benchmark
  uses small synthetic PNGs and is not a production speed estimate.
- Python 3.13 CI tests passed on Linux, macos-latest and Windows for engine
  revision `be287fa709e87ffab13a3fdacc4c8d0033dd7748` in draft PR #25.
  macOS runner testing is not Apple Silicon photographic field validation.
- Initial Linux CI passed. The macos-14 job was cancelled before tests ran;
  its annotation is not available through the connector. Use macos-latest for
  the current supported runner; do not infer a code failure from that cancellation.

Repository handoff: `https://github.com/dennisaduval/VolumePilot/pull/25`, branch
`feat/teambuilder-tb001-foundation`. Changes are additive and unmerged. Broader
repository .NET/HQ checks were still running when this record was updated.

### Known limitations / outstanding work

TB-001 is a foundation milestone, not field-ready software. No production UI,
hotfolder watcher, database, crash recovery, detection model/helper, persistent
detection cache, network router, print deduplication or packaged Mac app exists.
Manual correction data is immutable and serializable, but there is no operator
editor or general-purpose saved-job loader yet. CLI is synthetic-demo-only.

Face preflight uses conservative head-vs-body rectangles; wide body boxes can
create false positives. It reports review issues rather than guaranteeing face
visibility. Renderer can write a flagged draft; no automatic approval/routing
exists. Add silhouette-aware face visibility before any unattended routing.
Do not treat bounding-box fit as proof of photographic quality.

Real cropped/resized input needs original geometry metadata, original captures,
or operator-calibrated capture scale. Current explicit scale/height values are
synthetic/manual and do not claim automatic physical-height measurement.
No Core ML/Metal/Vision acceleration or production benchmark has been attempted.
Template settings, ICC color management and very-long-name font sizing need
production validation. A single enormous PNG can still require substantial
memory; add pixel/memory budgets before accepting untrusted unattended inputs.

### Next independently testable milestones

1. **TB-002 Detection and source manifests:** versioned job/team manifest loader,
   all-head Apple Vision adapter with CPU fallback, alpha/body/hair geometry,
   capture crop/resize provenance, reduced-resolution coordinate mapping,
   confidence flags and content/model-version keyed persistent detection cache.
   Add missing/multiple-head, scale ambiguity and crop metadata fixtures.
2. **TB-003 Preview/review UI:** large panoramic preview, job/queue/status header,
   navy/royal/orange/sky/cloud/instrument palette, Inter fallback; 1/8-inch controls,
   head/height editing, rank/row/slot moves, exclusion/restore, individual offsets,
   saved template overrides, cached-layout rebuild, approve and intentional reprocess.
3. **TB-004 Production:** stable-folder/ready-manifest ingestion, validate every
   image, checksum deduplication, SQLite state/leases and crash recovery, job paths,
   single render with verified multi-destination routing, upload/sample/processed/
   review/log folders, no overwrites, no duplicate printing, interruption and
   disconnected-network fault tests. Idle-time alone is insufficient proof of
   a complete network transfer; support an explicit producer-ready handoff.
4. **TB-005 Field validation:** actual athlete PNGs, matching original captures,
   templates, expected composites; validate height accuracy, alpha-aware face
   visibility, realistic scale, colors, speed/memory on Apple Silicon, extended
   unattended events. Package a signed/notarized Mac application after validation.

Future HQ exchange should include schema revision, job/event/group/subject IDs,
installation identity, immutable source hashes and stable idempotency IDs, with
a local outbox. Do not share HQ database models or make field work cloud-dependent.

## 2026-11-26 — Dedicated repository migration

The canonical project repository is now `dennisaduval/Pilot-TeamBuilder`.
The source was transferred directly from VolumePilot PR #25 at pinned head
`64269d0a532c231d3f1d53ef4156fb8e11fa4245`.
Source, tests, CSV and pyproject move unchanged from `apps/PilotTeamBuilder/`
to this repository root. Only README/development paths and CI working-directory/
trigger configuration change. The new repository's existing .gitignore is retained.

The local computer connection became unavailable during migration, so the
transfer uses GitHub directly. Do not assume a new local checkout was created.
Run validation through this repository's Linux/macOS/Windows CI.

Use feature branches and reviewed pull requests into main. The historical
VolumePilot PR #25 is superseded by the foundation PR in this repository;
its branch is retained as a historical reference. Do not merge it into VolumePilot.
Future work resumes here with TB-002 (manifests, offline detection and cache).
The earlier milestone record describes the original implementation history.

## 2026-11-26 — TB-002 / 0.2.0.dev0

### Implemented increment

- Strict schema-v1 manifest parser, recursive PNG inventory and explicit
  per-athlete capture scale/relative height/geometry/provenance. Unknown values
  remain review items rather than canvas-based guesses. See MANIFEST.md.
- Manifest-to-analysis-to-layout CLI, optional single draft JPEG, complete
  per-athlete results, explicit exclusions, manual head/row/inch-offset records,
  duplicate-content and unlisted-PNG checks. All active inputs must pass source
  preflight before layout. Layout collision warnings remain review flags.
- Offline native Swift Vision helper, native-architecture macOS build script,
  all-face observation contract, revision 3, default automatic compute selection
  and explicit CPU retry. Reduced-resolution RGBA preprocessing with neutral
  matte and independent x/y source-coordinate mapping.
- Hair-inclusive alpha head estimates near detected faces, truncated-window
  review checks. Anatomical face rectangles remain separate in analysis reports.
- SQLite WAL cache keyed by source SHA-256, helper/OS/compute identity and
  preprocessing version. Cache survives restart; source/model changes invalidate;
  manual corrections preserve raw detections; failed requests are not cached.
- Bounded immutable PNG snapshots, transparency/dimension validation, source
  content hashes checked against bytes actually decoded during final rendering.
  Existing renderer now uses the same safe loader.
- Tests exercise preflight, metadata uncertainty, coordinate mapping, CPU retry,
  all-face preservation, cache reuse/invalidation/corruption/restart, duplicate
  input, exclusions, source changes, full CLI rendering and review exit codes.

### Validation and operational limits

51 tests discovered locally with Python 3.13 and Pillow 11.3.0: 50 pass; one native
macOS helper smoke test is skipped on Linux. CI builds the native helper and
runs default/CPU blank-image smoke tests on macOS; these do not establish actual
face detection accuracy. Initial revision f348286 passed all 49 then-current tests
on macOS CI, including compiling the Swift helper and default/CPU blank-image
execution; Windows/Linux CI also passed (native-only test skipped). Final revision
results are tracked in [PR #2](https://github.com/dennisaduval/Pilot-TeamBuilder/pull/2).

Final review also added a regression for tiny cutouts in very large transparent
canvases: render crops to actual alpha bounds before scaling, preventing enormous
temporary allocations while retaining source-coordinate placement. The PNG loader
converts Pillow decompression-limit failures into preflight issues. Extreme source
scale values produce explicit review errors instead of numeric overflow failures.

No actual athlete photographs are available. No automatic physical-height
estimation, crop metadata recovery, eye/shoulder/foot landmark adapter or
silhouette-aware face occlusion solver has been validated. Capture metadata must
be provided/reviewed explicitly. Automatic detection is Mac-only; other platforms
can use reviewed manual-head records. Python adapter tests use injected synthetic
faces; production confidence thresholds/hair bounds need real sample validation.
The Swift source is compiled/tested on macOS CI, not on this Linux workstation.
Native binary signing, notarization and app packaging remain future milestones.

The initial repo foundation PR #1 remains unmerged. Develop this increment on
its feature head with a stacked PR so foundation review can remain independent.
Merge #1 first, then retarget the TB-002 PR to main before merging it. No existing
VolumePilot/PanoBuilder application or main branch is modified by this increment.

Continue with TB-003: production desktop review UI, saved jobs/templates, large
panoramic preview and correction tools; keep source preflight/calibration visible.
Before unattended routing, complete TB-004 stable handoff/state/recovery/print
idempotency and refine alpha-aware face visibility. Real photographs/templates
will validate quality and timing when available, without blocking UI development.

### Native API references

- https://developer.apple.com/documentation/vision/vndetectfacerectanglesrequest
- https://developer.apple.com/documentation/vision/vnrequest/supportedcomputestagedevices
- https://developer.apple.com/documentation/vision/vnrequest/setcomputedevice(_:for:)
- https://developer.apple.com/documentation/vision/vnrequest/usescpuonly

Modern CPU assignment selects a supported CPU device per compute stage on macOS
14+. The legacy property is only used on macOS 13. Vision chooses its own devices
in default mode; this is not a promise that each operation uses a particular GPU
or Neural Engine. Benchmarking with real athlete PNGs remains necessary.

## 2026-11-26 — First real-image sample inspection

Actual private photography is now available; the earlier statement that samples
were unavailable describes the initial TB-002 implementation only.

- Inspected 44 extracted RGBA PNGs in four team folders, with counts 11, 11, 5,
  and 17. All decode successfully at 4000 × 6000 (24 MP); no content duplicates.
- The 17-image team exercises the exact (8,9) two-row CSV configuration; the
  other three teams exercise single-row configurations. All photos retain the
  same camera-model and 50-mm focal-length metadata. Matching EXIF is supporting
  evidence, not proof of identical distance, crop or physical height.
- The operator explicitly confirmed the original canvas and extraction scale
  were retained. Source scale 1.0 is therefore appropriate for THIS sample set;
  it must not become an unverified default for future jobs. Private local
  manifests record that confirmation; relative-height measurements remain unset
  pending face/head/foot validation. No height is inferred from raw alpha height.
- Visible cases include head bows, floor reflections, wide arms/poses and large
  relative athlete-size differences. Raw nonzero alpha reaches the canvas bottom
  in all 44 images, confirming that reflection extent is unsuitable as a foot
  anchor. Body content must be distinguished from reflections and accessories.
- Twenty PNGs contain faint alpha whose bounds differ by more than 32 pixels
  from an alpha>8 support mask; largest measured extent difference is 1175 pixels.
  These are extraction-residue diagnostics, not invalid images. No faint pixels,
  reflections or accessories were removed or altered during inspection. Keep
  raw/supported/anatomical bounds distinct before refining layout containment.
- Added a private local sample inspector with selected EXIF hints, alpha-threshold
  diagnostics, hashes, counts and per-image results. It never emits GPS, authors,
  camera serials or raw XMP. Full decoding plus hashing/diagnostics took about
  27 seconds on the Linux development host; this excludes face detection/rendering
  and is not an Apple Silicon production-speed estimate.
- Fixed source discovery so Finder metadata and AppleDouble archive sidecars
  cannot become extra athletes or invalidate an otherwise complete manifest.
  Ordinary hidden PNGs remain included, and invalid real PNGs stay visible as
  errors. Inventory and preflight use the same discovery rules.
- Validation: 56 tests discovered locally: 55 pass; native-Mac test skipped on
  Linux. Five new tests cover metadata sidecars, hidden athletes, end-to-end
  preflight consistency and non-destructive/private sample inspection. The samples
  themselves remain outside Git. Only anonymous aggregate findings and synthetic
  regression fixtures are committed; no customer images or private reports.

Native Vision cannot execute on this Linux host. This inspection does not claim
real-photo face/head accuracy or approved composite quality. Continue with the
review interface and run these private samples through the native detector on a
Mac when the application is ready; never upload customer photos to public CI.

## 2026-11-26 — TB-003 / 0.3.0.dev0 — Initial desktop review

Implemented a separate Tk review layer using PanoBuilder's existing desktop
pattern: main-thread widgets and queued background image work. Reviewed the
current PanoBuilder app and the supplied VolumePilot Brand Style Guide v2 before
implementation. Reused the existing composition, validation, detection, CSV,
template and final rendering modules; no changes to other VP applications.

Features: saved jobs/recent-job selection; team queue/status/counts; large actual
panorama preview and placement overlays; athlete list; visual hair/head rectangles
and anatomical top/foot anchors; manual height ranks, row distributions, row/slot
moves, exclusions/restoration, 1/8-inch individual dragging; group settings in
inches; per-team templates and remembered template composition presets; verified
numbered full-JPEG export and saved export history. See DESKTOP.md.

Added a bounded geometry cache so layout and metadata edits do not repeatedly
decode all PNGs. It stores only dimensions, bounds, heads and source hashes, keyed
by current file version and detector identity. Small preview assets have a strict
64-MiB LRU budget; one worker owns both caches, and at most one replacement task
waits behind the active task. Stale results are closed rather than displayed.
Disk face caching is retained. Manual measurement failures never become approved
metadata or cause silent image omission.

Export rechecks a signature over the actual manifest, layout, source hashes and
template versions. The renderer additionally checks template versions before and
after rendering and source hashes against the decoded bytes. Manual out-of-area
placements block export; conservative overlap warnings may be explicitly reviewed.
Saved jobs use staged atomic writes and reject conflicting external edits.

Local validation: 73 tests discovered, 71 pass, native-Mac and graphical-display
tests skipped on this Linux development session. New tests cover job round trips,
external file conflicts, source-normalized height anchors, non-destructive restore,
manual rows/ranks, template presets, measurement/thumbnail reuse, cache bounds,
stale-template export rejection, full-size export, out-of-area export rejection,
bounded worker replacement, startup retry and an actual Tk review/export flow.
The GUI smoke runs separately under Xvfb in Linux CI; remote CI results and the
synthetic screenshot artifact are linked from the TB-003 PR. Local Xorg initialized
but this command environment could not connect a GUI client; no local visual
inspection is claimed until the CI smoke/screenshot is reviewed.

Initial revision d8fab39 passed Linux, Windows and Apple Silicon Mac CI. The
actual Linux Tk open/edit/save/export smoke also passed; its synthetic screenshot
is retained as a workflow artifact. Follow-up adds verified manifest import and
an Apple Silicon preview bundler (PyInstaller 6.22.3), bundled helper/CSV resolution,
signature verification and frozen-app startup smoke. The bundle uses an ad-hoc
signature and is not Developer-ID signed/notarized. Packaging results are tracked
in PR #3; do not claim an event release or private-photo Mac validation.

Preview revision 7574a64 built successfully on the native arm64 macOS-26 runner,
passed bundle signature verification and launched the frozen desktop with its
bundled row table/helper. CI uploaded the resulting ZIP; no Python/Xcode setup
is required on the test Mac. The Linux GUI smoke and Windows/Mac tests also passed.
A Demo toolbar action provides the same synthetic review/export flow without CLI
commands. Final artifact/check URLs are kept in PR #3's description.

PR sequencing: this increment is based on PR #2 head 7e664ed, while #1 and #2
remain unmerged. TB-003 is a stacked PR against #2's feature branch. Merge #1,
retarget #2 to main and merge it, then retarget TB-003 to main before merging.

Limits: first developer desktop preview, no notarized production Mac app; no automatic
head-to-floor physical-height estimation or arbitrary crop/resize calibration;
no alpha-residue cleaning or silhouette-aware face solver; no hotfolder processing,
route/print queues, crash recovery, job database or multi-destination approval.
Network destinations are selected mounted folders. The initial manual review
flow requires verified calibration and anchors/height values. Preview/source
validation remains conservative. Real photo/Apple Silicon UI field tests are still
needed using the private sample archive. Continue with desktop refinement and
TB-004 production workflow rather than treating this version as event-ready.


## 2026-11-26 — TB-003 / 0.3.1.dev0 — Folder selection and live layout

User field feedback: "Import team" misleadingly required a JSON manifest and hid
direct PNG selection under "New job." Main toolbar now explicitly offers
Choose team folder and Open saved job. The advanced manifest importer remains
available under its accurate name. Direct folders or parent collections load
without JSON; the source list populates before background analysis completes.
Adding an existing source selects it without overwriting manual corrections;
distinct same-named source folders receive distinct job IDs. A real-folder
selection from the synthetic Demo starts a real job with fresh paths.

The large panorama now has Layout/Athletes tabs underneath. Layout follows the
user-supplied simulator reference: included athlete count, requested rows,
back-to-front distribution, and live sliders for row separation, inverted-V,
head spacing and group scale. Advanced inch controls and visual head/height
corrections remain available. Athlete count reflects actual included files.
Auto remains authoritative CSV behavior. Explicit requested rows are a saved
manual override: divide count by requested rows, put remainder backmost first,
validate nonempty rows and capacity 16. Exclusion returns to Auto. No source is
silently omitted and no anatomical height estimator has been invented.

Slider changes debounce for 180 ms and reuse existing geometry/thumbnail caches.
Pending changes disable approval, flush before save/team changes/close, and
require an updated preview before export. Tests added for direct directory
selection without a JSON dialog, preserving edits, same-name identities, valid
requested distributions through 257 athletes, saved override validation, cached
rebuilds and actual live-slider/row-picker interactions under Xvfb. Cross-platform
CI and the rebuilt native bundle are the validation gate for this increment.
Real photography still requires reviewed head/height data before composition.


## 2026-11-27 — TB-004 / 0.4.0.dev0 — Automatic hotfolder production

User feedback established that the primary product flow must be saved job setup
and automatic hotfolder production, with review limited to exceptions. Replaced
exposed manifest import and the many toolbar actions with Choose hotfolder,
Job setup and Start/Pause. The correction pane is hidden by default; source errors
are readable and an exceptional team gets an all-source overview, not a blank
panorama. Folder names print verbatim. Default files can be selected directly;
the setup screen explains automatic naming and main screen shows the resolved pair.

Implemented color pairing from player filename tokens, case-insensitive default
and color/default names, consistent-team validation and no default fallback for
missing colors. Mixed/missing identifiers and duplicate roles are explicit errors.
The job row CSV is selectable with the bundled CSV as default. Composition settings
are job-wide, including later arrivals. A common source-to-output scale is calibrated
at 85% of the initial largest-team fit; smaller teams keep this size. Job size can
reach 300%; boundaries still block oversize teams. Fit largest team resets the
reference deliberately. Finished deliveries are not silently regenerated by edits.

For the user-confirmed original-canvas/fixed-camera setup, automatic face positions
supply a stature ranking proxy against one common capture reference. This avoids
individual foot/height approval and never uses transparent bounding-box height as
physical stature. Unknown crops/resizes, changed canvases, ambiguous faces and
uncertain heads remain exceptions. Recorded provenance distinguishes this ranking
proxy from a physical height measurement. Native Mac photographic validation is
still required. Replaced body-box visibility warnings in the desktop adapter with
sampled actual-alpha face coverage checks; the pure engine retains its conservative
contract for other callers.

Added a separate production coordinator and bounded worker, quiet-period and
optional team.ready transfer handling, serial full-resolution rendering, prepublish
source checks, cached file hashes, durable SQLite processing/route receipts,
content-derived output identities, interrupted-render verification, bounded retries
and JSON-line logs. Verified one JPEG is copied to upload/sample destinations.
Consumed print files never trigger automatic resend; ambiguous interrupted delivery
is held. Sources remain untouched; automatic archival is intentionally outstanding.
Job state auto-saves with the existing conflicting-write guard. The renderer's
optional prepublication callback leaves existing CLI callers compatible.

Export button maps navy text in every state, including disabled, to remove native
gray-on-orange ambiguity. Header and window title use actual package __version__.
Added a platform-wide version-display convention; Capture/PanoBuilder/HQ changes
need their own repository builds and are not claimed as changed here.

Initial local verification: 110 tests discovered, 106 pass, three graphical and one
native-Mac test skipped. Twenty-seven new production cases cover no-approval processing,
empty/incremental folders, stability/ready markers, source changes during render,
source preservation, colors/default overrides, common scale/enlargement, JPEG output,
routing/deduplication/consumed printing, recovery, exceptions and validation. The new
actual Tk automatic watch/route test will run with the existing GUI tests under
Xvfb in CI. This local host's Xorg cannot open a display transport, so local GUI
execution is not claimed; native Mac bundling and GUI results are recorded in PR #4.
Continue with private-photo Mac validation and operational error refinements before
calling this event-ready. Follow docs/DESKTOP.md and VERSION_DISPLAY.md on handoff.


TB-004 follow-up: canonicalized temporary paths in cross-platform tests, injected
the synthetic detector into both GUI workers, and preserved completed status when
pausing. Worker factories now capture only immutable paths rather than Tk-owning
application objects, and close cancels outstanding Tk callbacks. Auto stature
ranks can be adopted when an operator corrects one head or changes height order;
those corrections bind to source hashes so changed sources are held. An unchanged
autosave clears the dirty flag. Reopening/changing a job is blocked only while the
current production task is finishing, preventing results from merging into another
job. Final CI results and download links belong to PR #4.

Final UI inspection caught an internal autosave UUID in the job selector. It now
shows the saved job name, with a GUI assertion preventing UUID display regression.
A completed automatic team says Completed automatically rather than asking for
review. Selection boxes are shown only when the correction pane is open. Explicit
default file choices override ambiguous automatic defaults; ambiguous color pairs
still hold. GUI harness teardown collects retired Tk roots on the main thread.

Filename-color regression: use the appended suffix (before known processing
markers), not arbitrary athlete-name tokens. Mary_Green_42_Orange_team selects
Orange; Riley_White_42_team is uncolored. This prevents false mixed-color errors
for athlete surnames and keeps color selection aligned with Pilot Capture output.

Held-team recovery now fingerprints settings, corrections and template/CSV file
versions. Fixing a missing template or the capture setting retries that held team
automatically; unchanged failures stay held without repeating work. Completed
receipts remain independent of setting changes to preserve duplicate-print safety.
Regression cases cover repair/resume, setting correction/resume and unchanged holds.


## 2026-11-27 — TB-004 / 0.4.1.dev0 — Artwork versus printer canvas

User field report: the exact 3:1-only template validator blocked job setup. The
customer product remains 24 × 8 inches, while the printer receives a 26 × 8-inch
sheet containing a separate 2-inch identification allowance. Treating template
canvas dimensions as identical to final artwork was too restrictive.

The shared template loader now accepts either a 24 × 8 artwork canvas or a full
26 × 8 print canvas at arbitrary matching resolution, with one-pixel export
rounding tolerance in either dimension. Full-print templates use their LEFT 24/26
width as artwork; the rightmost 2/26 is excluded before resizing/compositing. The
app-generated identification strip remains separate. Background and foreground
can independently use either supported size. The artwork never stretches to fill
26 inches, and final output is still one 7800 × 2400 / 300-PPI JPEG. Source files
remain untouched. Foreground transparency is validated within the actual artwork,
so a transparent discard strip cannot mask an opaque design layer.

Updated setup guidance, dimension errors, desktop guide and displayed version.
Regression coverage includes both formats and mixed format pairs, cropped strip
sentinels, rounding, preview/final consistency, full JPEG dimensions/identification
and the automatic hotfolder flow with full-print templates. Tests and native Mac
bundle results are recorded in PR #4 before handoff. This does not add strip logos
or styling, which remain a future identification-layer enhancement.


## 2026-11-27 — TB-004 / 0.5.0.dev0 — Real operator automatic framing

User field feedback: nested team folders were not identified correctly, moderate
face confidence and height-ranking gates prevented automatic output, default
selection did not resolve missing color templates, original-photo size confirmation
was misleading, and full-body fitting made waist-up scaling/positioning difficult.

Added shared recursive team-folder discovery for picker and watcher. Real team
leaves are used rather than aggregate containers; common image wrappers keep the
parent team name. Re-selecting the same incoming folder rescans it and preserves
matching corrections; legacy aggregate rows are replaced when actual team leaves
are discovered. No source files are moved or changed.

Default relaxed mode accepts single faces at >=0.5 and does not block on uncertain
hair-analysis windows. Strict mode remains available at >=0.8. Geometry cache keys
include the policy to avoid reusing old strict holds. Height ranking uses the same
threshold, with a position-based proxy available for corrected manual heads under
confirmed original-size fixed capture. Missing/multiple/very-low-confidence faces
are still recoverable exceptions. Clarified source-photo size versus template
canvas language and made manual height/feet overrides explicitly optional.

Color-specific pairs still win when available. Missing pairs now use explicitly
selected defaults or a discovered complete default pair, with the fallback visible
in the main template label. Explicit default choices can also resolve mixed source
color labels. The source overview shows foreground/background designs even while
an athlete requires correction.

New waist-up display mode (upper 55% starting crop) preserves full source bounds
and dimensions for validation and stores a separate visible crop in placements.
The same clipping helper is used in preview and full render, clipping only athletes
to the placement box. Full-body mode retains the old complete-body fit contract.
Waist-up sizing anchors the back head line, so size no longer shifts the group
upward. Added visible job-wide up/down and left/right controls in 1/8-inch steps,
plus optional center guides that never enter final JPEGs. Old saved jobs migrate
once and recalibrate the common scale. This is a crop/framing policy, not an
anatomical-waist landmark detector or per-athlete head-size normalization.

New regression cases cover nested discovery/name preservation, watcher consistency,
moderate confidence and cached strict-mode changes, uncertain hair windows, manual
head-only recovery, default fallback, steady scaling anchors, independent position
changes, clipped lower-body canaries and legacy-job migration. Actual Tk CI also
runs automatic nested/color-fallback production with moderate detections and checks
position controls and guide toggles. Source policy/types and photographic quality
still need validation on the user's Mac; packaged preview/check results are in PR #4.

Visual validation follow-up: arrange the six live controls in two compact columns
and use weighted grid sizing for the panorama, reserving footer space before the
main pane. This keeps Export/framing controls visible on smaller screens. The GUI
smoke now asserts vertical button bounds. The completed count includes automatic
production receipts after preview updates, rather than counting manual exports only.


## 2026-11-27 — 0.6.0.dev0 foreground framing

Reviewed all 51 supplied flattened handmade composites privately. Samples show
centered small groups, wide larger groups, one/two/three rows, and lower-body
foreground fades. They cannot reveal source crop coordinates or hidden leg pixels;
no exact anatomical measurements or automated training claims are made. No customer
photographs or contact sheets are committed to the public repository.

Removed the crop checkbox and source trimming. Deprecated crop_body_fraction is
accepted for saved-job compatibility but never truncates source bounds. Production
foreground_framing uses full body widths, head-based placement, a 75%-body natural
scale estimate, and 10% lower initial multi-row scale. One global team scale is
bounded by width and the distance between back-row head tops and a front-row
head-bottom anchor 1/8 inch above the placement center guide. Source resizing is
undone before that common scale. Foreground hides intact legs; only the artwork
canvas boundary clips rendered overflow. Identification remains separate.

All job controls stay shared. Per-team width/row fitting supersedes fixed 85%
largest-team calibration to meet the requested row-aware sizing. Manual offsets
stay independent and out-of-bounds heads/width remain reviewable errors. Numeric
foreground_framing=0 retains the legacy full-body engine fit for API compatibility.
Version-2 job migration resets old base scale and crop presets once, retaining
non-destructive corrections and delivery receipts. Regression coverage includes
all 1–45 CSV sizes plus 64/100, single/two-row anchors, width use, resized source
normalization, intact leg canaries, foreground masking, and legacy job migration.
Actual photographic results still require a local run with source PNGs/templates;
flattened samples alone cannot validate detection or final face visibility.


## 2026-11-27 — 0.7.0.dev0 fast silhouette production

Operator feedback: inverted-V was too subtle/flat outside the cap; approximate head
boxes and offset boundary holds blocked automatic output. Speed takes priority over
anatomical head detection for this consistent original-size capture workflow.

Default desktop jobs now use transparency_mode=1, alpha>=16 top bands, original
incoming pixel scales, a common team scale, and top-coordinate ranking. No Vision
identity/detection or sampled face-obstruction gate runs on this path. Center-out
assignment/paint order keeps the hero in front; alpha tops descend at every outward
slot, distributing the capped slope rather than flattening outer athletes. Overlap
starts at 15% of representative silhouette width with an explicit percentage slider.
Group fitting accounts for ordinary individual/job offsets; lower bodies remain
intact behind the foreground. Pathological moves name Reset placement as the remedy.
Fast mode cannot certify faces or detect multi-person sources. Face mode remains
optional; fixed-capture/duplicate/source/template/delivery safeguards remain.

The largest first automatic team establishes the shared reference scale. Job setup
now saves AND starts the watcher. Pausing remains explicit. Held records retry after
configuration changes; completed receipts still prevent duplicate rendering/printing.
Version-3 migration resets the old reference and updates the default hero step once,
retaining manual changes, file hashes and delivery state.

Performance changes: geometry and UI thumbnails share one decode; preview edge is
640 with a 64-MiB budget; automatic workers skip thumbnail/panorama construction and
reuse the prepared layout for export. A disposable 2-GiB local raw-silhouette cache
avoids the second PNG decode. Original bytes are hashed before using cached pixels.
Rendering memory-maps one athlete at a time and resizes only the artwork intersection.
The same integer source window is used for cached/direct resampling so recovery
rerenders remain byte-identical. Cache misses/evictions fall back to originals.
Render/measurement stage timings and cache-hit counts are recorded in receipts/logs.

Private local measurements (Linux worker, not Apple Silicon production claims): four
24-MP PNGs/96 MP total loaded in 4.87 s through the previous two-decode thumbnail path
without any face detection, versus 2.94 s through the new shared-decode path (1.65x;
single run with possible warm filesystem cache; preview edge changed 1000 to 640).
Warm geometry was <1 ms. An 11-athlete real-source team produced zero holds; a later
automatic run took 7.08 s for measurement/cache and 2.46 s to export, with 11 raw cache
hits and 366 MiB disk use. Earlier uncached export was 12.66 s while regression tests
were also running, so that comparison is illustrative, not a controlled speed ratio.
The synthetic regression/CI results and packaged build are linked in PR #4. Customer
photographs, private renders, source paths and contact sheets are not committed.
Further native Mac/event throughput and template-specific visibility need validation.


## 2026-11-27 — 0.8.0.dev0 preview-first setup and maximal per-team fit

Operator correction: setup must remain paused while a representative team is
previewed and job-wide spacing/overlap/hero settings are tuned. Added Preview team
picker plus an independent setup field. External preview folders preserve Incoming,
settings and destinations; they are marked preview_only and excluded from processing
candidates. Preview re-selection preserves corrections. Save & preview never starts
the worker; only explicit Start does. The GUI regression includes existing incoming
PNGs during setup and asserts no production worker/output before explicit Start.

Reviewed sizing: a job scale frozen from the first/largest team could under-size
later teams, and fitting only the total head envelope could shift front heads down
when back rows reached the top. Fast mode now derives framing from the tallest
front-row silhouette (75% height reference; 90% multi-row cap). Exact pairwise linear
constraints choose the maximum feasible common scale from framing, full group width,
the front-anchor-to-highest-top distance, and all top-band bounds. Front head-band
bottoms stay 1/8 inch above the guide while back tops stay within the box. Defaults
remain shared; each subsequent team can grow or shrink independently. Individual
moves stay inch-valued; job X/Y offsets translate within bounds without resizing.
Reports retain limiting scales; the UI shows which boundary caps size.

Version-4 framing migration clears the stale fast-mode base_scale once and preserves
settings/corrections/receipts. Old fast receipts cannot reintroduce that cap. Legacy
face/full-body modes retain their existing scale contract. No automatic reprints or
source changes occur. Raw render cache, content verification, duplicate prevention
and copy-settle behavior from 0.7 remain in place. See docs/FITTING.md for formulas
and limits, including the approximate rather than anatomical three-quarter reference.

Added regression cases for external/internal preview selection, save/reload, no setup
exports, defaults inherited by actual incoming teams, preserved corrections, and
migration. Mathematical checks cover every CSV size 1–45 plus 64/100, centered/common
scale, fixed front anchor and saturation of a real width/top/framing constraint;
also later-team enlargement, front-row sizing, increased row spacing and the 10%
multi-row cap. Local suite: 161 tests, expected native/display skips. CI and packaged
preview evidence are maintained in PR #4. Native appearance still needs operator
validation with real event templates; fast top bands do not certify anatomical heads.

0.8 portability follow-up: normalize temporary fixture roots before comparing saved
paths (macOS /var aliases and Windows short names). Saved preview-only manifests
retain strict schema/path checks but do not require an external folder to remain
online after setup; actual preview/render paths still require live sources. Added
a removed-preview save/reload/production regression.


## 2026-11-28 — 0.8.1.dev0 live inventory and protected finished masters

Resume of operator feedback from 0.8 screenshots: folders/removed files were stale,
all completed teams could fall into a missing-master status, and Exclude was rejected
by the generic busy guard. The requested waist-to-three-quarter sizing change was
explicitly awaiting clarification; the question returned no answer. This patch keeps
0.8 composition/framing mathematics unchanged and completes independent fixes.

Added metadata-only InventoryScanner plus reconciliation helpers, independent of
render/preview workers, with a ten-second UI cadence and forced Refresh reconciliation.
It preserves current UI edits while merging older processing results; deleted entries
clean offsets/anchors/review hashes and invalidate exact row overrides. Stable inode
identities preserve renamed annotations. Content identities ignore filenames and
excluded images, so a rename or later removal of an excluded file cannot reprint an
unchanged composition. Legacy 0.8 ledger keys are adopted rather than starting a new
printing cycle. Byte-identical added copies remain explicit duplicates with clear
remove/exclude guidance. Only one uncached team's PNG bytes are hashed per tick.

Automatic renders now create a durable verified local JPEG before publishing tracked
copies to completed/upload/print destinations. Receipt master paths are independent
of consumer folders. Legacy completed masters recover from verified known copies or
via a local-only rebuild; no previous print delivery is resent. Current-settings
recovery retains the previous delivered digest and exposes a nonblocking notice if
the recovered local JPEG differs. Corrupted local copies are retained separately;
untracked/changed external copies are not overwritten. Added Job/Open finished image.

Exclude bypasses the generic busy guard, queues an edit after cancellation/finish of
an in-flight unit, autosaves, refreshes, and resumes only an already-running watcher.
Completed manual edits require intentional Rebuild for new delivery. Fast mode removes
misleading head approval prompts; anatomical controls remain in optional face mode.
Local suite and focused recovery tests cover live discovery, deletion/rename handling,
stale worker merges, invalid-alpha exclusion, old receipts, moved/corrupted outputs,
source changes and no-repeat printing. Two additional actual Tk flows exercise folder
discovery while production is deliberately blocked and exclusion during a busy tick.
CI results, source revision and packaged preview are recorded in PR #4.

Known: source top bands and 3/4 framing remain estimates; waist-to-3/4 adaptation is
pending operator clarification. Destination publication still requires atomic hard
links. Legacy local-only recovery may use current settings when no original master
copy exists; a notice states that prior deliveries were not resent. Original athlete
PNGs remain untouched. Source archival is still future work.

0.8.1 GUI follow-up: a background inventory result could reload slider variables
before their debounced change committed. Inventory application now flushes pending
edits first, and slider movement immediately invalidates older preview tokens. The
existing real GUI defaults-inheritance test covers this race. Re-selection assertions
compare saved semantic state while permitting new filesystem-identity metadata.


## 2026-11-28 — 0.9.0.dev0 confirmed waist-up to three-quarter fitting

Dennis confirmed: maximize team width while visible front-row athletes remain
between waist-up and three-quarter length; center teams that hit waist-up first.
Replaced the single 75%-of-body cap in fast mode with explicit 50%–75% silhouette
references at the foreground cover line. The line defaults to the placement-box
bottom; Advanced supports an optional shared inch-valued override, 0 = follow box.
An orange preview guide makes the reference visible. Original source pixels and
the foreground layering remain intact; there is no lower-body crop or new detector.

Added a pure piecewise-linear framing solver. It accounts for hero offsets,
individual inch moves, the front anchor and clamped job Y translation. Exact
candidate-line intersections bound each interval; linear inequalities yield legal
scale windows. All athletes retain the same pixel scale. Single-row default size
reaches the largest legal width/waist/top limit. Multi-row framing retains a modest
reduction before safety bounds. Job size preferences stop at the framing limits;
values above 100% can relax multi-row reduction but never exceed waist-up.

Where exact CSV rows, differing silhouettes or placement bounds make the 3/4
minimum size impossible, use the largest safe waist/width/top fit and expose a
nonblocking informational note. Do not discard athletes or invent different rows.
Extreme downward group moves that leave no framing room are limited rather than
turning a valid team into a production hold. Invalid individual geometry retains
specific correction guidance. Optional legacy face/full-body sizing is unchanged.

Version-5 migration clears obsolete fast calibration and preserves job defaults,
template presets, corrections and completed receipts. Existing completed teams are
not automatically reprinted; deliberate Rebuild applies the new fit to delivery.
Ten new regression cases cover medium-team enlargement, small-team waist limits,
size preferences, vertical/manual moves, cover lines, multi-row tops, every CSV size
plus 64/100, mixed geometry and migration. Existing maximal-fit assertions now use
the accepted range instead of the superseded single framing cap. CI build/results
and packaged preview revision are recorded in PR #4.

Framing is geometric, not anatomical: transparent bows, reflections, bent poses and
irregular foregrounds can alter apparent length. Verify the representative preview
and adjust the optional cover line when needed. No native-event speed/quality claim
is made; real PNG previews stay local and customer photographs are not sent to CI.

Local verification: 195 tests succeeded with 6 expected platform/display skips;
Ruff import/undefined-name checks passed. Private 11- and 17-athlete sample previews
were visually reviewed locally with 50% overlap, 92% size and -5/8-inch Y offset.
Their widths changed from approximately 16.41 to 22.00 inches and 17.65 to 20.08
inches respectively; front fractions stayed within the requested range. No source
files were modified and no customer images were sent to CI. Geometry-only timing
was about 2.03 ms/team (median of five Linux batches over CSV 1-45 plus 64/100),
excluding PNG decoding, preview/rendering, settling and delivery. This is not an
Apple Silicon/event throughput measurement. GUI and native bundle checks run in CI.


## 2026-11-28 — 0.10.0.dev0 event exports and frozen job geometry

Operator reported one visible export (Little Dippers) from an approximately
50-team run, plus inconsistent sizing/overlap under a fixed capture setup. No
field job/log report was supplied, so the exact state on that machine is not
established. Reproduced two concrete code failures: Completed depended on a
protected master while the visible archive could be absent, and publication
required hard links on destination volumes. Old outputs were also nested in
per-team directories, making the Completed root misleading.

Completed JPEGs now live directly in the configured archive. A Completed status
requires a byte-verified visible copy. Missing copies, including legacy receipts,
restore from local masters without resending consumed consumer deliveries. Changed
external files remain untouched and show Export blocked; other teams continue.
Archive and consumer directories must be separate. Atomic publication uses hard
links or exclusive platform rename (Apple RENAME_EXCL, Linux RENAME_NOREPLACE,
Windows non-replacing rename), never streaming a visible partial JPEG or an
unsafe check-then-overwriting rename. Job saves and manual rendering use the same
publication helper. Native constants were checked against Apple xnu and Linux
UAPI source headers. Actual removable/network media still needs field validation.

The preview now creates a persisted capture-space reference: median opaque width,
common floor plane, and top-band width/height. The fixed-camera workflow uses
floor-to-top coordinates rather than each file's reflection height. Every team
uses one source pitch and row-separation basis. The operator's reference overlap
is honored without per-team maximum-head-width overrides. Ordinary queue selection
and retries cannot recalibrate. Another Preview team or Use selected team as job
reference deliberately resets it. A job reference survives offline preview folders.
Opaque alpha >=192 supplies fitting cores, falling back to >=16 when necessary;
original pixels and full source bounds remain intact in rendering. Head grids
center independently of asymmetric poses, with bounds clamping for wide athletes.

The shared size reference can shrink for width/top/waist safety. Shorter teams
are no longer independently enlarged to a per-team 3/4 minimum. This deliberately
replaces the 0.9 normalization behavior in response to the consistency complaint.
One common pixel scale still applies to every athlete within a team. The 3/4
preference remains informational when inconsistent with natural stature or fixed
rows; there is no new athlete-approval gate. Fast mode still invokes no face model.

Added Open completed folder and an explicit Completed path in the header. Rebuild
all exports (no printing) creates a new batch folder, retains old files, increments
team versions and omits consumer deliveries; explicit Start remains required.
Rebuild selected team keeps its intentional delivery/printing behavior. An
image-free ZIP production report includes CSV/JSON summaries, exact errors,
master/export existence, scale/pitch/row spacing, job settings and recent logs.
This is the evidence path for diagnosing a specific event without uploading photos.

The UI dispatches queued work promptly and backs idle production checks off to
ten seconds; independent inventory monitoring remains ten seconds. No new runtime
dependencies, source-image edits or changes to other VolumePilot modules.

Added event regressions performing 50 full-resolution JPEG renders and archive/
print copies with hard links disabled on the simulated destination volume. The
batch restores 49 missing archive files from masters with no repeat render/print,
keeps one shared source pitch/row separation, tolerates simultaneous UI inventory
merges, and processes a later valid team despite a new invalid-alpha team. Separate
tests cover resumed receipts with one new team, export-only whole-job rebuilds,
fixed geometry under pose/height/noise changes, shared capture size, publication
races/no-overwrite, hardlink-free initial job saving and image-free diagnostics.
Local 209-test preflight passed with expected platform/display skips before the
last reference-floor refinements; focused reference/publication checks pass after
those refinements. Final CI counts, real GUI exercise and arm64 package are recorded
in PR #4. Private customer samples remain local; no photographs or private renders
are committed or sent to CI. Representative templates/event appearance and the
operator's actual failure reasons still require field verification/report evidence.

Final refinements: overlap now obeys the preview-width percentage without a proxy
head-width floor overriding the slider. Group-size reductions apply after fitting
for both width-bound and framing-bound teams. Added direct regressions for both.
Deliberate rebuilds use unique version tokens, preventing a stale saved job from
reusing an earlier rebuild receipt. A stale-job changed-settings render regression
covers that path. Ordinary legacy integer rebuild tokens remain readable.

Production-cache follow-up: final production views were requesting thumbnail
layers before every full render, evicting the full-size two-layer cache. They now
prepare full-size templates directly and reuse them across teams. A two-team
regression observes only two template decodes for the whole batch. Timing logs
include reference preparation and template preparation separately. No additional
cache budget or dependency was added. The final suite contains 214 cases plus the
existing actual GUI pass; exact platform results and artifact links are in PR #4.

Completed receipts expose their render signature so the UI can distinguish a
changed preview from its previously exported JPEG. Reports include the current UI
status and last production error as well as team records. Legacy jobs sharing an
archive/consumer folder remain openable; production setup requires separating
those destinations before automatic archive restoration can safely start.

## 2026-11-28 — 0.11.0.dev0, face-centered event spacing

Dennis confirmed all teams exported in the latest field batch. Review of its 55
flattened JPEGs showed that the fixed 0.10 source pitch produced different visual
overlap across ages/poses. Approved direction: face anchors plus bounded central
upper-body overlap, retaining automatic fallback, original proportions and exports.

Implemented optional eye midpoints in the native Vision helper/coordinate contract
and durable cache. Existing rectangle-only cache records remain readable; the
changed helper hash invalidates native results. Helper identity hashes are memoized
by file version. The original macOS 13 deployment target and CPU retry remain.

New hybrid measurements operate on the already-decoded source: reliable face/eye
anchor, separately measured hair bounds, a median central upper-body alpha profile,
and an 18-KiB transient alpha coverage grid. These grids are bounded by the existing
256-entry measurement cache and are never written into jobs, reports or layouts.
No face is selected arbitrarily from multiple detections. Missing/uncertain faces,
native failures and unavailable native helpers use explicit nonblocking fallbacks.
Manual head boxes override the detector and changing them invalidates that entry.

The pure spacing adapter derives pitch from median face width and job head spacing,
allows 20% row adaptation and 10% neighbor adaptation, and enforces face clearance.
Face/eye anchors define the inverted V; hair bounds only constrain the envelope.
Alpha coverage in paint order triggers at most three small corrective retries,
with common group fitting on each attempt. Severe residual coverage is actionable
review; detection uncertainty by itself is not. Original source bounds/pixels and
one common team scale remain intact. The preview's saved size/floor reference and
existing framing limits are reused. Fallback-only mode retains 0.10 geometry and
honors the new head-spacing multiplier relative to its default.

The main UI exposes Head spacing and Upper-body overlap, explains automatic
fallback in setup/details, and makes optional head correction accessible without
requiring approval. Framing migration 7 enables the new default once and preserves
explicit opt-out, corrections, references and completed receipts. Existing JPEGs
remain unchanged until a deliberate rebuild; export-only whole-batch rebuild is
the recommended comparison path. Production summaries retain spacing decisions.

Validation includes synthetic pose/age/tilt/bow cases, every CSV count plus 64/100,
face coverage correction, alpha-profile robustness, proportional deterministic
placement, disk-cache restart/invalidation, warm edits without PNG decoding or
detection, fallback/error paths, manual correction and full JPEG delivery/restart.
The existing 50-team full-resolution integration now exercises face-centered
placement including multi-row teams, archive/print routing and missing-export
restoration without printing twice. Final suite/GUI/native build outcomes belong
in the PR record after checks complete.

Private real-photo layout comparisons use approximate hand-marked observations on
44 supplied PNGs across four teams, alongside alpha-only and face-only variants.
These comparisons assess layout geometry, not native detection accuracy or speed.
Customer photos, private observations and generated renders stay out of GitHub/CI.
The flattened batch cannot establish actual per-athlete masks/landmarks. Actual
Vision accuracy, cold analysis speed and final appearance still need validation
on the production Mac with representative source PNGs/templates. Torso profiles
remain silhouettes rather than anatomical shoulder landmarks; props connected
to the body and unusual poses may need an override or a future pose adapter.

Control refinement: torso adjustments blend toward the overlap target rather than
replacing head pitch. This keeps small Head spacing slider changes responsive
instead of allowing body adaptation to cancel them. Added a 0.05-step regression.

The actual synthetic desktop capture caught correction buttons clipped by the old
fixed-height layout notebook after adding a control. Let the notebook request its
natural content height and added a GUI visibility assertion for those buttons.

## 2026-11-28 — 0.12.0.dev0, large-team style and completed delivery

Field feedback: most teams looked good and speed was acceptable; the large
three-row example needed the operator's adjusted wider/tighter-row appearance.
Dennis explicitly confirmed the app screenshot as the target rather than the
standalone automatic JPEG. Missing upload/sample copies were also reported.

Added a separate per-job style for three-or-more-row compositions, seeded from the
approved controls: head spacing 3.85, row separation 1.25 heads, overlap 9%, Y +0.25
in, X 0, hero step 0.125 in and edge cap 0.5 in. Current controls edit that scope
when a large team is selected; smaller-team spacing is preserved. Size/placement
area remain job-wide. Row counts derive from the CSV/requested/manual rows after
exclusions. Job setup offers opt-out; migration 8 adds the style once while keeping
existing settings, references, corrections and completed receipts. The regular
common-scale fitter, cached measurements and native detector are reused.

Code review reproduced a delivery gap: already-completed teams never considered
destinations configured later. The earlier comparison command also intentionally
omitted both destinations, including upload (not just printing). Neither fact
alone establishes the specific field-run cause without its production report.
Completed teams now fill pending configured routes from the verified master, one
team per tick, without another image decode/detection/render. An explicit Send
completed teams action can release previously omitted comparison deliveries.
Done receipts, consumed prints, ambiguous sending receipts and untracked target
files remain protected. Delivery failures preserve the completed archive and
produce a concrete pending state while other work continues. Header/status text
exposes configured folders and export-only behavior. Upload/sample role fields
remain distinct when one is blank.

New per-destination SQLite leases prevent concurrent running instances from
publishing the same consumer copy. Leases survive interruption, are reclaimed
only when the prior process is gone, and are cleared on orderly worker shutdown.
The existing sending/done ledger still protects the publish/consume crash window.
No source-image edits or new runtime dependencies were added.

Regressions cover late route configuration, exact existing-JPEG reuse, explicit
release of comparison omissions, persistence, consumed-print suppression, failed
destinations and unrelated later work, ambiguous/untracked files, concurrent
instances, style scoping/opt-out/migration, requested/manual/excluded row changes,
42-athlete width fitting and 64/100-athlete common-scale bounds. Actual GUI checks
exercise large/small control scoping and sending a completed batch without a new
render. The 50-team production regression remains. Final checks/artifact revision
are recorded in PR #4 after the build finishes. Customer images remain private.

Screen follow-up: reserve queue-summary space before the flexible source tree.
Long destination paths can increase header height; the completion/error totals
must remain fully visible. Added a real GUI bounds assertion for the summary.

## 2026-11-28 — 0.13.0.dev0, apply preview settings to completed exports

Dennis supplied matching preview/JPEG pairs for Madison Middle School (42), Tiny
Hurricane (11) and Teal (15). The previews show the intended overlap/framing; the
same-named JPEGs show older arrangements. All three screenshots explicitly report
a preview that differs from its Completed JPEG. Reproduced with an 11-athlete
synthetic team: after changing head spacing, tick returned Completed, preserving
the old JPEG bytes and pitch 99 while the new preview pitch was 143.425. The
protected Completed branch keyed only on source content, bypassing render settings.

Added a content-aware render contract alongside the existing input identity.
It includes effective settings (only the applicable row style), frozen geometry,
manual head/height/scale/row/position corrections, team name, selected template
bytes, row CSV bytes and detector/layout revision. Template/CSV digests are cached
by file version. Routing, UI metadata, source renames and reference labels do not
invalidate pixels. Exact layout plans and render stamps are recorded in receipts.
The same stamp travels with preview and production views. First-render capture
geometry is normalized in both strict and fast paths before publication checks.

The main action is now **Start / apply settings**. It explicitly opts into applying
the saved defaults to new and outdated completed teams, one render per tick. A
changed preview shows Settings pending, rather than a misleading Completed count
and a buried rebuild-only instruction. There is no automatic start during setup.
An explicit Send-completed action consumes a separate delivery-only start flag,
so sending an existing image does not unexpectedly apply an edited preview.

Each new render retains the old protected master in place and writes a revision
master with the canonical basename. An updating receipt is committed before
archive replacement. Only app-tracked derivative files matching prior receipt
digests may be atomically replaced. Unknown/external edits are held. Per-team
leases cover rendering through archive/delivery; destination leases span all
render versions. Recovery resumes a committed revision without another render.
An actual pixel change gets a new once-only delivery identity, including when
returning to a previously used style. Byte-identical renders retain old delivery
receipts. Consumed unchanged prints and ambiguous sending receipts stay protected.
Export-only batches keep their explicit delivery omission until Send.

New regression coverage uses 11-, 15- and 42-athlete teams in one batch: initial
export, settings/style changes, automatic update, exact preview/layout agreement,
preview/final raster comparison, identical Completed/Upload/Samples bytes, stable
Completed filenames, retained prior masters and original PNG hashes. Further cases
cover unstamped legacy receipts, unchanged resumes, source rename, route-only
changes, template/CSV edits, unused style changes, reverting settings, publication
interruption/restart, externally changed outputs, concurrent instances and updated
version sending ambiguity. The actual desktop flow now edits a completed preview,
checks Settings pending, presses Start and verifies a new master without Rebuild.

No composition/spacing rules, native detector or runtime dependencies changed in
this fix. The exact three photographic rebuilds still require checking on the
event Mac because only flattened outputs/screenshots, not those source PNGs, were
supplied. Private photographs remain outside GitHub/CI. Validation/build results
and the verified Mac download are recorded in PR #4 when CI finishes.

## 2026-11-29 — 0.14.0, shared head grid, larger-team fit and visible team actions

Dennis confirmed the 0.13 batch looked much more consistent and that correcting
and re-exporting a single team worked. Reviewed all 57 full-resolution JPEGs in
Photoday Upload.zip privately, including the corrected-team versions. Two-row
teams still showed drifting head gaps and unused width; the three-row example
was substantially closer to the approved appearance. This work refines spacing
and fitting without replacing the successful export/correction lifecycle.

The previous hybrid spacing used a per-team face median, a separate torso-based
pitch for each row (+/-20%) and per-neighbor adjustments (+/-10%). That arrangement
cannot maintain shared head gaps. Hybrid rows now share one capture-space pitch,
with one bounded overlap blend and a whole-grid face-clearance floor. The selected
reference saves reliable median face width/height and torso width. Old references
are enriched once from their own source, using cached measurements; their prior
body/head/floor calibration stays intact. An unavailable old reference keeps its
saved geometry rather than adopting a different team's face measurements. New
reference fields are validated and included in render-request receipts.

All adjacent rows alternate half-pitch phases, including unequal same-parity row
counts. Odd/even rows naturally remain centered; explicit offsets stay bounded
at half a pitch and do not accumulate sideways. Whole-group centering follows.
Manual order, rows, rank, offsets and exclusions remain authoritative. All-fallback
teams can reuse reliable reference face measurements. Cross-row face-coverage
correction tries vertical separation first, retaining horizontal grid alignment;
within-row correction expands the whole grid. No individual resizing was added.

Removed the 90% single-row reference preference for two-or-more-row teams. At 100%,
their exact feasible waist/width/head-envelope window now supplies the largest
scale. The group may use the placement box's full vertical space rather than
being capped at the single-row center-line anchor. Every front-row athlete stays
at or below estimated waist-up framing, all head bounds stay inside the box and
all source pixels keep one common scale. Job size percentages scale that fitted
baseline. Single-row shared-reference behavior remains. Horizontal fitting also
includes head bounds when they extend beyond the opaque placement core.

Moved Use selected team as job reference into Layout beside the row controls.
Rebuild selected team and Open finished JPEG are visible above the preview. Job
options is grouped around saved jobs, batch delivery/rebuild, reports and Demo.
Reference/rebuild actions pause monitoring, flush pending controls and remain
non-producing until explicit Start. The main correction/export workflow and 0.13
tracked-version/once-only delivery logic are reused.

Retrieved Dennis's 2026-11-29 VolumePilot General Chat convention: versioned
downloads, with the UI matching the filename; internal folder/app names may remain
stable. __version__ now supplies dynamic Python package metadata, UI/window text,
both bundle version fields, a bundled release manifest, the inner distribution
ZIP and outer Actions artifact. The expected name is
Pilot-TeamBuilder-0.14.0-macOS-arm64-preview.zip. The preview channel stays explicit.
Packaging verifies filenames/bundled values before exposing CI artifact outputs;
tests deliberately reject filename, plist and manifest drift.

New geometry regressions cover equal/unequal and odd/even rows, every CSV size plus
64/100 athletes, variable face/torso sizes under frozen reference geometry,
all-fallback teams, manual row/position corrections and one-time reference upgrade
without another PNG decode. Independent fit checks require saturation of a real
width/head-envelope/waist boundary, preserve every source proportion, respect size
reductions and reject invalid reference fields. The actual GUI flow exercises the
visible reference and rebuild buttons and verifies those actions left the menu.
Existing mixed 11/15/42 preview/export/destination parity, crash recovery and the
50-team full-resolution delivery regression remain. CI results and verified
download are recorded in PR #4 after the final build. Customer images remain
private; exact new renders of the supplied 57-team batch need the original PNGs
and event templates on the production Mac. No new runtime dependency was added.

Private source check: the available 17-athlete PNG team used its authoritative
8/9 rows and a separate saved-reference team, with saved manual head boxes and
placeholder templates. Every neighbor pitch and adjacent half-gap phase matched,
the minimum front-row visible fraction reached 0.5, and preview/Completed/Upload/
Samples shared the same layout/JPEG. Original PNG hashes were unchanged. Its
width stopped at approximately 12.77 inches because of the waist limit; the rule
does not stretch a waist-limited formation to fill 22 inches. This verifies
capture-coordinate/render behavior, not native detection accuracy or event-template
appearance.

## 2026-11-29 — 0.15.0, edit during production and replace corrected team exports

Dennis reported that automatic processing prevented team edits, and that selected
Rebuild/Export created another file instead of correcting the original. The UI's
global processing guard and independent numbered manual-export path caused these
two behaviors. This release unifies selected exports with the production engine.

**Edit team / Finish editing** is visible beside Rebuild above the preview. A
persisted per-team hold protects the selected draft while other teams continue.
Layout controls save `settings_override` only for that team; source corrections,
manual rows/ranks, exclusions and individual moves remain intact. A menu action
removes the team's slider overrides. Rebuild now prepares a held preview without
pausing the job. Export commits it through the serial production worker; Finish
returns it to automatic processing, including when the last run only sent existing
versions. Saved holds are rebound when reopening a job. Manual export briefly
locks editing, but neither editing nor a queued correction globally pauses the job.

`ProductionControl` serializes final publication with editing tokens and source
epochs. A hold started during rendering blocks remaining public copies; a later
release cannot revive the old generation. Private masters can finish, preserving
work, and other teams continue. Worker-result merging cannot erase a held draft.
Stage-copy failures remove temporary files and do not create sending receipts.
Pending slider changes build their current preview before an explicit Export.
Failed corrections keep their draft and do not stop unrelated automatic work.

A new outputs registry binds incoming root, relative team folder and output set to
one stable key/basename. Content fingerprints and rebuild nonces are separate
receipt inputs. Existing 0.14/older filenames are adopted on upgrade; corrected
layouts and source changes replace that tracked public JPEG. Private revisions
retain the old master. Manual export reconciles the selected source list and
verifies its reviewed signature, preventing an added/deleted image from being
silently ignored. No-op inventory refreshes preserve the raw manifest/signature.
Explicitly approved warnings can export without being trapped by the automatic
review cache; invalid sources/out-of-bounds placements remain blocked.

Completed, Upload and Samples share the same corrected filename. Repeated exports
of identical pixels reuse the master and once-only delivery receipts. A new
changed JPEG can deliver/print once. The comparison-only **Rebuild all exports**
action intentionally retains separate batches. Earlier duplicate files are not
deleted automatically, unknown/externally changed outputs remain protected, and
original athlete PNGs are never modified. No fitting rule or layout revision was
changed, and no new runtime dependency was added.

Regression coverage adds live editing/late render and stage-copy races, saved
holds, local overrides, stable filenames after rebuilds/source changes, legacy
receipt adoption without reprinting, explicit preview export, stale-preview
rejection and publication locking. The actual Tk flow edits and queues a selected
correction during another team's gated render, verifies the rest of the queue
finishes and re-export produces no duplicate; the exclusion/recovery flow now
checks that the watcher never pauses. Existing full-resolution 50-team delivery,
preview/output parity, crash recovery and release metadata checks remain.
Final CI results, verified versioned download and platform-specific limitations
are recorded in PR #4. Customer photographs remain outside GitHub/CI.

The first cross-platform check passed all 286 processing/model tests on macOS
and Linux and built the verified arm64 package. Actual desktop testing caught a
second queue-label writer in `_fill_lists` restoring an old Needs attention label
over a held draft. Queue status/counts now have one update path, and held previews
do not display obsolete production errors after correcting their source issues.
The busy-render edit/export workflow itself passed in that run. Final verification
uses the corrected revision listed in PR #4.
