from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import aiosqlite

from bot.constants import (
    ACTIVE_STATUSES,
    PAID_STATUSES,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_NEW,
    STATUS_PAID,
    STATUS_PAID_REVIEW,
    STATUS_SHIPPED,
)
from bot.utils import now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    emoji TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES categories(id),
    sku TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price INTEGER NOT NULL,
    stock INTEGER NOT NULL DEFAULT 0,
    is_digital INTEGER NOT NULL DEFAULT 0,
    digital_content TEXT NOT NULL DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT NOT NULL DEFAULT '',
    first_name TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    qty INTEGER NOT NULL,
    PRIMARY KEY (user_id, product_id)
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    delivery_method TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    items_total INTEGER NOT NULL,
    delivery_fee INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'new',
    payment_method TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    paid_at TEXT
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER,
    title TEXT NOT NULL,
    price INTEGER NOT NULL,
    qty INTEGER NOT NULL,
    is_digital INTEGER NOT NULL DEFAULT 0,
    digital_content TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);
"""


class CatalogError(ValueError):
    """Ошибка в файле каталога."""


class StockError(ValueError):
    """Товара не хватает на складе."""


def load_catalog_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise CatalogError(f"Файл каталога не найден: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"Некорректный JSON в {path.name}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("categories"), list):
        raise CatalogError("В каталоге должна быть структура {\"categories\": [...]}.")

    seen_skus: set[str] = set()
    for category in data["categories"]:
        if not isinstance(category, dict):
            raise CatalogError("Категория должна быть объектом.")
        for field in ("key", "title"):
            if not str(category.get(field, "")).strip():
                raise CatalogError(f"У категории не заполнено поле {field}.")
        products = category.get("products", [])
        if not isinstance(products, list):
            raise CatalogError(f"products категории {category['key']} должен быть списком.")
        for product in products:
            if not isinstance(product, dict):
                raise CatalogError("Товар должен быть объектом.")
            for field in ("sku", "title"):
                if not str(product.get(field, "")).strip():
                    raise CatalogError(f"У товара не заполнено поле {field}.")
            if product["sku"] in seen_skus:
                raise CatalogError(f"Повторяющийся sku: {product['sku']}")
            seen_skus.add(product["sku"])
            if not isinstance(product.get("price"), int) or product["price"] < 0:
                raise CatalogError(f"Некорректная цена у товара {product['sku']}.")
            stock = product.get("stock", 0)
            if not isinstance(stock, int) or stock < 0:
                raise CatalogError(f"Некорректный остаток у товара {product['sku']}.")
    return data


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных не подключена. Вызовите connect().")
        return self._conn

    async def connect(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @staticmethod
    def _rows(rows: list[aiosqlite.Row]) -> list[dict[str, Any]]:
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------ каталог

    async def sync_catalog(self, data: dict[str, Any]) -> dict[str, int]:
        """Создаёт или обновляет категории и товары из catalog.json.

        Остатки (stock) существующих товаров не перезаписываются, чтобы
        перезапуск бота не возвращал проданные позиции.
        """
        conn = self.conn
        seen_categories: list[str] = []
        seen_products: list[str] = []
        product_count = 0

        for cat_sort, category in enumerate(data.get("categories", [])):
            key = str(category["key"]).strip()
            seen_categories.append(key)
            await conn.execute(
                """
                INSERT INTO categories (key, title, emoji, sort, active)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(key) DO UPDATE SET
                    title = excluded.title,
                    emoji = excluded.emoji,
                    sort = excluded.sort,
                    active = 1
                """,
                (
                    key,
                    str(category["title"]).strip(),
                    str(category.get("emoji", "")).strip(),
                    cat_sort,
                ),
            )
            cursor = await conn.execute("SELECT id FROM categories WHERE key = ?", (key,))
            cat_row = await cursor.fetchone()
            category_id = int(cat_row["id"])

            for prod_sort, product in enumerate(category.get("products", [])):
                sku = str(product["sku"]).strip()
                seen_products.append(sku)
                product_count += 1
                is_digital = 1 if product.get("digital") else 0
                await conn.execute(
                    """
                    INSERT INTO products (
                        category_id, sku, title, description, price, stock,
                        is_digital, digital_content, sort, active
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                    ON CONFLICT(sku) DO UPDATE SET
                        category_id = excluded.category_id,
                        title = excluded.title,
                        description = excluded.description,
                        price = excluded.price,
                        stock = CASE WHEN products.active = 0 AND excluded.stock > products.stock
                                     THEN excluded.stock ELSE products.stock END,
                        is_digital = excluded.is_digital,
                        digital_content = excluded.digital_content,
                        sort = excluded.sort,
                        active = 1
                    """,
                    (
                        category_id,
                        sku,
                        str(product["title"]).strip(),
                        str(product.get("description", "")).strip(),
                        int(product["price"]),
                        int(product.get("stock", 0)),
                        is_digital,
                        str(product.get("digital_content", "")).strip(),
                        prod_sort,
                    ),
                )

        if seen_categories:
            placeholders = ",".join("?" for _ in seen_categories)
            await conn.execute(
                f"UPDATE categories SET active = 0 WHERE key NOT IN ({placeholders})",
                seen_categories,
            )
        if seen_products:
            placeholders = ",".join("?" for _ in seen_products)
            await conn.execute(
                f"UPDATE products SET active = 0 WHERE sku NOT IN ({placeholders})",
                seen_products,
            )
        await conn.commit()
        return {"categories": len(seen_categories), "products": product_count}

    async def list_categories(self) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            """
            SELECT c.* FROM categories c
            WHERE c.active = 1
              AND EXISTS (SELECT 1 FROM products p WHERE p.category_id = c.id AND p.active = 1)
            ORDER BY c.sort, c.id
            """
        )
        return self._rows(await cursor.fetchall())

    async def get_category(self, category_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            "SELECT * FROM categories WHERE id = ? AND active = 1", (category_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def list_products(self, category_id: int) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            "SELECT * FROM products WHERE category_id = ? AND active = 1 ORDER BY sort, id",
            (category_id,),
        )
        return self._rows(await cursor.fetchall())

    async def get_product(self, product_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute("SELECT * FROM products WHERE id = ?", (product_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------ пользователи

    async def upsert_user(self, user_id: int, username: str, first_name: str) -> None:
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name
            """,
            (user_id, username or "", first_name or "", now_iso()),
        )
        await self.conn.commit()

    async def get_user(self, user_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def save_user_contact(self, user_id: int, name: str, phone: str) -> None:
        await self.conn.execute(
            "UPDATE users SET name = ?, phone = ? WHERE user_id = ?", (name, phone, user_id)
        )
        await self.conn.commit()

    # ------------------------------------------------------------------ корзина

    async def cart_items(self, user_id: int) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            """
            SELECT ci.product_id, ci.qty, p.title, p.price, p.stock,
                   p.is_digital, p.active,
                   (p.price * ci.qty) AS line_total
            FROM cart_items ci
            JOIN products p ON p.id = ci.product_id
            WHERE ci.user_id = ?
            ORDER BY ci.product_id
            """,
            (user_id,),
        )
        return self._rows(await cursor.fetchall())

    async def cart_qty(self, user_id: int, product_id: int) -> int:
        cursor = await self.conn.execute(
            "SELECT qty FROM cart_items WHERE user_id = ? AND product_id = ?",
            (user_id, product_id),
        )
        row = await cursor.fetchone()
        return int(row["qty"]) if row else 0

    async def cart_count(self, user_id: int) -> int:
        cursor = await self.conn.execute(
            "SELECT COALESCE(SUM(qty), 0) AS cnt FROM cart_items WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        return int(row["cnt"])

    async def cart_summary(self, user_id: int) -> tuple[list[dict[str, Any]], int, int]:
        items = await self.cart_items(user_id)
        count = sum(int(item["qty"]) for item in items)
        total = sum(int(item["line_total"]) for item in items)
        return items, count, total

    async def add_to_cart(
        self, user_id: int, product_id: int, delta: int = 1
    ) -> tuple[int, str | None]:
        product = await self.get_product(product_id)
        if not product or not product["active"]:
            return await self.cart_qty(user_id, product_id), "Товар недоступен."
        current = await self.cart_qty(user_id, product_id)
        new_qty = current + delta
        if new_qty <= 0:
            await self.conn.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND product_id = ?",
                (user_id, product_id),
            )
            await self.conn.commit()
            return 0, None
        stock = int(product["stock"])
        if new_qty > stock:
            return current, f"В наличии только {stock} шт."
        await self.conn.execute(
            """
            INSERT INTO cart_items (user_id, product_id, qty)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, product_id) DO UPDATE SET qty = excluded.qty
            """,
            (user_id, product_id, new_qty),
        )
        await self.conn.commit()
        return new_qty, None

    async def remove_from_cart(self, user_id: int, product_id: int) -> None:
        await self.conn.execute(
            "DELETE FROM cart_items WHERE user_id = ? AND product_id = ?", (user_id, product_id)
        )
        await self.conn.commit()

    async def clear_cart(self, user_id: int) -> None:
        await self.conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        await self.conn.commit()

    # ------------------------------------------------------------------ заказы

    async def create_order(
        self,
        *,
        user_id: int,
        username: str,
        customer_name: str,
        phone: str,
        delivery_method: str,
        address: str,
        comment: str,
        delivery_fee: int,
    ) -> int:
        """Создаёт заказ из корзины, списывает остатки и очищает корзину."""
        conn = self.conn
        items = await self.cart_items(user_id)
        if not items:
            raise StockError("Корзина пуста.")

        now = now_iso()
        try:
            await conn.execute("BEGIN IMMEDIATE")
            items_total = 0
            for item in items:
                cursor = await conn.execute(
                    "SELECT title, price, stock, is_digital, digital_content, active "
                    "FROM products WHERE id = ?",
                    (item["product_id"],),
                )
                product = await cursor.fetchone()
                if not product or not product["active"]:
                    raise StockError(f"Товар «{item['title']}» больше недоступен.")
                if int(product["stock"]) < int(item["qty"]):
                    raise StockError(
                        f"Товара «{product['title']}» осталось только {product['stock']} шт."
                    )
                items_total += int(product["price"]) * int(item["qty"])

            digital_only = all(int(item["is_digital"]) for item in items)
            fee = 0 if delivery_method == "pickup" or digital_only else int(delivery_fee)
            total = items_total + fee

            cursor = await conn.execute(
                """
                INSERT INTO orders (
                    user_id, username, customer_name, phone, delivery_method, address,
                    comment, items_total, delivery_fee, total, status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    username or "",
                    customer_name,
                    phone,
                    "digital" if digital_only else delivery_method,
                    "" if digital_only else address,
                    comment,
                    items_total,
                    fee,
                    total,
                    STATUS_NEW,
                    now,
                    now,
                ),
            )
            order_id = int(cursor.lastrowid)

            for item in items:
                cursor = await conn.execute(
                    "SELECT title, price, stock, is_digital, digital_content FROM products WHERE id = ?",
                    (item["product_id"],),
                )
                product = await cursor.fetchone()
                await conn.execute(
                    """
                    INSERT INTO order_items (
                        order_id, product_id, title, price, qty, is_digital, digital_content
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        order_id,
                        item["product_id"],
                        product["title"],
                        int(product["price"]),
                        int(item["qty"]),
                        int(product["is_digital"]),
                        product["digital_content"],
                    ),
                )
                await conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ?",
                    (int(item["qty"]), item["product_id"]),
                )

            await conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            await conn.commit()
            return order_id
        except Exception:
            await conn.rollback()
            raise

    async def get_order(self, order_id: int) -> dict[str, Any] | None:
        cursor = await self.conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_order_items(self, order_id: int) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id", (order_id,)
        )
        return self._rows(await cursor.fetchall())

    async def list_orders(
        self,
        *,
        user_id: int | None = None,
        statuses: tuple[str, ...] | list[str] | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        if user_id is not None:
            where.append("user_id = ?")
            params.append(user_id)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            where.append(f"status IN ({placeholders})")
            params.extend(statuses)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        params.extend([int(limit), int(offset)])
        cursor = await self.conn.execute(
            f"SELECT * FROM orders {clause} ORDER BY id DESC LIMIT ? OFFSET ?", params
        )
        return self._rows(await cursor.fetchall())

    async def count_orders(
        self,
        *,
        user_id: int | None = None,
        statuses: tuple[str, ...] | list[str] | None = None,
    ) -> int:
        where: list[str] = []
        params: list[Any] = []
        if user_id is not None:
            where.append("user_id = ?")
            params.append(user_id)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            where.append(f"status IN ({placeholders})")
            params.extend(statuses)
        clause = f"WHERE {' AND '.join(where)}" if where else ""
        cursor = await self.conn.execute(f"SELECT COUNT(*) AS cnt FROM orders {clause}", params)
        row = await cursor.fetchone()
        return int(row["cnt"])

    async def update_order_status(
        self,
        order_id: int,
        new_status: str,
        *,
        paid: bool = False,
        payment_method: str | None = None,
        restore_stock: bool = False,
    ) -> None:
        conn = self.conn
        now = now_iso()
        try:
            await conn.execute("BEGIN IMMEDIATE")
            if restore_stock:
                cursor = await conn.execute(
                    "SELECT product_id, qty FROM order_items WHERE order_id = ?", (order_id,)
                )
                for row in await cursor.fetchall():
                    if row["product_id"] is not None:
                        await conn.execute(
                            "UPDATE products SET stock = stock + ? WHERE id = ?",
                            (int(row["qty"]), int(row["product_id"])),
                        )
            await conn.execute(
                """
                UPDATE orders
                SET status = ?,
                    updated_at = ?,
                    paid_at = CASE WHEN ? = 1 THEN ? ELSE paid_at END,
                    payment_method = COALESCE(?, payment_method)
                WHERE id = ?
                """,
                (new_status, now, 1 if paid else 0, now, payment_method, order_id),
            )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise

    async def finish_digital_order(self, order_id: int) -> None:
        await self.update_order_status(order_id, STATUS_DONE)

    async def get_stats(self) -> dict[str, Any]:
        cursor = await self.conn.execute("SELECT status, COUNT(*) AS cnt FROM orders GROUP BY status")
        by_status = {row["status"]: int(row["cnt"]) for row in await cursor.fetchall()}
        placeholders = ",".join("?" for _ in PAID_STATUSES)
        cursor = await self.conn.execute(
            f"SELECT COALESCE(SUM(total), 0) AS revenue FROM orders WHERE status IN ({placeholders})",
            PAID_STATUSES,
        )
        revenue = int((await cursor.fetchone())["revenue"])
        cursor = await self.conn.execute("SELECT COUNT(*) AS cnt FROM users")
        users = int((await cursor.fetchone())["cnt"])
        cursor = await self.conn.execute("SELECT COUNT(*) AS cnt FROM products WHERE active = 1")
        products = int((await cursor.fetchone())["cnt"])
        return {
            "total": sum(by_status.values()),
            "by_status": by_status,
            "revenue": revenue,
            "users": users,
            "products": products,
            "new": by_status.get(STATUS_NEW, 0),
            "paid_review": by_status.get(STATUS_PAID_REVIEW, 0),
            "active": sum(by_status.get(status, 0) for status in ACTIVE_STATUSES),
        }
