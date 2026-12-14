from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, User

from bot.config import Settings
from bot.constants import is_digital_only
from bot.db import Database, StockError
from bot.handlers.helpers import safe_edit
from bot.keyboards import (
    admin_order_kb,
    back_to_menu_kb,
    cancel_kb,
    comment_kb,
    delivery_kb,
    main_menu_kb,
    order_user_kb,
    phone_saved_kb,
)
from bot.services import notify_admins
from bot.states import CheckoutStates
from bot.texts import format_admin_order_card, format_order_card
from bot.utils import clean_text, esc, format_money, normalize_phone

router = Router(name="checkout")


@router.callback_query(F.data == "cart:checkout")
async def start_checkout(
    callback: CallbackQuery, db: Database, state: FSMContext
) -> None:
    items, _count, _total = await db.cart_summary(callback.from_user.id)
    if not items:
        await callback.answer("Корзина пуста — сначала добавьте товары.", show_alert=True)
        return
    await state.clear()
    await state.set_state(CheckoutStates.name)
    await callback.message.answer(
        "🧾 <b>Оформление заказа</b>\n\n"
        "Шаг 1/4. Как к вам обращаться? Напишите имя.",
        reply_markup=cancel_kb(),
    )
    await callback.answer()


@router.message(CheckoutStates.name, F.text, ~F.text.startswith("/"))
async def process_name(message: Message, state: FSMContext, db: Database) -> None:
    name = clean_text(message.text or "", 60)
    if len(name) < 2:
        await message.answer(
            "Имя слишком короткое. Напишите, как к вам обращаться (минимум 2 символа).",
            reply_markup=cancel_kb(),
        )
        return
    await state.update_data(name=name)
    await state.set_state(CheckoutStates.phone)
    user = await db.get_user(message.from_user.id)
    saved_phone = user["phone"] if user and user.get("phone") else ""
    if saved_phone:
        await message.answer(
            "Шаг 2/4. Укажите телефон для связи. "
            f"Можно оставить сохранённый: <b>{esc(saved_phone)}</b> — нажмите кнопку ниже "
            "или напишите другой номер.",
            reply_markup=phone_saved_kb(saved_phone),
        )
    else:
        await message.answer(
            "Шаг 2/4. Укажите телефон для связи, например: +7 900 000-00-00",
            reply_markup=cancel_kb(),
        )


async def _next_after_phone(
    db: Database, settings: Settings, state: FSMContext, user_id: int
) -> tuple[str, InlineKeyboardMarkup] | None:
    items, _count, _total = await db.cart_summary(user_id)
    if not items:
        return None
    if is_digital_only(items):
        await state.update_data(delivery="digital", address="")
        await state.set_state(CheckoutStates.comment)
        return (
            "📧 Все товары в заказе электронные — доставим их сообщением после оплаты.\n\n"
            "Шаг 4/4. Добавьте комментарий к заказу или нажмите «Без комментария».",
            comment_kb(),
        )
    await state.set_state(CheckoutStates.delivery)
    fee_line = (
        f"🚚 Доставка — {format_money(settings.delivery_fee, settings.currency)}"
        if settings.delivery_fee
        else "🚚 Доставка — бесплатно"
    )
    return (
        "Шаг 3/4. Как хотите получить заказ?\n\n"
        f"🏪 Самовывоз — бесплатно\n{fee_line}",
        delivery_kb(settings.delivery_fee, settings.currency),
    )


@router.message(CheckoutStates.phone, F.text, ~F.text.startswith("/"))
async def process_phone(message: Message, state: FSMContext, db: Database, settings: Settings) -> None:
    phone = normalize_phone(message.text or "")
    if not phone:
        await message.answer(
            "Не похоже на номер телефона. Введите номер в формате +7 900 000-00-00 "
            "(от 10 до 15 цифр).",
            reply_markup=cancel_kb(),
        )
        return
    await state.update_data(phone=phone)
    prompt = await _next_after_phone(db, settings, state, message.from_user.id)
    if prompt is None:
        await state.clear()
        await message.answer("Корзина пуста — оформить заказ нельзя.", reply_markup=main_menu_kb())
        return
    text, reply_markup = prompt
    await message.answer(text, reply_markup=reply_markup)


@router.callback_query(F.data == "co:phone_saved", CheckoutStates.phone)
async def use_saved_phone(
    callback: CallbackQuery, state: FSMContext, db: Database, settings: Settings
) -> None:
    user = await db.get_user(callback.from_user.id)
    phone = user["phone"] if user and user.get("phone") else ""
    if not phone:
        await callback.answer("Сохранённый телефон не найден — введите номер.", show_alert=True)
        return
    await state.update_data(phone=phone)
    prompt = await _next_after_phone(db, settings, state, callback.from_user.id)
    if prompt is None:
        await state.clear()
        await safe_edit(callback.message, "Корзина пуста — оформить заказ нельзя.", main_menu_kb())
        await callback.answer()
        return
    text, reply_markup = prompt
    await safe_edit(callback.message, text, reply_markup)
    await callback.answer(f"Телефон сохранён: {phone}")


@router.message(CheckoutStates.delivery, F.text, ~F.text.startswith("/"))
async def delivery_text_hint(message: Message, settings: Settings) -> None:
    await message.answer(
        "Пожалуйста, выберите способ получения кнопками ниже.",
        reply_markup=delivery_kb(settings.delivery_fee, settings.currency),
    )


@router.callback_query(F.data.startswith("co:delivery:"), CheckoutStates.delivery)
async def choose_delivery(
    callback: CallbackQuery, state: FSMContext, settings: Settings
) -> None:
    method = (callback.data or "").split(":")[-1]
    if method == "delivery":
        await state.update_data(delivery="delivery")
        await state.set_state(CheckoutStates.address)
        await safe_edit(
            callback.message,
            "🚚 <b>Доставка</b>\n\n"
            "Шаг 3/4. Напишите адрес доставки: улица, дом, квартира (можно ориентир).",
            cancel_kb(),
        )
    elif method == "pickup":
        await state.update_data(delivery="pickup", address="")
        await state.set_state(CheckoutStates.comment)
        await safe_edit(
            callback.message,
            "🏪 <b>Самовывоз</b>\n\n"
            "Шаг 4/4. Добавьте комментарий к заказу (например, удобное время) "
            "или нажмите «Без комментария».",
            comment_kb(),
        )
    else:
        await callback.answer("Неизвестный способ получения.", show_alert=True)
        return
    await callback.answer()


@router.message(CheckoutStates.address, F.text, ~F.text.startswith("/"))
async def process_address(message: Message, state: FSMContext) -> None:
    address = clean_text(message.text or "", 200)
    if len(address) < 5:
        await message.answer(
            "Адрес слишком короткий. Укажите улицу, дом и квартиру.", reply_markup=cancel_kb()
        )
        return
    await state.update_data(address=address)
    await state.set_state(CheckoutStates.comment)
    await message.answer(
        "Шаг 4/4. Добавьте комментарий к заказу (например, удобное время доставки) "
        "или нажмите «Без комментария».",
        reply_markup=comment_kb(),
    )


async def _finish_checkout(
    bot: Bot,
    db: Database,
    settings: Settings,
    state: FSMContext,
    user: User,
    comment: str,
) -> tuple[str, InlineKeyboardMarkup]:
    data = await state.get_data()
    name = data.get("name") or user.first_name or "Покупатель"
    phone = data.get("phone") or ""
    delivery = data.get("delivery") or "pickup"
    address = data.get("address") or ""
    if not phone:
        await state.clear()
        raise StockError("Сессия оформления устарела. Начните оформление заново из корзины.")

    order_id = await db.create_order(
        user_id=user.id,
        username=user.username or "",
        customer_name=name,
        phone=phone,
        delivery_method=delivery,
        address=address,
        comment=comment,
        delivery_fee=settings.delivery_fee,
    )
    await db.save_user_contact(user.id, name, phone)
    await state.clear()

    order = await db.get_order(order_id)
    items = await db.get_order_items(order_id)
    assert order is not None
    card = format_order_card(order, items, settings.currency)
    user_kb = order_user_kb(order, settings)
    admin_text = (
        "🆕 <b>Новый заказ!</b>\n\n"
        + format_admin_order_card(order, items, settings.currency)
    )
    await notify_admins(
        bot,
        settings.admin_ids,
        admin_text,
        reply_markup=admin_order_kb(order, status_filter="queue", page=0),
    )
    return card, user_kb


@router.message(CheckoutStates.comment, F.text, ~F.text.startswith("/"))
async def process_comment(
    message: Message, state: FSMContext, db: Database, settings: Settings, bot: Bot
) -> None:
    comment = clean_text(message.text or "", 300)
    try:
        card, user_kb = await _finish_checkout(
            bot, db, settings, state, message.from_user, comment
        )
    except StockError as exc:
        await state.clear()
        await message.answer(f"⚠️ {esc(exc)}", reply_markup=main_menu_kb())
        return
    await message.answer(card, reply_markup=user_kb)


@router.callback_query(F.data == "co:skip_comment", CheckoutStates.comment)
async def skip_comment(
    callback: CallbackQuery, state: FSMContext, db: Database, settings: Settings, bot: Bot
) -> None:
    try:
        card, user_kb = await _finish_checkout(
            bot, db, settings, state, callback.from_user, ""
        )
    except StockError as exc:
        await state.clear()
        await safe_edit(callback.message, f"⚠️ {esc(exc)}", main_menu_kb())
        await callback.answer()
        return
    await safe_edit(callback.message, card, user_kb)
    await callback.answer("Заказ оформлен ✅")


@router.callback_query(F.data == "co:cancel", StateFilter("*"))
async def cancel_checkout(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await safe_edit(
        callback.message, "❌ Оформление заказа отменено.", back_to_menu_kb()
    )
    await callback.answer()
