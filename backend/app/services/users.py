from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..models import Admin, Role, User
from ..util import utcnow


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
