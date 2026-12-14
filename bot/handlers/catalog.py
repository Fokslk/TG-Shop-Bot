from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot.config import Settings
from bot.db import Database
from bot.handlers.helpers import safe_edit, tail_int
from bot.keyboards import catalog_kb, category_kb, product_kb
from bot.texts import format_product_card
from bot.utils import esc

router = Router(name="catalog")


@router.callback_query(F.data == "catalog:list")
async def show_catalog(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    categories = await db.list_categories()
    text = (
        f"🛍 <b>Каталог — {esc(settings.shop_name)}</b>\n\n"
        "Выберите категорию:"
        if categories
        else "🛍 Каталог пока пуст. Загляните позже!"
    )
    await safe_edit(callback.message, text, catalog_kb(categories))
    await callback.answer()


@router.callback_query(F.data.startswith("cat:"))
async def show_category(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    category_id = tail_int(callback.data, "cat:")
    category = await db.get_category(category_id) if category_id is not None else None
    if not category:
        await callback.answer("Категория не найдена. Откройте каталог заново.", show_alert=True)
        return
    products = await db.list_products(category_id)
    title = f"{category['emoji']} <b>{esc(category['title'])}</b>".strip()
    text = f"{title}\n\nВыберите товар:" if products else f"{title}\n\nВ этой категории пока нет товаров."
    await safe_edit(callback.message, text, category_kb(category, products, settings.currency))
    await callback.answer()


@router.callback_query(F.data.startswith("prod:"))
async def show_product(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    product_id = tail_int(callback.data, "prod:")
    product = await db.get_product(product_id) if product_id is not None else None
    if not product or not product["active"]:
        await callback.answer("Товар больше недоступен.", show_alert=True)
        return
    qty = await db.cart_qty(callback.from_user.id, product_id)
    await safe_edit(
        callback.message,
        format_product_card(product, settings.currency, qty),
        product_kb(product, qty),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("add:"))
async def add_to_cart(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    product_id = tail_int(callback.data, "add:")
    product = await db.get_product(product_id) if product_id is not None else None
    if not product or not product["active"]:
        await callback.answer("Товар больше недоступен.", show_alert=True)
        return
    qty, error = await db.add_to_cart(callback.from_user.id, product_id, 1)
    if error:
        await callback.answer(f"⚠️ {error}", show_alert=True)
    else:
        await callback.answer(f"✅ Добавлено в корзину: {qty} шт.")
    fresh = await db.get_product(product_id)
    if fresh and fresh["active"]:
        await safe_edit(
            callback.message,
            format_product_card(fresh, settings.currency, qty),
            product_kb(fresh, qty),
        )
