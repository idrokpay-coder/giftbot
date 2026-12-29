"""To'lov tizimlari serverlari chaqiradigan manzillar."""
import logging

from fastapi import APIRouter, Request

from ..auth.deps import DB
from ..services import payments

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
log = logging.getLogger("payments")


@router.post("/click/prepare")
async def click_prepare(request: Request, db: DB):
    return await payments.click(db, {k: str(v) for k, v in (await request.form()).items()}, "0")


@router.post("/click/complete")
async def click_complete(request: Request, db: DB):
    return await payments.click(db, {k: str(v) for k, v in (await request.form()).items()}, "1")


@router.post("/payme")
async def payme(request: Request, db: DB):
    """JSON-RPC. HTTP holati doim 200, xato javob ichida bo'ladi."""
    rid = None
    try:
        try:
            body = await request.json()
            rid, method, params = body.get("id"), body["method"], body.get("params") or {}
        except (ValueError, KeyError, AttributeError):
            raise payments.PaymeError(-32700, "JSON xato")
        if not payments.payme_authorized(request.headers.get("authorization", "")):
            raise payments.PaymeError(-32504, "Ruxsat yo'q")
        return {"jsonrpc": "2.0", "id": rid, "result": await payments.payme(db, method, params)}
    except payments.PaymeError as e:
        return {"jsonrpc": "2.0", "id": rid, "error": e.body}
