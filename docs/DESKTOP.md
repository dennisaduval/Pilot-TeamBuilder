# TeamBuilder 0.15 — automatic team production

Pilot TeamBuilder is an offline hotfolder application. Set up a job once, start
monitoring, and drop team folders into the incoming folder. Valid teams render
and deliver automatically; only exceptions need an operator. Source PNGs are
never changed, moved or deleted. This is a developer preview, not an event release.

## Start a job

1. **Choose hotfolder…** selects the incoming folder. It may be empty. Real
   team folders are discovered at any depth. Container folders are not combined
   into one team. Common image wrappers such as Edited PNG/Images keep their
   parent team's name. A folder containing PNGs directly is also supported.
   Folder names are used verbatim as the printed team names, including prefixes.
2. **Preview team…** selects one team's PNG folder, independently of Incoming.
   It may be outside the hotfolder; external sources are marked **Preview only**
   and never exported automatically. Existing corrections are retained on re-selection.
3. **Job setup…** selects templates, row CSV, output and optional upload/printing
   destinations. Its preview-team field can also select the setup example. Choose
   **Save & preview** to return to the preview with production still paused.
4. Tune job-wide vertical spacing, athlete overlap, hero step, group size and
   position against the preview. Keep **Player PNGs keep their original size**
   enabled for the confirmed original-canvas capture workflow.
5. Explicitly press **Start / apply settings** when satisfied. The watcher
   waits for stable folders, places/renders each team, and routes its verified JPEG.
   Completed teams with older layout settings are updated automatically. Unchanged
   teams are reused. Changed images receive a new once-only delivery, including
   Samples; previously consumed copies of the same version are not resent.
   **Pause** prevents new work; a team already publishing/delivering finishes safely.

Opening jobs, choosing folders and saving setup never start watching automatically.
A preview inside Incoming becomes a normal team when you explicitly start; a
preview outside Incoming is excluded from all automatic output/routing.

Changing job defaults during setup keeps production paused. **Settings pending** means that the
preview is newer than the finished JPEG. Press **Start / apply settings** to apply
the saved defaults across the job, without selecting Rebuild for every team.
Completed filenames stay stable, with previous masters retained locally. Unknown
or externally edited destination files are held for review rather than replaced.
**Send completed teams (missing deliveries only)** instead sends existing JPEGs;
its next Start leaves any unapplied preview changes pending.

The header displays the actual application package version, matching the version
in both downloadable ZIP filenames. **Job options ▾** groups saved-job operations,
batch delivery/rebuild operations, reports and Demo. **Rebuild selected team** and
**Open finished JPEG** are visible above the preview. **Use selected team as job
reference** is in Layout beside the row controls. There is no manifest-import action
in the production screen. JSON is internal saved state; team lists come from folders.

## Correct a team while automatic processing runs

Select the team, then press **Edit team** above its preview. That team shows
**Editing** in the queue; other teams continue rendering and delivering. Layout
controls now say **Editing this team** and save overrides for this team only.
Head corrections, exclusions, ranks, rows and individual moves remain non-destructive.
Correction gestures also enter editing automatically while the watcher is running.

Press **Export selected team** to commit the reviewed preview. It waits for the
current production render, then replaces this team's existing Completed JPEG at
the same filename. Configured Upload and Samples receive the corrected version at
that filename too. Repeating Export with unchanged pixels does not resend a consumed
sample. A delivery failure leaves the verified Completed JPEG and a retry message.
Alternatively, **Finish editing** returns the saved draft to automatic processing;
when paused, Export or Start is still required. Holds survive saving/reopening jobs.

**Rebuild selected team** prepares a fresh draft and holds that team, without
pausing automatic processing of other teams. It reuses cached measurements. Export
or Finish editing applies it. **Job options → Use job layout for selected team**
removes its slider overrides; athlete corrections remain. Changing selected teams
does not release an unfinished draft. Per-team overrides remain after export until
explicitly removed. Setup controls without an editing hold still change job defaults.

If the selected team is already rendering, its private render can finish, but a
hold prevents its remaining public deliveries from publishing stale pixels. A
public copy already delivered before Edit was pressed cannot be recalled; the
corrected version replaces it on commit. Final renames are serialized with editing.
An active manual export briefly locks editing until that export finishes.

Each team now keeps a stable output identity across rebuilds and source changes.
Previous private masters remain for recovery, while public JPEGs are replaced
atomically. Old duplicates created by previous versions are not automatically
removed. Untracked or externally changed destination files still require attention.
The separate **Rebuild all exports (no printing)** comparison action intentionally
creates a new batch folder and retains its old copies.

## Templates and filename colors

Either select the default files directly in Job setup (any names), or use:

```text
Team Background_default.jpg
Team Foreground_default.png
Team Background_Orange.jpg
Team Foreground_Orange.png
Team Background_Aqua.jpg
Team Foreground_Aqua.png
```

Matching is case-insensitive. `_Default` and color/default combinations such as
`Team Background_Orange_default.jpg` work. Backgrounds must be JPEG, foregrounds
must have PNG transparency in the artwork. Each template can be either landscape
24 × 8-inch artwork or a full 26 × 8-inch print sheet, at any matching resolution
(e.g. 7200 × 2400 or 7800 × 2400 pixels). Background and foreground may use different
supported canvas sizes. Minor pixel-rounding differences are accepted.

For a full-print template, the LEFT 24 inches become the artwork; the rightmost
2 inches are excluded from both design layers. The app adds its identification
strip separately, so template content there cannot cover the team name or distort
the artwork. No extra 24-inch JPEG is created. Final output remains 7800 × 2400 at
300 PPI. Source templates remain unchanged. Templates are validated before use and
cached by file version.

Color selection reads the appended FILENAME color suffix, such as `_Orange`, `_Aqua`, `_Green`;
a later `_team` token is allowed. Earlier athlete-name tokens (Green, White, etc.)
never override the suffix. A color in the team folder name has no authority.
When a complete matching color pair exists, it is used. Otherwise the selected
explicit default pair, or the automatically discovered default pair, is used.
The main template label identifies this fallback. Explicitly selecting default
files also permits a consistent default design for mixed-color source labels.
Missing all usable pairs or ambiguous template roles still produces a clear error. Custom colors are discovered
from the template catalog; common colors are recognized even when their pair is missing.
The main screen shows the actual selected pair for the selected team.

## Preview and job-wide layout

The panorama is the main screen. The correction pane is hidden until **Fix a
detection / placement…** or a source selection requests it. **Sources & issues**
shows specific error text, not just a generic review flag. Reliable detections
require no individual approval. A failed team displays every source in a labeled
source overview instead of a blank preview; this is not a finished composite.

The **Layout** sliders set job-wide row separation, inverted-V step, head spacing
(1.65 face widths initially), upper-body overlap (15% initially),
athlete size (25–300%), and visible **Team up/down** and **Team left/right** offsets
in 1/8-inch steps. **Center guides** show the artwork horizontal center and the
placement-area vertical center, plus the orange foreground cover reference;
guides never appear in exported images.
For three-or-more-row teams, spacing, hero formation and offsets use a separate
saved large-team style; the scope label reads **3+ row layout defaults**. Smaller
teams retain their own job defaults. Overall size and placement area remain common
to the job. Job setup can disable the separate style. Initial large-team values
follow the approved three-row preview: 3.85 head spacing, 1.25-head row separation,
9% overlap and +0.25-inch vertical offset. Existing CSV/manual rows are unchanged.
Area controls remain under Advanced. **Auto**
follows the selected CSV exactly; requested/manual rows are explicit per-team
exceptions. Layout edits reuse geometry and thumbnail caches. Pending edits
invalidate export until the new preview is ready.

Face-centered placement with automatic silhouette fallback is the default. Athlete PNGs remain intact: the foreground hides lower bodies. There is no crop
checkbox and athletes are not clipped to the placement rectangle. Only the outer
24 × 8 artwork boundary limits rendered pixels, protecting the identification strip.

The center athlete is the hero. Slots are assigned tallest-first, center-out, and
painted outside-first so the hero appears in front. Each successive outward slot
has a lower face/eye anchor. The center-to-edge cap distributes the slope across
all slots, avoiding a flat outer section. Even rows share the two center heights,
with the taller center painting last. Exact incoming pixel scales are retained;
no athlete is individually enlarged, shrunk or stretched. Under the confirmed
fixed-capture workflow, anatomical face position supplies the height rank when
available; silhouette top is the explicit fallback.

The preview supplies one saved capture-space size/floor reference for the entire
job. Head spacing uses the reference's typical face width; its central upper-body
profile blends overlap into one pitch for every row and neighbor. Adjacent rows
use opposite half-pitch phases, including unequal same-parity counts. Full
arm/prop width does not establish the spacing. Hair and
bows count toward fitting but do not establish the V. Face measurements are cached;
slider edits do not rerun detection. The reference is saved with the job and
appears in the header. **Layout → Use selected team as job reference** deliberately
replaces it; choosing a different Preview team also resets it.

Single-row teams retain the shared size reference and remain centered. At 100%,
multi-row teams grow to the largest fit allowed by width, the head envelope and
every front-row athlete's waist boundary. The former 90% reduction is removed.
Single-row head bottoms remain 1/8 inch above the center guide before a requested
vertical move; multi-row teams can use the box's vertical space while all head
bounds stay inside. No athlete is independently resized. Only the explicitly
chosen preview supplies the job reference. The UI names the limiting boundary.
Job-size reductions apply equally after fitting, so a 92% setting also reduces a
width-limited team by 8% instead of affecting only smaller teams.

The foreground cover reference follows the placement-area bottom (6¾ in initially).
If the template covers bodies elsewhere, set **Advanced → Foreground cover line**
in inches; 0 follows the area bottom. This optional guide does not crop athletes.
The geometric range is an estimate from full-body transparency, not a measured
waist/knee. Size percentages are preferences bounded by the range: larger values
cannot hide athletes above waist-up. If exact rows/top/width limits require looser
than three-quarter framing, or the shared capture scale leaves shorter athletes
looser, the app explains that without holding automatic output.
See [fitting rules](FITTING.md).

Every athlete in a team always shares one identical scale. Small teams stay centered
rather than spreading unnaturally. Normal moves are fitted automatically. Full lower
bodies extend behind the foreground. **Reset placement** clears selected-team offsets
and job X/Y offsets, preserving other edits and completed receipts. **Reset automatic
fit** restores 100% group size while keeping the saved job reference.

Existing jobs migrate once to face-centered spacing, preserving corrections and
delivery history. Missed/uncertain detections use silhouette geometry automatically.
Use similar poses/clothing and the optional correction tools
where needed. The foreground determines visible body length; there is no lower-body
crop. Center guides never appear in finished JPEGs.

Changes affect previews until **Start / apply settings** applies them. Outdated
completed images then receive current layouts and one delivery per changed JPEG.
Unchanged versions are not resent. **Rebuild selected team** prepares an individual
draft; Export or Finish editing replaces its tracked JPEG. Changed pixels can
produce one new sample delivery. Rebuilding unchanged pixels does not print again.

For an export-only comparison batch, use **Job options → Rebuild all exports
(no printing)**. This keeps old JPEGs, selects a new Rebuilt batch folder and queues
every production team. Check the preview, then explicitly Start / apply settings.
Only Completed JPEGs are produced for those rebuilds; upload and sample printing
are not resent. New incoming teams still follow their configured normal routes.

**Job → Open completed folder** shows the active visible archive. JPEGs now sit
directly in that folder. Missing archive copies restore automatically; Completed
is not based on a hidden application-support master alone. The header shows the
actual Completed path. A changed/untracked file is never overwritten.

If a team remains held, **Job → Save production report…** creates a ZIP containing
summary.csv, report.json, saved-job.json and recent production logs. It includes
paths and filenames, statuses, exact errors and sizing decisions; no PNGs/JPEGs,
thumbnails or image caches are included. This report identifies the actual failure
without manually examining every athlete.

## Automatic measurements and exceptions

**Completed folder versus delivery folders:** ordinary processing sends the one
finished JPEG to the configured upload/sample folders. If folders are configured
after a team finished, Start now sends its existing JPEG without rebuilding it.
**Rebuild all exports (no printing)** is comparison-only and intentionally skips
both destinations. To send those finished versions, choose **Job → Send completed
teams (missing deliveries only)**, then Start. This releases omitted copies while
retaining done receipts, including files already consumed by a printer. It uses
the finished JPEG; rebuild edited previews first. Unavailable/conflicting folders
show **Delivery pending** and keep the verified Completed JPEG intact. Other teams
continue. New named upload/sample fields retain their roles even if one is blank.

Copy publication is serialized per team/destination across running app instances.
An interrupted sending receipt remains protected if it may already have printed;
the Send action does not bypass that protection or replace an unrelated file.

Each PNG is decoded once for measurements and cached for production rendering.
On Mac, the bundled offline Vision helper finds faces/eyes; disk caching survives
app restarts. Zero/multiple detections, confidence below 0.35 and native failures
fall back to silhouette placement and produce understandable detail warnings.
The operator does not have to approve every head. No source is silently omitted.

A small cached alpha grid checks whether later athletes cover detected central
faces. Up to three bounded geometry retries loosen spacing before review. Severe
remaining coverage can require attention. This is an approximate visibility check;
it does not certify every photographic result. See [fitting rules](FITTING.md).

Disable **Face-centered spacing with automatic silhouette fallback** in Job setup
to use only the saved transparency reference. Manual head corrections, height ranks,
exclusions, row/slot assignment and offsets remain non-destructive. The correction
pane is optional; dragging a corrected head box applies it without an approval step.

Invalid/duplicate PNGs, changed fixed-capture canvas geometry, missing/ambiguous
templates and unavailable destinations still have concrete recovery messages.
Held teams retry when their corrections, settings or templates change. Completed
deliveries stay protected from repeats; intentional Rebuild creates a new version.

## Performance

Automatic production reuses its calculated layout and does not build a preview
image on the processing worker. Selected teams still have previews in the UI.
A bounded disposable **2-GiB local disk cache per worker** stores decoded RGBA
silhouettes in original coordinates. It does not alter incoming PNGs. Final render
verifies the current original PNG hash, memory-maps one cached athlete at a time,
and resamples only artwork pixels. Cache eviction/unavailable temp storage falls
back to verified original PNG loading. Cached and uncached JPEGs are byte-identical,
including crash-recovery rerenders. The cache is removed when its worker closes.

Preview assets are separately bounded to 64 MiB. Live edits reuse geometry and
thumbnails. Source measurement, rendering and cache-hit timings appear in structured
production logs. The 20-second copy-settle interval is separate from processing time.

For a read-only local loading comparison after installing the package:

```sh
python scripts/benchmark_png_loading.py --team '/path/to/team' --limit 4
```

The baseline excludes face detection. Results depend on PNG size, storage and hardware;
this comparison does not measure Apple Vision or other software.

## Transfers, output, recovery and delivery

The default settling interval is 20 seconds without ANY file-list/size/mtime/ctime
change. Temporary transfer files block a team. Source versions/hashes are checked
again during rendering and immediately before publication. A stability interval
cannot prove that a copy paused longer than the interval has finished. For an
unambiguous handoff, enable **Require team.ready**, and create that marker only
after copying all files (or atomically rename a completed folder into Incoming).
The quiet interval still applies after the marker arrives.

A separate metadata-only inventory worker checks every **10 seconds** while paused
or processing. It discovers folders/additions without PNG decoding, removes deleted
entries and stale corrections, and preserves edits across worker updates. **Refresh
preview** forces this inventory step. A render never blocks queue discovery. Content
hashing for uncached teams is bounded so a whole event is not read before returning
the first queue update.

One production worker renders or recovers at most one team per poll; the preview
worker stays separate. Geometry, small previews and hashes are cached with file-version
invalidation. The existing quiet-copy interval is independent of discovery and stays
in force before rendering. No network service or model download is used.

The authoritative finished JPEG now lives in local application support under the
job's **Production/.../Masters** directory. Completed, Upload and Samples receive
byte-verified tracked copies. External programs may move/consume those copies without
turning a healthy local master into a missing-master error. Use **Job → Open finished
image** to open the protected copy.

Older completed receipts are adopted without reprinting. Recovery first uses any
verified completed/delivered copy; if none remains, it can rebuild a local master
from current inputs/settings. This local recovery never re-sends previously completed
print deliveries. When recovered settings differ, a nonblocking notice explains that
previous deliveries were unchanged. External files are never overwritten. See
[recovery behavior](RECOVERY.md).

**Exclude / restore athlete** works independently of a valid layout. During automatic
processing it cancels/finishes the current unit safely, applies the edit, then resumes
a watcher that was already running. Setup does not auto-start. Editing an already
completed composition requires deliberate **Rebuild selected team** for a new export.
Transparency-only mode hides head tools; face-centered mode offers optional drag
correction without a head-confirmation requirement.

An interrupted print publication can be ambiguous: if the published file is gone,
it might already have printed. That case is held for operator resolution rather
than risking duplicate printing. Publication uses hard links or the platform's
exclusive atomic rename, supporting removable/network destinations without hard
links. A volume supporting neither fails explicitly. There is no automatic source-folder archival in this
increment; originals remain in Incoming. Keep completed and delivery folders
outside Incoming. Structured logs and the durable ledger are under application
support for the incoming job.

## Validation and current limits

Tests cover automatic no-approval composition, transfer settling/ready markers,
late source changes, color matching/missing colors, shared scale, empty hotfolders,
full JPEG dimensions/PPI, routing, consumed print files, duplicate prevention,
interrupted output recovery and exception source previews. Native Apple Vision
and the bundled arm64 app are checked in macOS CI; the real Tk UI is exercised
under Xvfb in Linux CI. Private customer photography is never sent to CI.

The Apple Silicon bundle targets macOS 13+. It is ad-hoc signed and unnotarized.
Extract the GitHub artifact ZIP and its inner ZIP to obtain the app. No Python or
Xcode installation is needed. This increment does not certify real-photo stature
ranking, floor/reflection treatment, face visibility or production throughput.
Arbitrary crop/resize calibration and automatic source archival remain future work.
