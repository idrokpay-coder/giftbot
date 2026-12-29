import asyncio
from datetime import timedelta

from sqlalchemy import func, select, update

from backend.app import worker
from backend.app.db import Session
from backend.app.models import Commission, Gift, Listing, Notification, Rental, Sale, Transaction, User
from backend.app.services import marketapp, telegram, ton
from backend.app.util import utcnow


def rent(x, days, total, key="k" * 8): return {"json": {"listing_id": x, "days": days, "expected_total": total, "idempotency_key": key}}
def buy(x, total, key="k" * 8): return {"json": {"listing_id": x, "expected_total": total, "idempotency_key": key}}


async def ledger_ok():
    """Har bir balans daftardagi yozuvlar yig'indisiga teng."""
    async with Session() as db:
        bad = (await db.execute(select(User.id).outerjoin(Transaction).group_by(User.id).having(User.balance != func.coalesce(func.sum(Transaction.amount), 0)))).all()
    assert not bad


async def expire(id_):
    async with Session() as db, db.begin():
        await db.execute(update(Rental).where(Rental.id == id_).values(ends_at=utcnow() - timedelta(minutes=1)))


async def test_rental_example_from_brief(make_user, make_listing):
    owner, renter = await make_user(), await make_user(100_000)
    x = await make_listing(owner, rent=30_000)
    r = await renter("POST", "/rentals", 201, **rent(x, 3, 90_000))
    assert r["total"] == 90_000 and r["status"] == "processing" and await renter.balance() == 10_000
    await worker.run_simulated()
    r = await renter("GET", f"/rentals/{r['id']}")
    assert r["status"] == "active" and r["ends_at"]
    assert await owner.balance() == 0          # pul ijara tugaguncha ushlanadi
    await worker.run_deadlines()
    assert (await renter("GET", f"/rentals/{r['id']}"))["status"] == "active"
    await expire(r["id"])
    await worker.run_deadlines()
    await worker.run_deadlines()               # ikkinchi marta to'lanmaydi
    assert await owner.balance() == 81_000     # 10% komissiya
    assert (await renter("GET", f"/listings/{x}"))["status"] == "active"
    async with Session() as db:
        assert await db.scalar(select(Commission.amount).where(Commission.ref_type == "rental", Commission.ref_id == r["id"])) == 9_000
    await ledger_ok()


async def test_commission_change_applies_to_new_deals_only(make_user, make_listing):
    adm, owner, renter = await make_user(role="manager"), await make_user(), await make_user(10**6)
    x = await make_listing(owner, rent=100_000)
    a = await renter("POST", "/rentals", 201, **rent(x, 1, 100_000))
    await adm("PUT", "/admin/settings", json={"rental_commission_pct": 25})
    try:
        await worker.run_simulated(); await expire(a["id"]); await worker.run_deadlines()
        assert await owner.balance() == 90_000
        b = await renter("POST", "/rentals", 201, **rent(x, 1, 100_000, "second-key"))
        await worker.run_simulated(); await expire(b["id"]); await worker.run_deadlines()
        assert await owner.balance() == 165_000
    finally:
        await adm("PUT", "/admin/settings", json={"rental_commission_pct": 10})
    await adm("PUT", "/admin/settings", 400, json={"rental_commission_pct": 120})
    await adm("PUT", "/admin/settings", 400, json={"rental_commission_pct": "NaN"})
    await adm("PUT", "/admin/settings", 400, json={"yoq": 1})


async def test_guards(make_user, make_listing):
    owner, poor = await make_user(10**7), await make_user(10)
    x = await make_listing(owner)
    await owner("POST", "/rentals", 400, **rent(x, 1, 30_000))          # o'zinikini
    await poor("POST", "/rentals", 402, **rent(x, 1, 30_000))
    e = await poor("POST", "/rentals", 409, **rent(x, 1, 1))            # soxta narx
    assert e["code"] == "price_changed"
    await poor("POST", "/rentals", 400, **rent(x, 31, 930_000))
    assert (await poor("GET", f"/listings/{x}"))["status"] == "active" and await poor.balance() == 10


async def test_race_single_winner(make_user, make_listing):
    seller, buyers = await make_user(), [await make_user(10**6) for _ in range(6)]
    x = await make_listing(seller, sale=1_000_000)
    rs = await asyncio.gather(*(b.http.post("/sales", **buy(x, 1_000_000)) for b in buyers))
    assert sorted(r.status_code for r in rs) == [201] + [409] * 5
    await ledger_ok()


async def test_double_click_charges_once(make_user, make_listing):
    b = await make_user(10**6)
    x = await make_listing(await make_user(), sale=400_000)
    rs = await asyncio.gather(*(b.http.post("/sales", **buy(x, 400_000)) for _ in range(4)))
    assert {r.status_code for r in rs} == {201} and len({r.json()['id'] for r in rs}) == 1 and await b.balance() == 600_000
    assert (await b("POST", "/sales", 201, **buy(x, 400_000)))["price"] == 400_000


async def test_sale_simulated(make_user, make_listing):
    s, b = await make_user(), await make_user(10**6)
    x = await make_listing(s, sale=1_000_000)
    d = await b("POST", "/sales", 201, **buy(x, 1_000_000))
    await worker.run_simulated()
    assert await s.balance() == 950_000 and [g["listing"] for g in await b("GET", "/me/gifts")] == [None]
    await b("POST", "/ratings", 201, json={"ref_type": "sale", "ref_id": d["id"], "score": 5})
    await b("POST", "/ratings", 409, json={"ref_type": "sale", "ref_id": d["id"], "score": 1})
    await (await make_user())("GET", f"/sales/{d['id']}", 404)
    await ledger_ok()


async def test_live_sale_pays_only_after_transfer(make_user, make_listing, cfg, monkeypatch):
    cfg(app_mode="production")
    s, b = await make_user(), await make_user(2 * 10**6)
    x = await make_listing(s, sale=1_000_000)
    owned = []
    async def fake(tg): return owned
    monkeypatch.setattr(telegram, "owned_gifts", fake)
    d = await b("POST", "/sales", 201, **buy(x, 1_000_000))
    assert d["status"] == "awaiting_transfer"
    assert (await s("POST", f"/sales/{d['id']}/sent"))["status"] == "awaiting_transfer" and await s.balance() == 0
    await s("POST", f"/sales/{d['id']}/received", 409)      # sotuvchi o'zi tasdiqlay olmaydi
    owned.append({"slug": d["gift"]["slug"]})
    await worker.run_sale_checks()
    assert await s.balance() == 950_000
    # Yuborilmasa: pul qaytadi
    y = await make_listing(s, sale=500_000)
    owned.clear()
    d = await b("POST", "/sales", 201, **buy(y, 500_000, "other-key"))
    async with Session() as db, db.begin():
        await db.execute(update(Sale).where(Sale.id == d["id"]).values(deadline_at=utcnow() - timedelta(minutes=1)))
    await worker.run_sale_checks()
    assert (await b("GET", f"/sales/{d['id']}"))["status"] == "refunded" and await b.balance() == 10**6
    await ledger_ok()


async def test_listing_flow(make_user, cfg, monkeypatch, make_listing):
    s, adm = await make_user(), await make_user(role="moderator")
    x0 = await make_listing(await make_user())
    col = (await s("GET", f"/listings/{x0}"))["gift"]["collection_id"]
    base = {"collection_id": col, "number": 55555, "rent_price": 10_000, "max_days": 10}
    e = await s("POST", "/me/listings", 400, json={**base, "rent_price": 100})
    assert "5 000" in e["error"]                             # admin belgilagan eng kam narx
    await s("POST", "/me/listings", 400, json={**base, "rent_price": None})
    x = await s("POST", "/me/listings", 201, json=base)
    assert x["status"] == "pending"
    await s("POST", "/me/listings", 409, json=base)
    await adm("POST", f"/admin/listings/{x['id']}/review", 400, json={"action": "reject"})
    await adm("POST", f"/admin/listings/{x['id']}/review", json={"action": "approve"})
    assert (await s("PUT", f"/me/listings/{x['id']}", json={"rent_price": 20_000, "max_days": 5}))["status"] == "active"
    await (await make_user())("DELETE", f"/me/listings/{x['id']}", 404)
    await s("DELETE", f"/me/listings/{x['id']}")
    # production: egalik Telegramdan tekshiriladi
    cfg(app_mode="production")
    async def none(tg): return []
    monkeypatch.setattr(telegram, "owned_gifts", none)
    assert (await s("POST", "/me/listings", 422, json=base))["code"] == "not_owner"


# ------------------------------------------------ MarketApp
class FakeApi:
    def __init__(self, cost, rented=None, fail=False): self.cost, self.rented, self.fail = cost, rented, fail
    async def rent(self, address, days, nano):
        if self.fail: raise marketapp.MarketAppError("yo'q")
        return {"messages": [{"address": address, "amount": str(self.cost)}]}
    async def my_rented(self, address): return self.rented


async def live_rental(make_user, make_listing, cfg, monkeypatch, api, send):
    cfg(app_mode="production", marketapp_enabled=True)
    monkeypatch.setattr(marketapp, "client", lambda: api)
    monkeypatch.setattr(ton, "send", send)
    renter = await make_user(10**6)
    x = await make_listing(None, sale=None, rent=46_000, source="marketapp", provider_rent_nano=10**9)
    r = await renter("POST", "/rentals", 201, **rent(x, 2, 92_000))
    await worker.run_marketapp()
    return renter, r["id"], x


async def test_marketapp_rental_full_cycle(make_user, make_listing, cfg, monkeypatch):
    sent = []
    async def send(tx): sent.append(tx); return "hash1"
    api = FakeApi(2 * 10**9)
    renter, r, x = await live_rental(make_user, make_listing, cfg, monkeypatch, api, send)
    await worker.run_marketapp()
    assert len(sent) == 1 and (await renter("GET", f"/rentals/{r}"))["status"] == "processing"
    end = int((utcnow() + timedelta(days=2)).timestamp())
    api.rented = {"end_time": end}
    await worker.run_marketapp()
    assert (await renter("GET", f"/rentals/{r}"))["status"] == "active"
    await expire(r)
    await worker.run_marketapp()
    assert (await renter("GET", f"/rentals/{r}"))["status"] == "returning"   # hali qaytmagan
    api.rented = None
    await worker.run_marketapp()
    assert (await renter("GET", f"/rentals/{r}"))["status"] == "completed" and len(sent) == 1
    async with Session() as db:
        assert await db.scalar(select(Commission.amount).where(Commission.ref_type == "rental", Commission.ref_id == r)) == 12_000


async def test_marketapp_refunds_when_unavailable_or_expensive(make_user, make_listing, cfg, monkeypatch):
    async def send(tx): raise AssertionError("yuborilmasligi kerak")
    for api in (FakeApi(0, fail=True), FakeApi(50 * 10**9)):
        renter, r, _ = await live_rental(make_user, make_listing, cfg, monkeypatch, api, send)
        assert (await renter("GET", f"/rentals/{r}"))["status"] == "refunded" and await renter.balance() == 10**6
    await ledger_ok()


async def test_marketapp_never_resends_after_unclear_result(make_user, make_listing, cfg, monkeypatch):
    calls = []
    async def send(tx): calls.append(1); raise TimeoutError
    renter, r, _ = await live_rental(make_user, make_listing, cfg, monkeypatch, FakeApi(2 * 10**9), send)
    await worker.run_marketapp()
    assert len(calls) == 1 and (await renter("GET", f"/rentals/{r}"))["status"] == "needs_review"
    adm = await make_user(role="manager")
    await adm("POST", f"/admin/orders/rentals/{r}", json={"action": "refund", "reason": "Gift kelmadi"})
    assert await renter.balance() == 10**6
    await adm("POST", f"/admin/orders/rentals/{r}", 409, json={"action": "refund", "reason": "yana"})


async def test_shop_and_leaderboard(make_user, make_listing):
    u = await make_user(10**6)
    p = {"product": "stars", "quantity": 100, "recipient": "@durov", "expected_total": 23_000, "idempotency_key": "shop-key-1"}
    await u("POST", "/shop/orders", 400, json={**p, "recipient": "a b"})
    await u("POST", "/shop/orders", 409, json={**p, "expected_total": 1})
    await u("POST", "/shop/orders", 201, json=p)
    await worker.run_simulated()
    assert (await u("GET", "/shop/orders"))[0]["status"] == "completed" and await u.balance() == 977_000
    for b in ("buyers", "sellers", "renters", "active"):
        for period in ("week", "all"):
            await u("GET", f"/leaderboard?board={b}&period={period}")
    assert (await u("GET", "/leaderboard?board=active"))["me"]["value"] == 1


async def test_market_queries(make_user, make_listing):
    u = await make_user()
    x = await make_listing(await make_user(), sale=77_000_000)
    g = (await u("GET", f"/listings/{x}"))["gift"]
    for q in (f"{g['name']} #{g['number']}", str(g["number"]), g["name"]):
        assert x in [i["id"] for i in (await u("GET", "/listings", params={"q": q}))["items"]], q
    assert (await u("GET", "/listings", params={"q": "%_\\' OR 1=1--"}))["total"] == 0
    prices = [i["sale_price"] for i in (await u("GET", "/listings?mode=sale&sort=price_desc"))["items"]]
    assert prices == sorted(prices, reverse=True) and prices[0] == 77_000_000
    await u("PUT", f"/favorites/{g['id']}"); await u("PUT", f"/favorites/{g['id']}")
    assert (await u("GET", "/listings?favorites=true"))["total"] == 1
    await u("DELETE", f"/favorites/{g['id']}")
    assert (await u("GET", "/me"))["stats"]["favorites"] == 0


async def test_real_feed_in_test_mode(make_user, make_listing, cfg, monkeypatch):
    """Token yetarli: haqiqiy e'lonlar keladi, demo e'lonlar yashirinadi, ijara soxta va TON yuborilmaydi."""
    from backend.app.config import get_settings
    from backend.app.models import User
    from backend.app.services import sync
    async def never(tx): raise AssertionError("test rejimida TON yuborilmasin")
    class Feed:
        async def gift_collections(self): return [{"name": "Zz Feeds", "address": "EQcol"}]
        async def rentable(self, n):
            yield [{"nft_address": "EQnft1", "nft_name": "Zz Feed #12963", "price_per_day": str(10**9), "min_duration": 86400,
                    "max_duration": 86400 * 5, "is_sellable_during_rent": False, "attributes": [{"trait_type": "Model", "value": "Box"}]}]
        async def on_sale(self, n):
            yield [{"address": "EQnft2", "name": "Zz Feed #7", "collection_address": "EQcol", "min_bid": str(5 * 10**9), "currency": "TON", "attributes": []}]
    assert not get_settings().market_feed
    cfg(marketapp_token="t")
    assert get_settings().market_feed
    monkeypatch.setattr(marketapp, "client", lambda: Feed())
    monkeypatch.setattr(ton, "send", never)
    seller, renter = await make_user(), await make_user(10**7)
    demo, own = await make_listing(seller), await make_listing(await make_user())
    async with Session() as db, db.begin():
        (await db.get(User, seller.id)).is_demo = True
    async with Session() as db, db.begin():
        assert await sync.sync_marketapp(db) == 2
    async with Session() as db:
        lid = lambda v: v if isinstance(v, int) else v["id"] if isinstance(v, dict) else v.id
        assert (await db.get(Listing, lid(demo))).status == "removed" and (await db.get(Listing, lid(own))).status == "active"
    x = (await renter("GET", "/listings?mode=rent&q=Zz Feed"))["items"][0]
    assert x["source"] == "marketapp" and x["gift"]["model"] == "Box" and x["max_days"] == 5
    r = await renter("POST", "/rentals", 201, json={"listing_id": x["id"], "days": 1, "expected_total": x["rent_price"], "idempotency_key": "feed-rent-0001"})
    await worker.run_marketapp(); await worker.run_simulated()
    assert (await renter("GET", f"/rentals/{r['id']}"))["status"] == "active"
    assert (await renter("GET", "/listings?mode=rent&busy=true&q=Zz Feed"))["total"] == 1
    assert [c["count"] for c in await renter("GET", "/collections?mode=rent&busy=true") if c["name"].startswith("Zz")] == [1]
