import asyncio
import base64

from backend.app.db import Session
from backend.app.services import payments as P


async def test_test_payment_once(make_user, cfg):
    u, other = await make_user(), await make_user()
    p = await u("POST", "/payments", 201, json={"provider": "test", "amount": 50_000})
    assert await u.balance() == 0
    await other("POST", f"/payments/{p['id']}/test-confirm", 404)
    await asyncio.gather(*(u("POST", f"/payments/{p['id']}/test-confirm") for _ in range(4)))
    assert await u.balance() == 50_000
    await u("POST", "/payments", 422, json={"provider": "click", "amount": 50_000})
    await u("POST", "/payments", 400, json={"provider": "test", "amount": 1})
    q = await u("POST", "/payments", 201, json={"provider": "test", "amount": 50_000})
    cfg(app_mode="production")
    await u("POST", f"/payments/{q['id']}/test-confirm", 404)
    await u("POST", "/payments", 422, json={"provider": "test", "amount": 50_000})


async def test_click(make_user, anon, cfg):
    cfg(click_enabled=True, click_service_id="11", click_merchant_id="22", click_secret_key="sec")
    u = await make_user()
    p = await u("POST", "/payments", 201, json={"provider": "click", "amount": 50_000})
    assert "my.click.uz" in p["url"]
    def req(action, **over):
        d = {"click_trans_id": "900", "service_id": "11", "merchant_trans_id": str(p["id"]), "amount": "50000", "action": action,
             "error": "0", "sign_time": "2026-12-29 10:00:00", **over}
        return {"data": {**d, "sign_string": over.get("sign_string") or P.click_signature(d, action == "1")}}
    pre, com = "/webhooks/click/prepare", "/webhooks/click/complete"
    assert (await anon("POST", pre, **req("0", sign_string="0" * 32)))["error"] == -1
    assert (await anon("POST", pre, **req("0", amount="1")))["error"] == -2
    assert (await anon("POST", pre, data={}))["error"] == -8
    assert (await anon("POST", com, **req("1", merchant_prepare_id=str(p["id"]))))["error"] == -6   # Prepare'siz
    ok = await anon("POST", pre, **req("0"))
    assert ok["error"] == 0 and await u.balance() == 0
    assert (await anon("POST", com, **req("1", merchant_prepare_id=str(p["id"]))))["error"] == 0
    assert (await anon("POST", com, **req("1", merchant_prepare_id=str(p["id"]))))["error"] == -4
    assert await u.balance() == 50_000


async def test_payme(make_user, anon, cfg):
    cfg(payme_enabled=True, payme_merchant_id="m1", payme_key="key")
    u = await make_user()
    p = await u("POST", "/payments", 201, json={"provider": "payme", "amount": 50_000})
    assert f"ac.order_id={p['id']};a=5000000" in base64.b64decode(p["url"].rsplit("/", 1)[1]).decode()
    good = {"Authorization": "Basic " + base64.b64encode(b"Paycom:key").decode()}
    async def rpc(method, headers=good, **params):
        return await anon("POST", "/webhooks/payme", headers=headers, json={"id": 1, "method": method, "params": params})
    acc, now = {"order_id": str(p["id"])}, P._ms()
    assert (await rpc("CheckTransaction", headers={}, id="a"))["error"]["code"] == -32504
    assert (await rpc("Nope"))["error"]["code"] == -32601
    assert (await rpc("CheckPerformTransaction", amount=1, account=acc))["error"]["code"] == -31001
    assert (await rpc("CheckPerformTransaction", amount=5_000_000, account={"order_id": "x"}))["error"]["code"] == -31050
    assert (await rpc("CheckPerformTransaction", amount=5_000_000, account=acc))["result"] == {"allow": True}
    c = (await rpc("CreateTransaction", id="tx1", time=now, amount=5_000_000, account=acc))["result"]
    assert c == (await rpc("CreateTransaction", id="tx1", time=now, amount=5_000_000, account=acc))["result"]
    assert (await rpc("CreateTransaction", id="tx2", time=now, amount=5_000_000, account=acc))["error"]["code"] == -31051
    assert await u.balance() == 0
    a = (await rpc("PerformTransaction", id="tx1"))["result"]
    assert a["state"] == 2 and a == (await rpc("PerformTransaction", id="tx1"))["result"] and await u.balance() == 50_000
    assert (await rpc("PerformTransaction", id="zz"))["error"]["code"] == -31003
    st = (await rpc("GetStatement", **{"from": now - 1000, "to": now + 1000}))["result"]["transactions"]
    assert [t["id"] for t in st] == ["tx1"]
    x = (await rpc("CancelTransaction", id="tx1", reason=5))["result"]
    assert x["state"] == -2 and x == (await rpc("CancelTransaction", id="tx1", reason=5))["result"] and await u.balance() == 0
    # muddati o'tgan tranzaksiya
    q = await u("POST", "/payments", 201, json={"provider": "payme", "amount": 50_000})
    await rpc("CreateTransaction", id="old", time=now - P.PAYME_TIMEOUT_MS - 1000, amount=5_000_000, account={"order_id": q["id"]})
    assert (await rpc("PerformTransaction", id="old"))["error"]["code"] == -31008
    s = (await rpc("CheckTransaction", id="old"))["result"]
    assert s["state"] == -1 and s["reason"] == 4


async def test_payme_cannot_cancel_spent_money(make_user, anon, cfg):
    cfg(payme_enabled=True, payme_merchant_id="m1", payme_key="key")
    u = await make_user()
    p = await u("POST", "/payments", 201, json={"provider": "payme", "amount": 50_000})
    async with Session() as db, db.begin():
        await P.payme(db, "CreateTransaction", {"id": "sp", "time": P._ms(), "amount": 5_000_000, "account": {"order_id": p["id"]}})
        await P.payme(db, "PerformTransaction", {"id": "sp"})
    await u("POST", "/withdrawals", 201, json={"amount": 50_000, "card_number": "8600 0000 0000 0007", "card_holder": "ALI V"})
    h = {"Authorization": "Basic " + base64.b64encode(b"Paycom:key").decode()}
    r = await anon("POST", "/webhooks/payme", headers=h, json={"id": 1, "method": "CancelTransaction", "params": {"id": "sp", "reason": 5}})
    assert r["error"]["code"] == -31007


async def test_withdrawals_and_admin_refund(make_user):
    u, fin = await make_user(200_000), await make_user(role="finance")
    w = {"amount": 100_000, "card_number": "8600 0000 0000 0007", "card_holder": "Ali Valiyev"}
    await u("POST", "/withdrawals", 400, json={**w, "card_number": "8600000000000001"})
    await u("POST", "/withdrawals", 400, json={**w, "amount": 10})
    a = await u("POST", "/withdrawals", 201, json=w)
    await u("POST", "/withdrawals", 409, json=w)
    assert await u.balance() == 100_000
    await fin("POST", f"/admin/withdrawals/{a['id']}", 409, json={"action": "paid"})
    await fin("POST", f"/admin/withdrawals/{a['id']}", json={"action": "reject", "reason": "karta xato"})
    await fin("POST", f"/admin/withdrawals/{a['id']}", 409, json={"action": "reject", "reason": "karta xato"})
    assert await u.balance() == 200_000
    p = await u("POST", "/payments", 201, json={"provider": "test", "amount": 50_000})
    await u("POST", f"/payments/{p['id']}/test-confirm")
    await fin("POST", f"/admin/payments/{p['id']}/refund", json={"reason": "so'rov"})
    await fin("POST", f"/admin/payments/{p['id']}/refund", 409, json={"reason": "so'rov"})
    assert await u.balance() == 200_000


async def test_admin_pages(make_user):
    o = await make_user(role="owner")
    s = await o("GET", "/admin/stats?days=7")
    assert len(s["series"]) == 8
    for path in ("users", "listings", "collections", "orders/rentals?status=attention", "orders/sales", "orders/shop", "payments?status=flagged",
                 "withdrawals", "transactions", "settings", "announcements", "support", "admins", "audit"):
        await o("GET", f"/admin/{path}")
    for k in ("sales", "rentals", "payments"):
        assert (await o("GET", f"/admin/reports/{k}.csv")).status_code == 200
    n = await o("POST", "/admin/announcements", 201, json={"title": "Yangilik", "push": True})
    assert (await o("GET", "/config"))["announcements"][0]["id"] == n["id"]
    u = await make_user()
    await u("POST", "/support", 201, json={"message": "yordam kerak"})
    t = (await o("GET", "/admin/support"))["items"][0]
    await o("POST", f"/admin/support/{t['id']}/reply", json={"reason": "javob"})
    assert (await u("GET", "/support"))[0]["reply"] == "javob" and (await u("GET", "/me/notifications"))[0]["title"]


async def test_upload(make_user):
    import io
    from PIL import Image
    u, b = await make_user(), io.BytesIO()
    Image.new("RGB", (900, 500), "red").save(b, "PNG")
    r = await u("POST", "/me/uploads", 201, files={"file": ("a.png", b.getvalue())})
    assert r["url"].endswith(".webp")
    await u("POST", "/me/uploads", 415, files={"file": ("a.png", b"<svg onload=1>")})
