import asyncio
import io
import re
import secrets

from fastapi import APIRouter, Depends, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from ..auth.deps import DB, CurrentUser
from ..auth.ratelimit import limit
from ..config import get_settings
from ..errors import AppError, not_found
from ..models import (Admin, Collection, Favorite, Gift, Listing, Notification, Rental, Sale, SupportTicket, Transaction, User, Withdrawal)
from ..services import deals, payments, telegram
from ..services.ledger import move
from ..services.settings import get_all
from ..util import som
from . import serialize as S

router = APIRouter(tags=["me"])
LIVE = ("pending", "active", "reserved", "rented")


class ListingIn(BaseModel):
    collection_id: int
    number: int = Field(ge=1, le=10_000_000)
    model: str = Field("", max_length=128)
    sale_price: int | None = Field(None, ge=1, le=10**11)
    rent_price: int | None = Field(None, ge=1, le=10**10)
    min_days: int = Field(1, ge=1, le=180)
    max_days: int = Field(30, ge=1, le=180)
    description: str = Field("", max_length=500)
    image_url: str | None = Field(None, pattern=r"^/uploads/[a-f0-9]{32}\.webp$")


class ListingEdit(BaseModel):
    sale_price: int | None = Field(None, ge=1, le=10**11)
    rent_price: int | None = Field(None, ge=1, le=10**10)
    min_days: int = Field(1, ge=1, le=180)
    max_days: int = Field(30, ge=1, le=180)
    description: str = Field("", max_length=500)


class TopupIn(BaseModel):
    provider: str
    amount: int = Field(ge=1, le=10**11)


class WithdrawIn(BaseModel):
    amount: int = Field(ge=1, le=10**11)
    card_number: str = Field(max_length=25)
    card_holder: str = Field(min_length=3, max_length=64)


class TicketIn(BaseModel):
    message: str = Field(min_length=5, max_length=2000)


@router.get("/me")
async def me(db: DB, user: CurrentUser):
    async def count(model, *w):
        return await db.scalar(select(func.count()).select_from(model).where(*w))
    admin = await db.scalar(select(Admin.role).where(Admin.user_id == user.id))
    return {**S.user_card(user), "telegram_id": user.telegram_id, "balance": user.balance, "created_at": user.created_at, "role": admin,
            "held": await db.scalar(select(func.coalesce(func.sum(Rental.owner_amount), 0)).where(
                Rental.owner_id == user.id, Rental.status.in_(["processing", "active", "returning"]))),
            "stats": {"purchases": await count(Sale, Sale.buyer_id == user.id, Sale.status == "completed"),
                      "sales": await count(Sale, Sale.seller_id == user.id, Sale.status == "completed"),
                      "rentals": await count(Rental, Rental.renter_id == user.id, Rental.status.in_(["processing", "active", "returning"])),
                      "favorites": await count(Favorite, Favorite.user_id == user.id)},
            "unread": await count(Notification, Notification.user_id == user.id, Notification.is_read.is_(False))}


@router.get("/me/gifts")
async def my_gifts(db: DB, user: CurrentUser):
    """Foydalanuvchi egalik qiladigan Giftlar: Telegram profilidan. Test rejimida bazadagi test Giftlari ham qo'shiladi."""
    out, real = [], []
    if get_settings().is_test:
        rows = (await db.scalars(select(Gift).where(Gift.owner_id == user.id).order_by(Gift.id))).all()
        out = [S.gift(g) for g in rows]
        if not user.is_demo:
            try:
                real = await asyncio.wait_for(telegram.owned_gifts(user.telegram_id), 8)
            except (AppError, TimeoutError):
                pass   # test Giftlari baribir ko'rinadi
    else:
        real = await telegram.owned_gifts(user.telegram_id)
    known = {g["slug"] for g in out}
    real = [g for g in real if g["slug"] not in known]
    if real:
        cols = {c.slug: c for c in (await db.scalars(select(Collection))).all()}
        for g in real:
            slug = g["slug"].rsplit("-", 1)[0]
            col = cols.get(slug)
            if not col:   # Telegramda yangi chiqqan kolleksiya
                col = cols[slug] = Collection(slug=slug, name=g["name"])
                db.add(col)
                await db.flush()
            out.append({**g, "collection_id": col.id, "image": f"/api/img/gift/{g['slug']}"})
    listed = {x.gift.slug: x for x in (await db.scalars(select(Listing).where(Listing.seller_id == user.id, Listing.status.in_(LIVE)))).all()}
    for g in out:
        x = listed.get(g["slug"])
        g["listing"] = {"id": x.id, "status": x.status} if x else None
    return out


@router.get("/me/listings")
async def my_listings(db: DB, user: CurrentUser):
    rows = (await db.scalars(select(Listing).where(Listing.seller_id == user.id, Listing.status != "removed").order_by(Listing.id.desc()).limit(200))).all()
    return [S.listing(x, mine=True) for x in rows]


@router.post("/me/listings", status_code=201, dependencies=[Depends(limit("listing", 20, 60))])
async def create_listing(body: ListingIn, db: DB, user: CurrentUser):
    data = body.model_dump()
    data["description"] = data["description"].strip()
    return S.listing(await deals.create_listing(db, user, **data), mine=True)


async def _own_listing(db, user, id_) -> Listing:
    x = await deals.lock(db, Listing, id_, "E'lon")
    if x.seller_id != user.id:
        raise not_found("E'lon")
    if x.status not in ("pending", "active", "rejected"):
        raise AppError("Bitim davom etayotgan e'lonni o'zgartirib bo'lmaydi", 409)
    return x


@router.put("/me/listings/{id}")
async def edit_listing(id: int, body: ListingEdit, db: DB, user: CurrentUser):
    x, cfg = await _own_listing(db, user, id), await get_all(db)
    if x.status == "rejected":
        raise AppError("Rad etilgan e'lonni o'zgartirib bo'lmaydi. Yangisini joylang", 409)
    deals.check_prices(cfg, body.sale_price, body.rent_price, body.min_days, body.max_days)
    text_changed = body.description.strip() != x.description
    for k, v in body.model_dump().items():
        setattr(x, k, v.strip() if isinstance(v, str) else v)
    if text_changed and cfg["listing_approval"]:
        x.status = "pending"   # yangi matn qayta tekshiriladi
    return S.listing(x, mine=True)


@router.delete("/me/listings/{id}")
async def remove_listing(id: int, db: DB, user: CurrentUser):
    (await _own_listing(db, user, id)).status = "removed"
    return {"ok": True}


def _to_webp(raw: bytes) -> bytes:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 40_000_000
    img = Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"])
    img = ImageOps.fit(ImageOps.exif_transpose(img).convert("RGB"), (640, 640))
    out = io.BytesIO()
    img.save(out, "WEBP", quality=86)
    return out.getvalue()


@router.post("/me/uploads", status_code=201, dependencies=[Depends(limit("upload", 10, 60))])
async def upload(file: UploadFile, user: CurrentUser):
    raw = await file.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        raise AppError("Rasm 5 MB dan kichik bo'lsin", 413)
    try:
        data = await run_in_threadpool(_to_webp, raw)   # qayta kodlash: ichidagi begona ma'lumot yo'qoladi
    except Exception:
        raise AppError("Faqat JPG, PNG yoki WEBP rasm yuklang", 415)
    folder = get_settings().upload_dir
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(16)}.webp"
    (folder / name).write_bytes(data)
    return {"url": f"/uploads/{name}"}


@router.get("/me/transactions")
async def transactions(db: DB, user: CurrentUser, before: int | None = None):
    w = [Transaction.user_id == user.id] + ([Transaction.id < before] if before else [])
    rows = (await db.scalars(select(Transaction).where(*w).order_by(Transaction.id.desc()).limit(40))).all()
    return [{"id": t.id, "kind": t.kind, "amount": t.amount, "balance_after": t.balance_after, "note": t.note, "created_at": t.created_at} for t in rows]


@router.get("/me/notifications")
async def notifications(db: DB, user: CurrentUser):
    rows = (await db.scalars(select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(60))).all()
    out = [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "read": n.is_read, "created_at": n.created_at} for n in rows]
    await db.execute(update(Notification).where(Notification.user_id == user.id, Notification.is_read.is_(False)).values(is_read=True))
    return out


# ------------------------------ pul
@router.post("/payments", status_code=201, dependencies=[Depends(limit("pay", 20, 60))])
async def topup(body: TopupIn, db: DB, user: CurrentUser):
    p, url = await payments.create(db, user, body.provider, body.amount)
    return {"id": p.id, "provider": p.provider, "amount": p.amount, "stars": p.stars_amount, "status": p.status, "url": url}


@router.get("/payments")
async def my_payments(db: DB, user: CurrentUser):
    rows = (await db.scalars(select(payments.Payment).where(payments.Payment.user_id == user.id).order_by(payments.Payment.id.desc()).limit(50))).all()
    return [{"id": p.id, "provider": p.provider, "amount": p.amount, "status": p.status, "created_at": p.created_at} for p in rows]


async def _my_payment(db, user, id_):
    p = await deals.lock(db, payments.Payment, id_, "To'lov")
    if p.user_id != user.id:
        raise not_found("To'lov")
    return p


@router.get("/payments/{id}")
async def payment(id: int, db: DB, user: CurrentUser):
    p = await _my_payment(db, user, id)
    return {"id": p.id, "status": p.status, "amount": p.amount}


@router.post("/payments/{id}/test-confirm")
async def test_confirm(id: int, db: DB, user: CurrentUser):
    """Provayder javobini taqlid qiladi. Productionda mavjud emas."""
    if not get_settings().is_test:
        raise AppError("Topilmadi", 404)
    p = await _my_payment(db, user, id)
    if p.provider != "test":
        raise AppError("Bu test to'lovi emas", 409)
    await payments.mark_paid(db, p.id, f"test-{p.id}")
    return {"id": p.id, "status": p.status, "amount": p.amount}


def luhn(n: str) -> bool:
    d = [int(c) for c in n][::-1]
    return sum(d[0::2] + [x * 2 - 9 if x > 4 else x * 2 for x in d[1::2]]) % 10 == 0


@router.post("/withdrawals", status_code=201)
async def withdraw(body: WithdrawIn, db: DB, user: CurrentUser):
    card, cfg = re.sub(r"\D", "", body.card_number), await get_all(db)
    if len(card) != 16 or not luhn(card):
        raise AppError("Karta raqami noto'g'ri. 16 ta raqamni tekshiring")
    if body.amount < cfg["min_withdrawal"]:
        raise AppError(f"Kamida {som(cfg['min_withdrawal'])} yechish mumkin")
    await db.scalar(select(User.id).where(User.id == user.id).with_for_update())
    if await db.scalar(select(Withdrawal.id).where(Withdrawal.user_id == user.id, Withdrawal.status.in_(["pending", "approved"]))):
        raise AppError("Oldingi yechish so'rovingiz hali ko'rib chiqilmoqda", 409)
    w = Withdrawal(user_id=user.id, amount=body.amount, card_number=card, card_holder=body.card_holder.strip().upper())
    db.add(w)
    await db.flush()
    await move(db, user.id, -body.amount, "withdrawal", "withdrawal", w.id, f"Kartaga yechish: •{card[-4:]}")
    return {"id": w.id, "status": w.status}


@router.get("/withdrawals")
async def withdrawals(db: DB, user: CurrentUser):
    rows = (await db.scalars(select(Withdrawal).where(Withdrawal.user_id == user.id).order_by(Withdrawal.id.desc()).limit(30))).all()
    return [{"id": w.id, "amount": w.amount, "card": "•" + w.card_number[-4:], "status": w.status, "note": w.note, "created_at": w.created_at} for w in rows]


@router.post("/support", status_code=201, dependencies=[Depends(limit("support", 5, 300))])
async def support(body: TicketIn, db: DB, user: CurrentUser):
    db.add(SupportTicket(user_id=user.id, message=body.message.strip()))
    return {"ok": True}


@router.get("/support")
async def tickets(db: DB, user: CurrentUser):
    rows = (await db.scalars(select(SupportTicket).where(SupportTicket.user_id == user.id).order_by(SupportTicket.id.desc()).limit(20))).all()
    return [{"id": t.id, "message": t.message, "reply": t.reply, "status": t.status, "created_at": t.created_at} for t in rows]
