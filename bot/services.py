from __future__ import annotations

import logging
from typing import Any

from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup

from bot.constants import (
    ADMIN_TRANSITIONS,
    CANCELLABLE_BY_USER,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_NEW,
    STATUS_PAID,
    STATUS_PAID_REVIEW,
    is_digital_only,
)
from bot.db import Database
from bot.utils import esc

logger = logging.getLogger(__name__)


async def notify_admins(
    bot: Bot,
    admin_ids: tuple[int, ...] | list[int],
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
    *,
    exclude: set[int] | None = None,
) -> int:
    """Отправляет уведомление каждому администратору. Возвращает число доставленных."""
    delivered = 0
    for admin_id in admin_ids:
        if exclude and admin_id in exclude:
            continue
        try:
            await bot.send_message(admin_id, text, reply_markup=reply_markup)
            delivered += 1
        except Exception:  # noqa: BLE001 - один недоступный админ не должен ломать сценарий
            logger.exception("Не удалось отправить уведомление администратору %s", admin_id)
    return delivered


async def deliver_digital_items(
    bot: Bot, user_id: int, items: list[dict[str, Any]]
) -> list[str]:
    """Отправляет покупателю содержимое цифровых товаров. Возвращает список названий."""
    delivered: list[str] = []
    for item in items:
        if not int(item["is_digital"]):
            continue
        content = item["digital_content"] or "Менеджер отправит товар в ближайшее время."
        qty_note = f" (× {item['qty']})" if int(item["qty"]) > 1 else ""
        try:
            await bot.send_message(
                user_id,
                f"🎁 <b>{esc(item['title'])}</b>{qty_note}\n\n{esc(content)}",
            )
            delivered.append(item["title"])
        except Exception:  # noqa: BLE001
            logger.exception("Не удалось доставить цифровой товар %s пользователю %s", item["title"], user_id)
    return delivered


async def confirm_order_payment(
    bot: Bot,
    db: Database,
    order: dict[str, Any],
    items: list[dict[str, Any]],
    *,
    payment_method: str,
) -> tuple[bool, dict[str, Any], list[str]]:
    """Переводит заказ в оплаченный, выдаёт цифровые товары и закрывает цифровой заказ.

    Возвращает (успех, актуальный заказ, список выданных цифровых товаров).
    """
    current = await db.get_order(order["id"])
    if not current or current["status"] not in (STATUS_NEW, STATUS_PAID_REVIEW):
        return False, current or order, []

    await db.update_order_status(
        current["id"], STATUS_PAID, paid=True, payment_method=payment_method
    )
    digital_items = [item for item in items if int(item["is_digital"])]
    delivered = await deliver_digital_items(bot, int(current["user_id"]), digital_items)
    if is_digital_only(items):
        await db.update_order_status(current["id"], STATUS_DONE)
    fresh = await db.get_order(current["id"])
    assert fresh is not None
    return True, fresh, delivered


async def user_cancel_order(db: Database, order: dict[str, Any]) -> bool:
    if order["status"] not in CANCELLABLE_BY_USER:
        return False
    await db.update_order_status(order["id"], STATUS_CANCELLED, restore_stock=True)
    return True


async def change_order_status(db: Database, order: dict[str, Any], new_status: str) -> bool:
    """Меняет статус заказа по правилам ADMIN_TRANSITIONS, возвращая остатки при отмене."""
    if new_status not in ADMIN_TRANSITIONS.get(order["status"], ()):
        return False
    await db.update_order_status(
        order["id"], new_status, restore_stock=(new_status == STATUS_CANCELLED)
    )
    return True


def user_status_message(order_id: int, new_status: str) -> str:
    if new_status == "shipped":
        return f"🚚 Заказ №{order_id} передан в доставку / готов к выдаче."
    if new_status == STATUS_DONE:
        return f"🏁 Заказ №{order_id} завершён. Спасибо за покупку!"
    if new_status == STATUS_CANCELLED:
        return f"❌ Заказ №{order_id} отменён администратором."
    return f"Статус заказа №{order_id} обновлён."
