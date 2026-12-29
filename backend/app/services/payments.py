"""Balansni to'ldirish. To'lov faqat provayder serveri tasdiqlagandan keyin hisobga olinadi."""
import base64
import hashlib
import hmac
from datetime import timedelta
from urllib.parse import urlencode

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..errors import AppError
from ..models import Payment, PaymentStatus, User
from ..util import som, utcnow
from . import telegram
from .deals import lock
from .ledger import audit, move, notify
from .settings import get_all


def providers() -> list[dict]:
    s = get_settings()
    return [p for on, p in [
        (s.is_test, {"id": "test", "name": "Test to'lov", "hint": "Haqiqiy pul yechilmaydi"}),
        (s.stars_enabled, {"id": "stars", "name": "Telegram Stars", "hint": "Telegram ichida to'lanadi"}),
        (s.click_enabled, {"id": "click", "name": "Click", "hint": "Karta yoki Click hisobi"}),
        (s.payme_enabled, {"id": "payme", "name": "Payme", "hint": "Karta yoki Payme hisobi"})] if on]


async def create(db: AsyncSession, user: User, provider: str, amount: int) -> tuple[Payment, str | None]:
    if provider not in {p["id"] for p in providers()}:
        raise AppError("Bu to'lov usuli hozir ishlamaydi", 422)
    cfg = await get_all(db)
    if not cfg["min_topup"] <= amount <= cfg["max_topup"]:
        raise AppError(f"Summa {som(cfg['min_topup'])} dan {som(cfg['max_topup'])} gacha bo'lsin")
    open_count = await db.scalar(select(func.count()).select_from(Payment).where(
        Payment.user_id == user.id, Payment.status.in_(["created", "pending"]), Payment.created_at > utcnow() - timedelta(hours=1)))
    if open_count >= 10:
        raise AppError("Tugallanmagan to'lovlar ko'p. Bir soatdan keyin urinib ko'ring", 429)
    stars = None
    if provider == "stars":
        stars = -(-amount // cfg["star_topup_rate"])
        amount = stars * cfg["star_topup_rate"]
    p = Payment(user_id=user.id, provider=provider, amount=amount, stars_amount=stars, provider_data={})
    db.add(p)
    await db.flush()
    return p, await _pay_url(p)


async def _pay_url(p: Payment) -> str | None:
    s = get_settings()
    if p.provider == "click":
        return "https://my.click.uz/services/pay?" + urlencode({
            "service_id": s.click_service_id, "merchant_id": s.click_merchant_id, "amount": f"{p.amount}.00",
            "transaction_param": p.id, "return_url": s.public_url})
    if p.provider == "payme":
        raw = f"m={s.payme_merchant_id};ac.order_id={p.id};a={p.amount * 100};l=uz;c={s.public_url}"
        return f"{s.payme_checkout_url}/{base64.b64encode(raw.encode()).decode()}"
    if p.provider == "stars":
        return await telegram.stars_invoice(p.id, p.stars_amount, som(p.amount))
    return None


async def mark_paid(db: AsyncSession, payment_id: int, external_id: str, **data) -> Payment:
    """Qayta chaqirilsa ham pul bir marta qo'shiladi."""
    p = await lock(db, Payment, payment_id, "To'lov")
    if p.status == PaymentStatus.paid:
        return p
    if p.status not in (PaymentStatus.created, PaymentStatus.pending):
        raise AppError("To'lov bekor qilingan", 409)
    p.status, p.external_id, p.paid_at = PaymentStatus.paid, external_id, utcnow()
    p.provider_data = {**p.provider_data, **data}
    await db.flush()
    await move(db, p.user_id, p.amount, "topup", "payment", p.id, f"To'ldirish: {p.provider}")
    cfg = await get_all(db)
    day = await db.scalar(select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.user_id == p.user_id, Payment.paid_at > utcnow() - timedelta(days=1)))
    if day > cfg["fraud_daily_topup"]:
        p.flagged = f"24 soatda {som(day)} to'ldirildi"
        audit(db, None, "payment.flagged", "payment", p.id, {"day_total": int(day)})
    notify(db, p.user_id, "payment_paid", "Balans to'ldirildi", f"{som(p.amount)} qo'shildi.")
    return p


async def reverse(db: AsyncSession, p: Payment, reason: str) -> None:
    """To'langan pulni balansdan qaytarib oladi (balans yetarli bo'lsa)."""
    if p.status != PaymentStatus.paid:
        raise AppError("Faqat to'langan to'lovni qaytarish mumkin", 409)
    await move(db, p.user_id, -p.amount, "topup_refund", "payment", p.id, reason)
    p.status = PaymentStatus.refunded
    notify(db, p.user_id, "refund", "To'lov qaytarildi", f"{som(p.amount)} to'lov manbasiga qaytariladi. {reason}")


# ---------------------------------------------------------------- Click SHOP API
def click_signature(d: dict, complete: bool) -> str:
    parts = [d["click_trans_id"], d["service_id"], get_settings().click_secret_key, d["merchant_trans_id"]]
    parts += [d.get("merchant_prepare_id", "")] if complete else []
    parts += [d["amount"], d["action"], d["sign_time"]]
    return hashlib.md5("".join(parts).encode()).hexdigest()


async def click(db: AsyncSession, d: dict, action: str) -> dict:
    def reply(code: int, note: str, **extra):
        return {"click_trans_id": d.get("click_trans_id"), "merchant_trans_id": d.get("merchant_trans_id"),
                **extra, "error": code, "error_note": note}
    s = get_settings()
    if not s.click_enabled or any(k not in d for k in ("click_trans_id", "service_id", "merchant_trans_id", "amount",
                                                      "action", "sign_time", "sign_string")):
        return reply(-8, "Error in request from click")
    if d["service_id"] != s.click_service_id or not hmac.compare_digest(
            click_signature(d, action == "1").encode(), d["sign_string"].lower().encode()):
        return reply(-1, "SIGN CHECK FAILED!")
    if d["action"] != action:
        return reply(-3, "Action not found")
    try:
        p = await lock(db, Payment, int(d["merchant_trans_id"]), "To'lov")
        amount = float(d["amount"])
    except (AppError, ValueError):
        return reply(-5, "User does not exist")
    if p.provider != "click":
        return reply(-5, "User does not exist")
    if abs(amount - p.amount) > 0.01:
        return reply(-2, "Incorrect parameter amount")
    if p.status == PaymentStatus.paid:
        return reply(-4, "Already paid")
    if p.status in (PaymentStatus.cancelled, PaymentStatus.refunded):
        return reply(-9, "Transaction cancelled")
    if action == "0":
        p.status = PaymentStatus.pending
        p.provider_data = {**p.provider_data, "click_trans_id": d["click_trans_id"]}
        return reply(0, "Success", merchant_prepare_id=p.id)
    if d.get("merchant_prepare_id") != str(p.id) or p.provider_data.get("click_trans_id") != d["click_trans_id"]:
        return reply(-6, "Transaction does not exist")
    if int(d.get("error") or 0) < 0:
        p.status = PaymentStatus.cancelled
        return reply(-9, "Transaction cancelled")
    await mark_paid(db, p.id, d["click_trans_id"], click_paydoc_id=d.get("click_paydoc_id"))
    return reply(0, "Success", merchant_confirm_id=p.id)


# ---------------------------------------------------------------- Payme Merchant API
class PaymeError(Exception):
    def __init__(self, code: int, message: str, data=None):
        self.body = {"code": code, "message": {"uz": message, "ru": message, "en": message}, "data": data}


PAYME_TIMEOUT_MS = 43_200_000
_ms = lambda: int(utcnow().timestamp() * 1000)


def payme_authorized(header: str) -> bool:
    expected = "Basic " + base64.b64encode(f"Paycom:{get_settings().payme_key}".encode()).decode()
    return get_settings().payme_enabled and hmac.compare_digest(header.encode(), expected.encode())


async def payme(db: AsyncSession, method: str, params: dict) -> dict:
    handler = {"CheckPerformTransaction": _pm_check, "CreateTransaction": _pm_create, "PerformTransaction": _pm_perform,
               "CancelTransaction": _pm_cancel, "CheckTransaction": _pm_status, "GetStatement": _pm_statement}.get(method)
    if not handler:
        raise PaymeError(-32601, "Metod topilmadi", method)
    try:
        return await handler(db, params)
    except (KeyError, TypeError, ValueError):
        raise PaymeError(-32600, "So'rov noto'g'ri")


async def _pm_order(db, params) -> Payment:
    try:
        p = await lock(db, Payment, int(params["account"]["order_id"]), "To'lov")
    except (AppError, ValueError, KeyError, TypeError):
        raise PaymeError(-31050, "Buyurtma topilmadi", "order_id")
    if p.provider != "payme":
        raise PaymeError(-31050, "Buyurtma topilmadi", "order_id")
    if params["amount"] != p.amount * 100:
        raise PaymeError(-31001, "Summa noto'g'ri")
    return p


async def _pm_check(db, params):
    p = await _pm_order(db, params)
    if p.status != PaymentStatus.created:
        raise PaymeError(-31051, "Buyurtma to'lovga tayyor emas", "order_id")
    return {"allow": True}


async def _pm_find(db, params) -> Payment:
    p = await db.scalar(select(Payment).where(Payment.provider == "payme", Payment.external_id == str(params["id"]))
                        .with_for_update(of=Payment).execution_options(populate_existing=True))
    if not p:
        raise PaymeError(-31003, "Tranzaksiya topilmadi")
    return p


async def _pm_expire(db, p: Payment) -> bool:
    d = p.provider_data
    if d["state"] == 1 and _ms() - d["time"] > PAYME_TIMEOUT_MS:
        p.status = PaymentStatus.cancelled
        p.provider_data = {**d, "state": -1, "reason": 4, "cancel_time": _ms()}
        return True
    return False


async def _pm_create(db, params):
    tid = str(params["id"])
    p = await db.scalar(select(Payment).where(Payment.provider == "payme", Payment.external_id == tid).with_for_update(of=Payment))
    if p:
        if p.provider_data["state"] != 1 or await _pm_expire(db, p):
            raise PaymeError(-31008, "Amalni bajarib bo'lmaydi")
    else:
        p = await _pm_order(db, params)
        if p.status != PaymentStatus.created:
            raise PaymeError(-31051, "Buyurtma boshqa to'lov bilan band", "order_id")
        p.status, p.external_id = PaymentStatus.pending, tid
        p.provider_data = {"time": int(params["time"]), "create_time": _ms(), "perform_time": 0, "cancel_time": 0, "state": 1, "reason": None}
    return {"create_time": p.provider_data["create_time"], "transaction": str(p.id), "state": 1}


async def _pm_perform(db, params):
    p = await _pm_find(db, params)
    if p.provider_data["state"] == 1:
        if await _pm_expire(db, p):
            raise PaymeError(-31008, "Tranzaksiya muddati o'tgan")
        await mark_paid(db, p.id, p.external_id, state=2, perform_time=_ms())
    elif p.provider_data["state"] != 2:
        raise PaymeError(-31008, "Amalni bajarib bo'lmaydi")
    return {"transaction": str(p.id), "perform_time": p.provider_data["perform_time"], "state": 2}


async def _pm_cancel(db, params):
    p = await _pm_find(db, params)
    state = p.provider_data["state"]
    if state > 0:
        if state == 2:
            try:
                async with db.begin_nested():
                    await reverse(db, p, "Payme orqali bekor qilindi")
            except AppError:
                raise PaymeError(-31007, "Mablag' ishlatilgan, bekor qilib bo'lmaydi")
        else:
            p.status = PaymentStatus.cancelled
        p.provider_data = {**p.provider_data, "state": -state, "reason": params.get("reason"), "cancel_time": _ms()}
    return {"transaction": str(p.id), "cancel_time": p.provider_data["cancel_time"], "state": p.provider_data["state"]}


async def _pm_status(db, params):
    p = await _pm_find(db, params)
    return {**{k: p.provider_data[k] for k in ("create_time", "perform_time", "cancel_time", "state", "reason")}, "transaction": str(p.id)}


async def _pm_statement(db, params):
    lo, hi = int(params["from"]), int(params["to"])
    t = Payment.provider_data["time"].as_float()
    rows = (await db.scalars(select(Payment).where(Payment.provider == "payme", Payment.external_id.is_not(None),
                                                   t.between(lo, hi)).order_by(t))).all()
    return {"transactions": [{"id": p.external_id, "amount": p.amount * 100, "account": {"order_id": str(p.id)}, "transaction": str(p.id),
                              **{k: p.provider_data[k] for k in ("time", "create_time", "perform_time", "cancel_time", "state", "reason")}}
                             for p in rows]}
