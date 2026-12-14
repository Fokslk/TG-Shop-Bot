from __future__ import annotations

from aiogram import Dispatcher

from bot.handlers import admin, cart, catalog, checkout, common, orders


def setup_routers(dp: Dispatcher) -> None:
    """Порядок важен: FSM-сценарии и админка раньше fallback-обработчиков."""
    dp.include_router(checkout.router)
    dp.include_router(catalog.router)
    dp.include_router(cart.router)
    dp.include_router(orders.router)
    dp.include_router(admin.router)
    dp.include_router(common.router)
