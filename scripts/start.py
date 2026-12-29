"""Bitta serverda hammasini ishga tushiradi (Render, VPS): migratsiya, kolleksiyalar, API, worker, bot.

API, worker va bot BITTA jarayonda ishlaydi: alohida jarayonlar 512 MB xotiraga sig'maydi.
Worker yoki bot xato bersa, sayt to'xtamaydi, o'sha qism qayta ishga tushiriladi.
"""
import asyncio
import logging
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RETRY = 15   # soniya
log = logging.getLogger("start")


async def keep(name: str, job) -> None:
    while True:
        try:
            await job()
            log.error("%s to'xtadi", name)
        except Exception as e:
            log.error("%s xatosi: %s: %s", name, type(e).__name__, e, exc_info=not type(e).__name__.startswith("Telegram"))
        await asyncio.sleep(RETRY)


async def serve() -> None:
    import uvicorn

    from backend.app import worker
    from backend.app.config import get_settings
    from backend.app.main import app
    from bot import main as bot

    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=int(os.environ.get("PORT", "8000"))))
    web = asyncio.create_task(server.serve())
    while not server.started and not web.done():
        await asyncio.sleep(0.1)
    jobs = [asyncio.create_task(keep("Worker", worker.main))]
    if get_settings().bot_token:
        jobs.append(asyncio.create_task(keep("Bot", lambda: bot.main(handle_signals=False))))
    else:
        log.warning("BOT_TOKEN yo'q, bot ishga tushmadi")
    try:
        await web
    finally:
        for j in jobs:
            j.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    for step in (["-m", "alembic", "upgrade", "head"], ["-m", "backend.seed.load"]):
        subprocess.run([sys.executable, *step], env=env, check=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s", stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(serve())
