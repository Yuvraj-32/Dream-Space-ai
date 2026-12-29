# Synthetic training plans

Floor plans designed and drawn by code, each with an exact answer file. We own them: nothing is copied from a real
building or from a non-commercial dataset.

```bash
cd "cad update folder/training/synthetic"
..\..\..\backend\venv\Scripts\python build.py                  # the 12 plans, into plans/
..\..\..\backend\venv\Scripts\python build.py --total 1000 --out plans_1000    # adds varied ones until it holds 1000; those already there stay (6 min for 700, 1.3 GB, git-ignored)
..\..\..\backend\venv\Scripts\python check.py [folder]         # reads them with DreamSpace and scores it
```

- `plans.py`: the 12 designs, on wall centre lines. Add a design here.
- `house.py`: walls, openings, stairs, furniture, and the design check: minimum room sizes (after the National Building
  Code of India), every room can be reached, daylight, no doors hitting each other, no toilet opening off a kitchen.
  A plan that fails is not drawn.
- `styles.py`: 12 drawing-office habits: layer names, units, wall and door symbols, hatching, mess.
- `<plan>.json`: the benchmark's label format, plus `lines`: what each entity is (wall, door, window), by DXF handle.
  Not listed = other. `<plan>_answers.png` shows the answers over the drawing.

Limits: straight walls only, one floor per file, DXF only. The design check is a sanity check, not code approval.
Variants of one design are near copies: keep a whole design on one side of any train / test split, and
judge training on real drawings, never on these.
`line_reader_data.py own` turns them into training data and `train_line_reader.py --data fpc,own` trains with them.
- `windows.py`: six ways offices draw a window (plain lines, frames, one glass line, sliding, glazed, casement).
  `build.py --windows plain` draws them all as plain lines, as in the first try.

Tried twice on 26 Dec 2026. With plain windows it was no better on real drawings. With varied ones it found more windows on
our own plans; the app uses those weights for windows only (`backend/cad/linereader_windows.npz`). See benchmark/README.md.
