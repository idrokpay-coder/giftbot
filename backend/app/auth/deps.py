from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..errors import AppError
from ..models import Admin, Role, User
from ..util import utcnow
from . import ratelimit, tokens

DB = Annotated[AsyncSession, Depends(get_db)]

PERMISSIONS: dict[str, set[str]] = {
    Role.owner: {"*"},
    Role.manager: {"stats", "users.view", "users.edit", "listings", "orders.view", "orders.edit", "payments.view",
                   "payments.edit", "withdrawals", "settings.view", "settings.edit", "announcements", "support", "audit"},
    Role.moderator: {"stats", "users.view", "users.edit", "listings", "orders.view", "announcements", "support"},
    Role.finance: {"stats", "users.view", "orders.view", "payments.view", "payments.edit", "withdrawals",
                   "settings.view", "audit"},
}


async def current_user(request: Request, db: DB) -> User:
    header = request.headers.get("authorization", "")
    if not header.startswith("Bearer "):
        raise AppError("Avval tizimga kiring", 401, "unauthorized")
    user = await db.get(User, tokens.read(header[7:]))
    if not user:
        raise AppError("Qayta kiring", 401, "unauthorized")
    if user.is_banned:
        raise AppError("Hisobingiz bloklangan" + (f": {user.ban_reason}" if user.ban_reason else ""), 403, "banned")
    ratelimit.hit(f"user:{user.id}", 240, 60)
    if user.last_seen_at < utcnow() - timedelta(minutes=5):
        user.last_seen_at = utcnow()
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def has_permission(role: str, perm: str) -> bool:
    perms = PERMISSIONS.get(role, set())
    return "*" in perms or perm in perms


def require(perm: str):
    """Admin roli har so'rovda bazadan o'qiladi: huquq olib tashlansa darhol kuchga kiradi."""
    async def dep(user: CurrentUser, db: DB) -> User:
        admin = await db.scalar(select(Admin).where(Admin.user_id == user.id))
        if not admin or not has_permission(admin.role, perm):
            raise AppError("Bu bo'lim uchun ruxsatingiz yo'q", 403, "forbidden")
        return user
    return dep
