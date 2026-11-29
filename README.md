# Pilot TeamBuilder

**VolumePilot — MORE PHOTOS. LESS CHAOS.**

Repository: [dennisaduval/Pilot-TeamBuilder](https://github.com/dennisaduval/Pilot-TeamBuilder).

Version **0.15.0**, milestones TB-001 through TB-004. Includes an initial
desktop review application, composition engine, manifest preflight and offline
detection. Hotfolder processing and verified delivery are implemented; production field validation remains outstanding.

## Automatic production desktop

**Choose hotfolder → Preview team → Job setup → Start when ready.** Team folders are
team names; reliable teams render and deliver automatically without per-athlete
approval. Saved job-wide settings include templates, color variants, the selected
row CSV, common athlete size (up to 300%), overlap, placement and delivery locations.
The visible header/window version identifies the actual installed build.
The download uses the same version, including the outer CI ZIP:
`Pilot-TeamBuilder-0.15.0-macOS-arm64-preview.zip`. Package metadata, the app
bundle, release manifest and download names are verified together during CI.
Nested team folders are discovered recursively. The default production path uses
cached face/eye anchors with bounded upper-body spacing adjustments. Missed or
uncertain detections automatically fall back to transparency; no head approval is
required. Incoming proportions stay intact and one scale applies to the whole team.
Center heroes paint last; face anchors descend at each outward position. Head
spacing defaults to 1.65 typical face widths and upper-body overlap to 15%.
Selected defaults provide an explicit fallback for missing color templates.

Teams with three or more rows have a separate saved job style: initially 3.85 face
widths, 1.25-head row separation, 9% upper-body overlap and a ¼-inch downward move,
based on the approved large-team preview. Editing their layout controls preserves
one/two-row spacing. Group size and placement area remain shared. Job setup can
disable the separate style; CSV row counts and proportional safety fitting remain.

Every row now uses one head pitch from the job reference, with half-step phases
between adjacent rows, including unequal same-parity row counts. Individual torso
widths no longer shift neighboring gaps. Two-or-more-row teams at 100% grow to
their largest legal width/head-box/waist fit, without the old 90% reference cap.
No front-row athlete is hidden above the estimated waist. Single-row fitting and
incoming relative proportions remain. **Use selected team as job reference** is
in Layout; **Rebuild selected team** and **Open finished JPEG** are above the preview.

**Start / apply settings** builds new teams and updates completed teams whose
saved preview settings, templates, row CSV or manual corrections changed. Preview
and full-resolution rendering use the same layout, recorded with the master.
The current JPEG keeps its Completed filename; prior masters remain protected.
Changed images are delivered once as a new version, including a new sample copy.
Unchanged teams resume without rendering or resending consumed prints. A changed
preview is labelled **Settings pending** until explicitly applied. Originals stay intact.
Completed teams pick up newly configured delivery folders without rendering again.
**Job → Send completed teams (missing deliveries only)** releases copies omitted
by a comparison-only rebuild. Already delivered/consumed prints remain protected.
Normal Start sends configured copies; export-only rebuilds still skip both upload
and sample folders. The app shows configured folders and pending delivery failures.

**Edit team** above the preview holds only the selected team while automatic
processing continues for everyone else. Sliders then save per-team overrides;
job defaults stay intact. Correct athletes, rows or placement, then **Export
selected team** to replace its existing JPEG, or **Finish editing** to return it
to automatic processing. Rebuild prepares the selected team's draft without
pausing the job. Manual exports share the production queue and delivery receipts;
they wait for the current render and never create numbered duplicate exports.
Source additions/removals and deliberate rebuilds keep the same team filename.
Old private masters remain available for recovery. Earlier duplicate public files
are not automatically deleted; unfamiliar or externally modified files remain protected.

**Save & preview** keeps production paused. Select a preview-team folder, tune
job defaults, then explicitly **Start / apply settings** when ready. A preview
outside Incoming never enters automatic output. Each later team independently
uses the preview team's saved capture-space sizing and floor reference. Job-wide
head-spacing and overlap preferences use the reference's median face/upper-body
measurements, without letting extended arms or props establish the spacing. Teams fit
within width/top/waist limits. Shorter
athletes keep their natural incoming sizes. Small teams remain centered. The
foreground cover reference defaults to the placement-box bottom, with an optional
inch-valued override under Advanced. See [fitting rules](docs/FITTING.md).
A disposable 2-GiB local render cache avoids decoding PNGs twice during
automatic processing; original file hashes are verified before using cached pixels.
Final rendering remains full resolution and proportional. A visible **Reset placement**
action restores a centered formation. Job setup can disable face-centered spacing
to use only transparency. Changed canvas geometry, invalid sources and unsafe deliveries remain
recoverable exceptions. The correction pane is available on demand.

A separate metadata-only check runs every **10 seconds**, including while setup is
paused or another team is rendering. New folders/files appear automatically; deleted
files and stale corrections are removed. Surviving/renamed files retain annotations
when the filesystem supplies a stable file identity. **Refresh preview** forces an
immediate folder reconciliation before rebuilding the preview.

**Exclude / restore athlete** holds only the selected team for editing and applies
the change immediately; other teams continue. Fast mode no longer presents head approval
as a required correction. Exact copied images remain duplicate errors; renaming the
copy does not change its content, but removing/excluding it clears the hold.

Finished masters are retained locally under the job's application-support state.
The configured Completed folder contains the JPEGs directly, with no per-team
subfolders. Completed status requires a verified visible export; missing archive
copies are restored from retained masters. Upload/print folders receive separate
once-only copies, so consumed printing is not resent during archive recovery.
Portable exclusive rename supports destination volumes without hard links.
Legacy missing masters are imported from verified copies or rebuilt locally without
resending old print deliveries. **Open finished JPEG** above the preview opens the retained
master. **Job → Open completed folder** opens the visible archive.
**Rebuild all exports (no printing)** creates a new batch folder, preserving old
JPEGs, and queues all teams with current job settings; explicitly Start when ready.
It does not resend upload or sample-print copies. **Save production report…** saves
team statuses, output checks and recent logs without photographs.
See [recovery behavior](docs/RECOVERY.md).

The watcher still waits for stable folders, supports team.ready, verifies sources
before publication, tracks delivery in SQLite, prevents duplicate printing and
resumes interruptions. Sources remain untouched in Incoming; automatic source archival
is not yet implemented. Very large teams or conflicting row/placement settings
or naturally shorter athletes can require looser than three-quarter framing; an informational message explains
this without blocking automatic output or changing the selected CSV rows.

After installing the editable package, use `pilot-teambuilder-desktop` or
`pilot-teambuilder-desktop --demo`. Apple Silicon CI builds a self-contained app
including the native offline detector; no Python or Xcode is needed on the test
Mac. The app is ad-hoc signed, unnotarized and still requires real-photo/event
validation. See the [desktop guide](docs/DESKTOP.md) for templates, color naming,
scale, transfer handoff and print-recovery behavior.

## Run and test

Python 3.13+ and Pillow 11.3.0 are required. From the repository root:

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
pilot-teambuilder --demo 42 --output /tmp/teambuilder-demo
```

Without installation (when Pillow is already installed):

```sh
PYTHONPATH=src python -m pilot_teambuilder.cli --demo 42 --output /tmp/teambuilder-demo
```

The output directory must be new. The harness writes synthetic source PNGs,
placeholder templates, **one 7800 × 2400 JPEG at 300 PPI**, and `layout.json` with
input geometry, corrections, settings, layout, review flags, and stage timings.
It performs no upload, printing, archiving, or hotfolder monitoring.

## Analyze extracted PNGs

Create a new inventory without modifying source images:

```sh
pilot-teambuilder --inspect /path/to/team --output /path/to/new-inventory
```

The generated `team-manifest.json` lists every PNG. Confirm each athlete's
capture geometry/resize scale and relative-height measurement; an unknown value
remains an explicit review item. These fields are developer inputs for now; the
planned review interface will replace manual JSON editing.

On a Mac with Xcode Command Line Tools installed, build the native helper once:

```sh
python scripts/build_face_helper.py
```

Analyze a manifest; use `--templates` to optionally render a draft panorama:

```sh
pilot-teambuilder --manifest /path/to/team-manifest.json --output /path/to/new-analysis
pilot-teambuilder --manifest /path/to/team-manifest.json --output /path/to/new-draft --templates /path/to/Templates/Team
```

Each invocation needs a new output directory outside the source folder. It writes
`analysis.json` with every athlete's status, all detected faces, source hashes,
geometry, layout, issues and timings. A source-level problem blocks the entire
layout. A valid layout with possible face obstructions may render a **review
draft** and exits with code 2. Exit code 0 means preflight found no current review
issues; it is not photographic approval. No routing or print side effects occur.

The Mac helper uses Apple's installed Vision framework with automatic compute
selection and a CPU fallback, requires no network/model download, and returns all
face observations. `--cpu-only` forces CPU execution; `--face-helper` selects an
explicit binary (needed when using a non-editable installed wheel).
Windows/Linux support reviewed `manual_head` geometry in this milestone; no
automatic detector is bundled for those platforms.

Content/OS/helper/preprocessing keyed detections are stored in a local SQLite
cache beside the manifest in `.pilot-teambuilder/`. `--cache` selects a different
database; `--refresh-detections` bypasses cached face results. Manual head edits
never replace cached raw detections. See [manifest contract](docs/MANIFEST.md).

For private local image batches, run the non-destructive inspection harness:

```sh
python scripts/inspect_sample_batch.py /path/to/private-test-images --report /path/to/new-inspection.json
```

It verifies PNG decoding, counts every image by team, checks content duplicates,
records alpha bounds at multiple thresholds, and exports only selected capture
hints. It performs no face detection, uploads or source modifications. Known
macOS archive metadata (`__MACOSX`, `._*`, `.DS_Store`) is ignored consistently
by inventory and preflight; other hidden athlete PNGs remain included.

Use `--rows /path/to/row_counts.csv` to select an external row table.

## Implemented

- Exact supplied CSV distributions for 1–45 athletes; all occupied rows ≤16.
- Height sorting; tallest back row; center-out row ordering; deterministic ties.
- Head-centered spacing, subtle inverted-V formation, median head-based row
  separation, equal-row staggering, outside-first/center-last painting.
- Common capture-coordinate normalization, one global team scale, proportional
  placement within the default 22 × 6-inch area at (1, 0.75) inches.
- Inch-based composition settings and explicit manual row/slot assignment,
  exclusions/restoration, and per-athlete inch offsets in the engine API.
- Case-insensitive `_default` template discovery, duplicate detection, 24 × 8 artwork / 26 × 8
  print-template handling, alpha validation, and two-layer decoded cache.
- Serial PNG compositing, rotated identification strip adapted from PanoBuilder,
  verified JPEG publication, source-bound checks, no overwrite, stage timing.
- Conservative face-obstruction review flags and hard failures for missing,
  multiple, low-confidence heads or unknown capture scale/height.

## Architecture and continuation

See [development record](docs/DEVELOPMENT.md) for repository review, source
provenance, extension algorithm, assumptions, validation, and milestone backlog.
No existing Capture, HQ, PanoBuilder, or Hotfolder code is changed.
