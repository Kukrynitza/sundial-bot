# Модуль задач + Google Tasks

Голосовое или текстовое сообщение → задача в Google Tasks, в отдельном списке **SunDial**.

## Что нужно

1. `GEMINI_API_KEY` — Google AI Studio, free tier.
2. Apps Script Web App, который работает с Google Tasks.
3. Переменные на Bot-Hosting:

```env
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
TASKS_WEBAPP_URL=https://script.google.com/macros/s/.../exec
TASKS_WEBAPP_SECRET=длинная_случайная_строка
```

`GEMINI_API_KEY` и `TASKS_WEBAPP_SECRET` — Secret.

## 1. Список задач

1. Открой Google Calendar → раздел **«Задачи»**.
2. Нажми **⋮** → **«Создать новый список»**.
3. Назови его **SunDial**.

В приложении Google Tasks: меню → **«Создать список»**.

## 2. Apps Script

1. Открой https://script.google.com → **New project**.
2. Вставь содержимое `apps_script.js`.
3. Слева **Services** → **+** → **Tasks API** → **Add**.
4. **Project Settings** → **Script properties**:
   - `SECRET` = длинная случайная строка;
   - `TASK_LIST_TITLE` = `SunDial` (необязательно).
5. **Deploy** → **New deployment** → **Web app**:
   - **Execute as**: `Me`
   - **Who has access**: `Anyone`
6. Разреши доступ, скопируй **Web app URL**.
7. Проверь:

```bash
curl -s -X POST "URL" \
  -H "Content-Type: application/json" \
  -d '{"secret":"SECRET","action":"ping"}'
```

Ожидаемо:

```json
{"ok":true,"pong":true,"list":"SunDial"}
```

## 3. Как это работает

- Название, заметки и дата — в Google Tasks.
- Время **в названии**: `17:30 Созвон с врачом`.
- Время и «за сколько напомнить» — в SQLite (Google Tasks API их не поддерживает).
- Бот присылает напоминание в Telegram.
- Галочка в Google Calendar синхронизируется с ботом.
- Задачи без даты лежат в списке SunDial без `due` — это «Входящие».
- Просроченные задачи показываются с `⚠️`.

## 4. Команды

```
/tasks
/tasks_add
/tasks_today
/tasks_week
/tasks_inbox
```

Голосовое сообщение тоже создаёт задачу.

## 5. Безопасность

`SECRET` — это **не** Script ID и **не** Deployment ID. Это твой пароль:

- хранится в **Script Properties** и в Bot-Hosting как `TASKS_WEBAPP_SECRET`;
- передаётся в теле POST по HTTPS;
- в GitHub его нет.

Требования:

- 32–64 случайных символа (лучше `openssl rand -hex 32` — 256 бит);
- не вставлять в чат/скриншоты;
- если засветился — поменять в двух местах и перезапустить.

Защита:

- без правильного `SECRET` — `forbidden`;
- скрипт работает только со списком SunDial, личные задачи не трогает;
- `task_id` проверяется внутри списка;
- заголовок и заметки ограничены по длине, дата проверяется;
- ошибки наружу — `internal error`, детали в Apps Script → Executions.

Ограничения:

- Web App с доступом **Anyone** — ссылка публичная, защита только секретом. Не публикуй URL.
- Без секрета можно спамить запросами и жечь квоту Apps Script.
- Google Tasks API не умеет время и напоминания — их делает бот.

## 6. Если `internal error`

1. В Apps Script → **Настройки проекта** → **Свойства скрипта** добавь:

```text
DEBUG = 1
```

2. **Deploy → Manage deployments → New version → Deploy**.
3. Выполни:

```bash
curl -sL -X POST "URL" -H "Content-Type: application/json" \
  -d '{"secret":"SECRET","action":"diag"}'
```

4. В ответе будет точная ошибка, например:
   - `Tasks advanced service is not enabled`;
   - `Authorization is required`;
   - `API is not enabled`.
5. После диагностики убери `DEBUG=1` (или поставь `0`) и снова задеплой новую версию.

Если `ping` возвращает `calendar`, а не `list`, значит работает старая версия кода — нужен **New version**.

## 7. Ограничения

- 256 МБ RAM: Google SDK не используется, только HTTPS к Apps Script.
- Gemini free tier имеет лимиты; при 429 бот попросит повторить позже.
- Если Gemini не примет OGG/Opus, отправь задачу текстом.
- Apps Script может требовать повторной авторизации после изменения прав.
