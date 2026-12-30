"""
uploads_cleanup.py — delete uploaded plans once they are no longer needed.

The server needs a plan only while it is read and reviewed; saved projects have their
own copy in Supabase. Set DREAMSPACE_DELETE_UPLOADS_AFTER_HOURS (the Docker image sets
it to 1) to delete plans, and what was made from them, that many hours after their last
use. Unset or 0 keeps everything, which is what you want on your own computer.
"""
import os
import re
import shutil
import threading
import time

# Only what the server itself created is ever deleted.
_UPLOAD_NAME = re.compile(r"^[0-9a-f]{32}\.[a-z]{3,4}$")
_CAD_SESSION = re.compile(r"^[0-9a-f]{16}$")
_CHECK_EVERY_S = 600


def keep_hours() -> float:
    return float(os.environ.get("DREAMSPACE_DELETE_UPLOADS_AFTER_HOURS") or 0)


def _last_used(path) -> float:
    """A drawing's folder counts as used when anything in it was last written."""
    times = [os.path.getmtime(path)]
    for root, _, files in os.walk(path):
        times += [os.path.getmtime(os.path.join(root, f)) for f in files]
    return max(times)


def _names(folder):
    return os.listdir(folder) if os.path.isdir(folder) else []


def clean(upload_dir, cad_cache_dir, hours=None) -> int:
    """Delete everything unused for `hours`. Returns how many items were deleted."""
    hours = keep_hours() if hours is None else hours
    if hours <= 0:
        return 0
    oldest = time.time() - hours * 3600
    items = [os.path.join(upload_dir, n) for n in _names(upload_dir) if _UPLOAD_NAME.match(n)]
    items += [os.path.join(cad_cache_dir, n) for n in _names(cad_cache_dir) if _CAD_SESSION.match(n)]
    deleted = 0
    for path in items:
        try:
            if os.path.islink(path) or _last_used(path) > oldest:
                continue
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            deleted += 1
        except OSError as exc:            # in use, or already gone: try again next time
            print(f"[uploads] not deleted yet: {exc}")
    return deleted


def start(upload_dir, cad_cache_dir):
    """Clean now and every few minutes. Some hosts pause a server that nobody is using,
    timer included, so /upload also calls clean()."""
    if keep_hours() <= 0:
        return

    def loop():
        while True:
            clean(upload_dir, cad_cache_dir)
            time.sleep(_CHECK_EVERY_S)

    threading.Thread(target=loop, name="uploads-cleanup", daemon=True).start()
