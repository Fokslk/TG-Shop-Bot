from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env", override=True)

PAYMENT_MODES = ("demo", "manual", "both")


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Не задана переменная {name}. Скопируйте .env.example в .env и заполните его."
        )
    return value


def _parse_admin_ids(raw: str) -> tuple[int, ...]:
    ids: list[int] = []
    for chunk in raw.replace(";", ",").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            ids.append(int(chunk))
        except ValueError as exc:
            raise RuntimeError(f"ADMIN_IDS: «{chunk}» не является числом.") from exc
    if not ids:
        raise RuntimeError("ADMIN_IDS пуст. Укажите хотя бы один Telegram user ID.")
    return tuple(dict.fromkeys(ids))


def _resolve_path(raw: str, default: str) -> Path:
    path = Path(raw.strip() or default)
    if not path.is_absolute():
        path = BASE_DIR / path
    return path


def _int_env(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} должен быть целым числом.") from exc
    if value < minimum:
        raise RuntimeError(f"{name} не может быть меньше {minimum}.")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    bot_token: str
    admin_ids: tuple[int, ...]
    shop_name: str
    currency: str
    payment_mode: str
    payment_details: str
    delivery_fee: int
    support_contact: str
    db_path: Path
    catalog_path: Path
    log_dir: Path

    @property
    def admins(self) -> tuple[int, ...]:
        return self.admin_ids

    def can_pay_demo(self) -> bool:
        return self.payment_mode in ("demo", "both")

    def can_pay_manual(self) -> bool:
        return self.payment_mode in ("manual", "both")


def load_settings() -> Settings:
    payment_mode = (os.getenv("PAYMENT_MODE", "both").strip().lower() or "both")
    if payment_mode not in PAYMENT_MODES:
        raise RuntimeError(
            f"PAYMENT_MODE={payment_mode!r} не поддерживается. Допустимо: {', '.join(PAYMENT_MODES)}."
        )

    settings = Settings(
        bot_token=_required("BOT_TOKEN"),
        admin_ids=_parse_admin_ids(_required("ADMIN_IDS")),
        shop_name=os.getenv("SHOP_NAME", "Кофейня «Зерно»").strip() or "Кофейня «Зерно»",
        currency=os.getenv("CURRENCY", "₽").strip() or "₽",
        payment_mode=payment_mode,
        payment_details=os.getenv("PAYMENT_DETAILS", "").strip()
        or "Реквизиты не настроены. Свяжитесь с продавцом.",
        delivery_fee=_int_env("DELIVERY_FEE", 300),
        support_contact=os.getenv("SUPPORT_CONTACT", "").strip(),
        db_path=_resolve_path(os.getenv("DB_PATH", ""), "data/shop.db"),
        catalog_path=_resolve_path(os.getenv("CATALOG_PATH", ""), "catalog.json"),
        log_dir=_resolve_path(os.getenv("LOG_DIR", ""), "logs"),
    )

    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    return settings
