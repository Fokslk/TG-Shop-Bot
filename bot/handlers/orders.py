from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from bot.config import Settings
from bot.constants import (
    STATUS_NEW,
    STATUS_PAID_REVIEW,
)
from bot.db import Database
from bot.handlers.helpers import safe_edit, tail_int
from bot.keyboards import (
    admin_order_kb,
    manual_payment_kb,
    my_orders_kb,
    order_user_kb,
)
from bot.services import confirm_order_payment, notify_admins, user_cancel_order
from bot.texts import (
    format_admin_order_card,
    format_order_card,
    format_orders_list,
)
from bot.utils import esc, format_money

router = Router(name="orders")


async def _get_own_order(callback: CallbackQuery, db: Database, prefix: str):
    order_id = tail_int(callback.data, prefix)
    order = await db.get_order(order_id) if order_id is not None else None
    if not order or int(order["user_id"]) != callback.from_user.id:
        return None
    return order


@router.callback_query(F.data == "my:orders")
async def my_orders(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    orders = await db.list_orders(user_id=callback.from_user.id, limit=10)
    await safe_edit(
        callback.message,
        format_orders_list(orders, settings.currency),
        my_orders_kb(orders, settings.currency),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("order:view:"))
async def view_order(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    order = await _get_own_order(callback, db, "order:view:")
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    items = await db.get_order_items(order["id"])
    await safe_edit(
        callback.message,
        format_order_card(order, items, settings.currency),
        order_user_kb(order, settings),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("order:cancel:"))
async def cancel_order(
    callback: CallbackQuery, db: Database, settings: Settings, bot: Bot
) -> None:
    order = await _get_own_order(callback, db, "order:cancel:")
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if not await user_cancel_order(db, order):
        await callback.answer(
            "Этот заказ уже нельзя отменить. Напишите в поддержку.", show_alert=True
        )
        return
    fresh = await db.get_order(order["id"])
    items = await db.get_order_items(order["id"])
    assert fresh is not None
    await notify_admins(
        bot,
        settings.admin_ids,
        f"❌ <b>Покупатель отменил заказ №{fresh['id']}</b>\n\n"
        + format_admin_order_card(fresh, items, settings.currency),
        reply_markup=admin_order_kb(fresh, status_filter="queue", page=0),
    )
    await safe_edit(
        callback.message,
        format_order_card(fresh, items, settings.currency),
        order_user_kb(fresh, settings),
    )
    await callback.answer("Заказ отменён")


@router.callback_query(F.data.startswith("pay:demo:"))
async def pay_demo(
    callback: CallbackQuery, db: Database, settings: Settings, bot: Bot
) -> None:
    order = await _get_own_order(callback, db, "pay:demo:")
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if order["status"] != STATUS_NEW:
        await callback.answer("Заказ уже оплачен или недоступен для оплаты.", show_alert=True)
        return
    items = await db.get_order_items(order["id"])
    ok, fresh, _delivered = await confirm_order_payment(
        bot, db, order, items, payment_method="demo"
    )
    if not ok:
        await callback.answer("Не удалось оплатить заказ. Обновите карточку заказа.", show_alert=True)
        return
    await notify_admins(
        bot,
        settings.admin_ids,
        f"💰 <b>Заказ №{fresh['id']} оплачен (демо)</b>\n\n"
        + format_admin_order_card(fresh, items, settings.currency),
        reply_markup=admin_order_kb(fresh, status_filter="queue", page=0),
    )
    await safe_edit(
        callback.message,
        format_order_card(fresh, items, settings.currency),
        order_user_kb(fresh, settings),
    )
    await callback.answer("✅ Оплата прошла (демо)")


@router.callback_query(F.data.startswith("pay:manual:"))
async def pay_manual(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    order = await _get_own_order(callback, db, "pay:manual:")
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if order["status"] != STATUS_NEW:
        await callback.answer("Заказ уже оплачен или недоступен для оплаты.", show_alert=True)
        return
    text = (
        f"🧾 <b>Оплата заказа №{order['id']}</b>\n\n"
        f"Сумма к оплате: <b>{format_money(int(order['total']), settings.currency)}</b>\n\n"
        f"{esc(settings.payment_details)}\n\n"
        "После перевода нажмите «Я оплатил(а)» — администратор проверит поступление "
        "и подтвердит заказ."
    )
    await safe_edit(callback.message, text, manual_payment_kb(order["id"]))
    await callback.answer()


@router.callback_query(F.data.startswith("pay:sent:"))
async def pay_sent(
    callback: CallbackQuery, db: Database, settings: Settings, bot: Bot
) -> None:
    order = await _get_own_order(callback, db, "pay:sent:")
    if not order:
        await callback.answer("Заказ не найден.", show_alert=True)
        return
    if order["status"] == STATUS_PAID_REVIEW:
        await callback.answer("Оплата уже на проверке у администратора.")
        return
    if order["status"] != STATUS_NEW:
        await callback.answer("Заказ уже оплачен или недоступен для оплаты.", show_alert=True)
        return
    await db.update_order_status(order["id"], STATUS_PAID_REVIEW, payment_method="manual")
    fresh = await db.get_order(order["id"])
    items = await db.get_order_items(order["id"])
    assert fresh is not None
    await notify_admins(
        bot,
        settings.admin_ids,
        f"🧾 <b>Заказ №{fresh['id']} ожидает подтверждения оплаты</b>\n\n"
        + format_admin_order_card(fresh, items, settings.currency),
        reply_markup=admin_order_kb(fresh, status_filter="review", page=0),
    )
    await safe_edit(
        callback.message,
        format_order_card(fresh, items, settings.currency),
        order_user_kb(fresh, settings),
    )
    await callback.answer("Заявка отправлена на проверку ✅")
