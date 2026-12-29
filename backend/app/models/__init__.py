"""Ma'lumotlar bazasi modellari. Barcha summalar butun so'mda (BIGINT) saqlanadi."""
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric,
                        String, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..db import Base


class Role(StrEnum):
    owner = "owner"
    manager = "manager"
    moderator = "moderator"
    finance = "finance"


class ListingStatus(StrEnum):
    pending = "pending"      # admin tasdig'ini kutmoqda
    active = "active"
    reserved = "reserved"    # sotuv jarayonida
    rented = "rented"
    sold = "sold"
    rejected = "rejected"
    removed = "removed"


class RentalStatus(StrEnum):
    processing = "processing"      # to'langan, Gift berilmoqda
    needs_review = "needs_review"  # blokcheyn natijasi noaniq: admin tekshiradi
    active = "active"
    returning = "returning"        # muddat tugadi, qaytarilmoqda
    completed = "completed"
    refunded = "refunded"


class SaleStatus(StrEnum):
    awaiting_transfer = "awaiting_transfer"  # pul ushlab turilibdi, sotuvchi Giftni o'tkazadi
    processing = "processing"
    needs_review = "needs_review"
    disputed = "disputed"
    completed = "completed"
    refunded = "refunded"


class PaymentStatus(StrEnum):
    created = "created"
    pending = "pending"
    paid = "paid"
    cancelled = "cancelled"
    refunded = "refunded"


class WithdrawalStatus(StrEnum):
    pending = "pending"
    approved = "approved"
    paid = "paid"
    rejected = "rejected"


class Stamp:
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


def fk(target: str, **kw):
    return mapped_column(BigInteger, ForeignKey(target, ondelete=kw.pop("ondelete", "RESTRICT")), index=True, **kw)


def status(default):
    return mapped_column(String(24), default=default, index=True)


class User(Stamp, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("balance >= 0", name="balance_non_negative"),)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)
    username: Mapped[str | None] = mapped_column(String(64), index=True)
    first_name: Mapped[str] = mapped_column(String(128), default="")
    last_name: Mapped[str | None] = mapped_column(String(128))
    photo_url: Mapped[str | None] = mapped_column(Text)
    balance: Mapped[int] = mapped_column(BigInteger, default=0)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)
    ban_reason: Mapped[str | None] = mapped_column(Text)
    bot_started: Mapped[bool] = mapped_column(Boolean, default=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class Admin(Stamp, Base):
    __tablename__ = "admins"
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    role: Mapped[str] = mapped_column(String(16))
    user: Mapped[User] = relationship(lazy="joined")


class Collection(Stamp, Base):
    __tablename__ = "collections"
    slug: Mapped[str] = mapped_column(String(64), unique=True)   # t.me/nft/<slug>-<raqam>
    name: Mapped[str] = mapped_column(String(128), index=True)
    ton_address: Mapped[str | None] = mapped_column(String(80), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Gift(Stamp, Base):
    """Bitta noyob NFT Gift (kolleksiya + raqam)."""
    __tablename__ = "gifts"
    __table_args__ = (UniqueConstraint("collection_id", "number"),)
    collection_id: Mapped[int] = fk("collections.id")
    number: Mapped[int] = mapped_column(Integer)
    model: Mapped[str | None] = mapped_column(String(128))
    backdrop: Mapped[str | None] = mapped_column(String(128))
    symbol: Mapped[str | None] = mapped_column(String(128))
    image_url: Mapped[str | None] = mapped_column(Text)
    nft_address: Mapped[str | None] = mapped_column(String(80), unique=True)
    owner_id: Mapped[int | None] = fk("users.id", nullable=True)
    ownership_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collection: Mapped[Collection] = relationship(lazy="joined")

    @property
    def slug(self) -> str:
        return f"{self.collection.slug}-{self.number}"


class Listing(Stamp, Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint("sale_price IS NOT NULL OR rent_price IS NOT NULL", name="has_price"),
        CheckConstraint("sale_price > 0 AND rent_price > 0", name="positive_price"),
        Index("uq_listings_live_gift", "gift_id", unique=True,
              postgresql_where=text("status IN ('pending','active','reserved','rented')")),
        Index("ix_listings_status_sale_price", "status", "sale_price"),
        Index("ix_listings_status_rent_price", "status", "rent_price"),
    )
    gift_id: Mapped[int] = fk("gifts.id")
    seller_id: Mapped[int | None] = fk("users.id", nullable=True)   # NULL: tashqi bozor (MarketApp)
    source: Mapped[str] = mapped_column(String(16), default="user", index=True)  # user | marketapp
    sale_price: Mapped[int | None] = mapped_column(BigInteger)
    rent_price: Mapped[int | None] = mapped_column(BigInteger)       # 1 kun uchun
    min_days: Mapped[int] = mapped_column(Integer, default=1)
    max_days: Mapped[int] = mapped_column(Integer, default=30)
    provider_sale_nano: Mapped[int | None] = mapped_column(Numeric(30, 0))
    provider_rent_nano: Mapped[int | None] = mapped_column(Numeric(30, 0))
    provider_discount: Mapped[float | None] = mapped_column(Numeric(5, 2))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = status(ListingStatus.pending)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    gift: Mapped[Gift] = relationship(lazy="joined")
    seller: Mapped[User | None] = relationship(lazy="joined")


class Rental(Stamp, Base):
    __tablename__ = "rentals"
    __table_args__ = (Index("uq_rentals_idem", "renter_id", "idempotency_key", unique=True),
                      CheckConstraint("days > 0", name="days_positive"))
    listing_id: Mapped[int] = fk("listings.id")
    renter_id: Mapped[int] = fk("users.id")
    owner_id: Mapped[int | None] = fk("users.id", nullable=True)
    days: Mapped[int] = mapped_column(Integer)
    daily_price: Mapped[int] = mapped_column(BigInteger)
    total: Mapped[int] = mapped_column(BigInteger)
    commission_pct: Mapped[float] = mapped_column(Numeric(5, 2))
    commission: Mapped[int] = mapped_column(BigInteger)
    owner_amount: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = status(RentalStatus.processing)
    fulfillment: Mapped[str] = mapped_column(String(16))  # simulated | marketapp | manual
    provider_ref: Mapped[str | None] = mapped_column(Text)
    display_status: Mapped[str] = mapped_column(String(16), default="none")  # none | shown
    note: Mapped[str | None] = mapped_column(Text)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reminder_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    idempotency_key: Mapped[str] = mapped_column(String(64))
    listing: Mapped[Listing] = relationship(lazy="joined")
    renter: Mapped[User] = relationship(lazy="joined", foreign_keys=[renter_id])
    owner: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[owner_id])


class Sale(Stamp, Base):
    __tablename__ = "sales"
    __table_args__ = (Index("uq_sales_idem", "buyer_id", "idempotency_key", unique=True),)
    listing_id: Mapped[int] = fk("listings.id")
    buyer_id: Mapped[int] = fk("users.id")
    seller_id: Mapped[int | None] = fk("users.id", nullable=True)
    price: Mapped[int] = mapped_column(BigInteger)
    commission_pct: Mapped[float] = mapped_column(Numeric(5, 2))
    commission: Mapped[int] = mapped_column(BigInteger)
    seller_amount: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = status(SaleStatus.awaiting_transfer)
    fulfillment: Mapped[str] = mapped_column(String(16))
    provider_ref: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    seller_marked_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    listing: Mapped[Listing] = relationship(lazy="joined")
    buyer: Mapped[User] = relationship(lazy="joined", foreign_keys=[buyer_id])
    seller: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[seller_id])


class Transaction(Stamp, Base):
    """Balans daftari. Yozuvlar o'zgartirilmaydi; balans = yozuvlar yig'indisi."""
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("kind", "ref_type", "ref_id", "user_id"),)
    user_id: Mapped[int] = fk("users.id")
    kind: Mapped[str] = mapped_column(String(32), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
    balance_after: Mapped[int] = mapped_column(BigInteger)
    ref_type: Mapped[str] = mapped_column(String(24))
    ref_id: Mapped[int] = mapped_column(BigInteger)
    note: Mapped[str] = mapped_column(Text, default="")
    user: Mapped[User] = relationship(lazy="joined")


class Payment(Stamp, Base):
    __tablename__ = "payments"
    __table_args__ = (UniqueConstraint("provider", "external_id"), CheckConstraint("amount > 0", name="amount_positive"))
    user_id: Mapped[int] = fk("users.id")
    provider: Mapped[str] = mapped_column(String(16), index=True)    # test | click | payme | stars
    amount: Mapped[int] = mapped_column(BigInteger)
    stars_amount: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = status(PaymentStatus.created)
    external_id: Mapped[str | None] = mapped_column(String(128))
    provider_data: Mapped[dict] = mapped_column(JSONB, default=dict)
    flagged: Mapped[str | None] = mapped_column(Text)                # firibgarlik tekshiruvi izohi
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    user: Mapped[User] = relationship(lazy="joined")


class Commission(Stamp, Base):
    """Platforma ishlab topgan har bir komissiya yoki ustama."""
    __tablename__ = "commissions"
    __table_args__ = (UniqueConstraint("ref_type", "ref_id"),)
    ref_type: Mapped[str] = mapped_column(String(16), index=True)    # rental | sale | shop
    ref_id: Mapped[int] = mapped_column(BigInteger)
    base_amount: Mapped[int] = mapped_column(BigInteger)
    pct: Mapped[float] = mapped_column(Numeric(6, 2))
    amount: Mapped[int] = mapped_column(BigInteger)


class Withdrawal(Stamp, Base):
    __tablename__ = "withdrawals"
    user_id: Mapped[int] = fk("users.id")
    amount: Mapped[int] = mapped_column(BigInteger)
    card_number: Mapped[str] = mapped_column(String(19))
    card_holder: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = status(WithdrawalStatus.pending)
    note: Mapped[str | None] = mapped_column(Text)
    processed_by: Mapped[int | None] = fk("users.id", nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user: Mapped[User] = relationship(lazy="joined", foreign_keys=[user_id])


class Favorite(Stamp, Base):
    __tablename__ = "favorites"
    __table_args__ = (UniqueConstraint("user_id", "gift_id"),)
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE")
    gift_id: Mapped[int] = fk("gifts.id", ondelete="CASCADE")


class Rating(Stamp, Base):
    """Bitim tugagach qo'yiladigan 1-5 baho."""
    __tablename__ = "ratings"
    __table_args__ = (UniqueConstraint("author_id", "ref_type", "ref_id"), CheckConstraint("score BETWEEN 1 AND 5", name="score_range"))
    author_id: Mapped[int] = fk("users.id", ondelete="CASCADE")
    target_id: Mapped[int] = fk("users.id", ondelete="CASCADE")
    ref_type: Mapped[str] = mapped_column(String(16))
    ref_id: Mapped[int] = mapped_column(BigInteger)
    score: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(String(300), default="")


class Notification(Stamp, Base):
    """Navbat: worker Telegramga yuboradi, ilovada ham ko'rinadi."""
    __tablename__ = "notifications"
    user_id: Mapped[int] = fk("users.id", ondelete="CASCADE")
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery: Mapped[str] = mapped_column(String(12), default="queued", index=True)  # queued | sent | failed | skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AuditLog(Stamp, Base):
    __tablename__ = "audit_logs"
    actor_id: Mapped[int | None] = fk("users.id", nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64), default="")
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))
    actor: Mapped[User | None] = relationship(lazy="joined")


class Announcement(Stamp, Base):
    __tablename__ = "announcements"
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class StarGift(Stamp, Base):
    """Telegram do'konidagi oddiy (NFT bo'lmagan) Giftlar: getAvailableGifts orqali yangilanadi."""
    __tablename__ = "star_gifts"
    telegram_gift_id: Mapped[str] = mapped_column(String(64), unique=True)
    emoji: Mapped[str] = mapped_column(String(16), default="")
    star_count: Mapped[int] = mapped_column(Integer)
    remaining: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ShopOrder(Stamp, Base):
    """Stars, Premium va oddiy Gift buyurtmalari."""
    __tablename__ = "shop_orders"
    __table_args__ = (Index("uq_shop_orders_idem", "user_id", "idempotency_key", unique=True),)
    user_id: Mapped[int] = fk("users.id")
    product: Mapped[str] = mapped_column(String(16))          # stars | premium | gift
    quantity: Mapped[int] = mapped_column(Integer)            # stars soni yoki oy
    star_gift_id: Mapped[int | None] = fk("star_gifts.id", nullable=True)
    recipient: Mapped[str] = mapped_column(String(64))
    price: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = status("processing")                # processing | needs_review | completed | refunded
    fulfillment: Mapped[str] = mapped_column(String(16))
    provider_ref: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str] = mapped_column(String(64))
    user: Mapped[User] = relationship(lazy="joined")
    star_gift: Mapped[StarGift | None] = relationship(lazy="joined")


class SupportTicket(Stamp, Base):
    __tablename__ = "support_tickets"
    user_id: Mapped[int] = fk("users.id")
    message: Mapped[str] = mapped_column(Text)
    reply: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = status("open")
    user: Mapped[User] = relationship(lazy="joined")
