"""Bazadagi yozuvlarni API javobiga aylantirish."""
from ..config import get_settings
from ..models import Gift, Listing, Rental, Sale, ShopOrder, User
from ..services.deals import shop_title


def user_card(u: User | None) -> dict | None:
    if not u:
        return None
    return {"id": u.id, "name": " ".join(x for x in (u.first_name, u.last_name) if x) or "Foydalanuvchi",
            "username": u.username, "photo": u.photo_url}


def gift(g: Gift) -> dict:
    return {"id": g.id, "slug": g.slug, "name": g.collection.name, "number": g.number, "collection": g.collection.name,
            "collection_id": g.collection_id, "model": g.model, "backdrop": g.backdrop, "symbol": g.symbol,
            "image": g.image_url or f"/api/img/gift/{g.slug}", "link": f"https://t.me/nft/{g.slug}"}


def listing(x: Listing, favorites: set[int] = frozenset(), mine: bool = False) -> dict:
    out = {"id": x.id, "gift": gift(x.gift), "sale_price": x.sale_price, "rent_price": x.rent_price, "min_days": x.min_days,
           "max_days": x.max_days, "description": x.description, "status": x.status, "featured": x.is_featured,
           "source": x.source, "seller": user_card(x.seller), "favorite": x.gift_id in favorites, "views": x.views,
           "created_at": x.created_at,
           "delivery": "simulated" if get_settings().is_test else "auto" if x.source == "marketapp" else "manual"}
    if mine:
        out["reject_reason"] = x.reject_reason
    return out


def rental(r: Rental, me: int | None = None) -> dict:
    return {"id": r.id, "gift": gift(r.listing.gift), "listing_id": r.listing_id, "days": r.days, "daily_price": r.daily_price,
            "total": r.total, "status": r.status, "fulfillment": r.fulfillment, "display_status": r.display_status,
            "starts_at": r.starts_at, "ends_at": r.ends_at, "finished_at": r.finished_at, "created_at": r.created_at,
            "note": r.note if r.status == "refunded" else None, "role": "owner" if me and r.owner_id == me else "renter",
            **({"owner_amount": r.owner_amount, "commission": r.commission} if me and r.owner_id == me else {})}


def sale(s: Sale, me: int | None = None) -> dict:
    selling = bool(me and s.seller_id == me)
    out = {"id": s.id, "gift": gift(s.listing.gift), "price": s.price, "status": s.status, "fulfillment": s.fulfillment,
           "deadline_at": s.deadline_at, "created_at": s.created_at, "finished_at": s.finished_at,
           "note": s.note if s.status == "refunded" else None, "role": "seller" if selling else "buyer",
           "marked_sent": s.seller_marked_sent, "counterparty": user_card(s.buyer if selling else s.seller)}
    if selling:
        out |= {"seller_amount": s.seller_amount, "commission": s.commission}
    return out


def shop_order(o: ShopOrder) -> dict:
    return {"id": o.id, "title": shop_title(o), "product": o.product, "quantity": o.quantity, "recipient": o.recipient,
            "price": o.price, "status": o.status, "created_at": o.created_at, "note": o.note if o.status == "refunded" else None}
