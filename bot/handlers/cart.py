from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot.config import Settings
from bot.db import Database
from bot.handlers.helpers import safe_edit, tail_int
from bot.keyboards import cart_kb
from bot.texts import format_cart

router = Router(name="cart")


async def _render_cart(message, user_id: int, db: Database, settings: Settings) -> None:
    items, _count, total = await db.cart_summary(user_id)
    await safe_edit(
        message,
        format_cart(items, total, settings.currency),
        cart_kb(items),
    )


@router.callback_query(F.data == "cart:view")
async def show_cart(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    await _render_cart(callback.message, callback.from_user.id, db, settings)
    await callback.answer()


@router.callback_query(F.data.startswith("cart:inc:"))
async def inc_item(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    product_id = tail_int(callback.data, "cart:inc:")
    if product_id is None:
        await callback.answer("Некорректная кнопка.", show_alert=True)
        return
    _qty, error = await db.add_to_cart(callback.from_user.id, product_id, 1)
    if error:
        await callback.answer(f"⚠️ {error}", show_alert=True)
    else:
        await callback.answer("Количество увеличено")
    await _render_cart(callback.message, callback.from_user.id, db, settings)


@router.callback_query(F.data.startswith("cart:dec:"))
async def dec_item(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    product_id = tail_int(callback.data, "cart:dec:")
    if product_id is None:
        await callback.answer("Некорректная кнопка.", show_alert=True)
        return
    await db.add_to_cart(callback.from_user.id, product_id, -1)
    await callback.answer("Количество уменьшено")
    await _render_cart(callback.message, callback.from_user.id, db, settings)


@router.callback_query(F.data.startswith("cart:del:"))
async def del_item(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    product_id = tail_int(callback.data, "cart:del:")
    if product_id is None:
        await callback.answer("Некорректная кнопка.", show_alert=True)
        return
    await db.remove_from_cart(callback.from_user.id, product_id)
    await callback.answer("Товар удалён из корзины")
    await _render_cart(callback.message, callback.from_user.id, db, settings)


@router.callback_query(F.data == "cart:clear")
async def clear_cart(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    await db.clear_cart(callback.from_user.id)
    await callback.answer("Корзина очищена")
    await _render_cart(callback.message, callback.from_user.id, db, settings)
