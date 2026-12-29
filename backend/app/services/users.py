from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import Admin, Gift, Listing, Role, Transaction, User
from ..util import utcnow
from .ledger import move

TEST_BALANCE, TEST_GIFTS = 2_000_000, 3


async def upsert_telegram_user(db: AsyncSession, tg: dict, **extra) -> User:
    values = {"username": tg.get("username"), "first_name": (tg.get("first_name") or "")[:128],
              "last_name": tg.get("last_name"), "last_seen_at": utcnow(), **extra}
    if tg.get("photo_url"):
        values["photo_url"] = tg["photo_url"]
    uid = await db.scalar(insert(User).values(telegram_id=tg["id"], balance=0, is_banned=False, **{
        "bot_started": False, "is_demo": False, **values})
        .on_conflict_do_update(index_elements=[User.telegram_id], set_=values).returning(User.id))
    user = await db.scalar(select(User).where(User.id == uid).execution_options(populate_existing=True))
    if tg["id"] in get_settings().owner_ids:
        await db.execute(insert(Admin).values(user_id=uid, role=Role.owner).on_conflict_do_update(
            index_elements=[Admin.user_id], set_={"role": Role.owner}))
    return user


async def give_test_starter(db: AsyncSession, user: User) -> None:
    """Test rejimi: har kim bir marta test balansi va demo sotuvchilardan bir nechta Gift oladi.

    Chaqiruvchi foydalanuvchi qatorini qulflagan bo'lishi kerak (upsert_telegram_user qulflaydi).
    """
    if not get_settings().is_test or await db.scalar(select(Transaction.id).where(
            Transaction.user_id == user.id, Transaction.ref_type == "test_starter").limit(1)):
        return
    await move(db, user.id, TEST_BALANCE, "adjustment", "test_starter", user.id, "Test balansi")
    free = (await db.scalars(select(Gift).join(User, User.id == Gift.owner_id).where(
        User.is_demo, ~select(Listing.id).where(Listing.gift_id == Gift.id).exists())
        .order_by(User.telegram_id.desc(), Gift.id).limit(TEST_GIFTS).with_for_update(of=Gift, skip_locked=True))).all()
    for g in free:
        g.owner_id, g.ownership_verified_at = user.id, utcnow()
    await db.flush()
