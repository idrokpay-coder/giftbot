import json
import time
from urllib.parse import urlencode

import pytest
from pydantic import ValidationError

from backend.app.auth import ratelimit
from backend.app.auth.telegram import sign_init_data
from backend.app.config import Settings

TOKEN = "123456:TESTTOKEN"


def init(token=TOKEN, age=0, **over):
    f = {"auth_date": str(int(time.time()) - age), "query_id": "q", "signature": "abc",
         "user": json.dumps({"id": 777, "first_name": "Ali", "username": "ali"}), **over}
    return urlencode({**f, "hash": sign_init_data(f, token)})


async def test_login_creates_user(anon):
    t = (await anon("POST", "/auth/telegram", json={"init_data": init()}))["token"]
    me = await anon("GET", "/me", headers={"Authorization": f"Bearer {t}"})
    assert me["telegram_id"] == 777 and me["role"] is None


@pytest.mark.parametrize("raw", [init(token="1:WRONG"), init(age=7200), init().replace("777", "778"), "", "hash=1", init() + "&auth_date=1"])
async def test_bad_init_data(anon, raw):
    await anon("POST", "/auth/telegram", 401, json={"init_data": raw})


async def test_protected_and_tampered(anon):
    await anon("GET", "/me", 401)
    await anon("GET", "/me", 401, headers={"Authorization": "Bearer abc.def"})


async def test_banned(make_user):
    a, u = await make_user(role="moderator"), await make_user()
    await a("POST", f"/admin/users/{u.id}/ban", json={"reason": "spam"})
    assert "spam" in (await u("GET", "/me", 403))["error"]
    await a("POST", f"/admin/users/{u.id}/unban")
    await u("GET", "/me")


async def test_demo_off_in_production(anon, cfg, make_user):
    cfg(app_mode="production")
    await anon("GET", "/auth/demo", 404)
    await anon("POST", "/auth/demo", 404, json={"telegram_id": 1001})


def test_production_refuses_weak_config():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, app_mode="production", secret_key="dev-only-secret-change-me")


async def test_demo_off_on_public_test_server(anon, cfg):
    cfg(public_url="https://x.onrender.com")
    await anon("GET", "/auth/demo", 404)
    await anon("POST", "/auth/demo", 404, json={"telegram_id": 1002})


def test_unsafe_config_refused():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None, PUBLIC_URL="https://x.uz", secret_key="dev-only-secret-change-me")
    with pytest.raises(ValidationError, match="Test rejimida"):
        Settings(_env_file=None, click_enabled=True, click_service_id="1", click_merchant_id="1", click_secret_key="1")


async def test_rate_limit(anon, monkeypatch):
    monkeypatch.setattr(ratelimit, "enabled", True)
    for _ in range(30):
        await anon("POST", "/auth/telegram", 401, json={"init_data": "x"})
    await anon("POST", "/auth/telegram", 429, json={"init_data": "x"})
    ratelimit._hits.clear()


async def test_roles(make_user):
    user, mod, fin, own = [await make_user(role=r) for r in (None, "moderator", "finance", "owner")]
    await user("GET", "/admin/stats", 403)
    await mod("GET", "/admin/listings")
    await mod("GET", "/admin/payments", 403)
    await mod("PUT", "/admin/settings", 403, json={"rental_commission_pct": 1})
    await fin("GET", "/admin/withdrawals")
    await fin("POST", f"/admin/users/{user.id}/ban", 403, json={})
    await fin("POST", f"/admin/users/{user.id}/balance", 403, json={"amount": 1, "reason": "sabab bor"})
    await own("POST", "/admin/admins", 201, json={"telegram_id": 10_000 + 0 + (await user("GET", "/me"))["telegram_id"] - 10_000, "role": "finance"})
    await user("GET", "/admin/payments")


async def test_new_test_user_gets_starter_once(anon, make_user, make_listing):
    from sqlalchemy import select
    from backend.app.db import Session
    from backend.app.models import Transaction, User
    tokens_ = [(await anon("POST", "/auth/telegram", json={"init_data": init()}))["token"] for _ in range(2)]
    me = (await anon("GET", "/me", headers={"Authorization": f"Bearer {tokens_[1]}"}))
    async with Session() as db:
        uid = await db.scalar(select(User.id).where(User.telegram_id == me["telegram_id"]))
        rows = (await db.scalars(select(Transaction).where(Transaction.user_id == uid, Transaction.ref_type == "test_starter"))).all()
    assert len(rows) == 1 and me["balance"] == 2_000_000


async def test_no_starter_in_production(anon, cfg):
    cfg(app_mode="production")
    t = (await anon("POST", "/auth/telegram", json={"init_data": init(user='{"id": 987001, "first_name": "Prod"}')}))["token"]
    assert (await anon("GET", "/me", headers={"Authorization": f"Bearer {t}"}))["balance"] == 0
