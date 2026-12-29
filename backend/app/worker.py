"""Fon ishlari: bitimlarni bajarish, muddatlar, eslatmalar, xabarnomalar.

python -m backend.app.worker     (bir vaqtda faqat bitta nusxa ishlaydi: Postgres advisory lock)
"""
import asyncio
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from .config import get_settings
from .db import Session, engine
from .errors import AppError
from .models import Notification, Payment, Rental, RentalStatus, Sale, SaleStatus, ShopOrder, User
from .services import deals, marketapp, sync, telegram, ton
from .services.ledger import audit, notify
from .services.settings import get_all
from .util import utcnow

log = logging.getLogger("worker")
SENDING = "sending"
GAS_NANO = 500_000_000   # kontrakt gazi uchun ruxsat etilgan qo'shimcha


async def _ids(model, *where, limit=50) -> list[int]:
    async with Session() as db:
        return list((await db.scalars(select(model.id).where(*where).order_by(model.id).limit(limit))).all())


async def _each(model, what: str, handler, *where) -> None:
    """Har bir yozuv alohida tranzaksiyada: bittasining xatosi boshqalarini to'xtatmaydi."""
    for id_ in await _ids(model, *where):
        try:
            async with Session() as db, db.begin():
                await handler(db, await deals.lock(db, model, id_, what))
        except Exception:
            log.exception("%s #%s bajarilmadi", what, id_)


# ------------------------------------------------ test rejimi
async def run_simulated() -> None:
    if not get_settings().is_test:
        return
    await _each(Rental, "Ijara", deals.activate_rental, Rental.status == "processing", Rental.fulfillment == "simulated")
    await _each(Sale, "Sotuv", deals.complete_sale, Sale.status == "processing", Sale.fulfillment == "simulated")
    await _each(ShopOrder, "Buyurtma", deals.complete_shop, ShopOrder.status == "processing", ShopOrder.fulfillment == "simulated")


# ------------------------------------------------ MarketApp + TON
async def _review(model, id_: int, why: str) -> None:
    async with Session() as db, db.begin():
        row = await deals.lock(db, model, id_, "Yozuv")
        row.status, row.note = "needs_review", why
        audit(db, None, "deal.needs_review", model.__tablename__, id_, {"why": why})


async def pay_provider(model, id_: int, build, max_nano: int, refund) -> None:
    """Blokcheynga pulni ko'pi bilan bir marta yuboradi.

    'sending' belgisi yuborishdan OLDIN saqlanadi. Jarayon o'rtada uzilsa, qayta yuborilmaydi,
    admin tekshiruviga o'tadi: ikki marta to'lashdan ko'ra to'xtash xavfsizroq.
    """
    async def give_back(reason: str):
        async with Session() as db, db.begin():
            await refund(db, await deals.lock(db, model, id_, "Yozuv"), reason)
    try:
        tx = await build()
    except AppError as e:
        log.warning("%s #%s: %s", model.__tablename__, id_, e.message)
        return await give_back("Gift hozir mavjud emas yoki xizmat javob bermadi")
    if marketapp.cost_nano(tx) > max_nano + GAS_NANO:
        return await give_back("Gift narxi o'zgardi")
    async with Session() as db, db.begin():
        row = await deals.lock(db, model, id_, "Yozuv")
        if row.status != "processing" or row.provider_ref:
            return
        row.provider_ref = SENDING
    try:
        ref = await ton.send(tx)
    except Exception as e:
        log.exception("TON yuborish xatosi")
        return await _review(model, id_, f"TON yuborish natijasi noaniq: {type(e).__name__}. Hamyonni tekshiring")
    async with Session() as db, db.begin():
        (await deals.lock(db, model, id_, "Yozuv")).provider_ref = ref


async def run_marketapp() -> None:
    if not get_settings().marketapp_enabled:
        return
    api = marketapp.client()
    for model in (Rental, Sale, ShopOrder):   # oldingi ishga tushishda uzilib qolganlar
        for id_ in await _ids(model, model.status == "processing", model.provider_ref == SENDING):
            await _review(model, id_, "Yuborish o'rtasida uzildi. Hamyonni tekshiring")
    for id_ in await _ids(Rental, Rental.status == "processing", Rental.fulfillment == "marketapp", Rental.provider_ref.is_(None)):
        async with Session() as db:
            r = await db.get(Rental, id_)
        address, nano = r.listing.gift.nft_address, int(r.listing.provider_rent_nano)
        await pay_provider(Rental, id_, lambda: api.rent(address, r.days, nano), nano * r.days, deals.refund_rental)
    for id_ in await _ids(Sale, Sale.status == "processing", Sale.fulfillment == "marketapp", Sale.provider_ref.is_(None)):
        async with Session() as db:
            s = await db.get(Sale, id_)
        address, nano = s.listing.gift.nft_address, int(s.listing.provider_sale_nano)
        await pay_provider(Sale, id_, lambda: api.buy(address, nano), nano, deals.refund_sale)
    for id_ in await _ids(ShopOrder, ShopOrder.status == "processing", ShopOrder.fulfillment == "marketapp", ShopOrder.provider_ref.is_(None)):
        async with Session() as db:
            o = await db.get(ShopOrder, id_)
            rate = (await get_all(db))["ton_rate"]
        build = (lambda: api.buy_stars(o.recipient, o.quantity)) if o.product == "stars" else (lambda: api.buy_premium(o.recipient, o.quantity))
        await pay_provider(ShopOrder, id_, build, o.price * 10**9 // rate, deals.refund_shop)

    # Natijani blokcheyn/API orqali tasdiqlash
    for id_ in await _ids(Rental, Rental.status == "processing", Rental.fulfillment == "marketapp", Rental.provider_ref.not_in([SENDING])):
        async with Session() as db, db.begin():
            r = await deals.lock(db, Rental, id_, "Ijara")
            item = await api.my_rented(r.listing.gift.nft_address)
            if item:
                await deals.activate_rental(db, r, datetime.fromtimestamp(item["end_time"], UTC))
            elif r.created_at < utcnow() - timedelta(minutes=15):
                r.status, r.note = RentalStatus.needs_review, "To'lov yuborildi, lekin ijara 15 daqiqada ko'rinmadi"
    for model in (Sale, ShopOrder):
        for id_ in await _ids(model, model.status == "processing", model.fulfillment == "marketapp", model.provider_ref.not_in([SENDING])):
            await _review(model, id_, "Gift platforma hamyoniga olindi. Xaridorga o'tkazib, yakunlang" if model is Sale
                          else "To'lov yuborildi. Yetib borganini tekshirib, yakunlang")
    # Muddat tugagach ijara kontrakti Giftni o'zi qaytaradi, biz ro'yxatdan chiqqanini tekshiramiz
    for id_ in await _ids(Rental, Rental.status.in_(["active", "returning"]), Rental.fulfillment == "marketapp", Rental.ends_at < utcnow()):
        async with Session() as db, db.begin():
            r = await deals.lock(db, Rental, id_, "Ijara")
            item = await api.my_rented(r.listing.gift.nft_address)
            if item is None or item["end_time"] < utcnow().timestamp():
                await deals.complete_rental(db, r)
            else:
                r.status = RentalStatus.returning


async def run_bot_gifts() -> None:
    for id_ in await _ids(ShopOrder, ShopOrder.status == "processing", ShopOrder.fulfillment == "bot"):
        async with Session() as db, db.begin():
            o = await deals.lock(db, ShopOrder, id_, "Buyurtma")
            gift_id, to, unclear = o.star_gift.telegram_gift_id, int(o.recipient), o.provider_ref == SENDING
            o.provider_ref = SENDING
        if unclear:
            await _review(ShopOrder, id_, "Gift yuborish o'rtasida uzildi")
            continue
        try:
            await telegram.send_star_gift(gift_id, to)
        except (telegram.TelegramBadRequest, telegram.TelegramForbiddenError) as e:
            log.warning("Gift yuborilmadi: %s", e)
            async with Session() as db, db.begin():
                await deals.refund_shop(db, await deals.lock(db, ShopOrder, id_, "Buyurtma"), "Telegram Giftni yubora olmadi")
        except Exception as e:
            await _review(ShopOrder, id_, f"Gift yuborish natijasi noaniq: {type(e).__name__}")
        else:
            async with Session() as db, db.begin():
                await deals.complete_shop(db, await deals.lock(db, ShopOrder, id_, "Buyurtma"))


# ------------------------------------------------ muddatlar
async def _expire_manual(db, r: Rental) -> None:
    r.status = RentalStatus.returning
    notify(db, r.renter_id, "rental_expired", f"Ijara muddati tugadi: {deals.gift_title(r.listing.gift)}", "Giftni egasiga qaytaring.")


async def _remind(db, r: Rental) -> None:
    r.reminder_sent = True
    notify(db, r.renter_id, "rental_reminder", f"Ijara tugashiga oz qoldi: {deals.gift_title(r.listing.gift)}",
           f"Muddat {r.ends_at.astimezone(deals_tz()):%d.%m %H:%M} da tugaydi.")


def deals_tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo("Asia/Tashkent")


async def _check_sale(db, s: Sale) -> None:
    try:
        if await deals.verify_transfer(db, s):
            return
    except AppError as e:
        log.info("Sotuv #%s tekshirilmadi: %s", s.id, e.message)
        if s.deadline_at < utcnow():
            s.status, s.note = SaleStatus.disputed, "Gift o'tganini tekshirib bo'lmadi"
        return
    if s.deadline_at < utcnow() and s.status == SaleStatus.awaiting_transfer:
        if s.seller_marked_sent:
            s.status, s.note = SaleStatus.disputed, "Sotuvchi yubordim degan, lekin Gift xaridorda ko'rinmadi"
        else:
            await deals.refund_sale(db, s, "Sotuvchi Giftni o'z vaqtida o'tkazmadi", relist=False)


async def run_deadlines() -> None:
    await _each(Rental, "Ijara", deals.complete_rental, Rental.status == "active", Rental.fulfillment == "simulated", Rental.ends_at < utcnow())
    await _each(Rental, "Ijara", _expire_manual, Rental.status == "active", Rental.fulfillment == "manual", Rental.ends_at < utcnow())
    async with Session() as db:
        hours = (await get_all(db))["reminder_hours"]
    await _each(Rental, "Ijara", _remind, Rental.status == "active", Rental.reminder_sent.is_(False),
                Rental.ends_at < utcnow() + timedelta(hours=hours), Rental.ends_at > utcnow())
    async def drop(db, p):
        p.status = "cancelled"
    await _each(Payment, "To'lov", drop, Payment.status == "created", Payment.created_at < utcnow() - timedelta(days=1))


async def run_sale_checks() -> None:
    await _each(Sale, "Sotuv", _check_sale, Sale.status == "awaiting_transfer", Sale.fulfillment == "manual")


async def run_notifications() -> None:
    bot = telegram.get_bot()
    for id_ in await _ids(Notification, Notification.delivery == "queued", limit=100):
        async with Session() as db, db.begin():
            n = await deals.lock(db, Notification, id_, "Xabar")
            user = await db.get(User, n.user_id)
            if not bot or user.is_demo:
                n.delivery = "skipped"
                continue
            try:
                n.delivery = await telegram.send_message(user.telegram_id, f"{n.title}\n\n{n.body}".strip())
            except Exception:
                n.attempts += 1
                n.delivery = "failed" if n.attempts >= 5 else "queued"
                log.warning("Xabar #%s yuborilmadi (%s-urinish)", id_, n.attempts)
        await asyncio.sleep(0.05)   # Telegram limiti: soniyasiga ~30 xabar


async def run_sync() -> None:
    if get_settings().marketapp_enabled:
        async with Session() as db, db.begin():
            await sync.sync_marketapp(db)


async def run_star_sync() -> None:
    if telegram.get_bot() and not get_settings().is_test:
        async with Session() as db, db.begin():
            await sync.sync_star_gifts(db)


async def _loop(job, every: float) -> None:
    while True:
        try:
            await job()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("%s xatosi", job.__name__)
        await asyncio.sleep(every)


async def main() -> None:
    async with engine.connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        while not await conn.scalar(text("SELECT pg_try_advisory_lock(774411)")):
            log.info("Boshqa worker ishlayapti, kutilmoqda")
            await asyncio.sleep(10)
        log.info("Worker ishga tushdi")
        async with asyncio.TaskGroup() as tg:
            for job, every in [(run_simulated, 2), (run_marketapp, 10), (run_bot_gifts, 5), (run_deadlines, 10),
                               (run_sale_checks, 120), (run_notifications, 3), (run_sync, 300), (run_star_sync, 600)]:
                tg.create_task(_loop(job, every))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    asyncio.run(main())
