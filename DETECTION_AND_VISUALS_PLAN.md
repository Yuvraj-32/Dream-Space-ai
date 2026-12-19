# DreamSpace: plan to improve detection and visuals

Written 14 Nov 2026, from the code on `main` (`409b5a9`). Time estimates are rough.

**The short version:** detection is already strong on the plans we tuned it on, so the biggest gains now are elsewhere. Three things come first:

1. The 3D view throws away facts the detection already knows (wall thickness, which way each door swings).
2. A designer can't fix a wrong door or window in the editor, so one detection miss blocks the whole job.
3. We don't yet have an honest accuracy score on drawings the detector has never seen.

## 1. Where we are today

### Detection (CAD files)

| Measure, on 10 hand-checked plans | Now |
|---|---|
| Doors found correctly | 97.1% |
| Windows found correctly | 95.0% |
| Walls | 99.6% precise, 98.2% found |
| Labelled rooms found | 62 of 79 (78%) |
| Labelled rooms given the right type | 56 of 79 (71%) |
| First detection of a drawing | 20–60 seconds |

These scores are optimistic, because the rules were tuned on these same 10 plans.

Known misses:
- Doors with no swing drawn: sliding doors, and doors drawn as a diagonal line.
- Glass walls and curved walls.
- Spaces with no walls around them: terraces, parking, balconies with only a railing.
- A few false windows, and room labels attached to the wrong space.
- Columns, stairs, fixtures and furniture are not detected as objects.

### Visuals (3D view)

What the 3D view does today, read from `SceneCanvas.jsx`:

| Area | Today |
|---|---|
| Walls | Every wall is 0.15 m thick. CAD drawings give the real thickness (115 mm, 230 mm), and it is ignored. |
| Doors | The leaf always hinges at the same end and swings the same way. The drawing shows the real hinge and swing, and that isn't passed on. |
| Windows | A plain tinted glass box. No frame, and every sill is at 30% of the wall height. |
| Ceiling, skirting, stairs, columns | Not drawn. |
| Lighting | One sun-like light, plus a blue and a teal light that tint every surface. No sky, no light through windows, no soft contact shadows. |
| Materials | About 40 real scanned materials, per wall side and per room floor. This part is good. |
| Furniture and fixtures | None. |
| Outputs | No screenshot, plan export, 3D export or saved project. A page refresh loses everything. |

### Editor (2D)

- Walls can be drawn, moved and deleted.
- **Doors and windows can't be added, moved or deleted.**
- Rooms are not recalculated after the walls are edited, so floors can go stale.
- No undo, and no save.

## 2. How we will measure progress

**Detection:** the existing benchmark (`cad update folder/benchmark/`) scores every change. We add a held-out set: plans that are never used for tuning.

**Visuals:** there is no number for "looks good", so we use two checks:
- **Reference shots:** 3 plans, 3 fixed camera views each, saved before and after every visual change.
- **Speed:** the 3D view must hold 30 frames per second on a laptop with integrated graphics (the development laptop has Intel UHD 620 and 8 GB of memory). A Low/High quality switch covers weaker and stronger machines.

### Targets

| Measure | Now | Target |
|---|---|---|
| Doors, on held-out plans | not measured | 95% or better |
| Windows, on held-out plans | not measured | 90% or better |
| Labelled rooms found | 78% | 90% |
| Labelled rooms typed correctly | 71% | 85% |
| First detection time | 20–60 s | under 10 s |
| A designer can fix any wrong door or window | no | yes, in under 10 seconds each |
| 3D frame rate on integrated graphics | not measured | 30 fps |

## 3. The work, in four stages

### Stage 1: trust (about 1.5 weeks)

Make what we already detect show up correctly, and make every mistake fixable.

| # | Work | Why |
|---|---|---|
| 1.1 | **Held-out test set.** Label 8–10 more plans, mostly Indian residential, and never tune on them. Also score on FloorPlanCAD's test drawings once the download works. | An honest score. Everything else is judged against it. |
| 1.2 | **Editable doors and windows.** Add, move, resize, delete and switch type in the 2D editor. | Today one wrong door can't be fixed. |
| 1.3 | **Rooms follow the edits.** Recalculate rooms and floors when walls change. | Floors currently go stale after editing. |
| 1.4 | **Pass real geometry to 3D.** Wall thickness per wall; hinge side, swing direction and exact width per door. The backend sends them and the 3D view uses them. | The detection knows these and the 3D view ignores them. |
| 1.5 | **Honest lighting.** Remove the blue and teal lights, add sky and sun light, soft contact shadows (ambient occlusion), and a neutral background for presentation. | A designer has to see true material colours. |
| 1.6 | **Faster first detection.** Load the AI model when the server starts, run the door check only where the rules are unsure, and show progress while it runs. | 20–60 seconds feels broken. |

### Stage 2: accuracy (2–3 weeks)

| # | Work | Why |
|---|---|---|
| 2.1 | **Rule fixes for the known misses:** doors without a swing, false windows, labels on the wrong room, furniture labels (wardrobe, dresser) treated as rooms, open spaces closed by railings or a virtual boundary. | Each one is measured on the benchmark. |
| 2.2 | **Trained detector.** Run the training (Colab notebook or Mac kit), score it, and use it only if it beats the rules. First targets: sliding doors and windows. | Covers drawing styles the rules have never seen. |
| 2.3 | **More object types from the same training data:** stairs, columns, toilets, sinks, beds, wardrobes. FloorPlanCAD already labels these. | Needed for Stage 3 visuals and for furniture later. |
| 2.4 | **Confidence flags.** *(CAD doors and windows done Dec 2026; walls and rooms next.)* Each door, window and room gets a confidence. The editor highlights the doubtful ones ("check these 3 doors"). | Mistakes get caught in seconds without hunting. |

### Stage 3: designer value (2–3 weeks)

| # | Work | Why |
|---|---|---|
| 3.1 | **Complete the architecture:** ceilings (hidden from above, visible when walking), skirting, window frames, sill heights by room type (high in bathrooms), door types (single, double, sliding), stairs and columns in 3D. | Rooms read as rooms, not boxes. |
| 3.2 | **Finishes:** ceiling and skirting materials, door and window finishes, tile size and laying pattern, one-click presets per room type. | This is the designer's actual work. |
| 3.3 | **Save and reopen a project,** plus undo and redo in the editor. | A refresh loses everything today. |
| 3.4 | **Outputs:** high-resolution image per room, dimensioned 2D plan (PNG or PDF), walkthrough video, 3D file (glTF) for Blender or SketchUp. | Something to hand a client. |
| 3.5 | **Navigation:** room names and sizes on screen, a minimap while walking, click to jump to a room, a measuring tool. | Easier to present. |

### Stage 4: needs your decision first

| # | Work | Decision needed |
|---|---|---|
| 4.1 | **Furniture and fixtures in 3D,** placed from the drawing's own blocks and labels, at real sizes. Built-ins first: kitchen platform, wardrobes, sanitary ware. | You paused furniture earlier. |
| 4.2 | **Learning from corrections:** save designers' editor fixes, with their permission, as training data you own. | Needs a consent step and somewhere to store the data. |
| 4.3 | **JPG and PNG detection:** room names read from the image, and the same checks as CAD. | The image pipeline is frozen by your rule. |
| 4.4 | **Several floors:** switch between the floors in one CAD file, and later stack them. | Scope. |

## 4. Order and dependencies

1. **1.1 first.** Without a held-out score we can't tell real gains from over-tuning.
2. **1.2 and 1.3 next.** They make every later detection miss recoverable.
3. **1.4 before 3.1.** Ceilings, frames and door types build on real thickness and swing.
4. **2.2 waits on a training run.** That needs a free GPU session, or your colleague's Mac.
5. **2.3 before 4.1.** Furniture placement needs the object detector.

## 5. Rules this plan keeps

- **Free only.** New libraries must be open source (for example `@react-three/postprocessing`, MIT). Any 3D models must be CC0, checked one by one.
- **The JPG/PNG pipeline stays untouched** unless you say otherwise (item 4.3).
- **Licences.** CubiCasa5k, FloorPlanCAD and YOLO are for non-commercial use. Before DreamSpace is sold, the trained parts must be retrained on data you own, and the detector swapped for one with a permissive licence. Item 4.2 is how that data gets collected.
- **Every detection change is scored** on the benchmark, and kept only if the score doesn't drop.
- **Commits stay local** until you ask for a push.
