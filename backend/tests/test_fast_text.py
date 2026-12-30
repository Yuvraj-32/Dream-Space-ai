"""The faster text finder must read exactly what EasyOCR reads, or step aside."""
import cv2
import pytest

from conftest import fixture_path

easyocr = pytest.importorskip("easyocr", reason="easyocr not installed")
pytest.importorskip("onnxruntime", reason="onnxruntime not installed")
pytest.importorskip("onnx", reason="onnx not installed")

import fast_text


@pytest.fixture(scope="module")
def reader():
    return easyocr.Reader(["en"], gpu=False)


@pytest.fixture(scope="module")
def plan():
    """The middle of a real plan: labels in it, but quick to read."""
    image = cv2.imread(fixture_path("3br_cad.jpg"))
    h, w = image.shape[:2]
    return image[h // 4:3 * h // 4, w // 4:3 * w // 4]


def test_reads_the_same_labels(reader, plan, tmp_path):
    original = reader.detector
    before = reader.readtext(plan)
    try:
        assert fast_text.speed_up(reader, str(tmp_path / "finder.onnx"))
        assert reader.detector is not original
        after = reader.readtext(plan)
    finally:
        reader.detector = original
    assert len(before) >= 3
    assert [text for _, text, _ in after] == [text for _, text, _ in before]
    assert [[list(map(int, p)) for p in box] for box, _, _ in after] == \
           [[list(map(int, p)) for p in box] for box, _, _ in before]


def test_a_broken_model_file_leaves_easyocr_as_it_was(reader, tmp_path):
    bad = tmp_path / "finder.onnx"
    bad.write_bytes(b"not a model")
    original = reader.detector
    assert fast_text.speed_up(reader, str(bad)) is False
    assert reader.detector is original


def test_a_model_that_differs_is_not_kept(reader, tmp_path, monkeypatch):
    monkeypatch.setattr(fast_text, "_MAX_DIFFERENCE", -1)
    path = tmp_path / "finder.onnx"
    original = reader.detector
    assert fast_text.speed_up(reader, str(path)) is False
    assert reader.detector is original
    assert list(tmp_path.iterdir()) == []
