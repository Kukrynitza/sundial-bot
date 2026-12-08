# Модуль задач и мероприятий

Голосовое или текстовое сообщение → **задача** в Google Tasks или
**мероприятие** в Google Calendar. Отдельный список и отдельный календарь
**SunDial**.

## Что нужно

1. `GEMINI_API_KEY` — Google AI Studio, free tier.
2. Apps Script Web App с доступом к Tasks и Calendar.
3. Переменные на Bot-Hosting:

```env
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-2.5-flash
TASKS_WEBAPP_URL=https://script.google.com/macros/s/.../exec
TASKS_WEBAPP_SECRET=длинная_случайная_строка
```

`GEMINI_API_KEY` и `TASKS_WEBAPP_SECRET` — Secret.

## 1. Список и календарь

Список задач:

1. Google Calendar → раздел **«Задачи»**.
2. **⋮** → **«Создать новый список»** → **SunDial**.

Календарь:

1. Google Calendar → **«Другие календари»** → **+**.
2. **«Создать новый календарь»** → **SunDial**.

Календарь должен быть отдельным: скрипт читает и удаляет в нём события,
личные календари не трогает.

## 2. Apps Script

1. Открой https://script.google.com → **New project**.
2. Вставь содержимое `apps_script.js`.
3. Слева **Services** → **+** → **Tasks API** → **Add**.
4. **Project Settings**:
   - **Script properties**:
     - `SECRET` — длинная случайная строка;
     - `TASK_LIST_TITLE` = `SunDial` (необязательно);
     - `CALENDAR_TITLE` = `SunDial` (необязательно);
   - **Time zone**: `Europe/Minsk` — иначе события уедут по времени.
5. **Deploy** → **New deployment** → **Web app**:
   - **Execute as**: `Me`
   - **Who has access**: `Anyone`
6. Разреши доступ, скопируй **Web app URL**.

Если менял код или добавлял доступ к календарю — снова **Manage deployments →
карандаш → Version: New version → Deploy**. Просто сохранить файл недостаточно.

## 3. Проверка

```bash
curl -sL -X POST "URL" -H "Content-Type: application/json" \
  -d '{"secret":"SECRET","action":"ping"}'
```

Ожидаемо:

```json
{"ok":true,"pong":true,"list":"SunDial","calendar":"SunDial","version":"tasks-v2"}
```

Если `calendar` равно `null`, календарь не найден или нет доступа — проверь
`CALENDAR_TITLE` и авторизацию. `diag` покажет точную причину.

## 4. Как это работает

**Задача** — простое действие или момент времени:

- название и дата — в Google Tasks, список SunDial;
- время — в названии: `17:30 Созвон с врачом`;
- напоминание присылает бот в Telegram;
- без даты — «Входящие».

**Мероприятие** — то, у чего есть период:

- название, начало и конец — в Google Calendar, календарь SunDial;
- напоминание ставит Google Calendar (`addPopupReminder`);
- в чат по мероприятию бот не пишет, чтобы не дублировать телефон;
- в Google Tasks мероприятие не попадает.

**Тип** определяет Gemini: если назван период («с 10 до 12», «на два часа») —
мероприятие, иначе задача. Тип можно переключить в `✏️ Изменить`, тогда запись
переезжает между Tasks и Calendar.

**Категория** — свободная метка (`работа`, `дом`, `здоровье`). Gemini пишет её
сама, можно править. В календарь уходит `#категория` в описании, в задачи —
полем в SQLite.

**Заметки** — обычный текст, Gemini заполняет из фразы, в `✏️ Изменить` можно
переписать целиком; `-` очищает.

**Хранение**: выполненное и прошедшее старше 60 дней удаляется из SQLite.
Google не трогаем: выполненные задачи в Tasks остаются, события в календаре тоже.

## 5. Команды

```
/tasks
/tasks_add
/tasks_today
/tasks_week
/tasks_inbox
```

Голосовое сообщение тоже создаёт запись.

## 6. Безопасность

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
- скрипт работает только со списком и календарём SunDial;
- `task_id` и `event_id` проверяются внутри SunDial;
- заголовок, заметки и даты проверяются, время напоминания ограничено;
- ошибки наружу — `internal error`, детали в Apps Script → Executions.

Ограничения:

- Web App с доступом **Anyone** — ссылка публичная, защита только секретом.
  Не публикуй URL.
- Без секрета можно спамить запросами и жечь квоту Apps Script.
- Google Tasks API не умеет время и напоминания — их делает бот.

## 7. Если `internal error`

1. **Настройки проекта** → **Свойства скрипта** → `DEBUG = 1`.
2. **Deploy → Manage deployments → New version → Deploy**.
3. Выполни:

```bash
curl -sL -X POST "URL" -H "Content-Type: application/json" \
  -d '{"secret":"SECRET","action":"diag"}'
```

4. В ответе будет точная ошибка, например:
   - `Tasks advanced service is not enabled` — добавь Tasks API в Services;
   - `calendar not found: SunDial` — создай календарь или проверь `CALENDAR_TITLE`;
   - `Authorization is required` — запусти тестовую функцию и разреши доступ;
   - `API is not enabled` — включи API в Cloud-проекте.
5. После диагностики поставь `DEBUG = 0` и снова задеплой новую версию.

Если `ping` не содержит `version`, работает старая версия кода — нужен
**New version**.

## 8. Ограничения

- 256 МБ RAM: Google SDK не используется, только HTTPS к Apps Script.
- Gemini free tier имеет лимиты; при 429 бот попросит повторить позже.
- Если Gemini не примет OGG/Opus, отправь задачу текстом.
- Мероприятие всегда с временем начала; «весь день» без времени не поддерживается.
- Apps Script может требовать повторной авторизации после изменения прав.
