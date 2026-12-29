"""Balansni o'zgartiradigan yagona joy."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import AppError
from ..models import AuditLog, Commission, Notification, Transaction, User
from ..util import som


async def move(db: AsyncSession, user_id: int, amount: int, kind: str, ref_type: str, ref_id: int, note: str = "") -> Transaction:
    """Musbat summa qo'shadi, manfiy yechadi. Foydalanuvchi qatori qulflanadi; bir amal ikki marta o'tmaydi."""
    user = await db.scalar(select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise AppError("Foydalanuvchi topilmadi", 404)
    if user.balance + amount < 0:
        raise AppError(f"Balans yetarli emas. Yana {som(-(user.balance + amount))} kerak", 402, "insufficient_balance")
    user.balance += amount
    row = Transaction(user_id=user_id, kind=kind, amount=amount, balance_after=user.balance,
                      ref_type=ref_type, ref_id=ref_id, note=note)
    db.add(row)
    try:
        await db.flush()
    except IntegrityError as e:
        raise AppError("Bu amal allaqachon bajarilgan", 409, "duplicate") from e
    return row


def earn(db: AsyncSession, ref_type: str, ref_id: int, base: int, pct, amount: int) -> None:
    db.add(Commission(ref_type=ref_type, ref_id=ref_id, base_amount=base, pct=pct, amount=amount))


def notify(db: AsyncSession, user_id: int | None, kind: str, title: str, body: str = "") -> None:
    if user_id:
        db.add(Notification(user_id=user_id, kind=kind, title=title, body=body))


def audit(db: AsyncSession, actor_id: int | None, action: str, entity: str, entity_id="", data: dict | None = None, ip: str | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, entity=entity, entity_id=str(entity_id), data=data or {}, ip=ip))
