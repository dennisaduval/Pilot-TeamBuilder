# Preview defaults and automatic fitting

Choose the incoming hotfolder, then **Preview team…** (or the preview-folder field
in Job setup). The preview can be outside Incoming. **Save & preview**, opening a
job, selecting a folder, and adjusting controls never start production. Only the
main **Start / apply settings** action starts automatic output and routing.
An external preview is marked **Preview only** and never becomes a production
candidate. Moving/deleting that external folder after setup does not block saved
defaults or the watched teams; choose another preview when needed. A preview inside Incoming can be processed after Start like other teams.

Set head spacing, upper-body overlap, row spacing, hero step, group size and position against the preview.
These style settings are job-wide. Row CSV/manual row overrides determine the row
counts. The explicitly selected preview supplies a saved capture-space reference.
An ordinary processed team never silently replaces it. Single-row teams retain
the shared size baseline. Multi-row teams maximize their fit down to the front
row's waist boundary. All athletes retain their original relative proportions.

| Rule | Default behavior |
| --- | --- |
| Placement rectangle | 22 × 6 in: x = 1–23 in, y = ¾–6¾ in |
| Front-row framing | Prefer waist-up to three-quarter length at the cover line, while retaining shared capture scale; shorter athletes may remain looser |
| Shared source geometry | Preview size, floor plane and reliable median face/upper-body measurements saved once |
| Foreground cover line | Placement-area bottom by default (6¾ in); Advanced accepts an explicit inch value, 0 follows the area bottom |
| Multi-row size at 100% | Largest feasible width/head-envelope/waist fit; no 90% or single-row reference cap |
| Single-row head position | Bottom of the lowest measured head is ⅛ in above the rectangle's horizontal center guide |
| Multiple-row head position | Prefer the front-row anchor, then use available vertical space; all measured hair/head bounds remain inside the placement rectangle |
| Horizontal fit | Maximize within the shared size reference and safety bounds; center the head grid, clamped to keep opaque bodies inside the box |
| Hero formation | Center first by height rank, center painted last; eye/face anchors descend at every outward slot |
| Proportions | One identical pixel-to-output scale for every included athlete; no individual resizing or stretching |
| Lower bodies | Intact behind the foreground; only the outer artwork canvas limits rendered overflow |

Dennis confirmed the waist-up to three-quarter range on 2026-11-28. These are
geometric estimates from full-body alpha bounds, not anatomical landmark detection
or subject crops. The foreground still controls actual visible body length. Similar
standing poses, clean extractions and unchanged capture scale are the intended input.
Hair, bows, shadows, reflections and unusually bent poses can affect the estimate.

## Job head grid (0.14)

The Mac helper detects face rectangles and eye landmarks once per source version.
Results persist on disk, keyed by content and helper identity. Changes to spacing,
rows, hero step or group size reuse cached geometry. There is no cloud dependency
and no new Python runtime dependency. Actual first-pass speed must be measured on
the production Mac; synthetic detections are not a native performance benchmark.

**Head spacing** is a multiplier of the preview reference's median reliable face width, default
1.65. This controls distance, not individual head size. A central upper-body alpha
profile proposes overlap; detached elbows are excluded from its scanline runs.
One job pitch may differ by 20% from the face-based preference to blend the saved
upper-body overlap preference. Every row and neighbor uses that same pitch;
individual torso widths do not stretch a row or move heads out of the gaps.
Face clearance takes precedence and, when needed, expands the whole grid. **Upper-body overlap**
is a target for this central profile, not a promise that every garment/arm shares
an exact percentage. Unusual props touching the torso can affect the profile.

Eye midpoints anchor the V when both eyes are available; face centers with a
40%-height vertical reference are the fallback. Hair/bow bounds are checked
separately for top clearance. No athlete is resized independently. Adjacent rows
use opposite half-pitch phases. Odd/even counts naturally alternate and stay
centered; same-parity counts, even when unequal, receive an explicit half-step.
Offsets do not accumulate sideways and the whole team is centered after fitting.
Row spacing uses 1.35 times the frozen median face height as a representative head height.

A small cached alpha grid checks face coverage in actual paint order. At most
three retries can increase row separation by 25% for cross-row coverage while
keeping the horizontal grid. Within-row coverage can increase head spacing by
15% and relax overlap by 15 percentage points, applied to the entire grid.
Every retry refits the entire team and preserves original raw bounds and inch
offsets. Minor residual coverage is an informational note; more than 30% coverage
of a reliable central face after correction requires review. This is an approximate
alpha test, not a guarantee of photographic face visibility.

Zero/multiple faces, confidence below 0.35, detector failure, or an unavailable
native helper use an explicit, nonblocking silhouette fallback. No arbitrary face
is chosen from several detections. Fallbacks appear in athlete details/report
warnings. If a team's faces are unavailable but the reference has reliable face
measurements, fallback anchors use the same job grid. If neither has reliable
faces, the saved alpha reference remains in use and Head spacing scales that
reference relative to the 1.65 default.
Invalid PNGs, changed geometry and genuinely obstructed detected faces can still
require attention. Manual head boxes override automatic geometry and are cached.

Existing jobs migrate their placement preferences once without changing saved
size/position, manual edits or completed export/print receipts. Old references are
enriched once from their own preview team using cached measurements. Missing old
preview sources retain their prior geometry; select a reference again to freeze
new face measurements. **Start / apply settings** applies changed layouts; changed
JPEGs receive one new delivery. Upgrading alone does not start or resend printing.

## Large-team job style (0.12)

The approved three-row target uses a wider group with tighter vertical rows. Its
starting preferences are saved separately for teams with **three or more rows**:
head spacing 3.85 face widths, row separation 1.25 heads, upper-body overlap 9%,
vertical offset +0.25 in, horizontal offset 0, hero step 0.125 in and edge cap 0.5 in.
These are style settings derived from the operator's corrected preview, not fixed
athlete sizes or a new row-count algorithm. Standard fitting still maximizes the
common team scale within width/top/waist constraints; source pixels stay intact.

Selecting a large team loads its style into the existing controls. Editing layout
spacing, V or positioning changes the job's 3+ row style; it cannot replace the
one/two-row defaults. Overall group size, placement rectangle and foreground cover
line remain common job settings. The scope label identifies the active defaults.
Counts follow the selected CSV, requested rows or explicit manual rows after
exclusions. If these change the number of rows, the appropriate style is selected
automatically. Job setup can disable this behavior to use shared defaults instead.

The initial values reproduce the approved control settings, not a guaranteed
pixel match to the supplied flattened JPEG. Original extracted sources and the
job's measured geometry determine the final result. The 42-athlete and larger
synthetic tests verify common scale, head bounds, width filling and deterministic
placement. Exact photographic appearance still needs a rebuild on the event Mac.

When face-centered spacing is disabled, the reference freezes source-space pitch
and row separation as in 0.10. Overlap is a fraction of the preview's median opaque
width. Head proxies use the same reference band. The common floor
plane estimates height from original capture coordinates instead of each file's
reflection/canvas height. High-opacity bounds (alpha ≥192, falling back to ≥16 for
translucent sources) define the placement core. Faint edge/reflection pixels remain
in the rendered source and do not determine width or height fitting. All source
pixels are retained, and core bounds are reported separately from full source bounds.

**Use selected team as job reference** deliberately recalibrates. A newly selected
Preview team also resets it. Regular queue selection, retries and new incoming
teams keep the saved reference. Offline preview folders do not invalidate saved
geometry. This assumes the confirmed fixed camera/canvas/scale workflow.

The optional **Foreground cover line** is a shared job setting in ⅛-inch increments.
Use it when the foreground hides bodies above/below the placement-box bottom. It
is a reference only: it never crops subjects or changes the template. Center guides
show it as an orange dashed line; no guides appear in the JPEG. Irregular or partly
transparent foregrounds cannot be represented by a single exact cutoff, so verify
the representative preview before starting production.

The selected scale is the greatest one meeting all of these constraints:

1. The waist-up boundary for every front-row silhouette at the cover line,
   including actual hero steps, individual moves and clamped group Y translation.
2. The width of the opaque placement core, including intended overlap, staggering and
   individual moves.
3. For single-row teams, the distance between the front-row anchor and top band.
4. The vertical envelope of every top band.

Edges are linear functions of scale plus fixed inch-valued moves. Width/top
inequalities give the safe scale domain. The anchored/clamped vertical translation
is piecewise linear; candidate edges can exchange order only at their intersections.
Within each interval, waist and three-quarter inequalities are solved exactly.
The largest feasible scale is chosen within the job's size preference. There is no
iterative image analysis, face-model call or repeated source decode.

At 100%, a single-row team reaches its shared-reference, width, waist or top limit.
Multi-row teams reach the largest actual width/head-envelope/waist boundary. The
size slider scales that fitted baseline. Reductions apply after fitting, including width-limited teams;
they are not ignored simply because a team's width already fits the box.
It never hides athletes above waist-up. Natural stature differences
are retained within every team. Single-row teams keep the shared capture baseline;
multi-row teams can use waist-up framing to grow wider, without a three-quarter
size target or the former 90% preference.

If exact CSV rows, differing source heights, manual moves or width/top bounds make
the three-quarter minimum size impossible, or the shared scale leaves shorter
athletes looser, preserve all included athletes and the
CSV distribution. Choose the largest safe waist/width/top fit and display an
informational note that looser framing is required. This is not a production hold.
An extreme downward translation is limited if it would place even the heads on
the cover line. Invalid/incompatible geometry still has an explicit reset remedy.

Reports include limiting scales, the cover-line position, minimum/maximum front-row
visible fractions and informational fit notes. Optional legacy face/full-body modes
retain their earlier sizing contract; the new window applies to default fast mode.

Job X/Y offsets translate the fitted group within safe boundaries; the fitter
re-evaluates framing when the vertical position changes. Ordinary individual moves
participate in fitting. Conflicting extreme
moves have a specific **Reset placement** remedy. Manual rows/ranks/exclusions are
preserved; preview-team-specific corrections are not copied onto unrelated teams.

All CSV sizes 1–45, plus 64/100 athletes, are tested for a centered group, common
scale, single-row front anchor, multi-row head-gap phases, top/width bounds, and saturation of a real size
limit. Additional checks cover medium teams growing beyond the old fixed cap,
small-team waist stops, vertical/manual moves, explicit foreground lines, mixed
heights/wide poses, job size bounds and multi-row spacing. Version-6 migration
retains manual edits, job defaults and delivery receipts; changing fitting rules
does not automatically reprint completed teams. **Rebuild all exports (no printing)**
uses a new archive batch folder and current settings without consumer deliveries.
The 50-team integration test performs full JPEG renders and archive/print copies,
restores 49 missing archive exports without reprinting, verifies a constant source
pitch/row separation, and confirms that an invalid team cannot block later work.
