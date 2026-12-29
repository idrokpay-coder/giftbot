"""Admin panel API. Har bir manzil alohida ruxsat talab qiladi, har bir o'zgarish auditga yoziladi."""
import csv
import io
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, func, or_, select, text

from ..auth.deps import DB, PERMISSIONS, CurrentUser, require
from ..auth.ratelimit import client_ip
from ..config import get_settings
from ..errors import AppError, not_found
from ..models import (Admin, Announcement, AuditLog, Collection, Gift, Listing, Payment, Rental, Role,
                      Sale, ShopOrder, SupportTicket, Transaction, User, Withdrawal)
from ..services import deals, payments, settings as cfg_service, sync, telegram
from ..services.ledger import audit, move, notify
from ..util import som, utcnow
from . import serialize as S

router = APIRouter(prefix="/admin", tags=["admin"])
need = lambda perm: Annotated[User, Depends(require(perm))]
Page = Annotated[int, Query(ge=1, le=10_000)]
SIZE = 25


class Reason(BaseModel):
    reason: str = Field("", max_length=500)


class Action(Reason):
    action: str


class ListingPatch(BaseModel):
    sale_price: int | None = Field(None, ge=1, le=10**11)
    rent_price: int | None = Field(None, ge=1, le=10**10)
    featured: bool | None = None


class NewsIn(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    body: str = Field("", max_length=2000)
    push: bool = False


class AdminIn(BaseModel):
    telegram_id: int
    role: Role


class BalanceIn(BaseModel):
    amount: int = Field(ge=-10**10, le=10**10)
    reason: str = Field(min_length=5, max_length=300)


async def paged(db, stmt, page: int, render):
    total = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = (await db.scalars(stmt.offset((page - 1) * SIZE).limit(SIZE))).all()
    return {"total": total, "page": page, "pages": max(1, -(-total // SIZE)), "items": [render(r) for r in rows]}


def like(q: str) -> str:
    return "%" + q.strip().lstrip("@").replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def user_filter(q: str):
    return or_(User.username.ilike(like(q)), User.first_name.ilike(like(q)), cast(User.telegram_id, String) == q.strip())


def log(db, request: Request, actor: User, action: str, entity: str, id_="", **data):
    audit(db, actor.id, action, entity, id_, data, client_ip(request))


@router.get("/me")
async def me(db: DB, user: CurrentUser):
    role = await db.scalar(select(Admin.role).where(Admin.user_id == user.id))
    if not role:
        raise AppError("Siz admin emassiz", 403, "forbidden")
    return {**S.user_card(user), "role": role, "permissions": sorted(PERMISSIONS[role]), "test_mode": get_settings().is_test,
            "app_name": get_settings().app_name}


# ------------------------------------------------ statistika
@router.get("/stats")
async def stats(db: DB, _: need("stats"), days: int = Query(30, ge=7, le=365)):
    since = utcnow() - timedelta(days=days)
    one = lambda sql, **p: db.scalar(text(sql), p)
    totals = {
        "users": await one("SELECT count(*) FROM users"),
        "active_users": await one("SELECT count(*) FROM users WHERE last_seen_at > :s", s=utcnow() - timedelta(days=7)),
        "gifts": await one("SELECT count(*) FROM gifts"),
        "active_listings": await one("SELECT count(*) FROM listings WHERE status='active'"),
        "active_rentals": await one("SELECT count(*) FROM rentals WHERE status IN ('processing','active','returning')"),
        "sales": await one("SELECT count(*) FROM sales WHERE status='completed'"),
        "turnover": await one("""SELECT COALESCE((SELECT sum(price) FROM sales WHERE status='completed'),0)
            + COALESCE((SELECT sum(total) FROM rentals WHERE status='completed'),0)
            + COALESCE((SELECT sum(price) FROM shop_orders WHERE status='completed'),0)"""),
        "commission": await one("SELECT COALESCE(sum(amount),0) FROM commissions"),
        "user_balances": await one("SELECT COALESCE(sum(balance),0) FROM users"),
    }
    queue = {
        "listings": await one("SELECT count(*) FROM listings WHERE status='pending'"),
        "withdrawals": await one("SELECT count(*) FROM withdrawals WHERE status IN ('pending','approved')"),
        "rentals": await one("SELECT count(*) FROM rentals WHERE status IN ('needs_review','returning') OR (status='processing' AND fulfillment='manual')"),
        "sales": await one("SELECT count(*) FROM sales WHERE status IN ('needs_review','disputed')"),
        "shop": await one("SELECT count(*) FROM shop_orders WHERE status='needs_review' OR (status='processing' AND fulfillment='manual')"),
        "payments": await one("SELECT count(*) FROM payments WHERE flagged IS NOT NULL"),
        "support": await one("SELECT count(*) FROM support_tickets WHERE status='open'"),
    }
    series = (await db.execute(text("""
        SELECT d::date AS day,
          COALESCE((SELECT sum(price) FROM sales WHERE status='completed' AND (finished_at AT TIME ZONE INTERVAL '5 hours')::date=d::date),0) AS sales,
          COALESCE((SELECT sum(total) FROM rentals WHERE status='completed' AND (finished_at AT TIME ZONE INTERVAL '5 hours')::date=d::date),0) AS rentals,
          COALESCE((SELECT sum(price) FROM shop_orders WHERE status='completed' AND (finished_at AT TIME ZONE INTERVAL '5 hours')::date=d::date),0) AS shop,
          COALESCE((SELECT sum(amount) FROM commissions WHERE (created_at AT TIME ZONE INTERVAL '5 hours')::date=d::date),0) AS commission,
          (SELECT count(*) FROM users WHERE (created_at AT TIME ZONE INTERVAL '5 hours')::date=d::date) AS users
        FROM generate_series((:s AT TIME ZONE INTERVAL '5 hours')::date, (now() AT TIME ZONE INTERVAL '5 hours')::date, '1 day') d ORDER BY 1"""), {"s": since})).mappings().all()
    top = (await db.execute(text("""
        SELECT c.name, count(*) AS deals, sum(t.v) AS volume FROM (
          SELECT listing_id, price AS v FROM sales WHERE status='completed' AND finished_at > :s
          UNION ALL SELECT listing_id, total FROM rentals WHERE status='completed' AND finished_at > :s) t
        JOIN listings l ON l.id=t.listing_id JOIN gifts g ON g.id=l.gift_id JOIN collections c ON c.id=g.collection_id
        GROUP BY 1 ORDER BY 3 DESC LIMIT 8"""), {"s": since})).mappings().all()
    return {"totals": {k: int(v) for k, v in totals.items()}, "queue": queue,
            "series": [{**r, "day": r["day"].isoformat(), **{k: int(r[k]) for k in ("sales", "rentals", "shop", "commission")}} for r in series],
            "top_collections": [{**r, "volume": int(r["volume"])} for r in top]}


REPORTS = {
    "sales": (Sale, lambda s: [s.id, s.created_at, s.status, deals.gift_title(s.listing.gift), s.buyer.telegram_id, s.seller.telegram_id if s.seller else "tashqi", s.price, s.commission, s.seller_amount],
              ["id", "sana", "holat", "gift", "xaridor", "sotuvchi", "narx", "komissiya", "sotuvchiga"]),
    "rentals": (Rental, lambda r: [r.id, r.created_at, r.status, deals.gift_title(r.listing.gift), r.renter.telegram_id, r.owner.telegram_id if r.owner else "tashqi", r.days, r.total, r.commission, r.owner_amount],
                ["id", "sana", "holat", "gift", "ijarachi", "egasi", "kun", "jami", "komissiya", "egasiga"]),
    "payments": (Payment, lambda p: [p.id, p.created_at, p.status, p.provider, p.user.telegram_id, p.amount, p.external_id or ""],
                 ["id", "sana", "holat", "usul", "foydalanuvchi", "summa", "tranzaksiya"]),
}


@router.get("/reports/{kind}.csv")
async def report(kind: Literal["sales", "rentals", "payments"], db: DB, user: need("payments.view"), days: int = Query(30, ge=1, le=366)):
    model, row, head = REPORTS[kind]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v   # Excel formula in'ektsiyasi
    for x in (await db.scalars(select(model).where(model.created_at > utcnow() - timedelta(days=days)).order_by(model.id))).all():
        w.writerow([safe(v) for v in row(x)])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{kind}-{days}kun.csv"'})


# ------------------------------------------------ foydalanuvchilar
def _user(u: User) -> dict:
    return {**S.user_card(u), "telegram_id": u.telegram_id, "balance": u.balance, "banned": u.is_banned, "ban_reason": u.ban_reason,
            "created_at": u.created_at, "last_seen_at": u.last_seen_at}


@router.get("/users")
async def users(db: DB, _: need("users.view"), page: Page = 1, q: str = "", status: str = ""):
    st = select(User).order_by(User.id.desc())
    if q.strip():
        st = st.where(user_filter(q))
    if status == "banned":
        st = st.where(User.is_banned)
    return await paged(db, st, page, _user)


@router.post("/users/{id}/ban")
async def ban(id: int, body: Reason, request: Request, db: DB, actor: need("users.edit")):
    u = await deals.lock(db, User, id, "Foydalanuvchi")
    if await db.scalar(select(Admin.id).where(Admin.user_id == id)):
        raise AppError("Adminni bloklab bo'lmaydi. Avval rolini olib tashlang", 409)
    u.is_banned, u.ban_reason = True, body.reason or None
    for x in (await db.scalars(select(Listing).where(Listing.seller_id == id, Listing.status.in_(["pending", "active"])).with_for_update(of=Listing))).all():
        x.status = "removed"
    log(db, request, actor, "user.ban", "user", id, reason=body.reason)
    return _user(u)


@router.post("/users/{id}/unban")
async def unban(id: int, request: Request, db: DB, actor: need("users.edit")):
    u = await deals.lock(db, User, id, "Foydalanuvchi")
    u.is_banned, u.ban_reason = False, None
    log(db, request, actor, "user.unban", "user", id)
    return _user(u)


@router.post("/users/{id}/balance")
async def adjust(id: int, body: BalanceIn, request: Request, db: DB, actor: need("balance.adjust")):
    """Faqat owner. Daftarga va auditga yoziladi."""
    if body.amount == 0:
        raise AppError("Summa nol bo'lmasin")
    entry = AuditLog(actor_id=actor.id, action="user.balance", entity="user", entity_id=str(id), data=body.model_dump(), ip=client_ip(request))
    db.add(entry)
    await db.flush()
    await move(db, id, body.amount, "adjustment", "audit", entry.id, body.reason)
    return _user(await db.get(User, id))


# ------------------------------------------------ e'lonlar va kolleksiyalar
@router.get("/listings")
async def listings(db: DB, _: need("listings"), page: Page = 1, q: str = "", status: str = "", source: str = ""):
    st = select(Listing).join(Gift, Gift.id == Listing.gift_id).join(Collection, Collection.id == Gift.collection_id).order_by(Listing.id.desc())
    if status == "featured":
        st = st.where(Listing.is_featured)
    elif status:
        st = st.where(Listing.status == status)
    if source:
        st = st.where(Listing.source == source)
    if q.strip():
        cond = [Collection.name.ilike(like(q))]
        if q.strip().lstrip("#").isdigit():
            cond.append(Gift.number == int(q.strip().lstrip("#")[:9]))
        st = st.where(or_(*cond))
    return await paged(db, st, page, lambda x: S.listing(x, mine=True))


@router.post("/listings/{id}/review")
async def review(id: int, body: Action, request: Request, db: DB, actor: need("listings")):
    x = await deals.lock(db, Listing, id, "E'lon")
    title = deals.gift_title(x.gift)
    if body.action == "approve" and x.status == "pending":
        x.status = "active"
        notify(db, x.seller_id, "listing_approved", f"E'lon tasdiqlandi: {title}", "Endi u bozorda ko'rinadi.")
    elif body.action == "reject" and x.status == "pending":
        if not body.reason.strip():
            raise AppError("Rad etish sababini yozing")
        x.status, x.reject_reason = "rejected", body.reason
        notify(db, x.seller_id, "listing_rejected", f"E'lon rad etildi: {title}", body.reason)
    elif body.action == "remove" and x.status in ("pending", "active"):
        x.status = "removed"
        notify(db, x.seller_id, "listing_removed", f"E'lon olib tashlandi: {title}", body.reason)
    else:
        raise AppError("Bu amal hozirgi holatda mumkin emas", 409)
    log(db, request, actor, f"listing.{body.action}", "listing", id, reason=body.reason)
    return S.listing(x, mine=True)


@router.patch("/listings/{id}")
async def patch_listing(id: int, body: ListingPatch, request: Request, db: DB, actor: need("listings")):
    x = await deals.lock(db, Listing, id, "E'lon")
    sent = body.model_dump(exclude_unset=True)
    before = {"sale_price": x.sale_price, "rent_price": x.rent_price, "featured": x.is_featured}
    if "featured" in sent:
        x.is_featured = bool(sent["featured"])
    if {"sale_price", "rent_price"} & sent.keys():
        if x.status not in ("pending", "active"):
            raise AppError("Bitim davomida narxni o'zgartirib bo'lmaydi", 409)
        if x.source == "marketapp":
            raise AppError("Tashqi bozor narxi kurs va ustama orqali hisoblanadi. Sozlamalardan o'zgartiring", 409)
        x.sale_price, x.rent_price = sent.get("sale_price", x.sale_price), sent.get("rent_price", x.rent_price)
        if not x.sale_price and not x.rent_price:
            raise AppError("Kamida bitta narx qolsin")
        notify(db, x.seller_id, "listing_price", f"Narx o'zgartirildi: {deals.gift_title(x.gift)}", "Administrator e'lon narxini yangiladi.")
    log(db, request, actor, "listing.edit", "listing", id, before=before, after=sent)
    return S.listing(x, mine=True)


@router.get("/collections")
async def collections(db: DB, _: need("listings"), page: Page = 1, q: str = ""):
    st = select(Collection).order_by(Collection.name)
    if q.strip():
        st = st.where(Collection.name.ilike(like(q)))
    return await paged(db, st, page, lambda c: {"id": c.id, "name": c.name, "slug": c.slug, "active": c.is_active})


@router.post("/collections/{id}/toggle")
async def toggle_collection(id: int, request: Request, db: DB, actor: need("listings")):
    c = await deals.lock(db, Collection, id, "Kolleksiya")
    c.is_active = not c.is_active
    log(db, request, actor, "collection.toggle", "collection", id, active=c.is_active)
    return {"id": c.id, "active": c.is_active}


# ------------------------------------------------ bitimlar
def _rental(r: Rental) -> dict:
    return {**S.rental(r), "renter": S.user_card(r.renter), "owner": S.user_card(r.owner), "commission": r.commission, "commission_pct": float(r.commission_pct),
            "owner_amount": r.owner_amount, "note": r.note, "provider_ref": r.provider_ref}


def _sale(s: Sale) -> dict:
    return {**S.sale(s), "buyer": S.user_card(s.buyer), "seller": S.user_card(s.seller), "commission": s.commission, "commission_pct": float(s.commission_pct),
            "seller_amount": s.seller_amount, "note": s.note, "provider_ref": s.provider_ref}


def _shop(o: ShopOrder) -> dict:
    return {**S.shop_order(o), "user": S.user_card(o.user), "note": o.note, "fulfillment": o.fulfillment, "provider_ref": o.provider_ref}


KINDS = {"rentals": (Rental, _rental), "sales": (Sale, _sale), "shop": (ShopOrder, _shop)}
Kind = Literal["rentals", "sales", "shop"]


@router.get("/orders/{kind}")
async def orders(kind: Kind, db: DB, _: need("orders.view"), page: Page = 1, status: str = "", q: str = ""):
    model, render = KINDS[kind]
    st = select(model).order_by(model.id.desc())
    if status == "attention":
        manual = (model.status == "processing") & (model.fulfillment == "manual")
        st = st.where(or_(model.status.in_(["needs_review", "disputed", "returning"]), manual))
    elif status:
        st = st.where(model.status == status)
    if q.strip():
        who = {"rentals": Rental.renter_id, "sales": Sale.buyer_id, "shop": ShopOrder.user_id}[kind]
        st = st.where(or_(who.in_(select(User.id).where(user_filter(q))), cast(model.id, String) == q.strip().lstrip("#")))
    return await paged(db, st, page, render)


@router.post("/orders/{kind}/{id}")
async def order_action(kind: Kind, id: int, body: Action, request: Request, db: DB, actor: need("orders.edit")):
    """start (faqat ijara) | complete | refund"""
    model, render = KINDS[kind]
    x = await deals.lock(db, model, id, "Buyurtma")
    if body.action == "refund":
        if not body.reason.strip():
            raise AppError("Pul qaytarish sababini yozing")
        await {"rentals": deals.refund_rental, "sales": deals.refund_sale, "shop": deals.refund_shop}[kind](db, x, body.reason)
    elif body.action == "start" and kind == "rentals":
        await deals.activate_rental(db, x)
    elif body.action == "complete":
        await {"rentals": deals.complete_rental, "sales": deals.complete_sale, "shop": deals.complete_shop}[kind](db, x)
    else:
        raise AppError("Noma'lum amal")
    log(db, request, actor, f"{kind}.{body.action}", kind, id, reason=body.reason)
    await db.flush()
    return render(x)


# ------------------------------------------------ pul
def _payment(p: Payment) -> dict:
    return {"id": p.id, "user": S.user_card(p.user), "provider": p.provider, "amount": p.amount, "stars": p.stars_amount, "status": p.status,
            "external_id": p.external_id, "flagged": p.flagged, "created_at": p.created_at, "paid_at": p.paid_at}


@router.get("/payments")
async def payment_list(db: DB, _: need("payments.view"), page: Page = 1, status: str = "", q: str = ""):
    st = select(Payment).order_by(Payment.id.desc())
    if status == "flagged":
        st = st.where(Payment.flagged.is_not(None))
    elif status:
        st = st.where(Payment.status == status)
    if q.strip():
        st = st.where(or_(Payment.user_id.in_(select(User.id).where(user_filter(q))), Payment.external_id == q.strip()))
    return await paged(db, st, page, _payment)


@router.post("/payments/{id}/refund")
async def refund_payment(id: int, body: Reason, request: Request, db: DB, actor: need("payments.edit")):
    p = await deals.lock(db, Payment, id, "To'lov")
    if not body.reason.strip():
        raise AppError("Qaytarish sababini yozing")
    if p.provider == "payme":
        raise AppError("Payme to'lovini Payme Business kabinetida bekor qiling. Bu yerda o'zi yangilanadi", 409)
    await payments.reverse(db, p, body.reason)
    await db.flush()
    if p.provider == "stars":   # Telegram rad etsa, butun tranzaksiya bekor bo'ladi
        await telegram.refund_stars(p.user.telegram_id, p.external_id)
    log(db, request, actor, "payment.refund", "payment", id, reason=body.reason, provider=p.provider)
    return {**_payment(p), "hint": "Click kabinetida ham pulni qaytaring" if p.provider == "click" else None}


@router.post("/payments/{id}/unflag")
async def unflag(id: int, request: Request, db: DB, actor: need("payments.edit")):
    p = await deals.lock(db, Payment, id, "To'lov")
    log(db, request, actor, "payment.unflag", "payment", id, was=p.flagged)
    p.flagged = None
    return _payment(p)


@router.get("/withdrawals")
async def withdrawals(db: DB, _: need("withdrawals"), page: Page = 1, status: str = "", q: str = ""):
    st = select(Withdrawal).order_by(Withdrawal.id.desc())
    if status:
        st = st.where(Withdrawal.status == status)
    if q.strip():
        st = st.where(Withdrawal.user_id.in_(select(User.id).where(user_filter(q))))
    return await paged(db, st, page, lambda w: {"id": w.id, "user": S.user_card(w.user), "amount": w.amount, "card": w.card_number,
                                                "holder": w.card_holder, "status": w.status, "note": w.note, "created_at": w.created_at})


@router.post("/withdrawals/{id}")
async def withdrawal_action(id: int, body: Action, request: Request, db: DB, actor: need("withdrawals")):
    w = await deals.lock(db, Withdrawal, id, "So'rov")
    allowed = {"approve": ("pending",), "paid": ("approved",), "reject": ("pending", "approved")}
    if body.action not in allowed or w.status not in allowed[body.action]:
        raise AppError("Bu amal hozirgi holatda mumkin emas", 409)
    if body.action == "reject":
        if not body.reason.strip():
            raise AppError("Rad etish sababini yozing")
        await move(db, w.user_id, w.amount, "withdrawal_refund", "withdrawal", w.id, body.reason)
        w.status, w.note = "rejected", body.reason
        notify(db, w.user_id, "withdrawal", "Pul yechish rad etildi", f"{som(w.amount)} balansingizga qaytdi. {body.reason}")
    elif body.action == "approve":
        w.status = "approved"
    else:
        w.status = "paid"
        notify(db, w.user_id, "withdrawal", "Pul kartangizga o'tkazildi", f"{som(w.amount)}, karta •{w.card_number[-4:]}")
    w.processed_by, w.processed_at = actor.id, utcnow()
    log(db, request, actor, f"withdrawal.{body.action}", "withdrawal", id, amount=w.amount, reason=body.reason)
    return {"id": w.id, "status": w.status}


@router.get("/transactions")
async def transactions(db: DB, _: need("payments.view"), page: Page = 1, status: str = "", q: str = ""):
    st = select(Transaction).order_by(Transaction.id.desc())
    if status:
        st = st.where(Transaction.kind == status)
    if q.strip():
        st = st.where(Transaction.user_id.in_(select(User.id).where(user_filter(q))))
    return await paged(db, st, page, lambda t: {"id": t.id, "user": S.user_card(t.user), "kind": t.kind, "amount": t.amount,
                                                "balance_after": t.balance_after, "note": t.note, "created_at": t.created_at})


# ------------------------------------------------ sozlamalar
@router.get("/settings")
async def get_settings_(db: DB, _: need("settings.view")):
    values = await cfg_service.get_all(db)
    return [{"key": k, "value": values[k], "type": s[1], "min": s[2], "max": s[3], "group": s[4], "label": s[5]} for k, s in cfg_service.SPEC.items()]


@router.put("/settings")
async def put_settings(changes: dict, request: Request, db: DB, actor: need("settings.edit")):
    diff = await cfg_service.update(db, changes)
    if diff:
        log(db, request, actor, "settings.update", "settings", "", changes=diff)
    if {"ton_rate", "provider_markup_pct"} & diff.keys():   # tashqi e'lonlar narxi darhol yangilansin
        await db.flush()
        cfg = await cfg_service.get_all(db)
        for x in (await db.scalars(select(Listing).where(Listing.source == "marketapp", Listing.status == "active").with_for_update(of=Listing))).all():
            x.sale_price = deals.provider_price_uzs(x.provider_sale_nano, cfg) if x.provider_sale_nano else None
            x.rent_price = deals.provider_price_uzs(x.provider_rent_nano, cfg) if x.provider_rent_nano else None
    return {"changed": list(diff)}


@router.post("/sync")
async def run_sync(request: Request, db: DB, actor: need("settings.edit")):
    out = {}
    if get_settings().marketapp_enabled:
        out["marketapp"] = await sync.sync_marketapp(db)
    if telegram.get_bot():
        out["star_gifts"] = await sync.sync_star_gifts(db)
    if not out:
        raise AppError("Tashqi bozor va bot ulanmagan. .env faylini to'ldiring", 409)
    log(db, request, actor, "sync.run", "sync", "", **out)
    return out


# ------------------------------------------------ e'lonlar taxtasi, yordam, adminlar, audit
_news = lambda a: {"id": a.id, "title": a.title, "body": a.body, "active": a.is_active, "created_at": a.created_at}


@router.get("/announcements")
async def news(db: DB, _: need("announcements"), page: Page = 1):
    return await paged(db, select(Announcement).order_by(Announcement.id.desc()), page, _news)


@router.post("/announcements", status_code=201)
async def add_news(body: NewsIn, request: Request, db: DB, actor: need("announcements")):
    a = Announcement(title=body.title, body=body.body, is_active=True)
    db.add(a)
    await db.flush()
    if body.push:
        await db.execute(text("""INSERT INTO notifications (user_id, kind, title, body, is_read, delivery, attempts)
            SELECT id, 'announcement', :t, :b, false, 'queued', 0 FROM users WHERE NOT is_banned"""), {"t": body.title, "b": body.body})
    log(db, request, actor, "announcement.create", "announcement", a.id, push=body.push)
    await db.refresh(a)
    return _news(a)


@router.post("/announcements/{id}/toggle")
async def toggle_news(id: int, request: Request, db: DB, actor: need("announcements")):
    a = await deals.lock(db, Announcement, id, "E'lon")
    a.is_active = not a.is_active
    log(db, request, actor, "announcement.toggle", "announcement", id, active=a.is_active)
    return _news(a)


@router.get("/support")
async def support(db: DB, _: need("support"), page: Page = 1, status: str = ""):
    st = select(SupportTicket).order_by(SupportTicket.id.desc())
    if status:
        st = st.where(SupportTicket.status == status)
    return await paged(db, st, page, lambda t: {"id": t.id, "user": S.user_card(t.user), "message": t.message, "reply": t.reply, "status": t.status, "created_at": t.created_at})


@router.post("/support/{id}/reply")
async def reply(id: int, body: Reason, request: Request, db: DB, actor: need("support")):
    t = await deals.lock(db, SupportTicket, id, "Murojaat")
    if len(body.reason.strip()) < 2:
        raise AppError("Javob matnini yozing")
    t.reply, t.status = body.reason.strip(), "closed"
    notify(db, t.user_id, "support", "Yordam xizmati javob berdi", t.reply)
    log(db, request, actor, "support.reply", "ticket", id)
    return {"ok": True}


@router.get("/admins")
async def admins(db: DB, _: need("admins")):
    rows = (await db.scalars(select(Admin).order_by(Admin.id))).all()
    return {"total": len(rows), "page": 1, "pages": 1, "items": [{"id": a.id, "user": S.user_card(a.user), "telegram_id": a.user.telegram_id, "role": a.role, "created_at": a.created_at} for a in rows]}


@router.post("/admins", status_code=201)
async def add_admin(body: AdminIn, request: Request, db: DB, actor: need("admins")):
    u = await db.scalar(select(User).where(User.telegram_id == body.telegram_id))
    if not u:
        raise AppError("Bu odam hali ilovaga kirmagan. Avval botni ochsin", 404)
    if u.id == actor.id:
        raise AppError("O'z rolingizni o'zgartira olmaysiz", 409)
    a = await db.scalar(select(Admin).where(Admin.user_id == u.id))
    if a:
        a.role = body.role
    else:
        db.add(Admin(user_id=u.id, role=body.role))
    log(db, request, actor, "admin.set", "user", u.id, role=body.role)
    return {"ok": True}


@router.delete("/admins/{id}")
async def drop_admin(id: int, request: Request, db: DB, actor: need("admins")):
    a = await db.get(Admin, id)
    if not a:
        raise not_found("Admin")
    if a.user_id == actor.id or a.user.telegram_id in get_settings().owner_ids:
        raise AppError("Bu adminni o'chirib bo'lmaydi", 409)
    await db.delete(a)
    log(db, request, actor, "admin.remove", "user", a.user_id, role=a.role)
    return {"ok": True}


@router.get("/audit")
async def audit_list(db: DB, _: need("audit"), page: Page = 1, q: str = ""):
    st = select(AuditLog).order_by(AuditLog.id.desc())
    if q.strip():
        st = st.where(AuditLog.action.ilike(like(q)))
    return await paged(db, st, page, lambda a: {"id": a.id, "actor": S.user_card(a.actor), "action": a.action, "entity": a.entity,
                                                "entity_id": a.entity_id, "data": a.data, "ip": a.ip, "created_at": a.created_at})
