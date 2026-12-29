"""Boshlang'ich ma'lumotlar.   python -m backend.seed.load

Kolleksiyalar ikkala rejimda ham yuklanadi. Demo foydalanuvchi, e'lon va bitimlar FAQAT test rejimida.
Demo narxlar Fragment'dagi haqiqiy e'lon narxidan (TON) hisoblangan.
"""
import asyncio
import json
import random
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from ..app.config import get_settings
from ..app.db import Session, engine
from ..app.models import Admin, Collection, Commission, Favorite, Gift, Listing, Rental, Sale, StarGift, Transaction, User
from ..app.services import deals
from ..app.services.ledger import move
from ..app.services.settings import get_all
from ..app.util import utcnow

CATALOG = json.loads((Path(__file__).parent / "catalog.json").read_text(encoding="utf8"))
DEMO = [(1001, "Demo xaridor", None), (1002, "Demo admin", "owner"), (1003, "Aziza", None), (1004, "Jasur", None),
        (1005, "Malika", None), (1006, "Bekzod", None), (1007, "Dilnoza", None), (1008, "Sardor", None)]
STAR_GIFTS = [("💝", 15), ("🧸", 15), ("🎁", 25), ("🌹", 25), ("🎂", 50), ("💐", 50), ("🚀", 50), ("🍾", 50), ("🏆", 100), ("💍", 100), ("💎", 100)]


async def main():
    async with Session() as db, db.begin():
        if not get_settings().is_test and await db.scalar(select(User.id).where(User.is_demo).limit(1)):
            raise SystemExit("Bu test bazasi: undagi soxta balanslar haqiqiy pulga aylanib qoladi. Production uchun yangi, bo'sh baza oching")
        for c in CATALOG:
            await db.execute(insert(Collection).values(slug=c["slug"], name=c["name"], is_active=True).on_conflict_do_nothing())
        print(len(CATALOG), "kolleksiya yuklandi")
        if get_settings().is_test and not await db.scalar(select(func.count()).select_from(User).where(User.is_demo)):
            await demo(db)
            print("Demo ma'lumotlar yuklandi")
    await engine.dispose()


async def demo(db):
    rnd, cfg = random.Random(11), await get_all(db)
    users = []
    for tg, name, role in DEMO:
        u = User(telegram_id=tg, first_name=name, username=f"demo_{tg}", is_demo=True, balance=0)
        db.add(u)
        await db.flush()
        if role:
            db.add(Admin(user_id=u.id, role=role))
        users.append(u)
    for i, u in enumerate(users):
        await move(db, u.id, 5_000_000 if i < 2 else 60_000_000, "adjustment", "demo", u.id, "Demo balans")
    for i, (emoji, stars) in enumerate(STAR_GIFTS):
        db.add(StarGift(telegram_gift_id=f"demo-{i}", emoji=emoji, star_count=stars))
    cols = {c.slug: c for c in (await db.scalars(select(Collection))).all()}
    sellers, listings, spare = users[2:], [], 0
    for c in CATALOG:
        for rank, g in enumerate(c["gifts"]):
            has_attrs = "model" in g
            keep = rank == 2 or (not has_attrs and rank == 1)
            owner = users[spare % 2] if keep and spare < 12 else rnd.choice(sellers)
            spare += keep
            gift = Gift(collection_id=cols[c["slug"]].id, number=g["number"], model=g.get("model"), backdrop=g.get("backdrop"),
                        symbol=g.get("symbol"), owner_id=owner.id, ownership_verified_at=utcnow())
            db.add(gift)
            await db.flush()
            if keep:
                continue
            price = max(cfg["min_sale_price"], round(g["ton"] * cfg["ton_rate"] / 1000) * 1000)
            rent = max(cfg["min_rent_price"], round(price * rnd.uniform(.008, .02) / 500) * 500)
            kind = rnd.choice(["both", "both", "sale", "rent"])
            x = Listing(gift_id=gift.id, seller_id=owner.id, status="active", sale_price=price if kind != "rent" else None,
                        rent_price=rent if kind != "sale" else None, max_days=rnd.choice([7, 14, 30]), views=rnd.randint(3, 400),
                        created_at=utcnow() - timedelta(hours=rnd.uniform(1, 500)))
            db.add(x)
            listings.append(x)
    await db.flush()
    rnd.shuffle(listings)
    for x in listings[:6]:
        x.is_featured = True
    for u in users:
        for x in rnd.sample(listings, 5):
            await db.execute(insert(Favorite).values(user_id=u.id, gift_id=x.gift_id).on_conflict_do_nothing())
    # Reyting va grafiklar bo'sh turmasligi uchun yakunlangan demo bitimlar
    done = 0
    for x in listings:
        if done >= 34 or (x.sale_price or 0) > 4_000_000:
            continue
        buyer, when = rnd.choice([u for u in sellers if u.id != x.seller_id]), utcnow() - timedelta(days=rnd.triangular(0.2, 29, 3))
        if x.rent_price and done % 2:
            days = rnd.randint(1, 5)
            r = await deals.create_rental(db, buyer, x.id, days, x.rent_price * days, f"demo-rental-{x.id}")
            await deals.activate_rental(db, r)
            await deals.complete_rental(db, r)
            model, ref, id_ = Rental, "rental", r.id
        elif x.sale_price:
            s = await deals.create_sale(db, buyer, x.id, x.sale_price, f"demo-sale-{x.id}")
            await deals.complete_sale(db, s)
            model, ref, id_ = Sale, "sale", s.id
        else:
            continue
        await db.flush()
        await db.execute(update(model).where(model.id == id_).values(created_at=when, finished_at=when))
        await db.execute(update(Commission).where(Commission.ref_type == ref, Commission.ref_id == id_).values(created_at=when))
        await db.execute(update(Transaction).where(Transaction.ref_type == ref, Transaction.ref_id == id_).values(created_at=when))
        done += 1


if __name__ == "__main__":
    asyncio.run(main())
