"""Gift rasmlari keshi: Fragment'dan bir marta olinadi, keyin o'z serverimizdan beriladi."""
import asyncio
import re

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, RedirectResponse

from ..auth.ratelimit import limit
from ..config import get_settings
from ..errors import not_found

router = APIRouter(prefix="/img", tags=["images"], dependencies=[Depends(limit("img", 1500, 60))])
SOURCES = {"gift": ("https://nft.fragment.com/gift/{}.medium.jpg", re.compile(r"[a-z0-9]{2,64}-\d{1,8}"), "jpg"),
           "collection": ("https://fragment.com/file/gifts/{}/thumb.webp", re.compile(r"[a-z0-9]{2,64}"), "webp")}
_slots = asyncio.Semaphore(8)
_http = httpx.AsyncClient(timeout=15)


@router.get("/{kind}/{slug}")
async def image(kind: str, slug: str):
    if kind not in SOURCES or not SOURCES[kind][1].fullmatch(slug):
        raise not_found("Rasm")
    url, _, ext = SOURCES[kind]
    url, path = url.format(slug), get_settings().upload_dir / "cache" / kind / f"{slug}.{ext}"
    if not path.exists():
        try:
            async with _slots:
                r = await _http.get(url)
        except httpx.HTTPError:
            return RedirectResponse(url)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/") or len(r.content) > 2_000_000:
            raise not_found("Rasm")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{id(r)}.tmp")
        tmp.write_bytes(r.content)
        tmp.replace(path)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=31536000, immutable"})
