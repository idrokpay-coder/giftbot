"""Imzolangan qisqa sessiya tokenlari (HMAC-SHA256)."""
import base64
import hashlib
import hmac
import json
import time

from ..config import get_settings
from ..errors import AppError


def _sign(body: bytes) -> str:
    return hmac.new(get_settings().secret_key.encode(), body, hashlib.sha256).hexdigest()


def issue(user_id: int, purpose: str = "session", ttl: int | None = None) -> str:
    ttl = ttl or get_settings().session_hours * 3600
    body = base64.urlsafe_b64encode(json.dumps({"u": user_id, "p": purpose, "e": int(time.time()) + ttl}).encode())
    return f"{body.decode()}.{_sign(body)}"


def read(token: str, purpose: str = "session") -> int:
    try:
        body, sig = token.split(".")
        if not hmac.compare_digest(_sign(body.encode()).encode(), sig.encode()):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(body))
        if data["p"] != purpose or data["e"] < time.time():
            raise ValueError
        return int(data["u"])
    except (ValueError, KeyError, TypeError):
        raise AppError("Qayta kiring", 401, "unauthorized")
