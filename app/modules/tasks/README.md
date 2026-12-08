# Модуль задач + Google Calendar

Голосовое или текстовое сообщение → задача в основном Google Calendar.

## Что нужно

1. `GEMINI_API_KEY` — Google AI Studio, free tier.
2. Apps Script Web App, который пишет в твой календарь.
3. Переменные на Bot-Hosting:

```env
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
TASKS_WEBAPP_URL=https://script.google.com/macros/s/.../exec
TASKS_WEBAPP_SECRET=длинная_случайная_строка
```

`GEMINI_API_KEY` и `TASKS_WEBAPP_SECRET` — Secret.

## 1. Apps Script

1. Открой https://script.google.com → **New project**.
2. Удали код-заглушку и вставь содержимое `apps_script.js`.
3. **Project Settings** → **Time zone**: `Europe/Minsk`.
4. **Project Settings** → **Script properties** → добавь:
   - `SECRET` = длинная случайная строка (она же `TASKS_WEBAPP_SECRET`).
5. **Deploy** → **New deployment** → **Web app**:
   - **Execute as**: `Me`
   - **Who has access**: `Anyone`
6. Нажми **Deploy**, разреши доступ к календарю, скопируй **Web app URL**.
7. Проверь:

```bash
curl -s -X POST "ВСТАВЬ_URL" \
  -H "Content-Type: application/json" \
  -d '{"secret":"ТВОЙ_SECRET","action":"ping"}'
```

Должно вернуться:

```json
{"ok":true,"pong":true,"calendar":"..."}
```

## 2. Как это работает

- Задачи создаются в **основном** календаре.
- В описании события ставится маркер `[sundial]` — бот трогает только свои события.
- Выполненная задача получает `✅` в названии, зелёный цвет и `[done]` в описании.
- Локально в SQLite хранится `event_id`, дата, время и статус.
- Просроченные открытые задачи остаются в списке с `⚠️`, пока их не закроют или не перенесут.
- Если в календаре что-то удалить вручную, бот просто не найдёт событие и сообщит об ошибке.

## 3. Команды

```
/tasks
/tasks_add
/tasks_today
/tasks_week
```

Голосовое сообщение тоже создаёт задачу.

## 4. Ограничения

- 256 МБ RAM: Google SDK не используется, только HTTPS к Apps Script.
- Gemini free tier имеет лимиты; при 429 бот попросит повторить позже.
- Если Gemini не примет OGG/Opus, отправь задачу текстом. Позже можно добавить fallback на Cloudflare Whisper.
- Apps Script может требовать повторной авторизации после изменения прав.
