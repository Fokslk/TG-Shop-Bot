from __future__ import annotations

import html
import re
from datetime import datetime


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def format_dt(iso_value: str | None) -> str:
    if not iso_value:
        return "—"
    try:
        return datetime.fromisoformat(iso_value).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return iso_value


def format_money(amount: int, currency: str = "₽") -> str:
    return f"{amount:,}".replace(",", " ") + f" {currency}"


def normalize_phone(raw: str) -> str | None:
    """Возвращает телефон в виде +7XXXXXXXXXX или None, если цифр недостаточно."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) < 10 or len(digits) > 15:
        return None
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if len(digits) == 10:
        digits = "7" + digits
    return "+" + digits


def clean_text(raw: str, limit: int = 500) -> str:
    return " ".join(raw.split())[:limit]


def esc(value: object) -> str:
    return html.escape(str(value), quote=False)
