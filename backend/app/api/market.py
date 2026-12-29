from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from ..auth.deps import DB, CurrentUser
from ..config import get_settings
from ..errors import not_found
from ..models import Announcement, Collection, Favorite, Gift, Listing, Rating, User
from ..services import payments
from ..services.settings import get_all
from . import serialize as S

router = APIRouter(tags=["market"])
LIVE = ("active", "rented")


@router.get("/config")
async def config(db: DB):
    """Ilovaga kerakli ochiq sozlamalar."""
    cfg, s = await get_all(db), get_settings()
    keys = ("rental_commission_pct", "sale_commission_pct", "seller_commission_pct", "min_rent_price", "min_sale_price",
            "max_rent_days", "min_withdrawal", "min_topup", "max_topup", "star_topup_rate", "shop_enabled", "transfer_hours",
            "listing_approval", "support_username")
    news = (await db.scalars(select(Announcement).where(Announcement.is_active).order_by(Announcement.id.desc()).limit(3))).all()
    return {"app_name": s.app_name, "test_mode": s.is_test, "real_feed": s.market_feed, "bot_username": s.bot_username, "payment_methods": payments.providers(),
            "settings": {k: cfg[k] for k in keys}, "announcements": [{"id": a.id, "title": a.title, "body": a.body} for a in news]}


@router.get("/collections")
async def collections(db: DB, all: bool = False, mode: Literal["all", "sale", "rent"] = "all", busy: bool = False):
    live = [Listing.status == ("rented" if busy else "active")]
    if mode != "all":
        live.append((Listing.rent_price if mode == "rent" else Listing.sale_price).is_not(None))
    n = func.count(Listing.id).filter(*live)
    rows = await db.execute(select(Collection.id, Collection.name, Collection.slug, n.label("n"))
                            .outerjoin(Gift, Gift.collection_id == Collection.id).outerjoin(Listing, Listing.gift_id == Gift.id)
                            .where(Collection.is_active).group_by(Collection.id).order_by(n.desc(), Collection.name))
    return [{"id": r.id, "name": r.name, "slug": r.slug, "count": r.n} for r in rows if all or r.n]


async def favorites_of(db, user) -> set[int]:
    return set((await db.scalars(select(Favorite.gift_id).where(Favorite.user_id == user.id))).all())


@router.get("/listings")
async def listings(db: DB, user: CurrentUser, mode: Literal["all", "sale", "rent"] = "all", q: str = Query("", max_length=80),
                   collection_id: list[int] = Query([], max_length=50), model: str = Query("", max_length=128),
                   sort: Literal["new", "price_asc", "price_desc", "popular"] = "new", favorites: bool = False, busy: bool = False,
                   min_price: int | None = Query(None, ge=0), max_price: int | None = Query(None, ge=0),
                   offset: int = Query(0, ge=0, le=100_000), limit: int = Query(20, ge=1, le=50)):
    price = Listing.rent_price if mode == "rent" else Listing.sale_price if mode == "sale" else func.coalesce(Listing.sale_price, Listing.rent_price)
    stmt = select(Listing).join(Gift, Gift.id == Listing.gift_id).join(Collection, Collection.id == Gift.collection_id)
    where = [Listing.status.in_(LIVE if favorites else ("rented",) if busy else ("active",)), Collection.is_active]
    if mode == "sale":
        where.append(Listing.sale_price.is_not(None))
    if mode == "rent":
        where.append(Listing.rent_price.is_not(None))
    if q := q.strip().lstrip("#"):
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        name, _, num = q.rpartition("#") if "#" in q else q.rpartition(" ")
        opts = [Collection.name.ilike(like), Gift.model.ilike(like), Gift.backdrop.ilike(like)]
        if q.isdigit() and len(q) < 10:
            opts.append(Gift.number == int(q))
        elif num.strip().isdigit() and len(num) < 10:
            opts.append(Collection.name.ilike(f"%{name.strip()}%") & (Gift.number == int(num)))
        where.append(or_(*opts))
    if collection_id:
        where.append(Gift.collection_id.in_(collection_id))
    if model:
        where.append(Gift.model == model)
    if min_price is not None:
        where.append(price >= min_price)
    if max_price is not None:
        where.append(price <= max_price)
    if favorites:
        where.append(Gift.id.in_(select(Favorite.gift_id).where(Favorite.user_id == user.id)))
    fav_n = select(func.count()).where(Favorite.gift_id == Gift.id).correlate(Gift).scalar_subquery()
    order = {"new": [Listing.is_featured.desc(), Listing.id.desc()], "price_asc": [price.asc(), Listing.id],
             "price_desc": [price.desc(), Listing.id], "popular": [(fav_n * 5 + Listing.views).desc(), Listing.id.desc()]}[sort]
    total = await db.scalar(select(func.count()).select_from(stmt.where(*where).with_only_columns(Listing.id).subquery()))
    rows = (await db.scalars(stmt.where(*where).order_by(*order).offset(offset).limit(limit))).all()
    fav = await favorites_of(db, user)
    return {"total": total, "items": [S.listing(x, fav) for x in rows]}


@router.get("/listings/{id}")
async def listing(id: int, db: DB, user: CurrentUser):
    x = await db.get(Listing, id)
    if not x or (x.status not in (*LIVE, "reserved", "sold") and x.seller_id != user.id):
        raise not_found("E'lon")
    if x.seller_id != user.id:
        await db.execute(update(Listing).where(Listing.id == id).values(views=Listing.views + 1))
    out = S.listing(x, await favorites_of(db, user), mine=x.seller_id == user.id)
    out["is_mine"] = x.seller_id == user.id
    if x.seller_id:
        avg, n = (await db.execute(select(func.avg(Rating.score), func.count()).where(Rating.target_id == x.seller_id))).one()
        out["seller"] |= {"rating": round(float(avg), 1) if avg else None, "ratings": n}
    return out


@router.put("/favorites/{gift_id}")
async def add_favorite(gift_id: int, db: DB, user: CurrentUser):
    if not await db.get(Gift, gift_id):
        raise not_found("Gift")
    await db.execute(insert(Favorite).values(user_id=user.id, gift_id=gift_id).on_conflict_do_nothing())
    return {"favorite": True}


@router.delete("/favorites/{gift_id}")
async def remove_favorite(gift_id: int, db: DB, user: CurrentUser):
    row = await db.scalar(select(Favorite).where(Favorite.user_id == user.id, Favorite.gift_id == gift_id))
    if row:
        await db.delete(row)
    return {"favorite": False}


LEADERS = {
    # har biri (user_id, value) qaytaradi
    "buyers": "SELECT buyer_id AS uid, SUM(price) AS v FROM sales WHERE status='completed' AND finished_at > :since GROUP BY 1",
    "sellers": "SELECT seller_id AS uid, SUM(price) AS v FROM sales WHERE status='completed' AND seller_id IS NOT NULL AND finished_at > :since GROUP BY 1",
    "renters": "SELECT renter_id AS uid, COUNT(*) AS v FROM rentals WHERE status IN ('active','returning','completed') AND created_at > :since GROUP BY 1",
    "active": """SELECT uid, COUNT(*) AS v FROM (
        SELECT buyer_id AS uid FROM sales WHERE status='completed' AND created_at > :since
        UNION ALL SELECT seller_id FROM sales WHERE status='completed' AND seller_id IS NOT NULL AND created_at > :since
        UNION ALL SELECT renter_id FROM rentals WHERE status <> 'refunded' AND created_at > :since
        UNION ALL SELECT owner_id FROM rentals WHERE status <> 'refunded' AND owner_id IS NOT NULL AND created_at > :since
        UNION ALL SELECT user_id FROM shop_orders WHERE status='completed' AND created_at > :since) t GROUP BY 1""",
}


@router.get("/leaderboard")
async def leaderboard(db: DB, user: CurrentUser, board: Literal["buyers", "sellers", "renters", "active"] = "buyers",
                      period: Literal["week", "month", "all"] = "all"):
    from datetime import timedelta
    from sqlalchemy import text
    from ..util import utcnow
    since = utcnow() - timedelta(days={"week": 7, "month": 30, "all": 36500}[period])
    rows = (await db.execute(text(f"""WITH b AS ({LEADERS[board]}), r AS (
        SELECT b.uid, b.v, RANK() OVER (ORDER BY b.v DESC) AS place FROM b JOIN users u ON u.id=b.uid AND NOT u.is_banned)
        SELECT * FROM (SELECT * FROM r ORDER BY place, uid LIMIT 50) t UNION SELECT * FROM r WHERE uid=:me ORDER BY place, uid"""),
        {"since": since, "me": user.id})).all()
    people = {u.id: u for u in (await db.scalars(select(User).where(User.id.in_([r.uid for r in rows])))).all()}
    items = [{**S.user_card(people[r.uid]), "place": r.place, "value": int(r.v), "me": r.uid == user.id} for r in rows]
    return {"unit": "som" if board in ("buyers", "sellers") else "count", "items": items[:50], "me": next((i for i in items if i["me"]), None)}
