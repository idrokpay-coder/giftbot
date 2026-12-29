import itertools
import os
import tempfile
from pathlib import Path

import pgserver
import pytest

_dir = Path(tempfile.mkdtemp(prefix="giftbozor-test-"))
_pg = pgserver.get_server(_dir / "pg", cleanup_mode="delete")
os.environ.update(DATABASE_URL=_pg.get_uri().replace("postgresql://", "postgresql+asyncpg://"), APP_MODE="test",
                  BOT_TOKEN="123456:TESTTOKEN", UPLOAD_DIR=str(_dir / "up"), OWNER_TELEGRAM_IDS="", MARKETAPP_ENABLED="false",
                  CLICK_ENABLED="false", PAYME_ENABLED="false", STARS_ENABLED="false", SECRET_KEY="x" * 40)

import httpx  # noqa: E402
from backend.app.auth import ratelimit, tokens  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from backend.app.db import Base, Session, engine  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.app.models import Admin, Collection, Gift, Listing, User  # noqa: E402
from backend.app.services.ledger import move  # noqa: E402

ratelimit.enabled = False
seq = itertools.count(1)


@pytest.fixture(scope="session", autouse=True)
async def schema():
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()
    _pg.cleanup()


@pytest.fixture(autouse=True)
def no_telegram_gifts(monkeypatch):
    async def none(_):
        return []
    monkeypatch.setattr("backend.app.services.telegram.owned_gifts", none)


@pytest.fixture
def cfg(monkeypatch):
    s = get_settings()
    return lambda **kw: [monkeypatch.setattr(s, k, v) for k, v in kw.items()]


class Client:
    def __init__(self, user_id: int | None):
        self.id = user_id
        h = {"Authorization": f"Bearer {tokens.issue(user_id)}"} if user_id else {}
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api", headers=h)

    async def __call__(self, method, path, status=200, **kw):
        r = await self.http.request(method, path, **kw)
        assert r.status_code == status, f"{method} {path}: {r.status_code} {r.text}"
        return r.json() if "json" in r.headers.get("content-type", "") else r

    async def balance(self):
        return (await self("GET", "/me"))["balance"]


@pytest.fixture
def make_user():
    async def f(balance=0, role=None):
        n = next(seq)
        async with Session() as db, db.begin():
            u = User(telegram_id=10_000 + n, first_name=f"U{n}", username=f"user_{n}", balance=0)
            db.add(u)
            await db.flush()
            if balance:
                await move(db, u.id, balance, "adjustment", "t", u.id)
            if role:
                db.add(Admin(user_id=u.id, role=role))
        return Client(u.id)
    return f


@pytest.fixture
def make_listing():
    async def f(seller: Client | None, sale=1_000_000, rent=30_000, **kw):
        n = next(seq)
        async with Session() as db, db.begin():
            c = Collection(slug=f"col{n}", name=f"Col {n}")
            db.add(c)
            await db.flush()
            g = Gift(collection_id=c.id, number=n, owner_id=seller.id if seller else None, nft_address=f"EQ{n}")
            db.add(g)
            await db.flush()
            x = Listing(gift_id=g.id, seller_id=seller.id if seller else None, sale_price=sale, rent_price=rent, status="active", **kw)
            db.add(x)
        return x.id
    return f


@pytest.fixture
def anon():
    return Client(None)
