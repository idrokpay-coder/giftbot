"""Admin istalgan payt o'zgartiradigan platforma sozlamalari."""
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import AppError
from ..models import SystemSetting

# kalit: (standart, tur, eng kam, eng ko'p, guruh, nomi)
SPEC: dict[str, tuple] = {
    "rental_commission_pct": (10, "pct", 0, 90, "Komissiya", "Ijara komissiyasi"),
    "sale_commission_pct": (5, "pct", 0, 90, "Komissiya", "Sotuv komissiyasi"),
    "seller_commission_pct": (0, "pct", 0, 50, "Komissiya", "Sotuvchidan qo'shimcha komissiya"),
    "provider_markup_pct": (15, "pct", 0, 300, "Komissiya", "Tashqi bozor Giftlariga ustama"),
    "min_rent_price": (5_000, "som", 1, 10**9, "Narx chegaralari", "Eng kam ijara narxi (1 kun)"),
    "min_sale_price": (20_000, "som", 1, 10**10, "Narx chegaralari", "Eng kam sotuv narxi"),
    "max_rent_days": (30, "int", 1, 180, "Narx chegaralari", "Eng uzoq ijara muddati (kun)"),
    "min_withdrawal": (50_000, "som", 1, 10**9, "To'lovlar", "Eng kam yechish summasi"),
    "min_topup": (5_000, "som", 1000, 10**9, "To'lovlar", "Eng kam to'ldirish summasi"),
    "max_topup": (20_000_000, "som", 1000, 10**10, "To'lovlar", "Eng ko'p to'ldirish summasi"),
    "fraud_daily_topup": (30_000_000, "som", 1000, 10**11, "To'lovlar", "Kunlik to'ldirish shubha chegarasi"),
    "ton_rate": (40_000, "som", 1, 10**8, "Kurslar", "1 TON (GRAM) narxi"),
    "star_topup_rate": (150, "som", 1, 10**6, "Kurslar", "Stars bilan to'ldirish: 1 Star qiymati"),
    "star_price": (230, "som", 1, 10**6, "Do'kon", "1 Star sotuv narxi"),
    "premium_3_price": (190_000, "som", 1, 10**9, "Do'kon", "Premium 3 oy"),
    "premium_6_price": (250_000, "som", 1, 10**9, "Do'kon", "Premium 6 oy"),
    "premium_12_price": (430_000, "som", 1, 10**9, "Do'kon", "Premium 12 oy"),
    "shop_enabled": (True, "bool", None, None, "Do'kon", "Do'kon ochiq"),
    "listing_approval": (True, "bool", None, None, "Bitimlar", "E'lonlarni admin tasdiqlaydi"),
    "transfer_hours": (24, "int", 1, 168, "Bitimlar", "Sotuvchi Giftni topshirish muddati (soat)"),
    "reminder_hours": (3, "int", 1, 48, "Bitimlar", "Ijara tugashi haqida eslatma (soat oldin)"),
    "support_username": ("", "text", None, 64, "Boshqa", "Yordam uchun Telegram username"),
}


async def get_all(db: AsyncSession) -> dict:
    saved = {s.key: s.value["v"] for s in (await db.scalars(select(SystemSetting))).all()}
    return {k: saved.get(k, spec[0]) for k, spec in SPEC.items()}


def clean(key: str, value):
    if key not in SPEC:
        raise AppError(f"Noma'lum sozlama: {key}")
    _, kind, lo, hi, _, label = SPEC[key]
    if kind == "bool":
        if not isinstance(value, bool):
            raise AppError(f"{label}: ha yoki yo'q bo'lishi kerak")
        return value
    if kind == "text":
        value = str(value).strip().lstrip("@")
        if len(value) > hi:
            raise AppError(f"{label}: juda uzun")
        return value
    try:
        num = Decimal(str(value))
        if not num.is_finite():
            raise InvalidOperation
    except InvalidOperation:
        raise AppError(f"{label}: raqam kiriting")
    if kind != "pct" and num != num.to_integral_value():
        raise AppError(f"{label}: butun son kiriting")
    if not lo <= num <= hi:
        raise AppError(f"{label}: {lo} dan {hi} gacha bo'lsin")
    return round(float(num), 2) if kind == "pct" else int(num)


async def update(db: AsyncSession, changes: dict) -> dict:
    before = await get_all(db)
    new = {**before, **{k: clean(k, v) for k, v in changes.items()}}
    if new["min_topup"] > new["max_topup"]:
        raise AppError("Eng kam to'ldirish summasi eng ko'pidan katta bo'lmasin")
    if new["sale_commission_pct"] + new["seller_commission_pct"] > 95:
        raise AppError("Sotuv komissiyalari yig'indisi 95% dan oshmasin")
    for k in changes:
        await db.merge(SystemSetting(key=k, value={"v": new[k]}))
    return {k: {"old": before[k], "new": new[k]} for k in changes if before[k] != new[k]}
