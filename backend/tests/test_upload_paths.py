"""Uploads must survive the working folder changing under the server (ml_detector does
that briefly while the model loads in the background at startup)."""
import os

from fastapi.testclient import TestClient


def test_upload_while_the_working_folder_is_elsewhere(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import main
    assert os.path.isabs(main.UPLOAD_DIR) and os.path.isabs(main.CAD_CACHE_DIR)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    # no `with`: startup (model loading) is not needed here
    r = TestClient(main.app).post("/upload", files={"file": ("plan.png", b"x", "image/png")})
    assert r.status_code == 200
    saved = os.path.join(main.UPLOAD_DIR, r.json()["filename"])
    assert os.path.isfile(saved)
    os.remove(saved)
