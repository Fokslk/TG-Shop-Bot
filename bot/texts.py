from __future__ import annotations

from typing import Any

from bot.constants import (
    DELIVERY_LABELS,
    PAYMENT_LABELS,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_LABELS,
    STATUS_PAID_REVIEW,
)
from bot.utils import esc, format_dt, format_money


def order_status_line(order: dict[str, Any]) -> str:
    return STATUS_LABELS.get(order["status"], order["status"])


def format_items_short(items: list[dict[str, Any]], currency: str) -> str:
    lines: list[str] = []
    for item in items:
        mark = " 📧" if int(item["is_digital"]) else ""
        lines.append(
            f"• {esc(item['title'])}{mark} × {item['qty']} — "
            f"{format_money(int(item['price']) * int(item['qty']), currency)}"
        )
    return "\n".join(lines)


def format_order_card(
    order: dict[str, Any], items: list[dict[str, Any]], currency: str, *, for_admin: bool = False
) -> str:
    lines = [
        f"🧾 <b>Заказ №{order['id']}</b>",
        f"Статус: <b>{order_status_line(order)}</b>",
        f"Создан: {format_dt(order['created_at'])}",
        "",
        "<b>Состав заказа:</b>",
        format_items_short(items, currency),
        "",
        f"Товары: {format_money(int(order['items_total']), currency)}",
    ]
    if int(order["delivery_fee"]):
        lines.append(f"Доставка: {format_money(int(order['delivery_fee']), currency)}")
    lines.append(f"<b>Итого: {format_money(int(order['total']), currency)}</b>")
    lines.append("")
    lines.append(f"Получение: {DELIVERY_LABELS.get(order['delivery_method'], order['delivery_method'])}")
    if order["address"]:
        lines.append(f"Адрес: {esc(order['address'])}")
    lines.append(f"Получатель: {esc(order['customer_name'])}, {esc(order['phone'])}")
    if order["comment"]:
        lines.append(f"Комментарий: {esc(order['comment'])}")
    lines.append(f"Оплата: {PAYMENT_LABELS.get(order['payment_method'], order['payment_method'])}")
    if order["paid_at"]:
        lines.append(f"Оплачен: {format_dt(order['paid_at'])}")
    status = order["status"]
    if status == "new":
        if not for_admin:
            lines.append("\n💡 Выберите способ оплаты ниже.")
    elif status == STATUS_PAID_REVIEW:
        lines.append("\n⏳ Проверяем поступление оплаты. Обычно это занимает до 15 минут.")
    elif status == "paid":
        method = order["delivery_method"]
        if method == "pickup":
            lines.append("\n📦 Заказ оплачен. Ждём вас за самовывозом!")
        elif method == "delivery":
            lines.append("\n🚚 Заказ оплачен. Скоро передадим курьеру.")
    elif order["status"] == STATUS_DONE:
        lines.append("\n🏁 Заказ завершён. Спасибо за покупку!")
    elif order["status"] == STATUS_CANCELLED:
        lines.append("\n❌ Заказ отменён. Если это ошибка — напишите нам.")
    return "\n".join(lines)


def format_admin_order_card(order: dict[str, Any], items: list[dict[str, Any]], currency: str) -> str:
    card = format_order_card(order, items, currency, for_admin=True)
    buyer = f"@{esc(order['username'])}" if order["username"] else "без username"
    return f"{card}\n\n👤 Покупатель: {buyer} (ID <code>{order['user_id']}</code>)"


def format_product_card(product: dict[str, Any], currency: str, in_cart: int = 0) -> str:
    lines = [f"<b>{esc(product['title'])}</b>", "", esc(product["description"] or "Без описания."), ""]
    lines.append(f"Цена: <b>{format_money(int(product['price']), currency)}</b>")
    if int(product["is_digital"]):
        lines.append("📧 Электронный товар — придёт сообщением после оплаты.")
    else:
        stock = int(product["stock"])
        lines.append(f"В наличии: {stock} шт." if stock > 0 else "Нет в наличии")
    if in_cart:
        lines.append(f"🛒 В корзине: {in_cart} шт.")
    return "\n".join(lines)


def format_cart(items: list[dict[str, Any]], total: int, currency: str) -> str:
    if not items:
        return "🛒 <b>Корзина пуста</b>\n\nЗагляните в каталог — там свежий кофе и десерты."
    lines = ["🛒 <b>Корзина</b>", ""]
    for item in items:
        lines.append(
            f"• {esc(item['title'])} × {item['qty']} — "
            f"{format_money(int(item['line_total']), currency)}"
        )
    lines.extend(["", f"<b>Итого: {format_money(total, currency)}</b>"])
    lines.append("\nКоличество можно изменить кнопками под сообщением.")
    return "\n".join(lines)


def format_orders_list(orders: list[dict[str, Any]], currency: str, *, admin: bool = False) -> str:
    if not orders:
        return "📦 Заказов пока нет."
    title = "📋 <b>Все заказы</b>" if admin else "📦 <b>Мои заказы</b>"
    lines = [title, ""]
    for order in orders:
        lines.append(
            f"№{order['id']} от {format_dt(order['created_at'])} — "
            f"{format_money(int(order['total']), currency)}\n   {order_status_line(order)}"
        )
    lines.append("\nНажмите на заказ, чтобы открыть подробности.")
    return "\n".join(lines)


def format_stats(stats: dict[str, Any], currency: str) -> str:
    return (
        "📊 <b>Статистика магазина</b>\n\n"
        f"Пользователей: {stats['users']}\n"
        f"Товаров в каталоге: {stats['products']}\n"
        f"Всего заказов: {stats['total']}\n"
        f"🕐 Ожидают оплаты: {stats.get('new', 0)}\n"
        f"⏳ Ждут проверки оплаты: {stats.get('paid_review', 0)}\n"
        f"🔥 В работе: {stats.get('active', 0)}\n"
        f"💰 Выручка (оплаченные): {format_money(int(stats['revenue']), currency)}"
    )


def format_help(settings: Any) -> str:
    lines = [
        "ℹ️ <b>Помощь</b>",
        "",
        "🛍 <b>Каталог</b> — выберите категорию и добавьте товары в корзину.",
        "🛒 <b>Корзина</b> — измените количество и оформите заказ.",
        "📦 <b>Мои заказы</b> — статусы и подробности ваших заказов.",
        "",
    ]
    if settings.can_pay_demo():
        lines.append("💳 <b>Демо-оплата</b> — имитация оплаты для проверки сценария.")
    if settings.can_pay_manual():
        lines.append("🧾 <b>Оплата по реквизитам</b> — перевод по СБП, подтверждение администратором.")
    if settings.support_contact:
        lines.append(f"\nСвязь с нами: {esc(settings.support_contact)}")
    lines.append("\nКоманды: /start — меню, /cancel — отменить действие, /help — помощь.")
    return "\n".join(lines)
