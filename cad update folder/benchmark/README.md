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
| vector = pipeline, now   | 98.5 / 95.7 / 97.1 | 96.6 / 93.4 / 95.0 | 99.6 / 98.2 | 62 / 56 / 10                 |

"now" includes the wall-thickness, open-leaf and door/window merge fixes (see CAD_INPUT_PLAN.md). The
rules alone now get every arc door the referee used to correct, so the referee
changes nothing on this set. It stays in place as a safety net for unseen drawings.

## Confidence scores (backend/cad/confidence.py)

Every detected door and window gets a score from about a dozen checks (layer, lines, jambs, swing, schedule
tag...). At 80% or more it is simply added; below that it is added and flagged "to check"; the unlikeliest are
left out of the plan and offered as suggestions (`possible_openings`). The points per check are measured, not
chosen: `confidence_data.py practice` and `own` collect the evidence, `fit_confidence.py fit` prints the tables
to paste, `fit_confidence.py test` scores them. Dec 2026, rules only:

| set (no building shared with practice)  | windows in the plan that are right | real windows left out | doors right    |
|-----------------------------------------|------------------------------------|-----------------------|----------------|
| check, 300 tiles (cut-off chosen on it) | 47.5% -> 69.4%                     | 31 of 430             | 98.3% -> 98.4% |
| fresh, unused buildings (small)         | 44.9% -> 67.7%                     | 2 of 44               | 97.4% -> 97.4% |
| our 10 plans (part of the fitting)      | 96.6% -> 98.3%                     | 0 of 57               | 98.5% -> 98.5% |

Weak spot: drawings with no window layer at all. Only our own plans taught the score about them, and the few
such practice tiles were scored badly. The points come from FloorPlanCAD (non-commercial): measure them again
on owned drawings before selling the app. Seed 99 is still unused.
