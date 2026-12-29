from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal


def utcnow() -> datetime:
    return datetime.now(UTC)


def pct_of(amount: int, pct) -> int:
    """Foizni butun so'mga yaxlitlab hisoblaydi."""
    return int((Decimal(amount) * Decimal(str(pct)) / 100).quantize(Decimal(1), ROUND_HALF_UP))


def som(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " so'm"
