from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class CheckoutStates(StatesGroup):
    name = State()
    phone = State()
    delivery = State()
    address = State()
    comment = State()
