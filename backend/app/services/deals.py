"""Ijara, sotuv va do'kon bitimlari. Narx, komissiya va holat faqat shu yerda hisoblanadi.

Pul yo'li: xaridor balansidan yechiladi -> platformada ushlab turiladi -> bitim tugagach sotuvchi/egaga
o'tadi yoki xaridorga qaytadi.
"""
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..errors import AppError, not_found
from ..models import (Collection, Gift, Listing, ListingStatus, Rental, RentalStatus, Sale, SaleStatus, ShopOrder,
                      StarGift, User)
from ..util import pct_of, som, utcnow
from . import telegram
from .ledger import earn, move, notify
from .settings import get_all


async def lock(db: AsyncSession, model, id_: int, what: str):
    row = await db.scalar(select(model).where(model.id == id_).with_for_update(of=model).execution_options(populate_existing=True))
    if row is None:
        raise not_found(what)
    return row


async def serialize_user(db: AsyncSession, user_id: int) -> None:
    """Bitta foydalanuvchining buyurtmalari navbat bilan bajariladi: ikki marta bosish bitta buyurtma beradi."""
    await db.execute(select(func.pg_advisory_xact_lock(7744, user_id)))


def fulfillment_for(source: str) -> str:
    if get_settings().is_test:
        return "simulated"
    return "marketapp" if source == "marketapp" else "manual"


def gift_title(g: Gift) -> str:
    return f"{g.collection.name} #{g.number}"


async def _open_listing(db, listing_id: int, buyer: User) -> Listing:
    listing = await lock(db, Listing, listing_id, "E'lon")
    if listing.status != ListingStatus.active:
        raise AppError("Bu Gift hozir band yoki sotuvdan olingan", 409, "unavailable")
    if listing.seller_id == buyer.id:
        raise AppError("O'zingizning Giftingizni ololmaysiz")
    if listing.source == "marketapp" and not (get_settings().marketapp_enabled or get_settings().is_test):
        raise AppError("Tashqi bozor vaqtincha o'chirilgan", 503)
    return listing


def _check_price(expected: int, actual: int):
    if expected != actual:
        raise AppError(f"Narx yangilandi: {som(actual)}. Qayta tasdiqlang", 409, "price_changed")


# ---------------------------------------------------------------- e'lonlar
async def create_listing(db: AsyncSession, user: User, *, collection_id: int, number: int, model: str | None,
                         sale_price: int | None, rent_price: int | None, min_days: int, max_days: int,
                         description: str, image_url: str | None) -> Listing:
    cfg = await get_all(db)
    check_prices(cfg, sale_price, rent_price, min_days, max_days)
    col = await db.get(Collection, collection_id)
    if not col or not col.is_active:
        raise not_found("Kolleksiya")
    slug = f"{col.slug}-{number}"
    attrs: dict = {"model": model}
    if not get_settings().is_test:
        mine = next((g for g in await telegram.owned_gifts(user.telegram_id) if g["slug"] == slug), None)
        if not mine:
            raise AppError("Bu Gift profilingizda topilmadi. Gift sizga tegishli va profilda ko'rinadigan bo'lsin", 422, "not_owner")
        attrs = {k: mine[k] for k in ("model", "backdrop", "symbol")}
    gift = await db.scalar(select(Gift).where(Gift.collection_id == col.id, Gift.number == number).with_for_update(of=Gift))
    if gift is None:
        gift = Gift(collection_id=col.id, number=number)
        db.add(gift)
    elif get_settings().is_test and gift.owner_id not in (None, user.id):
        raise AppError("Bu Gift boshqa foydalanuvchiga tegishli", 422, "not_owner")
    for k, v in attrs.items():
        if v:
            setattr(gift, k, v)
    gift.owner_id, gift.ownership_verified_at = user.id, utcnow()
    if image_url:
        gift.image_url = image_url
    await db.flush()
    busy = await db.scalar(select(Listing).where(Listing.gift_id == gift.id, Listing.status.in_(
        [ListingStatus.pending, ListingStatus.active, ListingStatus.reserved, ListingStatus.rented])))
    if busy:
        if busy.seller_id == user.id or busy.status != ListingStatus.active:
            raise AppError("Bu Gift allaqachon e'londa turibdi", 409)
        busy.status = ListingStatus.removed   # Gift egasi almashgan, eski e'lon endi haqiqiy emas
        await db.flush()
    listing = Listing(gift_id=gift.id, seller_id=user.id, sale_price=sale_price, rent_price=rent_price, min_days=min_days,
                      max_days=max_days, description=description,
                      status=ListingStatus.pending if cfg["listing_approval"] else ListingStatus.active)
    db.add(listing)
    await db.flush()
    return await lock(db, Listing, listing.id, "E'lon")


def check_prices(cfg: dict, sale: int | None, rent: int | None, min_days: int = 1, max_days: int = 1) -> None:
    if not sale and not rent:
        raise AppError("Sotuv yoki ijara narxini kiriting")
    if sale and sale < cfg["min_sale_price"]:
        raise AppError(f"Sotuv narxi kamida {som(cfg['min_sale_price'])} bo'lsin")
    if rent and rent < cfg["min_rent_price"]:
        raise AppError(f"Ijara narxi kuniga kamida {som(cfg['min_rent_price'])} bo'lsin")
    if rent and not 1 <= min_days <= max_days <= cfg["max_rent_days"]:
        raise AppError(f"Ijara muddati 1 dan {cfg['max_rent_days']} kungacha bo'lsin")


# ---------------------------------------------------------------- ijara
async def create_rental(db: AsyncSession, renter: User, listing_id: int, days: int, expected_total: int, key: str) -> Rental:
    await serialize_user(db, renter.id)
    old = await db.scalar(select(Rental).where(Rental.renter_id == renter.id, Rental.idempotency_key == key))
    if old:
        return old
    listing = await _open_listing(db, listing_id, renter)
    if not listing.rent_price:
        raise AppError("Bu Gift ijaraga berilmaydi")
    if not listing.min_days <= days <= listing.max_days:
        raise AppError(f"Muddat {listing.min_days} dan {listing.max_days} kungacha bo'lsin")
    cfg = await get_all(db)
    total = listing.rent_price * days
    _check_price(expected_total, total)
    if listing.source == "marketapp":
        cost = min(total, provider_cost_uzs(listing.provider_rent_nano, cfg) * days)
        pct, commission = cfg["provider_markup_pct"], total - cost
    else:
        pct = cfg["rental_commission_pct"]
        commission = pct_of(total, pct)
    r = Rental(listing_id=listing.id, renter_id=renter.id, owner_id=listing.seller_id, days=days,
               daily_price=listing.rent_price, total=total, commission_pct=pct, commission=commission,
               owner_amount=total - commission, fulfillment=fulfillment_for(listing.source), idempotency_key=key)
    db.add(r)
    await db.flush()
    await move(db, renter.id, -total, "rental_payment", "rental", r.id, f"Ijara: {gift_title(listing.gift)}, {days} kun")
    listing.status = ListingStatus.rented
    title = gift_title(listing.gift)
    notify(db, renter.id, "rental_new", f"Ijara buyurtmasi qabul qilindi: {title}", f"{days} kun, {som(total)}. Gift tayyorlanmoqda.")
    notify(db, listing.seller_id, "rental_new", f"Giftingiz ijaraga olindi: {title}",
           f"{days} kun. Ijara tugagach sizga {som(total - commission)} o'tadi.")
    return await lock(db, Rental, r.id, "Ijara")


async def activate_rental(db: AsyncSession, r: Rental, ends_at: datetime | None = None) -> None:
    if r.status not in (RentalStatus.processing, RentalStatus.needs_review):
        raise AppError("Ijarani bu holatda boshlab bo'lmaydi", 409)
    r.status, r.starts_at = RentalStatus.active, utcnow()
    r.ends_at = ends_at or r.starts_at + timedelta(days=r.days)
    if r.fulfillment == "simulated":
        r.display_status = "shown"
    notify(db, r.renter_id, "rental_active", f"Ijara boshlandi: {gift_title(r.listing.gift)}", f"{r.days} kun davomida sizda.")


async def complete_rental(db: AsyncSession, r: Rental) -> None:
    if r.status not in (RentalStatus.active, RentalStatus.returning, RentalStatus.needs_review) or not r.starts_at:
        raise AppError("Bu ijarani yakunlab bo'lmaydi", 409)
    r.status, r.finished_at = RentalStatus.completed, utcnow()
    earn(db, "rental", r.id, r.total, r.commission_pct, r.commission)
    title = gift_title(r.listing.gift)
    if r.owner_id:
        await move(db, r.owner_id, r.owner_amount, "rental_income", "rental", r.id, f"Ijara daromadi: {title}")
        notify(db, r.owner_id, "rental_income", f"Ijara tugadi: {title}", f"Balansingizga {som(r.owner_amount)} qo'shildi.")
    notify(db, r.renter_id, "rental_done", f"Ijara muddati tugadi: {title}", "Gift egasiga qaytarildi.")
    await _release(db, r.listing_id)


async def refund_rental(db: AsyncSession, r: Rental, reason: str) -> None:
    if r.status not in (RentalStatus.processing, RentalStatus.needs_review, RentalStatus.active, RentalStatus.returning):
        raise AppError("Bu ijara uchun pul qaytarib bo'lmaydi", 409)
    r.status, r.finished_at, r.note = RentalStatus.refunded, utcnow(), reason
    await move(db, r.renter_id, r.total, "rental_refund", "rental", r.id, reason)
    notify(db, r.renter_id, "refund", f"Pul qaytarildi: {gift_title(r.listing.gift)}", f"{som(r.total)} balansingizda. {reason}")
    notify(db, r.owner_id, "refund", f"Ijara bekor qilindi: {gift_title(r.listing.gift)}", reason)
    await _release(db, r.listing_id)


async def _release(db: AsyncSession, listing_id: int) -> None:
    """Gift bo'shadi. Tashqi bozor e'lonini keyingi sinxronizatsiya o'zi qayta ochadi."""
    listing = await lock(db, Listing, listing_id, "E'lon")
    listing.status = ListingStatus.active if listing.source == "user" or get_settings().is_test else ListingStatus.removed


# ---------------------------------------------------------------- sotuv
async def create_sale(db: AsyncSession, buyer: User, listing_id: int, expected_total: int, key: str) -> Sale:
    await serialize_user(db, buyer.id)
    old = await db.scalar(select(Sale).where(Sale.buyer_id == buyer.id, Sale.idempotency_key == key))
    if old:
        return old
    listing = await _open_listing(db, listing_id, buyer)
    if not listing.sale_price:
        raise AppError("Bu Gift sotilmaydi, faqat ijaraga beriladi")
    _check_price(expected_total, listing.sale_price)
    cfg, price = await get_all(db), listing.sale_price
    if listing.source == "marketapp":
        cost = min(price, provider_cost_uzs(listing.provider_sale_nano, cfg))
        pct, commission = cfg["provider_markup_pct"], price - cost
    else:
        pct = round(cfg["sale_commission_pct"] + cfg["seller_commission_pct"], 2)
        commission = pct_of(price, pct)
    how = fulfillment_for(listing.source)
    s = Sale(listing_id=listing.id, buyer_id=buyer.id, seller_id=listing.seller_id, price=price, commission_pct=pct,
             commission=commission, seller_amount=price - commission, fulfillment=how, idempotency_key=key,
             status=SaleStatus.awaiting_transfer if how == "manual" else SaleStatus.processing,
             deadline_at=utcnow() + timedelta(hours=cfg["transfer_hours"]))
    db.add(s)
    await db.flush()
    title = gift_title(listing.gift)
    await move(db, buyer.id, -price, "purchase", "sale", s.id, f"Xarid: {title}")
    listing.status = ListingStatus.reserved
    notify(db, buyer.id, "sale_new", f"To'lov qabul qilindi: {title}", f"{som(price)} Gift sizga o'tguncha platformada saqlanadi.")
    who = f"@{buyer.username}" if buyer.username else f"ID {buyer.telegram_id}"
    notify(db, listing.seller_id, "sale_new", f"Giftingiz sotildi: {title}",
           f"Giftni {who} ga {cfg['transfer_hours']} soat ichida o'tkazing. Tekshirilgach {som(price - commission)} olasiz.")
    return await lock(db, Sale, s.id, "Sotuv")


async def complete_sale(db: AsyncSession, s: Sale) -> None:
    if s.status in (SaleStatus.completed, SaleStatus.refunded):
        raise AppError("Bu sotuv allaqachon yakunlangan", 409)
    s.status, s.finished_at = SaleStatus.completed, utcnow()
    earn(db, "sale", s.id, s.price, s.commission_pct, s.commission)
    listing = await lock(db, Listing, s.listing_id, "E'lon")
    listing.status = ListingStatus.sold
    gift = await lock(db, Gift, listing.gift_id, "Gift")
    gift.owner_id, gift.ownership_verified_at = s.buyer_id, utcnow()
    title = gift_title(gift)
    if s.seller_id:
        await move(db, s.seller_id, s.seller_amount, "sale_income", "sale", s.id, f"Sotuv: {title}")
        notify(db, s.seller_id, "sale_done", f"Sotuv yakunlandi: {title}", f"Balansingizga {som(s.seller_amount)} qo'shildi.")
    notify(db, s.buyer_id, "sale_done", f"Xarid yakunlandi: {title}", "Gift endi butunlay sizniki.")


async def refund_sale(db: AsyncSession, s: Sale, reason: str, relist: bool = True) -> None:
    if s.status in (SaleStatus.completed, SaleStatus.refunded):
        raise AppError("Bu sotuv allaqachon yakunlangan", 409)
    s.status, s.finished_at, s.note = SaleStatus.refunded, utcnow(), reason
    await move(db, s.buyer_id, s.price, "purchase_refund", "sale", s.id, reason)
    title = gift_title(s.listing.gift)
    notify(db, s.buyer_id, "refund", f"Pul qaytarildi: {title}", f"{som(s.price)} balansingizda. {reason}")
    notify(db, s.seller_id, "refund", f"Sotuv bekor qilindi: {title}", reason)
    if relist:
        await _release(db, s.listing_id)
    else:
        (await lock(db, Listing, s.listing_id, "E'lon")).status = ListingStatus.removed


async def verify_transfer(db: AsyncSession, s: Sale) -> bool:
    """Gift xaridorga o'tganini Telegramdan tekshiradi va o'tgan bo'lsa pulni sotuvchiga beradi."""
    if s.fulfillment != "manual" or s.status not in (SaleStatus.awaiting_transfer, SaleStatus.disputed):
        return False
    if await telegram.owns(s.buyer.telegram_id, s.listing.gift.slug):
        await complete_sale(db, s)
        return True
    return False


# ---------------------------------------------------------------- do'kon
def shop_price(cfg: dict, product: str, quantity: int, gift: StarGift | None) -> int:
    if product == "stars":
        if not 50 <= quantity <= 100_000:
            raise AppError("Stars soni 50 dan 100 000 gacha bo'lsin")
        return cfg["star_price"] * quantity
    if product == "premium":
        if quantity not in (3, 6, 12):
            raise AppError("Premium muddati 3, 6 yoki 12 oy bo'ladi")
        return cfg[f"premium_{quantity}_price"]
    if not gift or not gift.is_active or gift.remaining == 0:
        raise AppError("Bu Gift tugagan", 409)
    return cfg["star_price"] * gift.star_count


async def create_shop_order(db: AsyncSession, user: User, product: str, quantity: int, star_gift_id: int | None,
                            recipient: str, expected_total: int, key: str) -> ShopOrder:
    await serialize_user(db, user.id)
    old = await db.scalar(select(ShopOrder).where(ShopOrder.user_id == user.id, ShopOrder.idempotency_key == key))
    if old:
        return old
    cfg = await get_all(db)
    if not cfg["shop_enabled"]:
        raise AppError("Do'kon vaqtincha yopiq", 503)
    gift = await db.get(StarGift, star_gift_id) if product == "gift" and star_gift_id else None
    price = shop_price(cfg, product, quantity, gift)
    _check_price(expected_total, price)
    if product == "gift":
        recipient, quantity = str(user.telegram_id), 1   # Bot API username bo'yicha yubora olmaydi
    s = get_settings()
    how = "simulated" if s.is_test else "bot" if product == "gift" else "marketapp" if s.marketapp_enabled else "manual"
    o = ShopOrder(user_id=user.id, product=product, quantity=quantity, star_gift_id=gift.id if gift else None,
                  recipient=recipient, price=price, fulfillment=how, idempotency_key=key)
    db.add(o)
    await db.flush()
    await move(db, user.id, -price, "shop_payment", "shop", o.id, shop_title(o, gift))
    return await lock(db, ShopOrder, o.id, "Buyurtma")


def shop_title(o: ShopOrder, gift: StarGift | None = None) -> str:
    if o.product == "stars":
        return f"{o.quantity} Stars"
    if o.product == "premium":
        return f"Telegram Premium, {o.quantity} oy"
    g = gift or o.star_gift
    return f"Telegram Gift {g.emoji if g else ''}".strip()


async def complete_shop(db: AsyncSession, o: ShopOrder) -> None:
    if o.status not in ("processing", "needs_review"):
        raise AppError("Buyurtma allaqachon yakunlangan", 409)
    o.status, o.finished_at = "completed", utcnow()
    notify(db, o.user_id, "shop_done", f"Yetkazildi: {shop_title(o)}")


async def refund_shop(db: AsyncSession, o: ShopOrder, reason: str) -> None:
    if o.status not in ("processing", "needs_review"):
        raise AppError("Buyurtma allaqachon yakunlangan", 409)
    o.status, o.finished_at, o.note = "refunded", utcnow(), reason
    await move(db, o.user_id, o.price, "shop_refund", "shop", o.id, reason)
    notify(db, o.user_id, "refund", f"Pul qaytarildi: {shop_title(o)}", f"{som(o.price)} balansingizda. {reason}")


def provider_cost_uzs(nano, cfg: dict) -> int:
    """TON narxini so'mga o'tkazadi (yuqoriga yaxlitlanadi)."""
    return -(-int(nano or 0) * cfg["ton_rate"] // 10**9)


def provider_price_uzs(nano, cfg: dict) -> int:
    cost = provider_cost_uzs(nano, cfg)
    return max(1, -(-(cost + pct_of(cost, cfg["provider_markup_pct"])) // 100) * 100)
