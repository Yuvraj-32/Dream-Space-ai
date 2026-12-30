"""Old plans must go, and nothing else: not recent plans, not files the server did not create."""
import os
import time

import pytest
from fastapi.testclient import TestClient

import uploads_cleanup

SETTING = "DREAMSPACE_DELETE_UPLOADS_AFTER_HOURS"
OLD_PLAN, NEW_PLAN = "a" * 32 + ".jpg", "b" * 32 + ".dxf"
OLD_DRAWING, USED_DRAWING = "c" * 16, "d" * 16


def _age(path, hours):
    then = time.time() - hours * 3600
    os.utime(path, (then, then))


@pytest.fixture
def folders(tmp_path):
    uploads, cache = tmp_path / "uploads", tmp_path / "uploads" / "cad_cache"
    cache.mkdir(parents=True)
    for name, hours in ((OLD_PLAN, 2), (NEW_PLAN, 0.5), ("my notes.jpg", 99)):
        (uploads / name).write_bytes(b"x")
        _age(uploads / name, hours)
    for name, hours in ((OLD_DRAWING, 2), (USED_DRAWING, 0.5), ("keep-me", 99)):
        (cache / name / "thumbs").mkdir(parents=True)
        (cache / name / "thumbs" / "c0.png").write_bytes(b"x")
        _age(cache / name / "thumbs" / "c0.png", hours)
        _age(cache / name / "thumbs", 99)
        _age(cache / name, 99)
    return uploads, cache


def test_deletes_only_old_plans_and_drawings(folders):
    uploads, cache = folders
    assert uploads_cleanup.clean(uploads, cache, hours=1) == 2
    assert sorted(os.listdir(uploads)) == sorted([NEW_PLAN, "cad_cache", "my notes.jpg"])
    assert sorted(os.listdir(cache)) == sorted([USED_DRAWING, "keep-me"])


@pytest.mark.parametrize("value", [None, "", "0"])
def test_keeps_everything_unless_switched_on(folders, monkeypatch, value):
    monkeypatch.delenv(SETTING, raising=False)
    if value is not None:
        monkeypatch.setenv(SETTING, value)
    assert uploads_cleanup.clean(*folders) == 0
    assert (folders[0] / OLD_PLAN).exists()


def test_missing_folders_are_fine(tmp_path):
    assert uploads_cleanup.clean(tmp_path / "no", tmp_path / "no" / "cache", hours=1) == 0


def test_a_new_upload_clears_old_ones(folders, monkeypatch):
    import main
    uploads, cache = folders
    monkeypatch.setattr(main, "UPLOAD_DIR", str(uploads))
    monkeypatch.setattr(main, "CAD_CACHE_DIR", str(cache))
    monkeypatch.setenv(SETTING, "1")
    r = TestClient(main.app).post("/upload", files={"file": ("plan.png", b"x", "image/png")})
    assert r.status_code == 200
    assert (uploads / r.json()["filename"]).exists()
    assert not (uploads / OLD_PLAN).exists()


def test_a_plan_being_read_is_not_deleted(folders, monkeypatch):
    """Someone reviews a plan for over an hour, then another person's upload cleans up mid-reading."""
    import main
    uploads, cache = folders
    monkeypatch.setattr(main, "UPLOAD_DIR", str(uploads))

    def read(path, *_):
        uploads_cleanup.clean(uploads, cache, hours=1)
        return {"still_there": os.path.exists(path)}

    monkeypatch.setattr(main, "run_detection", read)
    client = TestClient(main.app)
    assert client.post(f"/detect/{OLD_PLAN}").json() == {"still_there": True}
    gone = client.post(f"/detect/{'e' * 32}.jpg")
    assert gone.status_code == 404 and "upload it again" in gone.json()["detail"]


def test_opening_a_drawing_again_counts_as_use(tmp_path):
    from cad.pipeline import INSPECT_VERSION, cache_session_id, inspect_file
    plan, cache = tmp_path / NEW_PLAN, tmp_path / "cad_cache"
    plan.write_bytes(b"drawing")
    folder = cache / cache_session_id(str(plan), str(cache))
    folder.mkdir(parents=True)
    saved = folder / "inspect.json"
    saved.write_text('{"inspect_version": %s}' % repr(INSPECT_VERSION).replace("'", '"'))
    _age(saved, 5)
    _age(folder, 5)
    assert inspect_file(str(plan), str(cache))["cached"]
    assert uploads_cleanup.clean(tmp_path, cache, hours=1) == 0
    assert folder.exists()
