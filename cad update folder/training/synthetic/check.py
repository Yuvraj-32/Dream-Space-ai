"""Reads the drawn plans with DreamSpace's own CAD detection and scores it against the answers.

    python check.py [folder]

Uses the benchmark's "vector" engine: the CAD rules and the line reader, without the slow image-AI referee.
Two uses: a low score on walls or positions points at a fault in the drawing or its answers; the rest shows
what DreamSpace still finds hard. This is not an accuracy figure for real drawings.
"""
import glob
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "benchmark"))


def covered(found, plan):
    """Share of the plan inside the drawing DreamSpace found: it may count the sheet border as part of it."""
    w, h = (min(found[i + 2], plan[i + 2]) - max(found[i], plan[i]) for i in (0, 1))
    return max(0, w) * max(0, h) / ((plan[2] - plan[0]) * (plan[3] - plan[1]))


def one(path):
    import bench_core
    import engines
    from bench_core import Plan, score
    bench_core._iou = covered                                    # one plan per file here
    with open(path, encoding="utf-8") as f:
        label = json.load(f)
    label["file"] = os.path.abspath(path[:-5] + ".dxf")
    found_unit = None
    try:
        plan = Plan({**label, "units": None})
        found_unit = plan.insp["units"]["name"]
        plan = Plan(label)
        got = engines.vector(plan)
        return label, found_unit, score(label, got), got, None
    except Exception as e:                                       # a plan that fails must show up, not stop the rest
        return label, found_unit, None, None, f"{type(e).__name__}: {e}"


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "plans")
    paths = sorted(glob.glob(os.path.join(folder, "*.json")))
    print(f"{'plan':<24}{'unit':>10}{'doors':>9}{'false':>6}{'windows':>9}{'false':>6}{'walls found/right':>19}{'rooms found/typed/merged':>26}")
    styles = {}
    with ProcessPoolExecutor(6) as pool:
        for label, unit, s, got, err in pool.map(one, paths):
            if err:
                print(f"{label['plan']:<24} FAILED {err}")
                continue
            if "-v" in sys.argv:
                for k in ("doors", "windows"):
                    print("   ", k, "missed", [label[k][i] for i in s[k]["missed"]], "false", [[round(v, 2) for v in got[k][j]] for j in s[k]["false"]])
            d, w, wl, r = s["doors"], s["windows"], s["walls"], s["rooms"]
            t = styles.setdefault(label["notes"][1].split("drawing style ")[1], [0] * 7)
            for i, v in enumerate((1, d["tp"], d["tp"] + d["fn"], d["fp"], w["tp"], w["tp"] + w["fn"], w["fp"])):
                t[i] += v
            print(f"{label['plan']:<24}{unit + ('' if unit == label['units'] else ' (!)'):>10}{d['tp']:>5}/{d['tp'] + d['fn']:<3}{d['fp']:>6}"
                  f"{w['tp']:>5}/{w['tp'] + w['fn']:<3}{w['fp']:>6}{wl['recall'] * 100:>11.0f}/{wl['precision'] * 100:<3.0f}"
                  f"{r['found']:>12}/{r['typed']}/{r['merged']} of {r['rooms']}", flush=True)
    print(f"\n{'drawing style':<16}{'plans':>6}{'doors':>12}{'false':>6}{'windows':>12}{'false':>6}")
    for name, t in [*sorted(styles.items()), ("ALL", [sum(c) for c in zip(*styles.values())])]:
        print(f"{name:<16}{t[0]:>6}{t[1]:>7}/{t[2]:<4}{t[3]:>6}{t[4]:>7}/{t[5]:<4}{t[6]:>6}")


if __name__ == "__main__":
    main()
