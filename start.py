"""Starts DreamSpace: updates the database, then runs the detection server and the website. Stop both with Ctrl + C.

    python3 start.py          (Windows: python start.py)
"""
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent
BACKEND, FRONTEND, WINDOWS = ROOT / "backend", ROOT / "frontend", os.name == "nt"
PYTHON = BACKEND / "venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
SITE = "http://127.0.0.1:5173"


def stop(message):
    sys.exit(f"\n{message}\n")


def taken(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main():
    npx = shutil.which("npx")
    if not PYTHON.exists():
        stop("The backend is not set up yet (backend/venv is missing). See README.md.")
    if not npx or not (FRONTEND / "node_modules").exists():
        stop("The website is not set up yet. Install Node.js, then run: cd frontend && npm install")
    for port, what in ((8001, "detection server"), (5173, "website")):
        if taken(port):
            stop(f"The {what} is already running (port {port} is in use). Stop it first, then start again.")

    sys.path.insert(0, str(BACKEND))
    from migrate import setting
    address = setting("DATABASE_URL")
    if address and "[YOUR-PASSWORD]" not in address:
        print("Updating the database...")
        if subprocess.run([PYTHON, str(BACKEND / "migrate.py")]).returncode:
            stop("DreamSpace was not started, because the app and the database would not match.")
    else:
        print("Database step skipped: " + ("put the database password in backend/.env in place of [YOUR-PASSWORD]." if address else "DATABASE_URL is not set in backend/.env (see backend/.env.example)."))

    # The servers do not need the database password, so they do not get it.
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    if pathlib.Path("/opt/homebrew/bin").exists():
        env["PATH"] = "/opt/homebrew/bin" + os.pathsep + env.get("PATH", "")        # dwg2dxf, for AutoCAD files
    group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}
    running = {
        "detection server": subprocess.Popen([str(PYTHON), "-m", "uvicorn", "main:app", "--port", "8001", "--reload", "--reload-dir", ".",
                                              "--reload-dir", "../cad update folder/backend", "--reload-exclude", "ml/*", "--reload-exclude", "venv/*"], cwd=BACKEND, env=env, **group),
        "website": subprocess.Popen([npx, "vite", "--host", "127.0.0.1", "--port", "5173", "--strictPort"], cwd=FRONTEND, env=env, **group),
    }

    def close():
        for p in running.values():
            if p.poll() is None:
                if WINDOWS:
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
                else:
                    os.killpg(p.pid, signal.SIGTERM)
        for p in running.values():
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    told = False
    try:
        while True:
            for name, p in running.items():
                if p.poll() is not None:
                    stop(f"The {name} stopped. The reason is in the messages above.")
            if not told and taken(8001) and taken(5173):
                told = True
                print(f"\nDreamSpace is running: {SITE}\nStop it with Ctrl + C.\n", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping DreamSpace...")
    finally:
        close()


if __name__ == "__main__":
    main()
