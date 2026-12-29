"""Tashqi manbalardan yangilash: MarketApp e'lonlari va Telegram do'koni Giftlari."""
import logging
import re

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import Collection, Gift, Listing, ListingStatus, StarGift, User
from ..util import utcnow
from . import marketapp, telegram
from .deals import provider_price_uzs
from .settings import get_all

log = logging.getLogger("sync")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


async def sync_star_gifts(db: AsyncSession) -> int:
    items = await telegram.available_gifts()
    await db.execute(update(StarGift).values(is_active=False))
    for g in items:
        await db.execute(insert(StarGift).values(**g, is_active=True).on_conflict_do_update(
            index_elements=[StarGift.telegram_gift_id], set_={**g, "is_active": True}))
    return len(items)


async def sync_marketapp(db: AsyncSession) -> int:
    """Ijaraga va sotuvga qo'yilgan barcha Giftlarni bazaga ko'chiradi."""
    api, cfg, started = marketapp.client(), await get_all(db), utcnow()
    pages = get_settings().marketapp_pages
    cols: dict[str, int] = {}
    known = {c.slug: c for c in (await db.scalars(select(Collection))).all()}
    for c in await api.gift_collections():
        slug = slugify(c["name"])
        row = known.get(slug) or known.get(re.sub(r"s$", "", slug))   # ko'plikdagi nomlar
        if not row:
            row = Collection(slug=slug, name=c["name"])
            db.add(row)
        row.ton_address = c["address"]
        await db.flush()
        cols[c["address"]] = row.id
    offers: dict[str, dict] = {}
    async for page in api.rentable(pages):
        for i in page:
            if not i.get("is_sellable_during_rent"):   # ijara o'rtasida sotilib ketadiganlar olinmaydi
                offers[i["nft_address"]] = {**i, "nft_name": i["nft_name"], "rent": int(i["price_per_day"]),
                                            "min_days": max(1, -(-i["min_duration"] // 86400)), "max_days": i["max_duration"] // 86400}
    async for page in api.on_sale(pages):
        for i in page:
            if i["currency"] in ("GRAM", "TON") and not i.get("is_restricted") and not i.get("is_banned"):
                offers.setdefault(i["address"], {**i, "nft_name": i["name"]})["sale"] = int(i["min_bid"])
    count = 0
    by_slug = {c.slug: c for c in (await db.scalars(select(Collection))).all()}
    by_id = {c.id: c for c in by_slug.values()}
    for address, o in offers.items():
        m = re.match(r"(.+?)\s*#(\d+)$", o["nft_name"])
        if not m:
            continue
        slug = slugify(m[1])
        col = by_id.get(cols.get(o.get("collection_address"))) or by_slug.get(slug) or by_slug.get(slug + "s")
        if not col:
            continue
        if col.slug == slug + "s" and slug not in by_slug:   # Gift havolasi va rasmi birlikdagi nom bilan ochiladi
            del by_slug[col.slug]
            col.slug, col.name = slug, m[1]
            by_slug[slug] = col
        col_id = col.id
        attrs = {a["trait_type"].lower(): str(a["value"]) for a in o.get("attributes", [])}
        vals = {"nft_address": address, "model": attrs.get("model"), "backdrop": attrs.get("backdrop"), "symbol": attrs.get("symbol")}
        gift_id = await db.scalar(insert(Gift).values(collection_id=col_id, number=int(m[2]), **vals).on_conflict_do_update(
            index_elements=[Gift.collection_id, Gift.number], set_=vals).returning(Gift.id))
        live = await db.scalar(select(Listing).where(Listing.gift_id == gift_id, Listing.status.in_(
            ["pending", "active", "reserved", "rented"])).with_for_update(of=Listing))
        if live and (live.source != "marketapp" or live.status != ListingStatus.active):
            continue
        row = live or Listing(gift_id=gift_id, source="marketapp", status=ListingStatus.active)
        rent, sale = o.get("rent"), o.get("sale")
        row.provider_rent_nano, row.provider_sale_nano = rent, sale
        row.rent_price = provider_price_uzs(rent, cfg) if rent else None
        row.sale_price = provider_price_uzs(sale, cfg) if sale else None
        row.min_days, row.max_days = o.get("min_days", 1), min(o.get("max_days", 1), cfg["max_rent_days"])
        if rent and row.min_days > row.max_days:
            row.rent_price = None
            if not sale:
                continue
        row.synced_at = utcnow()
        db.add(row)
        count += 1
    await db.flush()
    await db.execute(update(Listing).where(Listing.source == "marketapp", Listing.status == "active", Listing.synced_at < started)
                     .values(status=ListingStatus.removed))
    if count and get_settings().is_test:   # haqiqiy Giftlar kelgach, demo sotuvchilar e'lonlari kerak emas
        await db.execute(update(Listing).where(Listing.source == "user", Listing.status == "active", Listing.seller_id.in_(
            select(User.id).where(User.is_demo))).values(status=ListingStatus.removed))
    log.info("MarketApp: %s ta e'lon", count)
    return count
