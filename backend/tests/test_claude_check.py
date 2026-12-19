"""The optional Claude check. No test here reaches the internet or spends anything:
the real SDK runs against a fake transport that records the request it would send."""
import json
import math
import os

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import claude_check as cc

anthropic = pytest.importorskip("anthropic")
httpx2 = pytest.importorskip("httpx2")

IMG = "0123456789abcdef0123456789abcdef.png"
DOOR = {"id": "opening_0", "type": "door", "x": 200, "y": 150, "width_px": 80, "angle": 0.0}


@pytest.fixture
def plan_dir(tmp_path):
    img = np.full((300, 400, 3), 255, np.uint8)
    cv2.line(img, (0, 150), (400, 150), (0, 0, 0), 2)
    cv2.imwrite(str(tmp_path / IMG), img)
    return tmp_path


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in ("DREAMSPACE_CLAUDE_CHECK", "DREAMSPACE_CLAUDE_MODEL"):
        monkeypatch.delenv(k, raising=False)


def fake_claude(answer, sent, status=200, stop="end_turn"):
    def handler(request):
        sent.append((dict(request.headers), json.loads(request.content)))
        if status != 200:
            return httpx2.Response(status, json={"type": "error", "error": answer})
        return httpx2.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": answer if isinstance(answer, str) else json.dumps(answer)}],
            "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 500}})
    return anthropic.Anthropic(api_key="test", max_retries=0, http_client=anthropic.DefaultHttpxClient(
        transport=httpx2.MockTransport(handler)))


def app_client(plan_dir):
    app = FastAPI()
    app.include_router(cc.create_claude_router(str(plan_dir), str(plan_dir / "cad_cache")))
    return TestClient(app)


def request(openings):
    return cc.CheckRequest(source=IMG, openings=openings)


def test_off_by_default_and_never_calls_claude(plan_dir, monkeypatch):
    monkeypatch.setattr(cc, "make_client", lambda: pytest.fail("must not create a client"))
    api = app_client(plan_dir)
    assert api.get("/claude-check/status").json() == {"enabled": False}
    assert api.post("/claude-check", json={"source": IMG, "openings": [DOOR]}).status_code == 403


def test_answers_come_back_per_opening(plan_dir, monkeypatch):
    monkeypatch.setenv("DREAMSPACE_CLAUDE_CHECK", "1")
    sent = []
    claude = fake_claude({"openings": [
        {"number": 1, "kind": "window", "certainty": "high", "reason": "glazing lines"}]}, sent)
    monkeypatch.setattr(cc, "make_client", lambda: claude)
    r = app_client(plan_dir).post("/claude-check", json={"source": IMG, "openings": [DOOR]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["verdicts"] == [{"id": "opening_0", "x": 200, "y": 150, "kind": "window",
                                 "certainty": "high", "reason": "glazing lines"}]
    assert body["usd"] == pytest.approx(1000 * 4e-6 + 500 * 20e-6)
    headers, payload = sent[0]
    assert payload["model"] == "claude-opus-5-5" and payload["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in headers["anthropic-beta"]


def test_request_does_not_reveal_our_guess_or_the_file(plan_dir):
    sent = []
    cc.check(request([DOOR]), str(plan_dir), "", client=fake_claude({"openings": []}, sent))
    content = sent[0][1]["messages"][0]["content"]
    text = " ".join(b["text"] for b in content if b["type"] == "text")
    assert [b["type"] for b in content] == ["image", "text"]
    assert "opening_0" not in text and IMG not in text and "door" not in text


def test_bad_answers_are_dropped():
    ops = request([DOOR, {**DOOR, "id": "b"}]).openings
    good = {"number": 2, "kind": "door", "certainty": "low", "reason": "x" * 500}
    out = cc.to_verdicts({"openings": [
        good, {**good, "kind": "window"},                  # second answer for 2
        {**good, "number": 3}, {**good, "number": 0}, {**good, "number": True},
        {**good, "number": 1, "kind": "gate"}, "nonsense"]}, ops)
    assert [(v["id"], v["kind"]) for v in out] == [("b", "door")]
    assert len(out[0]["reason"]) == 160
    assert cc.to_verdicts([], ops) == [] and cc.to_verdicts({"openings": None}, ops) == []


def test_sheets_fit_claudes_size_limits_and_cover_every_opening():
    img = np.full((300, 400, 3), 255, np.uint8)
    ops = request([{**DOOR, "id": str(i)} for i in range(27)]).openings
    sheets = [cv2.imdecode(np.frombuffer(s, np.uint8), cv2.IMREAD_COLOR) for s in cc.build_sheets(img, ops)]
    assert [s.shape[:2] for s in sheets] == [(4 * 344, 1600), (2 * 344, 1600)]
    for s in sheets:
        h, w = s.shape[:2]
        assert max(h, w) <= 2576 and math.ceil(w / 28) * math.ceil(h / 28) <= 4784


def test_close_up_marks_both_ends_even_at_the_plan_edge():
    img = np.full((300, 400, 3), 255, np.uint8)
    for o in ({**DOOR}, {**DOOR, "x": 2, "y": 2, "angle": math.pi / 2}, {**DOOR, "x": -5000}):
        cell = cc._close_up(img, request([o]).openings[0], 1)
        red = (cell[:, :, 2].astype(int) - cell[:, :, 1] > 150).astype(np.uint8)
        assert cv2.connectedComponents(red)[0] - 1 == 2


def test_left_out_openings_are_reported(plan_dir):
    many = [{**DOOR, "id": str(i)} for i in range(cc.MAX_OPENINGS + 3)]
    out = cc.check(request(many), str(plan_dir), "", client=fake_claude({"openings": []}, []))
    assert (out["asked"], out["left_out"], out["unanswered"]) == (cc.MAX_OPENINGS, 3, cc.MAX_OPENINGS)


@pytest.mark.parametrize("answer,status,stop,expect", [
    ({"type": "authentication_error", "message": "bad key"}, 401, None, 503),
    ({"type": "rate_limit_error", "message": "slow down"}, 429, None, 429),
    ({"type": "invalid_request_error", "message": "Your credit balance is too low"}, 400, None, 402),
    ({"type": "api_error", "message": "oops"}, 500, None, 502),
    ("", 200, "refusal", 502),
    ('{"openings": [', 200, "max_tokens", 502),
    ("not json", 200, "end_turn", 502),
])
def test_failures_become_plain_messages(plan_dir, answer, status, stop, expect):
    with pytest.raises(cc.CheckError) as e:
        cc.check(request([DOOR]), str(plan_dir), "", client=fake_claude(answer, [], status, stop))
    assert e.value.status == expect


@pytest.mark.parametrize("profile", [None, "not-there"])
def test_missing_sign_in_is_explained(plan_dir, monkeypatch, tmp_path, profile):
    """No sign-in shows up either when the client is made or when it first sends."""
    for k in list(os.environ):
        if k.startswith("ANTHROPIC_"):
            monkeypatch.delenv(k)
    home = tmp_path / "home"
    home.mkdir()
    for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(k, str(home))
    if profile:
        monkeypatch.setenv("ANTHROPIC_PROFILE", profile)
    monkeypatch.setattr(httpx2.Client, "send", lambda *a, **k: pytest.fail("sent a request without a sign-in"))
    with pytest.raises(cc.CheckError) as e:
        cc.check(request([DOOR]), str(plan_dir), "")
    assert e.value.status == 503 and "sign-in" in str(e.value)


@pytest.mark.parametrize("source", ["../main.py", "/cad/preview/../x.png", "C:/x.png", "a" * 32 + ".dwg"])
def test_only_uploaded_plans_can_be_read(source, plan_dir):
    with pytest.raises(cc.CheckError) as e:
        cc.load_plan(source, str(plan_dir), str(plan_dir))
    assert e.value.status == 400


def test_cheaper_model_without_fallback(plan_dir, monkeypatch):
    monkeypatch.setenv("DREAMSPACE_CLAUDE_MODEL", "claude-haiku-5-5")
    sent = []
    cc.check(request([DOOR]), str(plan_dir), "", client=fake_claude({"openings": []}, sent))
    assert sent[0][1]["model"] == "claude-haiku-5-5" and "fallbacks" not in sent[0][1]
