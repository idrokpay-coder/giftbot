from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from ..auth.deps import DB, CurrentUser
from ..auth.ratelimit import limit
from ..config import get_settings
from ..errors import AppError, not_found
from ..models import Listing, Rating, Rental, Sale, ShopOrder, StarGift
from ..services import deals, marketapp
from ..services.settings import get_all
from . import serialize as S

router = APIRouter(tags=["deals"], dependencies=[Depends(limit("deals", 120, 60))])
Key = Field(min_length=8, max_length=64)


class RentalIn(BaseModel):
    listing_id: int
    days: int = Field(ge=1, le=365)
    expected_total: int
    idempotency_key: str = Key


class SaleIn(BaseModel):
    listing_id: int
    expected_total: int
    idempotency_key: str = Key


class ShopIn(BaseModel):
    product: Literal["stars", "premium", "gift"]
    quantity: int = Field(1, ge=1, le=100_000)
    star_gift_id: int | None = None
    recipient: str = Field("", max_length=33)
    expected_total: int
    idempotency_key: str = Key


class RatingIn(BaseModel):
    ref_type: Literal["rental", "sale"]
    ref_id: int
    score: int = Field(ge=1, le=5)
    comment: str = Field("", max_length=300)


# ------------------------------ ijara
@router.post("/rentals", status_code=201)
async def rent(body: RentalIn, db: DB, user: CurrentUser):
    return S.rental(await deals.create_rental(db, user, body.listing_id, body.days, body.expected_total, body.idempotency_key), user.id)


@router.get("/rentals")
async def rentals(db: DB, user: CurrentUser, role: Literal["renter", "owner"] = "renter"):
    col = Rental.renter_id if role == "renter" else Rental.owner_id
    rows = (await db.scalars(select(Rental).where(col == user.id).order_by(Rental.id.desc()).limit(100))).all()
    return [S.rental(r, user.id) for r in rows]


async def _my_rental(db, user, id_) -> Rental:
    r = await deals.lock(db, Rental, id_, "Ijara")
    if user.id not in (r.renter_id, r.owner_id):
        raise not_found("Ijara")
    return r


@router.get("/rentals/{id}")
async def rental(id: int, db: DB, user: CurrentUser):
    return S.rental(await _my_rental(db, user, id), user.id)


@router.post("/rentals/{id}/display")
async def display(id: int, db: DB, user: CurrentUser):
    """Ijaradagi Giftni mijozning Telegram profilida ko'rsatadi. Telegram ulanmagan bo'lsa, tasdiqlash havolasini beradi."""
    r = await _my_rental(db, user, id)
    if r.renter_id != user.id or r.status != "active":
        raise AppError("Faqat faol ijaradagi Giftni profilga qo'yish mumkin", 409)
    if r.fulfillment == "simulated":
        r.display_status = "shown"
        return {"status": "shown", "simulated": True}
    if r.fulfillment != "marketapp":
        raise AppError("Bu ijarada Giftni operator topshiradi", 409)
    api, customer = marketapp.client(), f"u{user.id}"
    conn = await api.tg_connect(customer)
    if conn["status"] not in ("ready", "confirmed"):
        return {"status": "connect", "link": conn.get("link")}
    await api.tg_display(r.listing.gift.nft_address, customer)
    r.display_status = "shown"
    return {"status": "shown"}


@router.get("/telegram-connection")
async def tg_connection(user: CurrentUser):
    return {"status": (await marketapp.client().tg_status(f"u{user.id}"))["status"]}


# ------------------------------ sotuv
@router.post("/sales", status_code=201)
async def buy(body: SaleIn, db: DB, user: CurrentUser):
    return S.sale(await deals.create_sale(db, user, body.listing_id, body.expected_total, body.idempotency_key), user.id)


@router.get("/sales")
async def sales(db: DB, user: CurrentUser, role: Literal["buyer", "seller"] = "buyer"):
    col = Sale.buyer_id if role == "buyer" else Sale.seller_id
    rows = (await db.scalars(select(Sale).where(col == user.id).order_by(Sale.id.desc()).limit(100))).all()
    return [S.sale(x, user.id) for x in rows]


async def _my_sale(db, user, id_) -> Sale:
    s = await deals.lock(db, Sale, id_, "Sotuv")
    if user.id not in (s.buyer_id, s.seller_id):
        raise not_found("Sotuv")
    return s


@router.get("/sales/{id}")
async def sale(id: int, db: DB, user: CurrentUser):
    return S.sale(await _my_sale(db, user, id), user.id)


@router.post("/sales/{id}/sent")
async def marked_sent(id: int, db: DB, user: CurrentUser):
    """Sotuvchi: "Giftni o'tkazdim". Pul faqat Telegram tekshiruvi yoki xaridor tasdig'idan keyin o'tadi."""
    s = await _my_sale(db, user, id)
    if s.seller_id != user.id or s.status != "awaiting_transfer":
        raise AppError("Bu amal hozir mumkin emas", 409)
    s.seller_marked_sent = True
    try:
        await deals.verify_transfer(db, s)
    except AppError:
        pass
    return S.sale(s, user.id)


@router.post("/sales/{id}/received")
async def received(id: int, db: DB, user: CurrentUser):
    s = await _my_sale(db, user, id)
    if s.buyer_id != user.id or s.status not in ("awaiting_transfer", "disputed"):
        raise AppError("Bu amal hozir mumkin emas", 409)
    await deals.complete_sale(db, s)
    return S.sale(s, user.id)


@router.post("/sales/{id}/dispute")
async def dispute(id: int, db: DB, user: CurrentUser):
    s = await _my_sale(db, user, id)
    if s.status != "awaiting_transfer":
        raise AppError("Bu amal hozir mumkin emas", 409)
    s.status, s.note = "disputed", f"Nizoni {'xaridor' if s.buyer_id == user.id else 'sotuvchi'} ochdi"
    return S.sale(s, user.id)


@router.post("/ratings", status_code=201)
async def rate(body: RatingIn, db: DB, user: CurrentUser):
    deal = await (_my_rental if body.ref_type == "rental" else _my_sale)(db, user, body.ref_id)
    a, b = (deal.renter_id, deal.owner_id) if body.ref_type == "rental" else (deal.buyer_id, deal.seller_id)
    target = b if user.id == a else a
    if deal.status != "completed" or not target:
        raise AppError("Faqat yakunlangan bitimni baholash mumkin", 409)
    if await db.scalar(select(Rating.id).where(Rating.author_id == user.id, Rating.ref_type == body.ref_type, Rating.ref_id == body.ref_id)):
        raise AppError("Siz allaqachon baho bergansiz", 409)
    db.add(Rating(author_id=user.id, target_id=target, **body.model_dump()))
    return {"ok": True}


# ------------------------------ do'kon
@router.get("/shop")
async def shop(db: DB):
    cfg = await get_all(db)
    gifts = (await db.scalars(select(StarGift).where(StarGift.is_active, or_(StarGift.remaining.is_(None), StarGift.remaining > 0))
                              .order_by(StarGift.star_count))).all()
    return {"enabled": cfg["shop_enabled"], "star_price": cfg["star_price"], "stars": [50, 100, 250, 500, 1000, 2500],
            "premium": {m: cfg[f"premium_{m}_price"] for m in (3, 6, 12)}, "simulated": get_settings().is_test,
            "gifts": [{"id": g.id, "emoji": g.emoji, "stars": g.star_count, "price": g.star_count * cfg["star_price"], "remaining": g.remaining} for g in gifts]}


@router.post("/shop/orders", status_code=201)
async def shop_order(body: ShopIn, db: DB, user: CurrentUser):
    import re
    to = body.recipient.strip().lstrip("@")
    if body.product != "gift" and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,31}", to):
        raise AppError("Qabul qiluvchining Telegram username'ini to'g'ri kiriting")
    return S.shop_order(await deals.create_shop_order(db, user, body.product, body.quantity, body.star_gift_id, to,
                                                      body.expected_total, body.idempotency_key))


@router.get("/shop/orders")
async def shop_orders(db: DB, user: CurrentUser):
    return [S.shop_order(o) for o in (await db.scalars(select(ShopOrder).where(ShopOrder.user_id == user.id).order_by(ShopOrder.id.desc()).limit(50))).all()]
