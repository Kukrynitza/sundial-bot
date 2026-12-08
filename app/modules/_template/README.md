# Шаблон модуля

1. Скопируй папку `_template` в `app/modules/<имя>`.
2. Переименуй `name` в `Module`.
3. Поменяй `MenuItem(label, callback, row)`.
4. Добавь команду в `commands` (с префиксом модуля, чтобы не пересекаться с другими ботами):

```python
from app.core.commands import CommandInfo

commands=(
    CommandInfo("mymodule_do", "Что делает команда", order=100),
)
```

5. Добавь роутер и пункт меню в `app/bot.py`:

```python
from app.modules import my_module

MODULES = (transport.module, my_module.module)
```

6. Если модулю нужны фоновые задачи:

```python
async def setup(bot, scheduler):
    scheduler.every("my-job", 60, my_job)

module = Module(..., setup=setup)
```

7. Если модулю нужна своя таблица — создай `storage.py` и используй
   `app.core.db.connect()`. Если БД не нужна — не создавай.

Модуль не должен импортировать другие модули. Общее — только `app.core`.
