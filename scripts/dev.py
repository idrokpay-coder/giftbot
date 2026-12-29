"""Mahalliy ishga tushirish: PostgreSQL + migratsiya + seed + API + worker (+ bot, agar BOT_TOKEN bo'lsa).

    python scripts/dev.py            http://localhost:8000
    python scripts/dev.py --reset    demo bazani tozalab, qaytadan boshlaydi

Kompyuterga PostgreSQL o'rnatish shart emas: pgserver paketi .pgdata papkasida haqiqiy PostgreSQL ochadi.
DATABASE_URL .env da ko'rsatilgan bo'lsa, o'sha baza ishlatiladi.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf8")
PY = sys.executable
env = {**os.environ, "PYTHONUTF8": "1"}
env_file = (ROOT / ".env").read_text(encoding="utf8") if (ROOT / ".env").exists() else ""
has = lambda key: bool(os.environ.get(key)) or any(l.startswith(key + "=") and l.split("=", 1)[1].strip() for l in env_file.splitlines())

db = None
if not has("DATABASE_URL"):
    import pgserver
    data = ROOT / ".pgdata"
    if "--reset" in sys.argv and data.exists():
        shutil.rmtree(data)
    for attempt in range(20):   # oldingi nusxa hali yopilayotgan bo'lishi mumkin
        try:
            db = pgserver.get_server(data)
            break
        except Exception as e:
            if attempt == 19:
                raise
            print("PostgreSQL kutilmoqda:", type(e).__name__, flush=True)
            pgserver.postgres_server.PostgresServer._instances.pop(data.resolve(), None)
            time.sleep(4)
    env["DATABASE_URL"] = db.get_uri().replace("postgresql://", "postgresql+asyncpg://")

run = lambda *a: subprocess.run([PY, *a], env=env, check=True)
procs = []
try:
    run("-m", "alembic", "upgrade", "head")
    run("-m", "backend.seed.load")
    port = os.environ.get("PORT", "8000")
    jobs = [["-m", "uvicorn", "backend.app.main:app", "--port", port], ["-m", "backend.app.worker"]]
    if has("BOT_TOKEN"):
        jobs.append(["-m", "bot.main"])
    procs = [subprocess.Popen([PY, *j], env=env) for j in jobs]
    print(f"\n  Ilova:  http://localhost:{port}/\n  Admin:  http://localhost:{port}/admin/\n  To'xtatish: Ctrl+C\n", flush=True)
    while all(p.poll() is None for p in procs):
        time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()
    if db:
        db.cleanup()
