from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import shutil, os, sys, uuid, threading, time

# CAD (.dwg/.dxf) support lives in "cad update folder/backend" (package `cad`),
# kept separate from the image-detection code in this folder.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "cad update folder", "backend"))
from cad.converter import CAD_EXTS, MAX_CAD_BYTES, CadError  # noqa: E402
from cad.detect import detect_file as detect_cad_file  # noqa: E402
from cad.routes import create_cad_router  # noqa: E402
from claude_check import create_claude_router  # noqa: E402
import uploads_cleanup  # noqa: E402

app = FastAPI(title="DreamSpace AI Backend", version="0.3.0")

# Websites whose pages may call this server, comma-separated, e.g.
# DREAMSPACE_ALLOWED_ORIGINS=https://dreamspace.vercel.app  (unset: any website, for local use)
ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in
                   os.environ.get("DREAMSPACE_ALLOWED_ORIGINS", "").split(",") if o.strip()] or ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Absolute: loading the CubiCasa model briefly changes the process's working folder, and
# that happens in the background at startup, while uploads may already be arriving.
UPLOAD_DIR = os.path.abspath("uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
CAD_CACHE_DIR = os.path.join(UPLOAD_DIR, "cad_cache")

ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp"}

app.include_router(create_cad_router(UPLOAD_DIR, CAD_CACHE_DIR))
app.include_router(create_claude_router(UPLOAD_DIR, CAD_CACHE_DIR))   # optional, off by default


# ── Model warm-up ────────────────────────────────────────────────────────────
# The first JPG detection used to pay ~50 s of one-off loading (torch, scipy,
# the CubiCasa model, the EasyOCR reader) on top of the detection itself. Load
# them in the background when the server starts instead, so the server answers
# at once and the first upload is as fast as later ones. Results are unchanged:
# the same singletons are created, only earlier. DREAMSPACE_PRELOAD=0 turns it off.
_warm_done = threading.Event()
_warm_info = {"state": "idle", "seconds": None, "error": None}


def _warm_models():
    t0 = time.perf_counter()
    _warm_info["state"] = "loading"
    try:
        import ml_detector
        ml_detector.load_ml_model()          # CubiCasa weights (singleton)
        import scipy.stats  # noqa: F401     # slow first import, used by ML post-processing
        import measurements
        measurements._get_reader()           # EasyOCR reader (singleton)
        _warm_info["state"] = "ready"
    except Exception as exc:                 # detection still works, it just loads on first use
        _warm_info.update(state="failed", error=str(exc))
    finally:
        _warm_info["seconds"] = round(time.perf_counter() - t0, 1)
        _warm_done.set()


@app.on_event("startup")
def _start_uploads_cleanup():
    uploads_cleanup.start(UPLOAD_DIR, CAD_CACHE_DIR)


@app.on_event("startup")
def _start_warmup():
    if os.environ.get("DREAMSPACE_PRELOAD", "1") == "0":
        _warm_info["state"] = "off"
        _warm_done.set()
        return
    threading.Thread(target=_warm_models, name="model-warmup", daemon=True).start()


def _wait_for_warmup():
    """A detection that arrives while models are still loading waits for that load
    instead of starting a second, competing one."""
    if _warm_info["state"] == "loading":
        _warm_done.wait(timeout=600)


@app.get("/status")
def status():
    """Readiness of the heavy models (state: idle | loading | ready | failed | off)."""
    return {"models": dict(_warm_info)}


def safe_filename(original: str) -> str:
    """UUID-based filename — avoids spaces and special chars causing URL issues."""
    ext = os.path.splitext(original)[-1].lower()
    if ext not in ALLOWED_EXTS and ext not in CAD_EXTS:
        ext = ".jpg"
    return f"{uuid.uuid4().hex}{ext}"


def _is_cad(path: str) -> bool:
    return os.path.splitext(path)[-1].lower() in CAD_EXTS


# Image detection uses every CPU core and 1-2 GB of memory, and the models are shared, so
# plans are read one at a time; others wait here without holding up the rest of the server.
_detect_lock = threading.Lock()


def run_detection(image_path: str, engine: str = "classical", measure: bool = False) -> dict:
    with _detect_lock:
        return _run_detection(image_path, engine, measure)


def _run_detection(image_path: str, engine: str, measure: bool) -> dict:
    """Dispatch to the requested detection engine.

    engine:
      "classical" — the OpenCV pipeline (default; zero heavy deps).
      "ml"        — the CubiCasa5k model; falls back to classical if torch or
                    the weights are unavailable, or on any inference error.
      "auto"      — try ml, fall back to classical.
    measure:
      When true, read the plan's printed dimension labels (OCR), calibrate a
      real-world scale, and annotate walls with length_ft and rooms with
      labeled/computed dimensions. Adds latency; degrades gracefully if OCR
      is unavailable. The returned JSON schema is otherwise identical across
      engines, so the frontend and 3D stages are engine-agnostic.
    """
    from detector import detect_floor_plan

    if engine in ("ml", "auto") or measure:
        _wait_for_warmup()

    if engine in ("ml", "auto"):
        try:
            from ml_detector import detect_floor_plan_ml
            result = detect_floor_plan_ml(image_path)
        except Exception as exc:
            result = detect_floor_plan(image_path)
            if engine == "ml":
                result.setdefault("stats", {})["ml_fallback"] = str(exc)
    else:
        result = detect_floor_plan(image_path)

    if measure:
        try:
            from measurements import measure_floor_plan
            result = measure_floor_plan(result, image_path)
        except Exception as exc:
            result.setdefault("stats", {})["measure_error"] = str(exc)

    text = result.pop("_text", None)
    try:
        from snap_openings import snap_openings
        snap_openings(result, image_path)
    except Exception as exc:                      # a bonus, never fatal
        result.setdefault("stats", {})["snap_error"] = str(exc)
    try:
        from shutters import shuttered_windows
        shuttered_windows(result, image_path)     # before the scale: it is checked against the doors
    except Exception as exc:                      # a bonus, never fatal
        result.setdefault("stats", {})["shutter_error"] = str(exc)
    _ensure_scale(result)
    try:
        from room_naming import open_balconies
        open_balconies(result, text)
    except Exception as exc:                      # a bonus, never fatal
        result["stats"]["balcony_error"] = str(exc)

    # Name each room (bedroom, kitchen, ...) from printed names, fixture
    # symbols and layout; see room_naming.py.
    try:
        from room_naming import name_rooms
        name_rooms(result)
    except Exception as exc:
        result.setdefault("stats", {})["room_naming_error"] = str(exc)
        for rm in result.get("rooms", []):
            rm.pop("evidence", None)
    return result


DOOR_CHECK = 1.6        # printed sizes and door widths may disagree by this factor
ONE_ROOM_CHECK = 1.15   # the same, when the printed size of a single room says the plan is smaller


def _ensure_scale(result: dict) -> None:
    """Guarantee a physically-grounded metres-per-pixel where one is derivable.

    The 3D stage sizes the whole world from this. Printed dimension labels are
    the trustworthy source, but they need `measure=true` AND legible text; when
    they are absent the app used to fall back to a flat 1px=1cm, which is just
    a function of image resolution (the same house came out 15.2 m wide from a
    2732px scan and 2.9 m wide from a 447px one). Detected door widths give a
    real-world anchor instead, so `scale_source` records which one was used and
    callers can present an estimate differently from a measurement.
    """
    stats = result.setdefault("stats", {})
    printed = stats.get("scale_ft_per_px")
    if printed:
        stats["scale_source"] = "dimension_labels"
        # Misread labels can agree with each other; the doors show it, as they
        # would come out far too small or too large.
        try:
            from measurements import estimate_scale_from_doors
            by_doors = estimate_scale_from_doors(result)
        except Exception:
            by_doors = None
        # One labelled room is thin evidence: if its outline also takes in a stair or
        # passage, the plan comes out too small, never too large.
        lowest = 1 / ONE_ROOM_CHECK if stats.get("scale_rooms") == 1 else 1 / DOOR_CHECK
        if not by_doors or lowest <= printed / by_doors <= DOOR_CHECK:
            return

    stats.setdefault("scale_ft_per_px", None)
    stats["scale_source"] = None
    try:
        from measurements import apply_scale, estimate_scale_from_doors
        ft_per_px = estimate_scale_from_doors(result)
    except Exception as exc:
        stats["scale_estimate_error"] = str(exc)
        return

    if ft_per_px:
        apply_scale(result, ft_per_px)
        stats["scale_ft_per_px"] = round(ft_per_px, 5)
        stats["scale_source"] = "door_width"


@app.get("/")
def health_check():
    return {"status": "ok", "service": "DreamSpace AI", "version": "0.4.0"}


# The routes below are plain `def` on purpose: FastAPI then runs them in worker threads, so
# the server keeps answering everyone else while a plan is being read. With `async def`, one
# 30 s detection froze every other request.
@app.post("/upload")
def upload_floor_plan(file: UploadFile = File(...)):
    """Accept a floor plan image or CAD drawing, save with a safe UUID filename."""
    original_name = file.filename or "upload.jpg"
    ext = os.path.splitext(original_name)[-1].lower()
    if ext not in ALLOWED_EXTS and ext not in CAD_EXTS:
        return JSONResponse(
            status_code=400,
            content={"error": f"Unsupported extension '{ext}'. Use JPEG, PNG, BMP, TIFF, WebP, DWG, or DXF."},
        )

    uploads_cleanup.clean(UPLOAD_DIR, CAD_CACHE_DIR)
    filename = safe_filename(original_name)
    save_path = os.path.join(UPLOAD_DIR, filename)

    with open(save_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    size = os.path.getsize(save_path)
    is_cad = ext in CAD_EXTS
    if is_cad and size > MAX_CAD_BYTES:
        os.remove(save_path)
        return JSONResponse(
            status_code=413,
            content={"error": f"CAD file is {size / 1048576:.1f} MB; the limit is {MAX_CAD_BYTES // 1048576} MB."},
        )

    return {
        "message": ("Uploaded. Call /cad/inspect/{filename} to review the drawing." if is_cad
                    else "Uploaded. Call /detect/{filename} to run wall detection."),
        "filename": filename,
        "original_name": original_name,
        "content_type": file.content_type,
        "size_bytes": size,
        "kind": "cad" if is_cad else "image",
        "status": "uploaded",
    }


@app.post("/detect/{filename}")
def detect_walls(filename: str, engine: str = "classical", measure: bool = False):
    """Run the detection pipeline on an uploaded image.

    Query params:
      `engine`: "classical" (default), "ml", or "auto".
      `measure`: when true, add real-world dimensions from the plan's labels.
    """
    image_path = os.path.join(UPLOAD_DIR, filename)
    if not os.path.exists(image_path):
        raise HTTPException(
            status_code=404,
            detail="This plan is no longer on the server. Please upload it again.",
        )
    os.utime(image_path)                    # in use: see uploads_cleanup.py
    if _is_cad(image_path):
        # Automatic path (suggested drawing + suggested layer roles). The UI uses
        # /cad/inspect + /cad/detect so the user can review both first.
        try:
            result = detect_cad_file(image_path, CAD_CACHE_DIR)
        except CadError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc))
        result["preview_url"] = f"/cad/preview/{result['session_id']}/{result.pop('preview_file')}"
        return result
    try:
        return run_detection(image_path, engine, measure)
    except ImportError:
        raise HTTPException(status_code=503, detail="OpenCV not installed.")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/upload-and-detect")
def upload_and_detect(file: UploadFile = File(...), engine: str = "classical",
                      measure: bool = False):
    """Single round-trip: upload + detect. Query params `engine`/`measure` as above."""
    original_name = file.filename or "upload.jpg"
    ext = os.path.splitext(original_name)[-1].lower()
    if ext not in ALLOWED_EXTS:
        return JSONResponse(
            status_code=400,
            content={"error": f"Unsupported extension '{ext}'."},
        )

    filename = safe_filename(original_name)
    save_path = os.path.join(UPLOAD_DIR, filename)

    with open(save_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    upload_info = {
        "filename": filename,
        "original_name": original_name,
        "content_type": file.content_type,
        "size_bytes": os.path.getsize(save_path),
    }

    try:
        detection = run_detection(save_path, engine, measure)
        return {"upload": upload_info, "detection": detection}
    except ImportError:
        return {"upload": upload_info, "detection": None, "warning": "OpenCV not installed."}
    except Exception as exc:
        return {"upload": upload_info, "detection": None, "error": str(exc)}
