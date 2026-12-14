"""Локальная проверка без Telegram: БД, корзина, заказы, оплата, остатки, клавиатуры."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path

from bot.config import Settings
from bot.constants import (
    ACTIVE_STATUSES,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_NEW,
    STATUS_PAID,
    STATUS_PAID_REVIEW,
    STATUS_SHIPPED,
)
from bot.db import Database, StockError, load_catalog_file
from bot.keyboards import (
    admin_list_kb,
    admin_order_kb,
    admin_panel_kb,
    cart_kb,
    catalog_kb,
    category_kb,
    main_menu_kb,
    order_user_kb,
    product_kb,
)
from bot.services import change_order_status, confirm_order_payment, user_cancel_order
from bot.texts import format_admin_order_card, format_cart, format_order_card, format_stats
from bot.utils import clean_text, format_money, normalize_phone

BASE_DIR = Path(__file__).resolve().parent


class FakeBot:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_message(self, chat_id: int, text: str, reply_markup=None):
        self.sent.append({"chat_id": chat_id, "text": text, "reply_markup": reply_markup})
        return None


def make_settings(db_path: Path) -> Settings:
    return Settings(
        bot_token="test-token",
        admin_ids=(100,),
        shop_name="Тестовый магазин",
        currency="₽",
        payment_mode="both",
        payment_details="Перевод по СБП: +7 900 000-00-00",
        delivery_fee=300,
        support_contact="@test_support",
        db_path=db_path,
        catalog_path=BASE_DIR / "catalog.json",
        log_dir=db_path.parent / "logs",
    )


async def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="shop_selftest_"))
    db = Database(tmp_dir / "test.db")
    await db.connect()
    settings = make_settings(tmp_dir / "test.db")
    bot = FakeBot()

    # --- каталог
    catalog = load_catalog_file(BASE_DIR / "catalog.json")
    synced = await db.sync_catalog(catalog)
    assert synced["categories"] == 4 and synced["products"] == 11, synced
    categories = await db.list_categories()
    assert len(categories) == 4
    coffee = categories[0]
    products = await db.list_products(coffee["id"])
    assert len(products) == 4
    espresso = products[0]
    assert espresso["price"] == 190 and espresso["stock"] == 50

    # повторная синхронизация не должна сбрасывать остатки
    await db.add_to_cart(1, espresso["id"], 1)
    await db.conn.execute("UPDATE products SET stock = 40 WHERE id = ?", (espresso["id"],))
    await db.conn.commit()
    await db.sync_catalog(catalog)
    await db.clear_cart(1)
    assert (await db.get_product(espresso["id"]))["stock"] == 40

    # --- корзина
    qty, error = await db.add_to_cart(1, espresso["id"], 1)
    assert (qty, error) == (1, None)
    qty, error = await db.add_to_cart(1, espresso["id"], 2)
    assert (qty, error) == (3, None)
    qty, error = await db.add_to_cart(1, espresso["id"], 100)
    assert qty == 3 and error is not None and "40" in error
    qty, error = await db.add_to_cart(1, espresso["id"], -1)
    assert qty == 2
    items, count, total = await db.cart_summary(1)
    assert count == 2 and total == 380 and items[0]["line_total"] == 380

    # --- оформление заказа с доставкой
    await db.upsert_user(1, "buyer", "Иван")
    order_id = await db.create_order(
        user_id=1,
        username="buyer",
        customer_name="Иван",
        phone="+79000000000",
        delivery_method="delivery",
        address="ул. Тестовая, 1",
        comment="Позвонить за час",
        delivery_fee=settings.delivery_fee,
    )
    order = await db.get_order(order_id)
    order_items = await db.get_order_items(order_id)
    assert order["status"] == STATUS_NEW
    assert order["items_total"] == 380 and order["delivery_fee"] == 300 and order["total"] == 680
    assert (await db.get_product(espresso["id"]))["stock"] == 38
    assert await db.cart_count(1) == 0
    card = format_order_card(order, order_items, settings.currency)
    assert "Заказ №1" in card and "680 ₽" in card
    assert "buyer" in format_admin_order_card(order, order_items, "₽")
    kb = order_user_kb(order, settings)
    datas = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert f"pay:demo:{order_id}" in datas and f"pay:manual:{order_id}" in datas

    # --- демо-оплата и переходы статусов
    ok, fresh, delivered = await confirm_order_payment(
        bot, db, order, order_items, payment_method="demo"
    )
    assert ok and fresh["status"] == STATUS_PAID and fresh["paid_at"]
    assert delivered == [] and fresh["payment_method"] == "demo"
    again, _fresh, _ = await confirm_order_payment(bot, db, order, order_items, payment_method="demo")
    assert not again  # повторная оплата запрещена
    assert await change_order_status(db, fresh, STATUS_SHIPPED)
    assert not await change_order_status(db, await db.get_order(order_id), STATUS_PAID)  # нельзя назад
    shipped = await db.get_order(order_id)
    assert shipped["status"] == STATUS_SHIPPED
    assert await change_order_status(db, shipped, STATUS_DONE)
    done = await db.get_order(order_id)
    assert done["status"] == STATUS_DONE and not await change_order_status(db, done, STATUS_CANCELLED)

    # --- отмена пользователем возвращает остатки
    qty, _ = await db.add_to_cart(2, espresso["id"], 1)
    assert qty == 1
    order2_id = await db.create_order(
        user_id=2,
        username="buyer2",
        customer_name="Пётр",
        phone="+79000000001",
        delivery_method="pickup",
        address="",
        comment="",
        delivery_fee=300,
    )
    order2 = await db.get_order(order2_id)
    assert order2["delivery_fee"] == 0 and order2["total"] == 190
    assert (await db.get_product(espresso["id"]))["stock"] == 37
    assert await user_cancel_order(db, order2)
    assert not await user_cancel_order(db, await db.get_order(order2_id))
    assert (await db.get_product(espresso["id"]))["stock"] == 38
    cancelled = await db.get_order(order2_id)
    assert cancelled["status"] == STATUS_CANCELLED

    # --- ручная оплата: ожидание проверки -> подтверждение
    await db.add_to_cart(3, espresso["id"], 1)
    order3_id = await db.create_order(
        user_id=3,
        username="buyer3",
        customer_name="Анна",
        phone="+79000000002",
        delivery_method="pickup",
        address="",
        comment="",
        delivery_fee=300,
    )
    await db.update_order_status(order3_id, STATUS_PAID_REVIEW, payment_method="manual")
    order3 = await db.get_order(order3_id)
    kb3 = admin_order_kb(order3, status_filter="review", page=0)
    datas3 = [b.callback_data for row in kb3.inline_keyboard for b in row]
    assert f"adm:pay:{order3_id}:review:0" in datas3
    assert f"adm:set:{order3_id}:cancelled:review:0" in datas3
    ok, paid3, _ = await confirm_order_payment(
        bot, db, order3, await db.get_order_items(order3_id), payment_method="manual"
    )
    assert ok and paid3["status"] == STATUS_PAID

    # --- цифровой товар: выдача сразу после оплаты и автозавершение
    digital = next(p for p in await db.list_products(categories[3]["id"]) if p["is_digital"])
    qty, err = await db.add_to_cart(4, digital["id"], 1)
    assert (qty, err) == (1, None)
    order4_id = await db.create_order(
        user_id=4,
        username="digital_buyer",
        customer_name="Олег",
        phone="+79000000003",
        delivery_method="delivery",  # для цифрового заказа доставка принудительно digital, сбор 0
        address="",
        comment="",
        delivery_fee=300,
    )
    order4 = await db.get_order(order4_id)
    assert order4["delivery_method"] == "digital" and order4["delivery_fee"] == 0
    assert order4["total"] == digital["price"]
    ok, fresh4, delivered_names = await confirm_order_payment(
        bot, db, order4, await db.get_order_items(order4_id), payment_method="demo"
    )
    assert ok and fresh4["status"] == STATUS_DONE
    assert delivered_names == [digital["title"]]
    assert len(bot.sent) == 1 and bot.sent[0]["chat_id"] == 4
    assert "10 напитков" in bot.sent[0]["text"]
    kb4 = admin_order_kb(fresh4, status_filter="all", page=0)
    datas4 = [b.callback_data for row in kb4.inline_keyboard for b in row]
    assert f"adm:order:{order4_id}:all:0" in datas4

    # --- нехватка остатков
    await db.add_to_cart(5, digital["id"], 1)
    await db.conn.execute("UPDATE products SET stock = 0 WHERE id = ?", (digital["id"],))
    await db.conn.commit()
    try:
        await db.create_order(
            user_id=5,
            username="",
            customer_name="Без остатков",
            phone="+79000000004",
            delivery_method="pickup",
            address="",
            comment="",
            delivery_fee=300,
        )
        raise AssertionError("ожидалась ошибка StockError")
    except StockError as exc:
        assert "осталось только 0" in str(exc)
    assert await db.cart_count(5) == 1  # корзина не очищена при ошибке
    await db.clear_cart(5)

    # --- статистика и клавиатуры
    stats = await db.get_stats()
    assert stats["total"] == 4
    assert stats["by_status"].get(STATUS_PAID) == 1
    assert stats["by_status"].get(STATUS_DONE) == 2
    assert stats["by_status"].get(STATUS_CANCELLED) == 1
    assert stats["revenue"] == 680 + 190 + digital["price"]
    assert f"Выручка" in format_stats(stats, "₽")
    assert await db.count_orders(statuses=ACTIVE_STATUSES) == 1
    assert await db.count_orders(user_id=1) == 1
    listed = await db.list_orders(user_id=1, limit=10)
    assert len(listed) == 1 and listed[0]["id"] == order_id

    for markup in (
        main_menu_kb(3),
        catalog_kb(categories),
        category_kb(coffee, products, "₽"),
        product_kb(espresso, 2),
        cart_kb(items),
        admin_panel_kb(stats),
        admin_list_kb(listed, status_filter="all", page=0, pages=1, currency="₽"),
    ):
        assert markup.inline_keyboard
    assert "Корзина пуста" in format_cart([], 0, "₽")

    # --- утилиты
    assert normalize_phone("8 (900) 123-45-67") == "+79001234567"
    assert normalize_phone("+7 900 123 45 67") == "+79001234567"
    assert normalize_phone("12345") is None
    assert normalize_phone("+44 7700 900123") == "+447700900123"
    assert clean_text("  Иван \n Петров  ") == "Иван Петров"
    assert format_money(1234567, "₽") == "1 234 567 ₽"

    await db.close()
    print("selftest OK: каталог, корзина, заказы, оплата, остатки, статистика, клавиатуры")


if __name__ == "__main__":
    asyncio.run(main())
