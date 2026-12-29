"""Muhit sozlamalari. Sirlar faqat .env / muhit o'zgaruvchilaridan olinadi."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    app_name: str = "GiftBozor"
    # test       -> demo kirish, soxta to'lov, soxta yetkazish. Haqiqiy pul va NFT ishtirok etmaydi.
    # production -> yuqoridagilarning barchasi o'chiq.
    app_mode: Literal["test", "production"] = "test"
    secret_key: str = "dev-only-secret-change-me"
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/giftbozor"
    # Render RENDER_EXTERNAL_URL ni o'zi beradi
    public_url: str = Field("http://localhost:8000", validation_alias=AliasChoices("PUBLIC_URL", "RENDER_EXTERNAL_URL"))
    session_hours: int = 24
    init_data_max_age: int = 3600
    trust_proxy: bool = False
    upload_dir: Path = ROOT / "uploads"

    bot_token: str = ""
    bot_username: str = ""
    owner_telegram_ids: str = ""   # vergul bilan: 123,456

    click_enabled: bool = False
    click_service_id: str = ""
    click_merchant_id: str = ""
    click_secret_key: str = ""

    payme_enabled: bool = False
    payme_merchant_id: str = ""
    payme_key: str = ""
    payme_checkout_url: str = "https://checkout.paycom.uz"

    stars_enabled: bool = False

    marketapp_enabled: bool = False
    marketapp_token: str = ""
    marketapp_url: str = "https://api.marketapp.org"
    marketapp_pages: int = 5   # har yangilashda ijara va sotuvdan 100 tadan nechta sahifa olinadi
    ton_mnemonic: str = ""
    ton_wallet_version: Literal["v3r2", "v4r2", "v5r1"] = "v5r1"
    ton_wallet_address: str = ""
    toncenter_api_key: str = ""

    @field_validator("database_url")
    @classmethod
    def async_driver(cls, v: str) -> str:
        """Hosting beradigan postgres:// manzilini asyncpg ko'rinishiga keltiradi."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                v = "postgresql+asyncpg://" + v[len(prefix):]
        return v.replace("sslmode=", "ssl=")

    @field_validator("public_url")
    @classmethod
    def no_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def is_test(self) -> bool:
        return self.app_mode == "test"

    @property
    def market_feed(self) -> bool:
        """Haqiqiy e'lonlar ro'yxati. Test rejimida token yetarli: ro'yxat haqiqiy, bitim va pul soxta."""
        return bool(self.marketapp_token) and (self.is_test or self.marketapp_enabled)

    @property
    def demo_login(self) -> bool:
        """Parolsiz demo kirish faqat mahalliy kompyuterda. Internetdagi test serverida hech qachon yoqilmaydi."""
        return self.is_test and not self.public_url.startswith("https://")

    @property
    def owner_ids(self) -> set[int]:
        return {int(x) for x in self.owner_telegram_ids.replace(" ", "").split(",") if x}

    @model_validator(mode="after")
    def check(self):
        problems = []
        if self.app_mode == "production":
            if not self.bot_token:
                problems.append("BOT_TOKEN kerak")
            if not self.public_url.startswith("https://"):
                problems.append("PUBLIC_URL https:// bilan boshlansin")
            if not self.owner_ids:
                problems.append("OWNER_TELEGRAM_IDS kerak")
        if self.public_url.startswith("https://") or self.app_mode == "production":
            if len(self.secret_key) < 32 or self.secret_key.startswith("dev-only"):
                problems.append("SECRET_KEY kamida 32 belgili tasodifiy qiymat bo'lsin")
        if self.is_test and (self.click_enabled or self.payme_enabled or self.stars_enabled or self.marketapp_enabled):
            problems.append("Test rejimida haqiqiy to'lov yoki MARKETAPP_ENABLED yoqilmaydi (ro'yxat uchun MARKETAPP_TOKEN yetarli)")
        if self.click_enabled and not (self.click_service_id and self.click_merchant_id and self.click_secret_key):
            problems.append("CLICK_ENABLED uchun CLICK_* kalitlari kerak")
        if self.payme_enabled and not (self.payme_merchant_id and self.payme_key):
            problems.append("PAYME_ENABLED uchun PAYME_* kalitlari kerak")
        if self.stars_enabled and not self.bot_token:
            problems.append("STARS_ENABLED uchun BOT_TOKEN kerak")
        if self.marketapp_enabled and not (self.marketapp_token and self.ton_mnemonic and self.ton_wallet_address):
            problems.append("MARKETAPP_ENABLED uchun MARKETAPP_TOKEN, TON_MNEMONIC va TON_WALLET_ADDRESS kerak")
        if problems:
            raise ValueError("; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
