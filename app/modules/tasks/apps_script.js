/**
 * Sundial → Google Calendar.
 *
 * 1. script.google.com → New project.
 * 2. Paste this file.
 * 3. Project Settings → Time zone: Europe/Minsk.
 * 4. Project Settings → Script properties → add SECRET = длинная случайная строка.
 * 5. Deploy → New deployment → Web app:
 *      Execute as: Me
 *      Who has access: Anyone
 * 6. Authorize Calendar access and copy the Web app URL.
 *
 * SECRET — это НЕ Script ID и НЕ Deployment ID. Это твой собственный пароль.
 */

const MARKER = '[sundial]';
const DONE = '[done]';
const DEFAULT_DURATION_MINUTES = 60;
const MAX_TITLE = 200;
const MAX_NOTES = 4000;

function doGet() {
  return json({ ok: true, service: 'sundial-calendar' });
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
    const calendar = CalendarApp.getDefaultCalendar();

    switch (action) {
      case 'ping':
        return json({ ok: true, pong: true, calendar: calendar.getName() });

      case 'create': {
        const task = cleanTask(body.task);
        const event = createEvent(calendar, task);
        return json({ ok: true, event_id: event.getId() });
      }

      case 'update': {
        const task = cleanTask(body.task);
        const event = getEvent(calendar, body.event_id);
        updateEvent(event, task);
        return json({ ok: true, event_id: event.getId() });
      }

      case 'close': {
        const event = getEvent(calendar, body.event_id);
        closeEvent(event);
        return json({ ok: true, event_id: event.getId() });
      }

      case 'delete': {
        const event = getEvent(calendar, body.event_id);
        event.deleteEvent();
        return json({ ok: true });
      }

      case 'list':
        return json({ ok: true, events: listEvents(calendar, body.from, body.to) });

      default:
        return json({ ok: false, error: 'unknown action' });
    }
  } catch (err) {
    console.error(err && err.stack ? err.stack : String(err));
    return json({ ok: false, error: 'internal error' });
  }
}

function getSecret() {
  return PropertiesService.getScriptProperties().getProperty('SECRET') || '';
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

function getEvent(calendar, eventId) {
  const event = calendar.getEventById(String(eventId || ''));
  if (!event) throw new Error('event not found');
  const description = event.getDescription() || '';
  if (description.indexOf(MARKER) < 0) {
    throw new Error('event is not a sundial task');
  }
  return event;
}

function cleanTask(task) {
  if (!task || typeof task !== 'object') throw new Error('bad task');

  const title = String(task.title || '').trim().slice(0, MAX_TITLE);
  if (!title) throw new Error('empty title');

  const notes = String(task.notes || '').trim().slice(0, MAX_NOTES);
  const date = String(task.date || '');
  parseDate(date);

  const time = task.time ? String(task.time) : null;
  if (time) parseDateTime(date, time);

  return { title: title, notes: notes, date: date, time: time };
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

function parseDateTime(dateValue, timeValue) {
  const date = parseDate(dateValue);
  const parts = String(timeValue || '').split(':').map(Number);
  if (parts.length !== 2 || isNaN(parts[0]) || isNaN(parts[1])) {
    throw new Error('bad time');
  }
  if (parts[0] < 0 || parts[0] > 23 || parts[1] < 0 || parts[1] > 59) {
    throw new Error('bad time');
  }
  date.setHours(parts[0], parts[1], 0, 0);
  return date;
}

function descriptionFor(notes, done) {
  let text = MARKER;
  if (notes) text += '\n' + notes;
  if (done) text += '\n' + DONE;
  return text;
}

function createEvent(calendar, task) {
  const description = descriptionFor(task.notes, false);
  if (task.time) {
    const start = parseDateTime(task.date, task.time);
    const end = new Date(start.getTime() + DEFAULT_DURATION_MINUTES * 60 * 1000);
    return calendar.createEvent(task.title, start, end, { description: description });
  }
  return calendar.createAllDayEvent(task.title, parseDate(task.date), {
    description: description,
  });
}

function updateEvent(event, task) {
  const description = event.getDescription() || '';
  const wasDone = description.indexOf(DONE) >= 0;

  event.setTitle(task.title);
  event.setDescription(descriptionFor(task.notes, wasDone));

  if (task.time) {
    const start = parseDateTime(task.date, task.time);
    const end = new Date(start.getTime() + DEFAULT_DURATION_MINUTES * 60 * 1000);
    event.setTime(start, end);
  } else {
    event.setAllDayDate(parseDate(task.date));
  }
}

function closeEvent(event) {
  const description = event.getDescription() || '';
  const notes = description
    .replace(MARKER, '')
    .replace(DONE, '')
    .trim();

  let title = event.getTitle();
  if (title.indexOf('✅') !== 0) title = '✅ ' + title;

  event.setTitle(title);
  event.setDescription(descriptionFor(notes, true));
  event.setColor(CalendarApp.EventColor.GREEN);
}

function listEvents(calendar, from, to) {
  const start = parseDate(from);
  const end = parseDate(to);
  end.setHours(23, 59, 59, 999);

  return calendar
    .getEvents(start, end)
    .filter(function (event) {
      return (event.getDescription() || '').indexOf(MARKER) >= 0;
    })
    .map(function (event) {
      const description = event.getDescription() || '';
      return {
        event_id: event.getId(),
        title: event.getTitle(),
        notes: description.replace(MARKER, '').replace(DONE, '').trim(),
        start: event.getStartTime().toISOString(),
        end: event.getEndTime().toISOString(),
        is_all_day: event.isAllDayEvent(),
        is_done: description.indexOf(DONE) >= 0,
      };
    });
}

function json(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(
    ContentService.MimeType.JSON
  );
}
