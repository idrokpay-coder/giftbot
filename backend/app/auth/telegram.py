"""Telegram Mini App initData tekshiruvi (core.telegram.org/bots/webapps)."""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from ..errors import AppError


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    return hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()


def validate_init_data(raw: str, bot_token: str, max_age: int, now: float | None = None) -> dict:
    """Imzo va muddatni tekshirib, `user` obyektini qaytaradi."""
    bad = AppError("Telegram ma'lumoti tasdiqlanmadi. Ilovani bot orqali qayta oching", 401, "bad_init_data")
    if not bot_token or not raw or len(raw) > 8192:
        raise bad
    pairs = parse_qsl(raw, keep_blank_values=True)
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise bad
    received = fields.pop("hash", "")
    if not hmac.compare_digest(sign_init_data(fields, bot_token).encode(), received.encode()):
        raise bad
    try:
        age = (now or time.time()) - int(fields["auth_date"])
        user = json.loads(fields["user"])
        user["id"] = int(user["id"])
    except (KeyError, ValueError, TypeError):
        raise bad
    if age > max_age or age < -60:
        raise AppError("Sessiya eskirgan. Ilovani qayta oching", 401, "init_data_expired")
    return user
