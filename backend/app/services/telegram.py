"""Bot API bilan ishlash. Faqat rasmiy, hujjatlashtirilgan usullar ishlatiladi."""
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice, WebAppInfo

from ..config import get_settings
from ..errors import AppError

_bot: Bot | None = None


def get_bot() -> Bot | None:
    global _bot
    token = get_settings().bot_token
    if _bot is None and token:
        _bot = Bot(token, default=DefaultBotProperties(parse_mode=None))
    return _bot


async def close() -> None:
    global _bot
    if _bot:
        await _bot.session.close()
        _bot = None


async def owned_gifts(telegram_id: int) -> list[dict]:
    """Foydalanuvchi egalik qiladigan noyob Giftlar.

    exclude_from_blockchain: TON'dan profilga faqat *ko'rsatish* uchun ulangan (ijaradagi) Giftlar chiqarib
    tashlanadi, aks holda ijarachi birovning Giftini sotuvga qo'yishi mumkin edi.
    """
    bot = get_bot()
    if not bot:
        raise AppError("Bot ulanmagan, egalikni tekshirib bo'lmaydi", 503)
    out, offset = [], ""
    try:
        for _ in range(20):
            page = await bot.get_user_gifts(telegram_id, exclude_unlimited=True, exclude_limited_upgradable=True,
                                            exclude_limited_non_upgradable=True, exclude_from_blockchain=True,
                                            offset=offset, limit=100)
            for item in page.gifts:
                g = getattr(item, "gift", None)
                if item.type == "unique" and g and not getattr(g, "is_from_blockchain", False) and not getattr(g, "is_burned", False):
                    out.append({"slug": g.name.lower(), "name": g.base_name, "number": g.number, "model": g.model.name,
                                "backdrop": g.backdrop.name, "symbol": g.symbol.name})
            offset = page.next_offset or ""
            if not offset:
                break
    except TelegramAPIError as e:
        raise AppError("Telegram Giftlaringizni ko'rsatmadi. Botni ishga tushiring va Giftni profilingizda oching", 422) from e
    return out


async def owns(telegram_id: int, slug: str) -> bool:
    return any(g["slug"] == slug.lower() for g in await owned_gifts(telegram_id))


async def stars_invoice(payment_id: int, stars: int, amount_label: str) -> str:
    return await get_bot().create_invoice_link(
        title="Balansni to'ldirish", description=f"Balansga {amount_label} qo'shiladi", payload=f"pay:{payment_id}",
        provider_token="", currency="XTR", prices=[LabeledPrice(label="Balans", amount=stars)])


async def refund_stars(telegram_id: int, charge_id: str) -> None:
    try:
        await get_bot().refund_star_payment(telegram_id, charge_id)
    except TelegramAPIError as e:
        raise AppError(f"Telegram Stars qaytarishni rad etdi: {e.message}", 502) from e


async def available_gifts() -> list[dict]:
    return [{"telegram_gift_id": g.id, "emoji": g.sticker.emoji or "", "star_count": g.star_count,
             "remaining": g.remaining_count} for g in (await get_bot().get_available_gifts()).gifts]


async def send_star_gift(gift_id: str, recipient_id: int) -> None:
    await get_bot().send_gift(gift_id=gift_id, user_id=recipient_id)


async def send_message(telegram_id: int, text: str) -> str:
    """'sent' | 'failed' (qayta urinilmaydi). Vaqtinchalik xatolar yuqoriga uzatiladi."""
    s = get_settings()
    kb = None
    if s.public_url.startswith("https://"):
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Ilovani ochish", web_app=WebAppInfo(url=s.public_url))]])
    try:
        await get_bot().send_message(telegram_id, text, reply_markup=kb)
        return "sent"
    except (TelegramForbiddenError, TelegramBadRequest):
        return "failed"
