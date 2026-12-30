"""While one plan is being read, the server must still answer everyone else, and plans must
be read one at a time (each needs every CPU core and 1-2 GB of memory)."""
import asyncio
import threading
import time

import httpx


def test_other_requests_are_answered_while_plans_are_read_one_at_a_time(tmp_path, monkeypatch):
    import main
    (tmp_path / "a.png").write_bytes(b"x")
    monkeypatch.setattr(main, "UPLOAD_DIR", str(tmp_path))
    started, release = threading.Event(), threading.Event()
    running, most = [], []

    def slow_detection(path, engine, measure):
        running.append(path)
        most.append(len(running))
        started.set()
        release.wait(10)
        running.pop()
        return {"walls": []}

    monkeypatch.setattr(main, "_run_detection", slow_detection)

    async def scenario():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            plans = [asyncio.create_task(client.post("/detect/a.png")) for _ in range(2)]
            try:
                while not started.is_set():
                    await asyncio.sleep(0.01)
                t0 = time.perf_counter()
                status = await client.get("/status")
                waited = time.perf_counter() - t0
                still_reading = not any(p.done() for p in plans)
            finally:
                release.set()
            return status, waited, still_reading, await asyncio.gather(*plans)

    status, waited, still_reading, plans = asyncio.run(asyncio.wait_for(scenario(), 30))
    assert status.status_code == 200 and still_reading and waited < 2
    assert [p.status_code for p in plans] == [200, 200]
    assert max(most) == 1
