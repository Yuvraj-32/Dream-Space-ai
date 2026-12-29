# CAD detection benchmark

Measures CAD detection against hand-checked ground truth, so every change is scored
instead of judged by eye.

```bash
cd "cad update folder/benchmark"
..\..\backend\venv\Scripts\python score.py vector pipeline ml --details
```

- `vector`: the CAD rules alone. `pipeline`: what the app runs (the rules plus the
  image-AI door referee, `backend/cad/ai_assist.py`). `ml`: the image model alone, run on
  a black-on-white render of the plan.
- Doors and windows are scored by precision and recall. A detection matches a labelled
  opening if their centres are within max(0.5 m, 0.6 x width). Walls are scored by length:
  the share of true wall length that has a detected wall within 0.2 m, and the reverse.
  Rooms are scored per printed room label: whether it falls inside a detected room
  (found), whether that room has the right type (typed), and whether one detected room
  holds two labelled rooms (merged). Rooms that share a `zone` are open plan, so they
  may share one detected room.
- The sample drawings are not in git. They live in the repo root (see the handoff zip).
  The `.cache/` and `out/` folders are git-ignored.

## Labels (`labels/<plan>.json`)

Coordinates are metres from the plan's own corner (`plan_bbox`, in drawing units), with
y pointing up. A label lists walls (centre lines), doors and windows (opening centre and
width), and rooms (label point, type, and printed size if given).

A new plan is added like this:
1. Run `python draft_labels.py <slug> <file> <cluster>`. This writes a draft from the
   current detection and the drawing's own room labels, plus `out/<slug>_review.png`.
2. Check the review image against the drawing, and correct it with
   `review.edit(slug, note=..., remove=[...], walls=[...], doors=[...], ...)`. Every
   correction adds a note to the file.
3. A category that can't be judged from the drawing goes into `"skip"`. A plan that
   can't be judged at all gets `"status": "excluded"`.

Note: the wall ground truth started from the detector's own output and was then
corrected by eye, which flatters wall precision a little. Doors, windows and rooms were
checked against independent evidence: swing arcs, glazing symbols and printed labels.

## Results (10 plans: 76 doors, 62 windows, 79 labelled rooms)

| engine (date)            | doors P / R / F1   | windows P / R / F1 | walls P / R | rooms found / typed / merged |
|--------------------------|--------------------|--------------------|-------------|------------------------------|
| vector, Phase 1 start    | 89.4 / 85.5 / 87.4 | 96.5 / 90.2 / 93.2 | 97.7 / 97.6 | 58 / 52 / 10                 |
| ml (image model alone)   | 77.9 / 76.8 / 77.4 | 60.3 / 67.2 / 63.6 | 81.6 / 82.2 | 54 / 14 / 26                 |
| pipeline, Phase 1        | 97.0 / 94.2 / 95.6 | 96.5 / 90.2 / 93.2 | 97.7 / 97.6 | 58 / 52 / 10                 |
| vector, before room work | 97.0 / 94.2 / 95.6 | 98.3 / 93.4 / 95.8 | 99.5 / 98.1 | 65 / 59 / 6                  |
| vector = pipeline, now   | 98.5 / 95.7 / 97.1 | 98.3 / 93.4 / 95.8 | 99.1 / 98.9 | 79 / 77 / 0                  |

The last two rows use the same answers, corrected on 23 Dec 2026 (see "Rooms" below). With the answers as they
were before, rooms go from 62 / 56 / 10 to 75 / 72 / 6.

"now" includes the wall-thickness, open-leaf and door/window merge fixes (see CAD_INPUT_PLAN.md). The
rules alone now get every arc door the referee used to correct, so the referee
changes nothing on this set. It stays in place as a safety net for unseen drawings.

## Rooms, 23 Dec 2026

What was wrong, and what changed (`cad/spaces.py`, `rooms.py`):

- Lines drawn across doorways also cut rooms where there is no doorway. Pieces with nothing narrow between them are
  joined again; a gap between two buildings is no longer a room.
- Terraces, balconies and parking have no walls: found from the thin lines around their printed name.
- A name was placed where its text starts, often on a wall. Now its middle is used.
- Partitions thinner than the drawing's usual walls (a 10 cm store) are kept when walls hold both ends.
- A door is no longer put across a line just in front of a solid wall.

Read the score with care:

- **The rules were made while looking at these 10 plans**, so 79 of 79 is not what a new drawing will give.
- **The answers for `ishver_c0` were corrected**: its pooja door stood in front of a solid wall (copied from the
  detector), four name points lay on a wall, and shower + bath and living + dining are open plan. Listed in its notes.
- **Seven other floors in the same files, never used before**: printed names that land in a room of the right type
  went from 36 to 43 of 57 at first look. Two faults seen there were then fixed (45), so they are no longer unseen.
  8 of the 12 left are on one "floor" that has names but no walls. No house from another office was tested.
- `threebed_c1` walls read 95.7% because its real 10 cm store walls are missing from the answers.
- FloorPlanCAD check tiles: doors and windows unchanged, walls 90.2 / 92.0 -> 90.3 / 92.0.

## Corrections, 23 Dec 2026 (read this before the FloorPlanCAD tables below)

- **The test tiles share drawings with practice.** Of the 328 check and fresh tiles, 155 contain a copy of something
  drawn in a practice tile (same line lengths, other file name). The heading "no building shared with practice" was
  true for file names only. `splits.py` now finds the copies and `out/splits.json` lists them, so scores can be given
  without them; the line reader's training leaves out the test buildings and every tile found to be a copy of theirs.
- **Some tiles were read at the wrong scale.** `floorplancad.tile_scale()` enlarged tiles whose doors are cubicle doors.
  It no longer does. Most of the wide-door gain (52 of 54 doors) in "Doors with other swings" was that error, not the rule.
- **The check tiles are no longer untouched.** Missed doors were traced on them, so scores there are a little flattering.
- The "13 wide leaves with a free end" below was never checked against the drawings.

The sections below keep the numbers as first measured. The rules alone at the right scale:

| set                              | doors found    | doors right | windows found | windows right | walls found / right |
|----------------------------------|----------------|-------------|---------------|---------------|---------------------|
| check, 300 tiles                 | 848 of 1017    | 97.4%       | 328 of 480    | 76.5%         | 90.1% / 91.9%       |
| check without copies, 164 tiles  | 394 of 467     | 97.8%       | 119 of 178    | 66.5%         | 87.7% / 93.8%       |
| fresh, 28 tiles                  | 88 of 110      | 96.7%       | 35 of 52      | 77.8%         | 94.8% / 94.8%       |

## Confidence scores (backend/cad/confidence.py)

Every detected door and window gets a score from about a dozen checks (layer, lines, jambs, swing, schedule
tag...). At 80% or more it is simply added; below that it is added and flagged "to check"; the unlikeliest are
left out of the plan and offered as suggestions (`possible_openings`). The points per check are measured, not
chosen: `confidence_data.py practice` and `own` collect the evidence, `fit_confidence.py fit` prints the tables
to paste, `fit_confidence.py test` scores them. Dec 2026, rules only:

| set (no building shared with practice)  | windows in the plan that are right | real windows left out | doors right    |
|-----------------------------------------|------------------------------------|-----------------------|----------------|
| check, 300 tiles (cut-off chosen on it) | 59.5% -> 79.2%                     | 7 of 422              | 98.1% -> 98.1% |
| fresh, unused buildings (small)         | 60.3% -> 81.5%                     | 0 of 44               | 98.2% -> 98.2% |
| our 10 plans (part of the fitting)      | 96.6% -> 98.3%                     | 0 of 57               | 98.5% -> 98.5% |

Weak spot: drawings with no window layer at all. Only our own plans taught the score about them, and the few
such practice tiles were scored badly. The points come from FloorPlanCAD (non-commercial): measure them again
on owned drawings before selling the app. Seed 99 is still unused.

## Sliding doors (backend/cad/sliding.py)

A window's lines run the full width; a sliding door is drawn as thin closed panels that each cover part of it,
either at stepped depths or end to end beside a track line. Windows drawn that way become doors
(`door_style: "sliding"`), and ones standing in an empty wall gap are added. Before this every one was missed.
A door that closes the space between two side walls brings its own wall piece, but only when it is drawn on a
door or window layer: shower screens and wardrobe fronts are drawn the same way.
Limits tuned on the practice tiles; the layer condition comes from two false doors on our own plans:

| set (no building shared with practice) | sliding doors found | called sliding but aren't |
|----------------------------------------|---------------------|---------------------------|
| check, 300 tiles                       | 127 of 145          | 4                         |
| fresh, unused buildings (small)        | 14 of 18            | 0                         |
| our 10 plans                           | 0 of 1              | 0                         |

Our one missed door (nitin_sf, bedroom to balcony) is a plain opening with one line through it, exactly like a
window. Also missed: single panels with an arrow, and doors with no detected wall beside them.

## Doors with other swings (backend/cad/swings.py)

Doors read as windows turned out not to lack a swing: theirs just isn't a 90 degree arc of 0.5-1.3 m. They are drawn
half open (45 or 60 degrees) or have small leaves (shafts, cupboards, the small half of an unequal double door). The
proof asked for is the leaf, a line from the arc's centre to one of its ends. A lone leaf under 0.5 m must also be on
a door or window layer (rounded corners look the same), and one in a window twice its width is an opening sash.
A leaf of 1.3-1.8 m (any sweep) is kept only with wall in line on both sides of its doorway.

| set (no building shared with practice) | hinged doors found | doors that aren't there |
|----------------------------------------|--------------------|-------------------------|
| check, 300 tiles                       | 618 -> 726 of 880  | 12 -> 15                |
| fresh, unused buildings (small)        | 65 -> 78 of 92     | 1 -> 1                  |
| our 10 plans                           | 66 -> 66 of 69     | 1 -> 1                  |

Found = each real door matched to at most one detected door. Still missed on check (154): about 86 cubicle, shower,
cupboard and shaft doors with no wall on the wall layer to stand in, 36 drawn without an arc (15 a bare leaf, 14 folding
zigzags), 13 wide leaves with a free end, 8 shallow arcs without a leaf in one building, and a few others.

## Curved walls (backend/cad/curves.py)

Curves are read before the straight-wall rules, from arcs, bulged and splined polylines, ovals, many-sided lines and
single lines, with the windows and doors that stand in them. They leave as short straight pieces (the rest of the app
knows straight walls only); pieces with the same `curve` number are one wall. Old code -> new code:

| set                                   | walls found      | windows found  | wrong windows | doors          |
|---------------------------------------|------------------|----------------|---------------|----------------|
| our 10 plans                          | 98.9 -> 99.4%    | 57 -> 60 of 62 | 1 -> 1        | same           |
| 124 FloorPlanCAD tiles with curves    | 79.6 -> 79.8%    | 39 -> 39 of 85 | 25 -> 37      | same           |
| 47 ordinary tiles                     | same             | same           | same          | same           |

The 124 gain little: their curves are nearly all plain arcs, which the old code read too. All 12 extra "wrong" windows
there are curved glass on the drawing's own window layer that the dataset labels as wall (two tiles). Not a clean unseen
set: 20 tiles were used while building, and two faults seen in the other 104 were then fixed. The confidence of
curved windows and doors is set by rule, not measured. The bay's third glass pane (win13) was added to simple_c0.json, and
floorplancad.py now follows labelled arcs instead of cutting straight between their ends.

## Wall thickness (backend/cad/thickness.py)

Joining wall pieces keeps the largest thickness, so one short thick stretch made a whole wall too thick (Simple Country's
west wall: 20 cm for a wall drawn 15). Once doors and windows are known, each wall gets the thickness most of its solid
length is drawn with; only rooms and 3D see it, the opening rules keep the joined one. 15 walls on our 11 plans change by
1 to 15 cm; there are no thickness labels, so the bigger changes were checked by eye against the drawing. Openings and wall
scores are the same on the 11 plans and 80 FloorPlanCAD tiles, and every room is still found. Two labelled room sizes moved:
one 4.6 -> 3.4% off, one 2.5 -> 8.4% off (Ishver). A wall whose thickness really changes half way still gets one value.

## Line reader (backend/cad/linereader.py, readerdoors.py, readerwindows.py): on by default

A small network (109,000 weights, runs in numpy) reads every line as wall, window, door or other from the lines around
it and the rest of its layer. Its doors and windows are used only where the rules found neither, and each is flagged
"to check". It is on since 23 Dec 2026; the environment variable `DREAMSPACE_CAD_READER=0` turns it off. Layers the user
sets to "ignore" are not read, a plan without walls gets no doors from it, and if it fails the rules' result is used.

| set                              | doors found, rules -> with reader | doors that aren't there |
|----------------------------------|-----------------------------------|-------------------------|
| check, 300 tiles                 | 848 -> 966 of 1017                | 19 -> 19                |
| check without copies, 164 tiles  | 394 -> 437 of 467                 | 8 -> 8                  |
| fresh, 28 tiles                  | 88 -> 100 of 110                  | 2 -> 2                  |
| fresh without copies, 9 tiles    | 17 -> 18 of 21                    | 1 -> 1                  |
| our 10 plans                     | 66 -> 66 of 69                    | 1 -> 1                  |

It does nothing for our own plans yet: their 3 missed doors stay missed. At first it added 5 false doors on one of them
(folds in a bedspread), so a swing now needs a leaf or a wall beside it; the "1 -> 1" was reached with that plan in view.
It takes 0.4 to 7 s more per plan.

Windows (readerwindows.py, 26 Dec 2026): only in a wall, at least two lines side by side.

| set                              | windows found    | windows that aren't there |
|----------------------------------|------------------|---------------------------|
| check, 300 tiles                 | 328 -> 348 of 480 | 99 -> 104                |
| check without copies, 164 tiles  | 119 -> 122 of 178 | 60 -> 60                 |
| tune, 101 tiles                  | 32 -> 40 of 60    | 34 -> 35                 |
| fresh, 28 tiles                  | 35 -> 35 of 52    | 11 -> 11                 |
| our 11 plans                     | 60 -> 60 of 62    | 1 -> 2                   |

Trained again with our 300 drawn plans added (training/synthetic, 26 Dec 2026), not taken over: on real drawings it was no
better. Doors: check 966 -> 969 of 1017 (19 -> 20 false), without copies 437 -> 436, our plans the same. On our plans it did
add three real windows the rules miss (two on Ishver, one on Popat, not in the labels) and one doubtful one.
On two designs it had never seen it found every door (419 -> 425 of 425) and nearly every window (375 -> 424 of 425):
it learned the drawn windows, which all look alike, and not the frames, sashes and glass lines of real offices.

The weak spot this showed: our 11 plans with the wall, door and window layers merged into one. The rules then find 36 of
62 windows instead of 60; with everything on layer 0, 4 of 50 (10 plans), and 11 with the reader. Doors: 68 of 76 (as before), and 55 of 69 on layer 0.

Third training, the 300 plans redrawn with six kinds of window symbol (26 Dec 2026), also with the window step:

| set                                   | doors found (false), now -> new | windows found (false), now -> new |
|---------------------------------------|---------------------------------|-----------------------------------|
| check, 300 tiles                      | 966 (19) -> 973 (21) of 1017    | 348 (94) -> 347 (94) of 480       |
| check without copies, 164 tiles       | 437 (8) -> 436 (10) of 467      | 122 (54) -> 121 (57) of 178       |
| fresh, 28 tiles                       | 100 (2) -> 100 (2) of 110       | 35 (8) -> 35 (8) of 52            |
| our 11 plans                          | 68 (6) -> 68 (6) of 76          | 60 (2) -> 60 (1) of 62            |
| the same, 3 layers merged into one    | 68 (6) -> 68 (6) of 76          | 36 (2) -> 39 (1) of 62            |
| 10 of them, everything on layer 0     | 55 (7) -> 55 (7) of 69          | 11 (4) -> 17 (5) of 50            |

The rule set beforehand was: switch only if doors on real drawings get no worse and it finds clearly more real windows than
wrong ones. On tiles that are no copies it is slightly worse at doors, so walls and doors keep the old weights. Its gain is on our own plans, and the
window symbols were chosen after looking at some of those, so expect less from a new office.

In use since 26 Dec 2026, chosen by the owner: these weights for windows only (`backend/cad/linereader_windows.npz`), the old
ones for the rest. Measured together: every door figure is the "now" one and every window figure the "new" one, so on tiles
from other offices it finds 1 window less and 3 wrong ones more. It costs 0.1 to 1.1 s more per plan, 8 s on the largest
(17,800 lines). Without that file the old weights read the windows too.

```bash
python splits.py                                   # who may teach, who is a copy
cd ../training && python line_reader_data.py       # features, git-ignored, 232 MB
python train_line_reader.py --minutes 40           # writes backend/cad/linereader.npz
python train_line_reader.py --minutes 40 --data fpc,own --out ../backend/cad/linereader_windows.npz    # after line_reader_data.py own
```

Trained on FloorPlanCAD (CC BY-NC, non-commercial): retrain on owned drawings before selling the app.
