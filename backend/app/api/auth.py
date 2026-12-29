from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..auth import tokens
from ..auth.deps import DB
from ..auth.ratelimit import limit
from ..auth.telegram import validate_init_data
from ..config import get_settings
from ..errors import AppError
from ..models import User
from ..services.users import upsert_telegram_user

router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(limit("auth", 30, 60))])


class InitData(BaseModel):
    init_data: str = Field(max_length=8192)


class Code(BaseModel):
    code: str = Field(max_length=512)


class Demo(BaseModel):
    telegram_id: int


@router.post("/telegram")
async def telegram_login(body: InitData, db: DB):
    s = get_settings()
    tg = validate_init_data(body.init_data, s.bot_token, s.init_data_max_age)
    user = await upsert_telegram_user(db, tg)
    if user.is_banned:
        raise AppError("Hisobingiz bloklangan", 403, "banned")
    return {"token": tokens.issue(user.id)}


@router.post("/code")
async def code_login(body: Code, db: DB):
    """Botdagi /admin buyrug'i bergan 5 daqiqalik havola orqali brauzerda kirish."""
    user = await db.get(User, tokens.read(body.code, "admin_login"))
    if not user or user.is_banned:
        raise AppError("Kirish rad etildi", 403)
    return {"token": tokens.issue(user.id, ttl=8 * 3600)}


@router.get("/demo")
async def demo_users(db: DB):
    if not get_settings().demo_login:
        raise AppError("Topilmadi", 404)
    users = (await db.scalars(select(User).where(User.is_demo).order_by(User.id).limit(4))).all()
    return [{"telegram_id": u.telegram_id, "name": u.first_name} for u in users]


@router.post("/demo")
async def demo_login(body: Demo, db: DB):
    """Faqat test rejimi: Telegramsiz demo hisobga kirish."""
    if not get_settings().demo_login:
        raise AppError("Topilmadi", 404)
    user = await db.scalar(select(User).where(User.telegram_id == body.telegram_id, User.is_demo))
    if not user:
        raise AppError("Demo foydalanuvchi topilmadi", 404)
    return {"token": tokens.issue(user.id)}
