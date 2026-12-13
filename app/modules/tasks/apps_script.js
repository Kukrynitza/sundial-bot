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
const CALENDAR_TITLE_PROP = 'CALENDAR_TITLE';
const DEFAULT_LIST_TITLE = 'SunDial';
const DEFAULT_CALENDAR_TITLE = 'SunDial';
const MAX_TITLE = 1024;
const MAX_NOTES = 8192;
const MAX_REMIND = 40320;
const VERSION = 'tasks-v3';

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

    switch (action) {
      case 'ping': {
        let listTitle = null;
        try {
          listTitle = Tasks.Tasklists.get(getTaskListId()).title;
        } catch (err) {
          listTitle = null;
        }
        let calendar = null;
        try {
          calendar = getCalendar().getName();
        } catch (err) {
          calendar = null;
        }
        return json({
          ok: true,
          pong: true,
          list: listTitle,
          calendar: calendar,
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
        let calendar = null;
        try {
          calendar = getCalendar().getName();
        } catch (err) {
          calendar = String(err);
        }
        return json({
          ok: true,
          version: VERSION,
          tasks: true,
          list_id: id,
          list_title: list.title,
          calendar: calendar,
        });
      }

      case 'create': {
        const listId = getTaskListId();
        const task = cleanTask(body.task);
        const created = Tasks.Tasks.insert(toRemote(task, false), listId);
        return json({ ok: true, task_id: created.id, status: created.status });
      }

      case 'update': {
        const listId = getTaskListId();
        const task = cleanTask(body.task);
        const taskId = String(body.task_id || '');
        getTask(listId, taskId);
        const updated = Tasks.Tasks.patch(toRemote(task, true), listId, taskId);
        return json({ ok: true, task_id: updated.id, status: updated.status });
      }

      case 'close': {
        const listId = getTaskListId();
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
        const listId = getTaskListId();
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
        const listId = getTaskListId();
        const taskId = String(body.task_id || '');
        getTask(listId, taskId);
        Tasks.Tasks.remove(listId, taskId);
        return json({ ok: true });
      }

      case 'list': {
        const listId = getTaskListId();
        return json({ ok: true, tasks: listTasks(listId) });
      }

      case 'event_create': {
        const event = cleanEvent(body.event);
        const created = createCalendarEvent(event);
        return json({ ok: true, event_id: created.getId() });
      }

      case 'event_update': {
        const eventId = String(body.event_id || '');
        const event = cleanEvent(body.event);
        const calendar = getCalendar();
        const recurrence = buildRecurrence(event.recurrence, event.start);
        const wasRecurring = Boolean(body.was_recurring);

        if (recurrence) {
          const series = calendar.getEventSeriesById(eventId);
          if (!series) throw new Error('event not found');
          series.setTitle(event.title);
          series.setRecurrence(recurrence, event.start, event.end);
          applyEventDetails(series, event);
          return json({ ok: true, event_id: eventId });
        }

        if (wasRecurring) {
          const created = calendar.createEvent(
            event.title,
            event.start,
            event.end
          );
          applyEventDetails(created, event);
          const series = calendar.getEventSeriesById(eventId);
          if (series) series.deleteEventSeries();
          return json({ ok: true, event_id: created.getId() });
        }

        const existing = getCalendarEvent(eventId);
        existing.setTitle(event.title);
        existing.setTime(event.start, event.end);
        applyEventDetails(existing, event);
        return json({ ok: true, event_id: eventId });
      }

      case 'event_delete': {
        const eventId = String(body.event_id || '');
        const series = getCalendar().getEventSeriesById(eventId);
        if (series) {
          series.deleteEventSeries();
        } else {
          getCalendarEvent(eventId).deleteEvent();
        }
        return json({ ok: true });
      }

      case 'event_list': {
        return json({
          ok: true,
          events: listEvents(String(body.start || ''), String(body.end || '')),
        });
      }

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

function getCalendar() {
  const props = PropertiesService.getScriptProperties();
  const title =
    props.getProperty(CALENDAR_TITLE_PROP) || DEFAULT_CALENDAR_TITLE;
  const calendars = CalendarApp.getCalendarsByName(title);
  if (!calendars || calendars.length === 0) {
    throw new Error('calendar not found: ' + title);
  }
  return calendars[0];
}

function getCalendarEvent(eventId) {
  if (!eventId) throw new Error('empty event id');
  const event = getCalendar().getEventById(eventId);
  if (!event) throw new Error('event not found');
  return event;
}

function parseDateTime(value) {
  const match = String(value || '').match(
    /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})$/
  );
  if (!match) throw new Error('bad datetime');
  const parts = match.slice(1).map(Number);
  const date = new Date(
    parts[0],
    parts[1] - 1,
    parts[2],
    parts[3],
    parts[4]
  );
  if (
    date.getFullYear() !== parts[0] ||
    date.getMonth() !== parts[1] - 1 ||
    date.getDate() !== parts[2] ||
    date.getHours() !== parts[3] ||
    date.getMinutes() !== parts[4]
  ) {
    throw new Error('bad datetime');
  }
  return date;
}

function cleanEvent(input) {
  if (!input || typeof input !== 'object') throw new Error('bad event');

  const title = String(input.title || '').trim().slice(0, MAX_TITLE);
  if (!title) throw new Error('empty title');

  const notes = String(input.notes || '').trim().slice(0, MAX_NOTES);
  const category = String(input.category || '')
    .trim()
    .replace(/^#/, '')
    .slice(0, 32);

  const start = parseDateTime(String(input.start || ''));
  let end = parseDateTime(String(input.end || ''));
  if (end.getTime() <= start.getTime()) {
    end = new Date(start.getTime() + 60 * 60 * 1000);
  }

  let remind = Number(input.remind_before || 0);
  if (!isFinite(remind) || remind < 0) remind = 0;
  if (remind > MAX_REMIND) remind = MAX_REMIND;

  const recurrence = String(input.recurrence || '').trim().slice(0, 24);
  if (
    recurrence &&
    !/^(daily|weekly|monthly|yearly|every:\d{1,3})$/.test(recurrence)
  ) {
    throw new Error('bad recurrence');
  }

  return {
    title: title,
    notes: notes,
    category: category,
    start: start,
    end: end,
    remind: remind,
    recurrence: recurrence,
  };
}

function weekdayEnum(day) {
  return [
    CalendarApp.Weekday.SUNDAY,
    CalendarApp.Weekday.MONDAY,
    CalendarApp.Weekday.TUESDAY,
    CalendarApp.Weekday.WEDNESDAY,
    CalendarApp.Weekday.THURSDAY,
    CalendarApp.Weekday.FRIDAY,
    CalendarApp.Weekday.SATURDAY,
  ][day];
}

function monthEnum(month) {
  return [
    CalendarApp.Month.JANUARY,
    CalendarApp.Month.FEBRUARY,
    CalendarApp.Month.MARCH,
    CalendarApp.Month.APRIL,
    CalendarApp.Month.MAY,
    CalendarApp.Month.JUNE,
    CalendarApp.Month.JULY,
    CalendarApp.Month.AUGUST,
    CalendarApp.Month.SEPTEMBER,
    CalendarApp.Month.OCTOBER,
    CalendarApp.Month.NOVEMBER,
    CalendarApp.Month.DECEMBER,
  ][month];
}

function buildRecurrence(code, start) {
  if (!code) return null;

  const recurrence = CalendarApp.newRecurrence();
  if (code === 'daily') {
    recurrence.addDailyRule();
  } else if (code === 'weekly') {
    recurrence.addWeeklyRule().onlyOnWeekday(weekdayEnum(start.getDay()));
  } else if (code === 'monthly') {
    recurrence.addMonthlyRule().onlyOnMonthDay(start.getDate());
  } else if (code === 'yearly') {
    recurrence
      .addYearlyRule()
      .onlyOnMonthDay(start.getDate())
      .onlyInMonth(monthEnum(start.getMonth()));
  } else if (code.indexOf('every:') === 0) {
    const days = parseInt(code.slice(6), 10);
    if (!isFinite(days) || days < 1 || days > 365) {
      throw new Error('bad recurrence');
    }
    recurrence.addDailyRule().interval(days);
  } else {
    throw new Error('bad recurrence');
  }
  return recurrence;
}

function applyEventDetails(event, data) {
  let description = '';
  if (data.category) description += '#' + data.category;
  if (data.notes) description += (description ? '\n' : '') + data.notes;
  event.setDescription(description);

  event.removeAllReminders();
  if (data.remind > 0) {
    event.addPopupReminder(data.remind);
  }
}

function createCalendarEvent(data) {
  const calendar = getCalendar();
  const recurrence = buildRecurrence(data.recurrence, data.start);
  const event = recurrence
    ? calendar.createEventSeries(data.title, data.start, data.end, recurrence)
    : calendar.createEvent(data.title, data.start, data.end);
  applyEventDetails(event, data);
  return event;
}

function pad2(value) {
  return (value < 10 ? '0' : '') + value;
}

function formatDateTime(value) {
  return (
    value.getFullYear() +
    '-' +
    pad2(value.getMonth() + 1) +
    '-' +
    pad2(value.getDate()) +
    'T' +
    pad2(value.getHours()) +
    ':' +
    pad2(value.getMinutes())
  );
}

function parseDateOnly(value) {
  const parts = String(value || '').split('-').map(Number);
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) {
    throw new Error('bad date');
  }
  return new Date(parts[0], parts[1] - 1, parts[2]);
}

function listEvents(startValue, endValue) {
  const start = parseDateOnly(startValue);
  const end = parseDateOnly(endValue);
  end.setDate(end.getDate() + 1);

  const items = getCalendar().getEvents(start, end);
  const byId = {};
  const now = new Date();
  now.setHours(0, 0, 0, 0);

  items.forEach(function (event) {
    const id = event.getId();
    const eventStart = event.getStartTime();
    const current = byId[id];
    if (!current) {
      byId[id] = { event: event, start: eventStart };
      return;
    }
    const eventFuture = eventStart.getTime() >= now.getTime();
    const currentFuture = current.start.getTime() >= now.getTime();
    if (eventFuture) {
      if (!currentFuture || eventStart.getTime() < current.start.getTime()) {
        byId[id] = { event: event, start: eventStart };
      }
    } else if (!currentFuture && eventStart.getTime() > current.start.getTime()) {
      byId[id] = { event: event, start: eventStart };
    }
  });

  return Object.keys(byId).map(function (id) {
    const event = byId[id].event;
    return {
      event_id: id,
      title: event.getTitle() || '',
      description: event.getDescription() || '',
      start: formatDateTime(event.getStartTime()),
      end: formatDateTime(event.getEndTime()),
      reminders: event.getPopupReminders() || [],
    };
  });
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
      completed: task.completed || null,
      status: task.status || 'needsAction',
    };
  });
}

function json(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(
    ContentService.MimeType.JSON
  );
}
