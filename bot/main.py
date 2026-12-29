"""Telegram bot: ilovani ochish, admin havolasi, Stars to'lovlari.   python -m bot.main"""
import asyncio
import logging

from aiogram import Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, MenuButtonWebApp, Message, PreCheckoutQuery, WebAppInfo)
from sqlalchemy import select

from backend.app.auth import tokens
from backend.app.config import get_settings
from backend.app.db import Session
from backend.app.errors import AppError
from backend.app.models import Admin, Payment
from backend.app.services import payments, telegram
from backend.app.services.users import upsert_telegram_user

dp = Dispatcher()
s = get_settings()
https = s.public_url.startswith("https://")


async def save_user(m: Message):
    async with Session() as db, db.begin():
        return await upsert_telegram_user(db, m.from_user.model_dump(include={"id", "username", "first_name", "last_name"}), bot_started=True)


@dp.message(CommandStart())
async def start(m: Message):
    await save_user(m)
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Bozorni ochish", web_app=WebAppInfo(url=s.public_url))]]) if https else None
    await m.answer(f"{s.app_name} — Telegram Giftlarini sotib olish, sotish va ijaraga berish.\n\nBitimlar bo'yicha xabarlar shu yerga keladi."
                   + ("" if https else "\n\nTugma chiqishi uchun PUBLIC_URL https bo'lishi kerak."), reply_markup=kb)


@dp.message(Command("admin"), F.chat.type == "private")
async def admin(m: Message):
    user = await save_user(m)
    async with Session() as db:
        if not await db.scalar(select(Admin.id).where(Admin.user_id == user.id)):
            return await m.answer("Bu buyruq faqat administratorlar uchun.")
    code = tokens.issue(user.id, "admin_login", 300)
    await m.answer(f"Admin panel havolasi 5 daqiqa ishlaydi. Hech kimga yubormang:\n{s.public_url}/admin/#code={code}", disable_web_page_preview=True)


@dp.message(Command("paysupport"))
async def paysupport(m: Message):
    await m.answer("To'lov bo'yicha savol bo'lsa, ilovada Profil → Yordam bo'limiga yozing.")


def payment_id(payload: str) -> int:
    kind, _, num = payload.partition(":")
    if kind != "pay" or not num.isdigit():
        raise AppError("Noto'g'ri to'lov")
    return int(num)


@dp.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    try:
        async with Session() as db:
            p = await db.get(Payment, payment_id(q.invoice_payload))
        ok = bool(p and p.provider == "stars" and p.status == "created" and q.currency == "XTR"
                  and p.stars_amount == q.total_amount and p.user.telegram_id == q.from_user.id and not p.user.is_banned)
    except AppError:
        ok = False
    await q.answer(ok=ok, error_message=None if ok else "To'lov eskirgan. Ilovada qaytadan boshlang")


@dp.message(F.successful_payment)
async def paid(m: Message):
    pay = m.successful_payment
    async with Session() as db, db.begin():
        await payments.mark_paid(db, payment_id(pay.invoice_payload), pay.telegram_payment_charge_id, stars=pay.total_amount)


async def main(handle_signals: bool = True):
    bot = telegram.get_bot()
    if not bot:
        raise SystemExit("BOT_TOKEN .env faylida ko'rsatilmagan")
    if https:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Bozor", web_app=WebAppInfo(url=s.public_url)))
    await dp.start_polling(bot, handle_signals=handle_signals)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
