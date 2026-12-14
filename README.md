# TG-Shop-Bot — Telegram-бот магазина

Шаблон магазина на Python, aiogram 3 и SQLite: каталог из `catalog.json`, корзина, оформление заказа, доставка или самовывоз, оплата (демо и/или вручную), цифровые товары и админ-панель.

## Запуск

1. Создайте бота у [@BotFather](https://t.me/BotFather), узнайте свой Telegram ID (например, через @userinfobot).
2. Запустите `start.bat`: при первом запуске он создаст `.venv`, установит зависимости и откроет `.env`. Укажите `BOT_TOKEN` и `ADMIN_IDS`.
3. Запустите `start.bat` снова. Вручную: `python -m venv .venv`, `.\.venv\Scripts\pip install -r requirements.txt`, `Copy-Item .env.example .env`, `.\.venv\Scripts\python run.py`.
4. В Telegram отправьте боту `/start`; администратору доступна `/admin`.

## Настройки (`.env`)

- `BOT_TOKEN`, `ADMIN_IDS` — токен и ID администраторов через запятую (обязательно).
- `PAYMENT_MODE` — `demo`, `manual` или `both`; `PAYMENT_DETAILS` — реквизиты для ручной оплаты.
- `SHOP_NAME`, `CURRENCY`, `DELIVERY_FEE`, `SUPPORT_CONTACT` — название, валюта, доставка, поддержка.
- `CATALOG_PATH`, `DB_PATH`, `LOG_DIR` — пути (по умолчанию `catalog.json`, `data/shop.db`, `logs`).

## Каталог (`catalog.json`)

Разделы `categories` → `products`: `sku`, `title`, `description`, `price`, `stock`. Для цифрового товара добавьте `"digital": true` и `"digital_content"`. Остатки хранятся в БД. После правки файла: `/admin` → «Обновить каталог из файла».

## Команды

- `/start` — каталог, корзина, мои заказы, помощь.
- `/help`, `/cancel`.
- `/admin` — статистика, заказы по статусам, подтверждение ручной оплаты, смена статусов, обновление каталога.

## Проверка

```powershell
.\.venv\Scripts\python.exe selftest.py
```

Проверяет каталог, корзину, остатки, заказы, оплату, цифровые товары и статистику без Telegram.

## Ограничения

Реальная оплата не подключена (демо-кнопка или подтверждение администратором). Фото товаров не поддерживаются. FSM хранится в памяти: незавершённое оформление после перезапуска начинается заново. `.env`, `data/` и `logs/` в `.gitignore`.

Код — в `bot/`: `handlers/` (роутеры), `services.py` (оплата и статусы), `db.py` (SQLite), `keyboards.py`, `texts.py`.
