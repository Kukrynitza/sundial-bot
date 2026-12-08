/**
 * Sundial → Google Tasks.
 *
 * 1. script.google.com → New project.
 * 2. Paste this file.
 * 3. Services → + → Tasks API → Add. Authorize.
 * 4. Project Settings → Script properties:
 *      SECRET = длинная случайная строка
 *      TASK_LIST_TITLE = SunDial (необязательно)
 * 5. Deploy → New deployment → Web app:
 *      Execute as: Me
 *      Who has access: Anyone
 * 6. Copy the Web app URL.
 *
 * SECRET — это НЕ Script ID и НЕ Deployment ID.
 */

const SECRET_PROP = 'SECRET';
const LIST_TITLE_PROP = 'TASK_LIST_TITLE';
const LIST_ID_PROP = 'TASK_LIST_ID';
const DEFAULT_LIST_TITLE = 'SunDial';
const MAX_TITLE = 1024;
const MAX_NOTES = 8192;
const VERSION = 'tasks-v1';

function doGet() {
  return json({ ok: true, service: 'sundial-tasks', version: VERSION });
}

function doPost(e) {
  try {
    const raw = e && e.postData && e.postData.contents;
    if (!raw) return json({ ok: false, error: 'bad request' });

    let body;
    try {
      body = JSON.parse(raw);
    } catch (err) {
      return json({ ok: false, error: 'bad request' });
    }

    const expected = getSecret();
    if (!expected || !safeEqual(String(body.secret || ''), expected)) {
      return json({ ok: false, error: 'forbidden' });
    }

    const action = String(body.action || '');
    const listId = getTaskListId();

    switch (action) {
      case 'ping': {
        const list = Tasks.Tasklists.get(listId);
        return json({
          ok: true,
          pong: true,
          list: list.title,
          version: VERSION,
          tasks_service: typeof Tasks !== 'undefined',
        });
      }

      case 'diag': {
        if (typeof Tasks === 'undefined') {
          return json({ ok: true, version: VERSION, tasks: false });
        }
        const id = getTaskListId();
        const list = Tasks.Tasklists.get(id);
        return json({
          ok: true,
          version: VERSION,
          tasks: true,
          list_id: id,
          list_title: list.title,
        });
      }

      case 'create': {
        const task = cleanTask(body.task);
        const created = Tasks.Tasks.insert(toRemote(task, false), listId);
        return json({ ok: true, task_id: created.id, status: created.status });
      }

      case 'update': {
        const task = cleanTask(body.task);
        const taskId = String(body.task_id || '');
        getTask(listId, taskId);
        const updated = Tasks.Tasks.patch(toRemote(task, true), listId, taskId);
        return json({ ok: true, task_id: updated.id, status: updated.status });
      }

      case 'close': {
        const taskId = String(body.task_id || '');
        getTask(listId, taskId);
        const updated = Tasks.Tasks.patch(
          { status: 'completed' },
          listId,
          taskId
        );
        return json({ ok: true, task_id: updated.id, status: updated.status });
      }

      case 'reopen': {
        const taskId = String(body.task_id || '');
        getTask(listId, taskId);
        const updated = Tasks.Tasks.patch(
          { status: 'needsAction' },
          listId,
          taskId
        );
        return json({ ok: true, task_id: updated.id, status: updated.status });
      }

      case 'delete': {
        const taskId = String(body.task_id || '');
        getTask(listId, taskId);
        Tasks.Tasks.remove(listId, taskId);
        return json({ ok: true });
      }

      case 'list':
        return json({ ok: true, tasks: listTasks(listId) });

      default:
        return json({ ok: false, error: 'unknown action' });
    }
  } catch (err) {
    console.error(err && err.stack ? err.stack : String(err));
    const debug =
      PropertiesService.getScriptProperties().getProperty('DEBUG') === '1';
    return json({
      ok: false,
      error: debug ? String(err) : 'internal error',
      version: VERSION,
    });
  }
}

function getSecret() {
  return PropertiesService.getScriptProperties().getProperty(SECRET_PROP) || '';
}

function safeEqual(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string') return false;
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

function getTaskListId() {
  if (typeof Tasks === 'undefined') {
    throw new Error('Tasks advanced service is not enabled');
  }
  const props = PropertiesService.getScriptProperties();
  const saved = props.getProperty(LIST_ID_PROP);
  if (saved) {
    try {
      Tasks.Tasklists.get(saved);
      return saved;
    } catch (err) {
      props.deleteProperty(LIST_ID_PROP);
    }
  }

  const title = props.getProperty(LIST_TITLE_PROP) || DEFAULT_LIST_TITLE;
  const lists = (Tasks.Tasklists.list().items || []);
  let list = lists.filter(function (item) {
    return item.title === title;
  })[0];

  if (!list) {
    list = Tasks.Tasklists.insert({ title: title });
  }

  props.setProperty(LIST_ID_PROP, list.id);
  return list.id;
}

function getTask(listId, taskId) {
  if (!taskId) throw new Error('empty task id');
  const task = Tasks.Tasks.get(listId, taskId);
  if (!task) throw new Error('task not found');
  return task;
}

function cleanTask(task) {
  if (!task || typeof task !== 'object') throw new Error('bad task');

  const title = String(task.title || '').trim().slice(0, MAX_TITLE);
  if (!title) throw new Error('empty title');

  const notes = String(task.notes || '').trim().slice(0, MAX_NOTES);
  const date = task.date ? String(task.date) : null;
  if (date) parseDate(date);

  return { title: title, notes: notes, date: date };
}

function parseDate(value) {
  const parts = String(value || '').split('-').map(Number);
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) {
    throw new Error('bad date');
  }
  const date = new Date(parts[0], parts[1] - 1, parts[2]);
  if (
    date.getFullYear() !== parts[0] ||
    date.getMonth() !== parts[1] - 1 ||
    date.getDate() !== parts[2]
  ) {
    throw new Error('bad date');
  }
  return date;
}

function toRemote(task, clearDue) {
  const remote = {
    title: task.title,
    notes: task.notes,
  };
  if (task.date) {
    remote.due = task.date + 'T00:00:00.000Z';
  } else if (clearDue) {
    remote.due = null;
  }
  return remote;
}

function listTasks(listId) {
  let items = [];
  let pageToken = null;

  do {
    const options = {
      showCompleted: true,
      showHidden: true,
      maxResults: 100,
    };
    if (pageToken) options.pageToken = pageToken;
    const page = Tasks.Tasks.list(listId, options);
    items = items.concat(page.items || []);
    pageToken = page.nextPageToken;
  } while (pageToken);

  return items.map(function (task) {
    return {
      task_id: task.id,
      title: task.title || '',
      notes: task.notes || '',
      due: task.due || null,
      status: task.status || 'needsAction',
    };
  });
}

function json(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(
    ContentService.MimeType.JSON
  );
}
