"""Bitta serverda hammasini ishga tushiradi (Render, VPS): migratsiya, kolleksiyalar, API, worker, bot.

Biror qism to'xtasa, hammasi to'xtaydi va hosting xizmati qayta ishga tushiradi.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
from backend.app.config import get_settings  # noqa: E402

env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
for step in (["-m", "alembic", "upgrade", "head"], ["-m", "backend.seed.load"]):
    subprocess.run([sys.executable, *step], env=env, check=True)

jobs = [["-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", os.environ.get("PORT", "8000")],
        ["-m", "backend.app.worker"]]
if get_settings().bot_token:
    jobs.append(["-m", "bot.main"])
procs = [subprocess.Popen([sys.executable, *j], env=env) for j in jobs]


def stop(*_):
    for p in procs:
        p.terminate()


signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)
while all(p.poll() is None for p in procs):
    time.sleep(1)
stop()
for p in procs:
    p.wait(20)
sys.exit(max(abs(p.returncode or 0) for p in procs) and 1)
