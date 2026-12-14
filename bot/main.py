from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from bot.config import Settings, load_settings
from bot.db import CatalogError, Database, load_catalog_file
from bot.handlers import setup_routers
from bot.logging_setup import setup_logging
from bot.services import notify_admins
from bot.utils import esc

logger = logging.getLogger("bot")


async def main() -> None:
    try:
        settings: Settings = load_settings()
    except RuntimeError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    setup_logging(settings.log_dir)

    try:
        catalog_data = load_catalog_file(settings.catalog_path)
    except CatalogError as exc:
        logger.error("Ошибка каталога: %s", exc)
        print(f"Ошибка каталога: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    db = Database(settings.db_path)
    await db.connect()
    try:
        synced = await db.sync_catalog(catalog_data)
        logger.info(
            "Каталог загружен: категорий %s, товаров %s", synced["categories"], synced["products"]
        )
    except Exception:
        await db.close()
        raise

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())
    dp["settings"] = settings
    dp["db"] = db
    setup_routers(dp)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        logger.exception("Необработанная ошибка: %s", event.exception, exc_info=event.exception)
        await notify_admins(
            bot,
            settings.admin_ids,
            f"⚠️ <b>Ошибка бота</b>\n<code>{esc(event.exception)}</code>",
        )
        return True

    try:
        await bot.set_my_commands(
            [
                BotCommand(command="start", description="Главное меню"),
                BotCommand(command="help", description="Помощь"),
                BotCommand(command="cancel", description="Отменить действие"),
            ]
        )
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info(
            "Бот запущен. Магазин: %s. Администраторы: %s",
            settings.shop_name,
            settings.admin_ids,
        )
        await dp.start_polling(bot)
    except TelegramUnauthorizedError as exc:
        logger.error("Telegram отклонил BOT_TOKEN: %s", exc)
        print(
            "Ошибка: Telegram отклонил токен бота. Проверьте BOT_TOKEN в .env.",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
    finally:
        await db.close()
        await bot.session.close()
        logger.info("Бот остановлен.")


def run() -> None:
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass
