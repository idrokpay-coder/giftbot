"""Xotiradagi sirg'aluvchi oyna limiti. Bir nechta API nusxasi uchun nginx yoki Redis limiti ham qo'ying."""
import time
from collections import defaultdict, deque

from fastapi import Request

from ..config import get_settings
from ..errors import AppError

_hits: dict[str, deque] = defaultdict(deque)
enabled = True


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[-1].strip()   # oxirgisini bizning proxy qo'shadi
    return request.client.host if request.client else "?"


def hit(key: str, limit: int, window: int) -> None:
    if not enabled:
        return
    now = time.monotonic()
    q = _hits[key]
    while q and q[0] < now - window:
        q.popleft()
    if len(q) >= limit:
        raise AppError("Juda ko'p so'rov. Birozdan keyin urinib ko'ring", 429, "rate_limited")
    q.append(now)
    if len(_hits) > 50_000:
        for k in [k for k, v in _hits.items() if not v or v[-1] < now - 3600]:
            del _hits[k]


def limit(name: str, count: int, window: int):
    async def dep(request: Request):
        hit(f"{name}:{client_ip(request)}", count, window)
    return dep
