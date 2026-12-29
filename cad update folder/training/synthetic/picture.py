"""Pictures of finished DXF files, read back from disk by ezdxf's own viewer code, so they show what a CAD program would."""
import json
import os

import cv2
import ezdxf
import numpy as np
from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.json import CustomJSONBackend

SIDE, EDGE, FINE = 2000, 20, 4           # longest side and margin in pixels; FINE: bits of sub-pixel accuracy


def flat(cmds):
    """A path's commands -> its points, curves cut into short lines."""
    pts = []
    for c in cmds:
        if c[0] in ("M", "L"):
            pts.append(c[1:3])
        elif c[0] in ("Q", "C"):
            ctrl = [pts[-1]] + [c[i:i + 2] for i in range(1, len(c), 2)]
            for k in range(1, 11):
                row = ctrl
                while len(row) > 1:
                    row = [tuple(a + (b - a) * k / 10 for a, b in zip(p, q)) for p, q in zip(row, row[1:])]
                pts.append(row[0])
    return pts


def bgr(colour):
    c = tuple(int(colour[i:i + 2], 16) for i in (5, 3, 1))
    return (0, 0, 0) if min(c) > 200 else tuple(int(v * .75) for v in c)          # white on black becomes black on white


def picture(folder, name):
    doc = ezdxf.readfile(os.path.join(folder, name + ".dxf"))
    back = CustomJSONBackend()
    Frontend(RenderContext(doc), back).draw_layout(doc.modelspace())
    lines, fills = [], []
    for e in back.get_json_data():
        g, colour, kind = e["geometry"], bgr(e["properties"]["color"]), e["type"]
        if kind == "lines":
            lines += [([r[:2], r[2:]], colour) for r in g]
        elif kind == "path":
            lines.append((flat(g), colour))
        elif kind == "filled-paths":
            fills.append(([flat(r) for r in g], colour))
        elif kind == "filled-polygon":
            fills.append(([g], colour))
    pts = np.array([p for g, _ in lines for p in g] + [p for g, _ in fills for r in g for p in r])
    (x0, y0), (x1, y1) = pts.min(0), pts.max(0)
    k = (SIDE - 2 * EDGE) / max(x1 - x0, y1 - y0)

    def at(row):
        q = (np.array(row, float) - (x0, y1)) * (k, -k) + EDGE
        return np.round(q * 2 ** FINE).astype(np.int32)

    img = np.full((int((y1 - y0) * k) + 2 * EDGE, int((x1 - x0) * k) + 2 * EDGE, 3), 255, np.uint8)
    for rings, colour in fills:
        cv2.fillPoly(img, [at(r) for r in rings], colour, cv2.LINE_AA, FINE)
    for g, colour in lines:
        cv2.polylines(img, [at(g)], False, colour, 1, cv2.LINE_AA, FINE)
    cv2.imwrite(os.path.join(folder, name + ".png"), img)

    with open(os.path.join(folder, name + ".json"), encoding="utf-8") as f:
        a = json.load(f)
    per_m = {"mm": 1000.0, "in": 1 / .0254, "m": 1.0}[a["units"]]
    px = lambda p: tuple(int(v) for v in at([[p[i] * per_m + a["plan_bbox"][i] for i in (0, 1)]])[0] >> FINE)     # noqa: E731
    img = cv2.addWeighted(img, .45, np.full_like(img, 255), .55, 0)
    for w in a["walls"]:
        cv2.line(img, px(w["a"]), px(w["b"]), (90, 125, 10), 4, cv2.LINE_AA)
    for key, colour in (("doors", (15, 72, 217)), ("windows", (208, 95, 28))):
        for o in a[key]:
            cv2.circle(img, px(o["at"]), int(o["w"] * per_m * k / 2), colour, 3, cv2.LINE_AA)
    for r in a["rooms"]:
        (tw, _), _ = cv2.getTextSize(r["type"], cv2.FONT_HERSHEY_SIMPLEX, .7, 2)
        x, y = px(r["at"])
        cv2.putText(img, r["type"], (x - tw // 2, y + 8), cv2.FONT_HERSHEY_SIMPLEX, .7, (162, 31, 123), 2, cv2.LINE_AA)
    cv2.imwrite(os.path.join(folder, name + "_answers.png"), img)
