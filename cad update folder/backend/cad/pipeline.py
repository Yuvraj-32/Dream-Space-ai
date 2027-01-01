"""CAD inspect: convert (DWG only) → read DXF → units → flatten → layer roles →
drawing clusters → thumbnails. (Wall generation lives in detect.py.)

Cached per file content hash in `<cache_root>/<session_id>/`: inspect.json for
the API, state.pkl (parsed records) so detect never re-reads the DXF.
"""
import hashlib
import json
import os
import pickle
import tempfile
import time

from .clusters import find_clusters
from .converter import CadError, ConversionFailed, ensure_dxf, file_session_id
from .layers import analyze_layers
from .loader import flatten, header_units, load_doc
from .orphans import flatten_blocks, plan_blocks
from .render import render_cluster
from .units import resolve_units

INSPECT_VERSION = 18
REFLATTEN_MAX_RECORDS = 150_000


STEPS = ["Converting the DWG", "Reading the drawing", "Expanding blocks and units",
         "Finding layers", "Finding floor plans", "Drawing previews"]


def _progress(sdir, step, started):
    """Tell a polling client where inspect is (step 1..len(STEPS)); written atomically."""
    data = {"step": step, "total": len(STEPS), "message": STEPS[step - 1] if 1 <= step <= len(STEPS) else "Done",
            "elapsed_s": round(time.time() - started, 1), "done": step > len(STEPS)}
    tmp = os.path.join(sdir, "progress.json.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, os.path.join(sdir, "progress.json"))
    except OSError:
        pass                              # progress is a courtesy: never fail inspect over it


def read_progress(src_path, cache_root):
    """Latest inspect progress for an uploaded file, or {"step": 0, "message": "Waiting"}."""
    path = os.path.join(session_dir(cache_root, cache_session_id(src_path, cache_root)), "progress.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"step": 0, "total": len(STEPS), "message": "Waiting", "elapsed_s": 0, "done": False}


def session_dir(cache_root, session_id):
    return os.path.join(cache_root, session_id)


def _usable(sdir):
    """A cache folder this process can use: absent, or every file in it readable and the
    folder writable. Folders left by another Windows account can lock their files against
    this one (Permission denied reading plan.dxf), so they are skipped, not crashed on."""
    if not os.path.isdir(sdir):
        return True
    try:
        for root, _, files in os.walk(sdir):
            for name in files:
                with open(os.path.join(root, name), "rb") as f:
                    f.read(1)
        probe = os.path.join(sdir, f".probe-{os.getpid()}")
        with open(probe, "w", encoding="utf-8"):
            pass
        os.remove(probe)
        return True
    except OSError:
        return False


def cache_session_id(src_path, cache_root, tries=8):
    """The file's content hash names its cache folder; if that folder is unusable, a fresh
    sibling with another 16-hex id is used (same shape, so the routes accept it)."""
    base = file_session_id(src_path)
    for k in range(tries):
        sid = base if k == 0 else hashlib.sha256(f"{base}:{k}".encode()).hexdigest()[:16]
        if _usable(session_dir(cache_root, sid)):
            return sid
    raise CadError("The drawing's cache folders can't be read or written by this server; "
                   "check the permissions of the uploads/cad_cache folder.")


def write_atomic(path, data, mode="w"):
    """Write a whole file or nothing: two requests at once must not interleave (a cached
    inspect.json with stray bytes at its end made every later inspect of that file fail)."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    try:
        with os.fdopen(fd, mode, **({"encoding": "utf-8"} if "b" not in mode else {})) as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def inspect_file(src_path, cache_root, use_cache=True):
    sid = cache_session_id(src_path, cache_root)
    sdir = session_dir(cache_root, sid)
    os.makedirs(sdir, exist_ok=True)
    cache_json = os.path.join(sdir, "inspect.json")
    if use_cache and os.path.isfile(cache_json):
        try:
            with open(cache_json, encoding="utf-8") as f:
                cached = json.load(f)
        except (OSError, ValueError):      # damaged cache: rebuild it below
            cached = {}
        if cached.get("inspect_version") == INSPECT_VERSION:
            cached["cached"] = True
            os.utime(cache_json)           # still in use: see backend/uploads_cleanup.py
            return cached

    timings = {}
    started = time.time()
    _progress(sdir, 1, started)
    t = time.time()
    dxf_path, source = ensure_dxf(src_path, sdir)
    timings["convert"] = round(time.time() - t, 2)

    _progress(sdir, 2, started)
    t = time.time()
    doc, audit = load_doc(dxf_path)
    timings["read"] = round(time.time() - t, 2)

    _progress(sdir, 3, started)
    t = time.time()
    code, header_name, header_mpu = header_units(doc)
    flat_mpu = header_mpu or 0.001
    records, flat_stats, inserts = flatten(doc, flat_mpu)
    if not records:
        # Phase 0: a 35 MB AutoCAD 2010 file "converted" successfully into an
        # empty drawing — LibreDWG can silently drop everything.
        raise ConversionFailed(
            "The drawing came out empty after reading"
            + (" — the DWG converter couldn't read this file's content (a known "
               "limitation for some AutoCAD 2010+ files)." if source["format"] == "dwg" else ".")
            + " Save it as .dxf from AutoCAD and upload that instead."
        )
    units = resolve_units(records, header_name)
    units["insunits"] = code
    mpu = units["metres_per_unit"]
    if not 0.5 <= mpu / flat_mpu <= 2.0 and len(records) <= REFLATTEN_MAX_RECORDS:
        # Curve-flattening tolerance was based on the wrong unit; redo it. (Skipped on huge files:
        # a second full pass would double the wait just to smooth curves a little.)
        records, flat_stats, inserts = flatten(doc, mpu)
    timings["flatten"] = round(time.time() - t, 2)

    _progress(sdir, 4, started)
    t = time.time()
    layers = analyze_layers(doc, records, mpu)
    roles = {l["name"]: l["suggested_role"] for l in layers}
    timings["layers"] = round(time.time() - t, 2)

    _progress(sdir, 5, started)
    t = time.time()
    clusters, cluster_stats = find_clusters(records, mpu, roles)
    recovered = {}
    if not any(c["kind_guess"] == "floor_plan" for c in clusters):
        # No confident plan in model space: look for one stored in a block that
        # nothing places (THREE BEDROOM). Never runs for files that already work.
        names = plan_blocks(doc)
        if names:
            new_inserts, spans = flatten_blocks(doc, names, records, mpu, base_top=flat_stats["top_level_entities"])
            inserts.extend(new_inserts)
            if spans:
                layers = analyze_layers(doc, records, mpu)
                roles = {l["name"]: l["suggested_role"] for l in layers}
                clusters, cluster_stats = find_clusters(records, mpu, roles)
                for c in clusters:
                    for name, (a, b) in spans.items():
                        if any(a <= i < b for i in c["_records"][:50]):
                            c["recovered_from_block"] = recovered[c["id"]] = name
                cluster_stats["recovered_blocks"] = sorted(spans)
    timings["clusters"] = round(time.time() - t, 2)

    _progress(sdir, 6, started)
    t = time.time()
    thumbs_dir = os.path.join(sdir, "thumbs")
    os.makedirs(thumbs_dir, exist_ok=True)
    for c in clusters:
        w, h = render_cluster(records, c["_records"], c["bbox"], roles,
                              os.path.join(thumbs_dir, f"{c['id']}.png"))
        c["thumbnail_size"] = [w, h]
    timings["thumbnails"] = round(time.time() - t, 2)

    # Keep the parsed drawing so /cad/detect doesn't re-read the DXF (up to ~10 s).
    write_atomic(os.path.join(sdir, "state.pkl"),
                 pickle.dumps({"inspect_version": INSPECT_VERSION, "records": records, "inserts": inserts,
                               "members": {c["id"]: c["_records"] for c in clusters}},
                              protocol=pickle.HIGHEST_PROTOCOL), mode="wb")

    result = {
        "inspect_version": INSPECT_VERSION,
        "session_id": sid,
        "source": {**source, **audit},
        "units": units,
        "clusters": [{k: v for k, v in c.items() if not k.startswith("_")} for c in clusters],
        "layers": layers,
        "stats": {**flat_stats, **cluster_stats, "timings_s": timings},
        "warnings": _warnings(source, flat_stats, clusters, layers, units),
        "cached": False,
    }
    write_atomic(cache_json, json.dumps(result, ensure_ascii=False))
    _progress(sdir, len(STEPS) + 1, started)
    return result


def _warnings(source, flat_stats, clusters, layers, units):
    out = []
    if flat_stats.get("truncated"):
        out.append("This drawing is very large; only part of it was read. "
                   "Consider saving just the floor plan to a separate file.")
    if not clusters:
        out.append("No drawings were found in this file's model space.")
    elif not any(c["suggested"] for c in clusters):
        out.append("Nothing in this file looks clearly like a floor plan (no drawing has both wall "
                   "lines and room names or door swings). If one of the drawings is your plan, pick it manually.")
    blocks = sorted({c["recovered_from_block"] for c in clusters if c.get("recovered_from_block")})
    if blocks:
        out.append(f"The floor plan was stored in an unplaced block ({', '.join(blocks)}) that the DWG "
                   "converter left out of the drawing; it was recovered from there. Please check it looks right.")
    for c in clusters:
        if c.get("walls_missing") and not blocks:
            out.append(f"Drawing {c['id']} has room names ({', '.join(c['room_labels'][:3])}…) but no walls — "
                       "they were likely lost when converting the DWG. If that's your floor plan, "
                       "save it as .dxf from AutoCAD and upload that instead.")
    if not any(l["suggested_role"] == "wall" for l in layers):
        out.append("No layer was recognised as walls — please mark the wall layer(s) in the review step.")
    if units["confidence"] == "guess":
        out.append(f"The drawing has no units set; its geometry suggests '{units['name']}' — please confirm.")
    elif units["confidence"] == "corrected":
        out.append(f"The drawing says its units are '{units['header']}', but its walls and doors only make "
                   f"sense in '{units['name']}', so '{units['name']}' is used — please confirm.")
    if source.get("converter_warnings"):
        out.append(f"The DWG converter reported {source['converter_warnings']} minor warnings "
                   "(usually harmless; check the preview looks complete).")
    return out
