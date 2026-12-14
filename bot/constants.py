from __future__ import annotations

STATUS_NEW = "new"
STATUS_PAID_REVIEW = "paid_review"
STATUS_PAID = "paid"
STATUS_SHIPPED = "shipped"
STATUS_DONE = "done"
STATUS_CANCELLED = "cancelled"

STATUS_LABELS: dict[str, str] = {
    STATUS_NEW: "🕐 Ожидает оплаты",
    STATUS_PAID_REVIEW: "⏳ Ожидает подтверждения оплаты",
    STATUS_PAID: "✅ Оплачен",
    STATUS_SHIPPED: "🚚 Передан в доставку / готов к выдаче",
    STATUS_DONE: "🏁 Завершён",
    STATUS_CANCELLED: "❌ Отменён",
}

PAID_STATUSES = (STATUS_PAID, STATUS_SHIPPED, STATUS_DONE)
ACTIVE_STATUSES = (STATUS_NEW, STATUS_PAID_REVIEW, STATUS_PAID, STATUS_SHIPPED)
CANCELLABLE_BY_USER = (STATUS_NEW, STATUS_PAID_REVIEW)

# Какие статусы администратор может выставить вручную из карточки заказа.
ADMIN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    STATUS_NEW: (STATUS_CANCELLED,),
    STATUS_PAID_REVIEW: (STATUS_CANCELLED,),
    STATUS_PAID: (STATUS_SHIPPED, STATUS_CANCELLED),
    STATUS_SHIPPED: (STATUS_DONE, STATUS_CANCELLED),
    STATUS_DONE: (),
    STATUS_CANCELLED: (),
}

DELIVERY_LABELS: dict[str, str] = {
    "pickup": "🏪 Самовывоз",
    "delivery": "🚚 Доставка",
    "digital": "📧 Электронная доставка (в чат)",
}

PAYMENT_LABELS: dict[str, str] = {
    "": "—",
    "demo": "💳 Демо-оплата",
    "manual": "🧾 Перевод по реквизитам",
}


def is_digital_only(items: list[dict]) -> bool:
    return bool(items) and all(bool(item["is_digital"]) for item in items)
