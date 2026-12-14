from __future__ import annotations

import logging
import math
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.constants import (
    ACTIVE_STATUSES,
    STATUS_PAID_REVIEW,
    STATUS_NEW,
    STATUS_LABELS,
)
from bot.db import CatalogError, Database, load_catalog_file
from bot.filters import IsAdmin
from bot.handlers.helpers import safe_edit, split_callback
from bot.keyboards import (
    ADMIN_FILTER_TITLES,
    ADMIN_PAGE_SIZE,
    admin_list_kb,
    admin_order_kb,
    admin_panel_kb,
    order_user_kb,
)
from bot.services import change_order_status, confirm_order_payment, notify_admins, user_status_message
from bot.texts import format_admin_order_card, format_order_card, format_stats
from bot.utils import esc, format_dt, format_money

logger = logging.getLogger(__name__)
router = Router(name="admin")
router.message.filter(IsAdmin())
router.callback_query.filter(IsAdmin())


def _filter_statuses(status_filter: str) -> tuple[tuple[str, ...] | None, str]:
    if status_filter == "new":
        return (STATUS_NEW,), ADMIN_FILTER_TITLES["new"]
    if status_filter == "review":
        return (STATUS_PAID_REVIEW,), ADMIN_FILTER_TITLES["review"]
    if status_filter == "active":
        return ACTIVE_STATUSES, ADMIN_FILTER_TITLES["active"]
    if status_filter == "queue":
        return ACTIVE_STATUSES, ADMIN_FILTER_TITLES["queue"]
    return None, ADMIN_FILTER_TITLES["all"]


async def _render_list(
    message: Any, db: Database, settings: Settings, status_filter: str, page: int
) -> None:
    statuses, title = _filter_statuses(status_filter)
    total = await db.count_orders(statuses=statuses)
    pages = max(1, math.ceil(total / ADMIN_PAGE_SIZE))
    page = max(0, min(page, pages - 1))
    orders = await db.list_orders(
        statuses=statuses, limit=ADMIN_PAGE_SIZE, offset=page * ADMIN_PAGE_SIZE
    )
    lines = [f"{title} · стр. {page + 1}/{pages}", ""]
    if not orders:
        lines.append("Заказов в этой категории нет.")
    else:
        for order in orders:
            lines.append(
                f"№{order['id']} от {format_dt(order['created_at'])} — "
                f"{format_money(int(order['total']), settings.currency)}\n"
                f"   {STATUS_LABELS.get(order['status'], order['status'])} · "
                f"{esc(order['customer_name'])}"
            )
        lines.append("\nНажмите на заказ, чтобы открыть карточку.")
    await safe_edit(
        message,
        "\n".join(lines),
        admin_list_kb(
            orders,
            status_filter=status_filter,
            page=page,
            pages=pages,
            currency=settings.currency,
        ),
    )


@router.message(Command("admin"))
async def admin_panel(message: Message, db: Database, settings: Settings, state: FSMContext) -> None:
    await state.clear()
    await db.upsert_user(message.from_user.id, message.from_user.username or "", message.from_user.first_name or "")
    stats = await db.get_stats()
    await message.answer(format_stats(stats, settings.currency), reply_markup=admin_panel_kb(stats))


@router.callback_query(F.data == "adm:panel")
async def admin_panel_cb(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    stats = await db.get_stats()
    await safe_edit(callback.message, format_stats(stats, settings.currency), admin_panel_kb(stats))
    await callback.answer()


@router.callback_query(F.data.startswith("adm:list:"))
async def admin_list(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    parts = split_callback(callback.data)
    # adm:list:{filter}:{page}
    status_filter = parts[2] if len(parts) > 2 else "all"
    try:
        page = int(parts[3]) if len(parts) > 3 else 0
    except ValueError:
        page = 0
    await _render_list(callback.message, db, settings, status_filter, page)
    await callback.answer()


async def _order_and_context(callback: CallbackQuery, db: Database):
    parts = split_callback(callback.data)
    # adm:order:{id}:{filter}:{page} / adm:pay:{id}:{filter}:{page} / adm:set:{id}:{status}:{filter}:{page}
    if len(parts) < 3:
        return None, None, "all", 0
    try:
        order_id = int(parts[2])
    except ValueError:
        return None, None, "all", 0
    if parts[1] == "set":
        status_filter = parts[4] if len(parts) > 4 else "all"
        page = int(parts[5]) if len(parts) > 5 and parts[5].isdigit() else 0
    else:
        status_filter = parts[3] if len(parts) > 3 else "queue"
        page = int(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0
    order = await db.get_order(order_id)
    return order, parts, status_filter, page


@router.callback_query(F.data.startswith("adm:order:"))
async def admin_order(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    order, _parts, status_filter, page = await _order_and_context(callback, db)
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    items = await db.get_order_items(order["id"])
    await safe_edit(
        callback.message,
        format_admin_order_card(order, items, settings.currency),
        admin_order_kb(order, status_filter=status_filter, page=page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:pay:"))
async def admin_confirm_payment(
    callback: CallbackQuery, db: Database, settings: Settings, bot: Bot
) -> None:
    order, parts, status_filter, page = await _order_and_context(callback, db)
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    items = await db.get_order_items(order["id"])
    ok, fresh, _delivered = await confirm_order_payment(
        bot, db, order, items, payment_method="manual"
    )
    if not ok:
        await safe_edit(
            callback.message,
            format_admin_order_card(fresh, items, settings.currency),
            admin_order_kb(fresh, status_filter=status_filter, page=page),
        )
        await callback.answer("Оплата уже подтверждена или заказ изменён.", show_alert=True)
        return

    try:
        await bot.send_message(
            int(fresh["user_id"]),
            f"✅ <b>Оплата заказа №{fresh['id']} подтверждена!</b>\n\n"
            + format_order_card(fresh, items, settings.currency),
            reply_markup=order_user_kb(fresh, settings),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось уведомить покупателя заказа %s", fresh["id"])

    await notify_admins(
        bot,
        settings.admin_ids,
        f"✅ <b>Оплата заказа №{fresh['id']} подтверждена</b> администратором "
        f"@{esc(callback.from_user.username or callback.from_user.id)}.\n\n"
        + format_admin_order_card(fresh, items, settings.currency),
        reply_markup=admin_order_kb(fresh, status_filter=status_filter, page=page),
        exclude={callback.from_user.id},
    )

    await safe_edit(
        callback.message,
        format_admin_order_card(fresh, items, settings.currency),
        admin_order_kb(fresh, status_filter=status_filter, page=page),
    )
    await callback.answer("Оплата подтверждена ✅")


@router.callback_query(F.data.startswith("adm:set:"))
async def admin_set_status(
    callback: CallbackQuery, db: Database, settings: Settings, bot: Bot
) -> None:
    order, parts, status_filter, page = await _order_and_context(callback, db)
    if not order or not parts or len(parts) < 4:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    new_status = parts[3]
    if not await change_order_status(db, order, new_status):
        await callback.answer(
            "Это действие недоступно для текущего статуса заказа. Обновите карточку.",
            show_alert=True,
        )
        return
    fresh = await db.get_order(order["id"])
    items = await db.get_order_items(order["id"])
    assert fresh is not None
    try:
        await bot.send_message(
            int(fresh["user_id"]),
            user_status_message(int(fresh["id"]), new_status)
            + "\n\n"
            + format_order_card(fresh, items, settings.currency),
            reply_markup=order_user_kb(fresh, settings),
        )
    except Exception:  # noqa: BLE001
        logger.exception("Не удалось уведомить покупателя заказа %s", fresh["id"])
    await notify_admins(
        bot,
        settings.admin_ids,
        f"ℹ️ <b>Статус заказа №{fresh['id']} изменён</b> администратором "
        f"@{esc(callback.from_user.username or callback.from_user.id)}: "
        f"{STATUS_LABELS.get(new_status, new_status)}.",
        exclude={callback.from_user.id},
    )
    await safe_edit(
        callback.message,
        format_admin_order_card(fresh, items, settings.currency),
        admin_order_kb(fresh, status_filter=status_filter, page=page),
    )
    await callback.answer(f"Статус обновлён: {STATUS_LABELS.get(new_status, new_status)}")


@router.callback_query(F.data == "adm:reload")
async def admin_reload_catalog(
    callback: CallbackQuery, db: Database, settings: Settings
) -> None:
    try:
        data = load_catalog_file(settings.catalog_path)
        result = await db.sync_catalog(data)
    except CatalogError as exc:
        await callback.answer(f"Ошибка каталога: {exc}", show_alert=True)
        return
    stats = await db.get_stats()
    await safe_edit(callback.message, format_stats(stats, settings.currency), admin_panel_kb(stats))
    await callback.answer(
        f"Каталог обновлён: категорий — {result['categories']}, товаров — {result['products']}.",
        show_alert=True,
    )
