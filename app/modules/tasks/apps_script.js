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
 */

const MARKER = '[sundial]';
const DONE = '[done]';
const DEFAULT_DURATION_MINUTES = 60;

function doGet() {
  return json({ ok: true, service: 'sundial-calendar' });
}

function doPost(e) {
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (!body.secret || body.secret !== getSecret()) {
      return json({ ok: false, error: 'forbidden' });
    }

    const action = body.action;
    const calendar = CalendarApp.getDefaultCalendar();

    if (action === 'ping') {
      return json({ ok: true, pong: true, calendar: calendar.getName() });
    }

    if (action === 'create') {
      const task = body.task || {};
      const event = createEvent(calendar, task);
      return json({ ok: true, event_id: event.getId() });
    }

    if (action === 'update') {
      const event = getEvent(calendar, body.event_id);
      updateEvent(event, body.task || {});
      return json({ ok: true, event_id: event.getId() });
    }

    if (action === 'close') {
      const event = getEvent(calendar, body.event_id);
      closeEvent(event);
      return json({ ok: true, event_id: event.getId() });
    }

    if (action === 'delete') {
      const event = getEvent(calendar, body.event_id);
      event.deleteEvent();
      return json({ ok: true });
    }

    if (action === 'list') {
      return json({ ok: true, events: listEvents(calendar, body.from, body.to) });
    }

    return json({ ok: false, error: 'unknown action' });
  } catch (err) {
    return json({ ok: false, error: String(err) });
  }
}

function getSecret() {
  return PropertiesService.getScriptProperties().getProperty('SECRET') || '';
}

function getEvent(calendar, eventId) {
  const event = calendar.getEventById(String(eventId || ''));
  if (!event) throw new Error('event not found');
  return event;
}

function descriptionFor(notes, done) {
  let text = MARKER;
  if (notes) text += '\n' + notes;
  if (done) text += '\n' + DONE;
  return text;
}

function parseDate(value) {
  const parts = String(value || '').split('-').map(Number);
  if (parts.length !== 3 || !parts[0] || !parts[1] || !parts[2]) {
    throw new Error('bad date: ' + value);
  }
  return new Date(parts[0], parts[1] - 1, parts[2]);
}

function parseDateTime(dateValue, timeValue) {
  const date = parseDate(dateValue);
  const parts = String(timeValue || '').split(':').map(Number);
  if (parts.length !== 2 || isNaN(parts[0]) || isNaN(parts[1])) {
    throw new Error('bad time: ' + timeValue);
  }
  date.setHours(parts[0], parts[1], 0, 0);
  return date;
}

function createEvent(calendar, task) {
  const title = String(task.title || 'Задача');
  const notes = String(task.notes || '');
  const description = descriptionFor(notes, false);

  if (task.time) {
    const start = parseDateTime(task.date, task.time);
    const end = new Date(start.getTime() + DEFAULT_DURATION_MINUTES * 60 * 1000);
    return calendar.createEvent(title, start, end, { description: description });
  }
  return calendar.createAllDayEvent(title, parseDate(task.date), {
    description: description,
  });
}

function updateEvent(event, task) {
  const title = String(task.title || event.getTitle());
  const notes = String(task.notes || '');
  const description = event.getDescription() || '';
  const wasDone = description.indexOf(DONE) >= 0;

  event.setTitle(title);
  event.setDescription(descriptionFor(notes, wasDone));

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
        notes: description
          .replace(MARKER, '')
          .replace(DONE, '')
          .trim(),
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
