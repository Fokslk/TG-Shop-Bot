from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.db import Database
from bot.handlers.helpers import safe_edit
from bot.keyboards import back_to_menu_kb, main_menu_kb
from bot.texts import format_help
from bot.utils import esc

router = Router(name="common")


async def _greeting_text(
    user_id: int, first_name: str, db: Database, settings: Settings
) -> str:
    text = (
        "👋 <b>Добро пожаловать!</b>\n\n"
        f"Это чат-магазин <b>{esc(settings.shop_name)}</b>. "
        "Здесь можно посмотреть каталог, собрать корзину и оформить заказ."
    )
    if user_id in settings.admin_ids:
        text += "\n\n🛠 Вы администратор. Панель управления: /admin"
    return text + "\n\nВыберите действие:"


@router.message(CommandStart())
async def cmd_start(
    message: Message, state: FSMContext, db: Database, settings: Settings
) -> None:
    await state.clear()
    user = message.from_user
    await db.upsert_user(user.id, user.username or "", user.first_name or "")
    cart_count = await db.cart_count(user.id)
    await message.answer(
        await _greeting_text(user.id, user.first_name or "", db, settings),
        reply_markup=main_menu_kb(cart_count),
    )


@router.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext, settings: Settings) -> None:
    await state.clear()
    await message.answer(format_help(settings), reply_markup=back_to_menu_kb())


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, db: Database, settings: Settings) -> None:
    was_active = await state.get_state() is not None
    await state.clear()
    cart_count = await db.cart_count(message.from_user.id)
    text = "❌ Действие отменено.\n\n" if was_active else ""
    await message.answer(text + "Главное меню:", reply_markup=main_menu_kb(cart_count))


@router.callback_query(F.data == "menu:main")
async def menu_main(
    callback: CallbackQuery, state: FSMContext, db: Database, settings: Settings
) -> None:
    await state.clear()
    user = callback.from_user
    await db.upsert_user(user.id, user.username or "", user.first_name or "")
    cart_count = await db.cart_count(user.id)
    await safe_edit(
        callback.message,
        await _greeting_text(user.id, user.first_name or "", db, settings),
        main_menu_kb(cart_count),
    )
    await callback.answer()


@router.callback_query(F.data == "help:show")
async def help_show(callback: CallbackQuery, settings: Settings) -> None:
    await safe_edit(callback.message, format_help(settings), back_to_menu_kb())
    await callback.answer()


@router.message(F.text)
async def fallback_text(message: Message, db: Database, settings: Settings) -> None:
    text = (message.text or "").strip()
    if text.startswith("/"):
        if text.split()[0].split("@")[0] == "/admin":
            await message.answer("Команда /admin доступна только администратору магазина.")
        else:
            await message.answer(
                "Неизвестная команда. Доступны: /start — меню, /help — помощь, /cancel — отмена."
            )
        return
    cart_count = await db.cart_count(message.from_user.id)
    await message.answer(
        "Я лучше понимаю кнопки 🙂 Выберите действие в меню ниже или откройте /help.",
        reply_markup=main_menu_kb(cart_count),
    )


@router.message()
async def fallback_other(message: Message, db: Database) -> None:
    cart_count = await db.cart_count(message.from_user.id)
    await message.answer(
        "Пожалуйста, отправьте текстовое сообщение или выберите действие кнопками.",
        reply_markup=main_menu_kb(cart_count),
    )


@router.callback_query()
async def fallback_callback(callback: CallbackQuery) -> None:
    await callback.answer("Кнопка устарела или недоступна. Откройте меню /start.", show_alert=True)
