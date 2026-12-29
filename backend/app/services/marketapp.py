"""MarketApp API mijozi (https://api.marketapp.ws/docs). Uchinchi tomon xizmati, Telegramga tegishli emas."""
import httpx

from ..config import get_settings
from ..errors import AppError

NANO = 10**9


class MarketAppError(AppError):
    def __init__(self, message: str):
        super().__init__(message, 502, "provider_error")


class MarketApp:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        s = get_settings()
        self.http = httpx.AsyncClient(base_url=s.marketapp_url, headers={"Authorization": s.marketapp_token},
                                      timeout=30, transport=transport)

    async def _call(self, method: str, path: str, **kw) -> dict | list:
        try:
            r = await self.http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise MarketAppError("Ijara xizmati javob bermadi") from e
        if r.status_code >= 400:
            raise MarketAppError(f"Ijara xizmati xatosi ({r.status_code}): {r.text[:200]}")
        return r.json()

    async def gift_collections(self): return await self._call("GET", "/v1/collections/gifts/")

    async def _pages(self, path: str, max_pages: int, **params):
        cursor = None
        for _ in range(max_pages):
            page = await self._call("GET", path, params={"limit": 100, **params, **({"cursor": cursor} if cursor else {})})
            yield page["items"]
            cursor = page.get("cursor")
            if not cursor or not page["items"]:
                return

    def rentable(self, max_pages=10): return self._pages("/v1/rent/gifts/", max_pages)
    def on_sale(self, max_pages=10): return self._pages("/v1/gifts/onsale/", max_pages)

    async def nft(self, address: str) -> dict: return await self._call("GET", f"/v1/nfts/{address}/")

    async def my_rented(self, address: str) -> dict | None:
        async for items in self._pages("/v1/rent/my-rented/", 20):
            for i in items:
                if i["nft_address"] == address:
                    return i
        return None

    async def rent(self, address: str, days: int, nano_per_day: int) -> dict:
        r = await self._call("POST", f"/v1/rent/{address}/pay/", json={
            "duration": days * 86400, "price_per_day": str(nano_per_day), "sale_during_rent": False})
        return r["transaction"]

    async def buy(self, address: str, nano: int, currency: str = "GRAM") -> dict:
        return (await self._call("POST", "/v1/nfts/buy/", json={"data": [
            {"nft_address": address, "price": nano / NANO, "currency": currency}]}))["transaction"]

    async def buy_stars(self, username: str, quantity: int) -> dict:
        return (await self._call("POST", "/v1/fragment/stars/buy/", json={
            "username": username, "quantity": quantity, "currency": "GRAM"}))["transaction"]

    async def buy_premium(self, username: str, months: int) -> dict:
        return (await self._call("POST", "/v1/fragment/premium/buy/", json={
            "username": username, "months": months, "currency": "GRAM"}))["transaction"]

    # Ijaradagi Giftni mijozning Telegram profilida ko'rsatish
    async def tg_connect(self, customer: str): return await self._call("POST", "/v1/rent/tg/connect/", json={"customer_id": customer})
    async def tg_status(self, customer: str): return await self._call("GET", "/v1/rent/tg/status/", params={"customer_id": customer})
    async def tg_display(self, address: str, customer: str):
        return await self._call("POST", f"/v1/rent/tg/{address}/display/", json={"customer_id": customer})


_client: MarketApp | None = None


def client() -> MarketApp:
    global _client
    if not get_settings().marketapp_enabled:
        raise AppError("Tashqi bozor ulanmagan", 503)
    if _client is None:
        _client = MarketApp()
    return _client


def cost_nano(tx: dict) -> int:
    return sum(int(m["amount"]) for m in tx["messages"])
