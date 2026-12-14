from __future__ import annotations

from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.config import Settings
from bot.constants import (
    ACTIVE_STATUSES,
    ADMIN_TRANSITIONS,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_NEW,
    STATUS_PAID,
    STATUS_PAID_REVIEW,
    STATUS_SHIPPED,
)
from bot.utils import format_money

ADMIN_PAGE_SIZE = 6

ADMIN_FILTER_TITLES: dict[str, str] = {
    "new": "🆕 Новые заказы",
    "review": "⏳ Ждут подтверждения оплаты",
    "active": "🔥 Заказы в работе",
    "queue": "🔥 Очередь заказов",
    "all": "📋 Все заказы",
}

STATUS_SHORT: dict[str, str] = {
    STATUS_NEW: "🕐",
    STATUS_PAID_REVIEW: "⏳",
    STATUS_PAID: "✅",
    STATUS_SHIPPED: "🚚",
    STATUS_DONE: "🏁",
    STATUS_CANCELLED: "❌",
}


def btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


# ------------------------------------------------------------------ пользователь


def main_menu_kb(cart_count: int = 0) -> InlineKeyboardMarkup:
    cart_label = f"🛒 Корзина ({cart_count})" if cart_count else "🛒 Корзина"
    return kb(
        [btn("🛍 Каталог", "catalog:list"), btn(cart_label, "cart:view")],
        [btn("📦 Мои заказы", "my:orders"), btn("ℹ️ Помощь", "help:show")],
    )


def catalog_kb(categories: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    rows = [
        [btn(f"{cat['emoji']} {cat['title']}".strip(), f"cat:{cat['id']}")] for cat in categories
    ]
    rows.append([btn("🛒 Корзина", "cart:view"), btn("🏠 Меню", "menu:main")])
    return kb(*rows)


def category_kb(
    category: dict[str, Any], products: list[dict[str, Any]], currency: str
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for product in products:
        mark = "📧 " if int(product["is_digital"]) else ""
        price = format_money(int(product["price"]), currency)
        stock = "" if int(product["stock"]) > 0 else " (нет)"
        rows.append(
            [btn(f"{mark}{product['title']} — {price}{stock}", f"prod:{product['id']}")]
        )
    rows.append([btn("⬅️ Каталог", "catalog:list"), btn("🛒 Корзина", "cart:view")])
    return kb(*rows)


def product_kb(product: dict[str, Any], in_cart: int = 0) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if int(product["stock"]) > 0:
        label = "➕ В корзину" if not in_cart else f"➕ Добавить ещё (в корзине {in_cart})"
        rows.append([btn(label, f"add:{product['id']}")])
    if in_cart:
        rows.append([btn("🛒 Перейти в корзину", "cart:view")])
    rows.append(
        [
            btn("⬅️ Назад", f"cat:{product['category_id']}"),
            btn("🏠 Меню", "menu:main"),
        ]
    )
    return kb(*rows)


def cart_kb(items: list[dict[str, Any]]) -> InlineKeyboardMarkup:
    if not items:
        return kb(
            [btn("🛍 В каталог", "catalog:list")],
            [btn("🏠 Меню", "menu:main")],
        )
    rows: list[list[InlineKeyboardButton]] = []
    for item in items:
        title = item["title"]
        short_title = title if len(title) <= 18 else title[:17] + "…"
        pid = item["product_id"]
        rows.append(
            [
                btn("➖", f"cart:dec:{pid}"),
                btn(f"{short_title} × {item['qty']}", f"prod:{pid}"),
                btn("➕", f"cart:inc:{pid}"),
                btn("🗑", f"cart:del:{pid}"),
            ]
        )
    rows.append([btn("✅ Оформить заказ", "cart:checkout")])
    rows.append([btn("🧹 Очистить корзину", "cart:clear")])
    rows.append([btn("⬅️ В каталог", "catalog:list"), btn("🏠 Меню", "menu:main")])
    return kb(*rows)


def order_user_kb(order: dict[str, Any], settings: Settings) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    order_id = order["id"]
    if order["status"] == STATUS_NEW:
        if settings.can_pay_demo():
            rows.append([btn("💳 Оплатить (демо)", f"pay:demo:{order_id}")])
        if settings.can_pay_manual():
            rows.append([btn("🧾 Оплата по реквизитам", f"pay:manual:{order_id}")])
        rows.append([btn("❌ Отменить заказ", f"order:cancel:{order_id}")])
    elif order["status"] == STATUS_PAID_REVIEW:
        rows.append([btn("🔄 Проверить статус", f"order:view:{order_id}")])
    rows.append([btn("📦 Мои заказы", "my:orders"), btn("🏠 Меню", "menu:main")])
    return kb(*rows)


def manual_payment_kb(order_id: int) -> InlineKeyboardMarkup:
    return kb(
        [btn("✅ Я оплатил(а)", f"pay:sent:{order_id}")],
        [btn("⬅️ К заказу", f"order:view:{order_id}")],
    )


def my_orders_kb(orders: list[dict[str, Any]], currency: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for order in orders:
        short = STATUS_SHORT.get(order["status"], "•")
        rows.append(
            [
                btn(
                    f"№{order['id']} {short} {format_money(int(order['total']), currency)}",
                    f"order:view:{order['id']}",
                )
            ]
        )
    rows.append([btn("🏠 Меню", "menu:main")])
    return kb(*rows)


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return kb([btn("🏠 Меню", "menu:main")])


def cancel_kb() -> InlineKeyboardMarkup:
    return kb([btn("❌ Отмена", "co:cancel")])


def phone_saved_kb(phone: str) -> InlineKeyboardMarkup:
    return kb(
        [btn(f"✅ Оставить {phone}", "co:phone_saved")],
        [btn("❌ Отмена", "co:cancel")],
    )


def delivery_kb(delivery_fee: int, currency: str) -> InlineKeyboardMarkup:
    fee = f" (+{format_money(delivery_fee, currency)})" if delivery_fee else ""
    return kb(
        [btn("🏪 Самовывоз", "co:delivery:pickup"), btn(f"🚚 Доставка{fee}", "co:delivery:delivery")],
        [btn("❌ Отмена", "co:cancel")],
    )


def comment_kb() -> InlineKeyboardMarkup:
    return kb(
        [btn("Без комментария", "co:skip_comment")],
        [btn("❌ Отмена", "co:cancel")],
    )


# ------------------------------------------------------------------ администратор


def admin_panel_kb(stats: dict[str, Any]) -> InlineKeyboardMarkup:
    return kb(
        [
            btn(f"🆕 Новые ({stats.get('new', 0)})", "adm:list:new:0"),
            btn(f"⏳ Проверка ({stats.get('paid_review', 0)})", "adm:list:review:0"),
        ],
        [
            btn(f"🔥 В работе ({stats.get('active', 0)})", "adm:list:active:0"),
            btn(f"📋 Все ({stats.get('total', 0)})", "adm:list:all:0"),
        ],
        [btn("🔄 Обновить каталог из файла", "adm:reload")],
        [btn("🏠 Меню", "menu:main")],
    )


def admin_list_kb(
    orders: list[dict[str, Any]],
    *,
    status_filter: str,
    page: int,
    pages: int,
    currency: str,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for order in orders:
        short = STATUS_SHORT.get(order["status"], "•")
        rows.append(
            [
                btn(
                    f"№{order['id']} {short} {format_money(int(order['total']), currency)} · "
                    f"{order['customer_name'][:16]}",
                    f"adm:order:{order['id']}:{status_filter}:{page}",
                )
            ]
        )
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(btn("⬅️ Назад", f"adm:list:{status_filter}:{page - 1}"))
    if page + 1 < pages:
        nav.append(btn("Вперёд ➡️", f"adm:list:{status_filter}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([btn("⬅️ В админ-панель", "adm:panel"), btn("🏠 Меню", "menu:main")])
    return kb(*rows)


def admin_order_kb(
    order: dict[str, Any], *, status_filter: str = "queue", page: int = 0
) -> InlineKeyboardMarkup:
    order_id = order["id"]
    status = order["status"]
    ctx = f"{status_filter}:{page}"
    rows: list[list[InlineKeyboardButton]] = []
    if status == STATUS_PAID_REVIEW:
        rows.append([btn("✅ Подтвердить оплату", f"adm:pay:{order_id}:{ctx}")])
    if status in ADMIN_TRANSITIONS and STATUS_SHIPPED in ADMIN_TRANSITIONS[status]:
        rows.append([btn("🚚 Передан в доставку / готов", f"adm:set:{order_id}:{STATUS_SHIPPED}:{ctx}")])
    if status in ADMIN_TRANSITIONS and STATUS_DONE in ADMIN_TRANSITIONS[status]:
        rows.append([btn("🏁 Завершить заказ", f"adm:set:{order_id}:{STATUS_DONE}:{ctx}")])
    if status in ADMIN_TRANSITIONS and STATUS_CANCELLED in ADMIN_TRANSITIONS[status]:
        rows.append([btn("❌ Отменить заказ", f"adm:set:{order_id}:{STATUS_CANCELLED}:{ctx}")])
    rows.append(
        [
            btn("🔄 Обновить", f"adm:order:{order_id}:{ctx}"),
            btn("⬅️ К списку", f"adm:list:{ctx}"),
        ]
    )
    return kb(*rows)
