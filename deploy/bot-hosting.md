# Деплой на Bot-Hosting Free

Бесплатный тариф без карты: 256 МБ RAM, 512 МБ диска, 1 деплой, без сна,
бэкап каждый час, SQLite на постоянном диске.

Минус: продление вручную каждые 4 дня.

## 1. Аккаунт

1. Открой https://bot-hosting.net/login.
2. Зарегистрируйся — карта не нужна.
3. Подтверди email.

## 2. Деплой

1. **New deployment** → **Application** → **Python**.
2. Source → **GitHub**.
3. Репозиторий: `Kukrynitza/sundial-bot`, ветка `master`.
4. Entry file: `main.py`.
5. Runtime: Python 3.14 (по умолчанию).
6. Start command оставь стандартный — он установит `requirements.txt` и запустит `main.py`.
   Если поля нет, укажи:

```bash
pip install -r requirements.txt && python main.py
```

## 3. Переменные

В **Environment** добавь:

```env
BOT_TOKEN=токен_из_BotFather
OWNER_ID=1837897327
PASS_RW_USE_GOOGLE_PROXY=1
TZ=Europe/Minsk
DATA_DIR=/home/container/data

GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
TASKS_WEBAPP_URL=https://script.google.com/macros/s/.../exec
TASKS_WEBAPP_SECRET=...
```

Необязательно — группа с темами:

```env
GROUP_CHAT_ID=-1001234567890
```

Напоминание о продлении сервера:

```env
HOSTING_URL=https://bot-hosting.net/dash/deployments/...
HOSTING_REPEAT_DAYS=4
HOSTING_FIRST_DUE=2026-12-17
```

`/hosting` показывает статус, «Продлил» сдвигает срок на 4 дня.

Кино (TMDB):

```env
TMDB_API_KEY=...
TMDB_SESSION_ID=...
TMDB_ACCOUNT_ID=...
```

`TMDB_ACCOUNT_ID` необязателен. Как получить ключ и сессию — в
`app/modules/movies/README.md`. Тема **«Кино»** создаётся автоматически.

1. Создай **приватную** группу и включи в ней **«Темы»**.
2. Добавь бота и сделай админом с правом **«Управлять темами»**.
3. В группе отправь **`/chatid`** и скопируй `ID чата` в `GROUP_CHAT_ID`.
4. Бот сам создаст темы **Транспорт** и **Календарь**. Дальше:
   - **General** — голосовые расшифровываются в текст;
   - **Транспорт** — поиск, результаты, пересадки, наблюдения и уведомления;
   - **Календарь** — задачи, мероприятия, напоминания и дайджесты.

   Команды и кнопки работают только в своей теме, иначе бот подскажет, куда перейти.
   Без `GROUP_CHAT_ID` всё работает в личке.

`BOT_TOKEN`, `GEMINI_API_KEY` и `TASKS_WEBAPP_SECRET` отметь как **Secret**.
Для задач сначала настрой Apps Script: `app/modules/tasks/README.md`.
В Apps Script включи **Services → Tasks API** и создай список и календарь
**SunDial**, иначе задачи и мероприятия не заработают.

## 4. Запуск

1. Нажми **Launch deployment**.
2. Открой **Console**.
3. Должно появиться:

```text
Подсказки команд установлены: start, menu, transport, ..., tasks
Планировщик запущен: 5 задач
Start polling
Run polling for bot @Bel3Trans3Bot
```

4. Напиши боту `/start` и проверь меню.

## 5. Важно перед запуском

**Останови локального бота.** Два polling-инстанса с одним токеном дают:

```text
Conflict: terminated by other getUpdates request
```

Закрой окно `start_bot.bat` или останови процесс `python main.py` / `python -m app.bot`.

## 6. Продление

Бесплатный тариф не продлевается сам:

1. Панель → **Billing**.
2. **Renew free plan**.
3. Пройди bot-check.
4. **Renew for 4 days**.

Письмо и предупреждение за 48 часов приходят заранее. Если пропустить —
3 дня грейса, потом деплой удаляется (бэкапы хранятся 30 дней).

Автоматические продления запрещены правилами хостинга.

## 7. Обновления

1. Запушь изменения в `master`.
2. В панели нажми **Redeploy** / **Pull** (или перезапусти деплой).
3. Проверь Console.

Если включён auto-pull, бот подтянет изменения при перезапуске.

## 8. Что сохраняется

- `data/bot.db` — SQLite с наблюдениями и кэшем поисков.
- Бэкапы каждый час, история 24 часа.
- Файлы и база переживают перезапуск и обновление из Git.

## Если что-то не работает

- **`Conflict`** — где-то запущен второй бот с этим токеном. Останови локальный.
- **`ModuleNotFoundError`** — проверь `requirements.txt` и start command.
- **`BOT_TOKEN` не задан** — проверь Environment, имя переменной и Secret.
- **Бот падает по памяти** — 256 МБ впритык. Смотри Console; бот уже лениво
  грузит `dateparser` и `bs4`. Если не хватает — оптимизируем дальше или
  переходим на платный Starter.
- **Неверная дата/время** — проверь `TZ=Europe/Minsk`.
