'use strict';

/* ==========================================================================
   Скорая 03 — клиентская часть веб-приложения
   Работает с JSON API (server.py): вызовы, бригады, статистика, события.
   ========================================================================== */

const state = {
  meta: null,
  route: 'dashboard',
  callsFilter: { status: 'all', q: '' },
  openCallId: null
};

const STATUS_CLASSES = {
  new: 'badge--blue',
  waiting: 'badge--amber',
  en_route: 'badge--violet',
  on_scene: 'badge--teal',
  done: 'badge--green',
  canceled: 'badge--gray',
  free: 'badge--green',
  unavailable: 'badge--gray'
};

const PRIORITY_CLASSES = {
  1: 'badge--red',
  2: 'badge--amber',
  3: 'badge--blue'
};

const TIMELINE_CLASSES = {
  new: '',
  waiting: 'amber',
  en_route: 'violet',
  on_scene: 'teal',
  done: 'green',
  canceled: 'gray'
};

const AMBULANCE_ICON =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
  'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  '<path d="M3 7h10v9H3z"/><path d="M13 10h4l4 4v2h-8z"/>' +
  '<circle cx="7" cy="17.5" r="1.7"/><circle cx="17" cy="17.5" r="1.7"/>' +
  '<path d="M8 9.3v3.4M6.3 11h3.4"/></svg>';

/* ---------- Вспомогательные функции ---------- */

function $(id) {
  return document.getElementById(id);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) {
    node.className = className;
  }
  if (text !== undefined && text !== null) {
    node.textContent = String(text);
  }
  return node;
}

function createBadge(text, className) {
  return el('span', `badge ${className}`, text);
}

function cell(className, ...content) {
  const td = document.createElement('td');
  if (className) {
    td.className = className;
  }
  td.append(...content);
  return td;
}

function statusClass(code) {
  return STATUS_CLASSES[code] || 'badge--gray';
}

function priorityClass(priority) {
  return PRIORITY_CLASSES[priority] || 'badge--blue';
}

function timelineClass(code) {
  const modifier = TIMELINE_CLASSES[code];
  return modifier ? `timeline__item--${modifier}` : '';
}

function formatDateTime(value) {
  if (!value) {
    return '—';
  }
  return String(value).replace('T', ' ').slice(0, 16);
}

function brigadeIconClass(type) {
  if (type.includes('Реанимац')) {
    return 'brigade__icon--reanim';
  }
  if (type.includes('Врачеб')) {
    return 'brigade__icon--doctor';
  }
  return 'brigade__icon--feldsher';
}

function miniIconClass(type) {
  if (type.includes('Реанимац')) {
    return 'mini-item__icon--red';
  }
  if (type.includes('Врачеб')) {
    return 'mini-item__icon--blue';
  }
  return 'mini-item__icon--teal';
}

async function api(path, { method = 'GET', body } = {}) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }

  const response = await fetch(path, options);
  let data = null;
  try {
    data = await response.json();
  } catch (error) {
    data = null;
  }

  if (!response.ok) {
    const message = data && data.error ? data.error : `Ошибка запроса (${response.status})`;
    throw new Error(message);
  }
  return data;
}

function showToast(message, type = 'success') {
  const container = $('toastContainer');
  if (!container) {
    return;
  }
  const toast = el('div', `toast toast--${type}`, message);
  container.append(toast);
  setTimeout(() => toast.remove(), 3800);
}

function openDialog(dialog) {
  if (typeof dialog.showModal === 'function') {
    if (!dialog.open) {
      dialog.showModal();
    }
  } else {
    dialog.setAttribute('open', '');
  }
}

function closeDialog(dialog) {
  if (typeof dialog.close === 'function' && dialog.open) {
    dialog.close();
  } else {
    dialog.removeAttribute('open');
  }
}

/* ---------- Справочники ---------- */

async function loadMeta() {
  state.meta = await api('/api/meta');

  const statusSelect = $('statusFilter');
  statusSelect.replaceChildren();
  statusSelect.append(new Option('Все статусы', 'all'));
  state.meta.statuses.forEach((status) => {
    statusSelect.append(new Option(status.name, status.code));
  });
  statusSelect.value = state.callsFilter.status;

  const reasonSelect = $('newReason');
  reasonSelect.replaceChildren();
  state.meta.reasons.forEach((reason) => {
    reasonSelect.append(new Option(reason.name, String(reason.id)));
  });

  const prioritySelect = $('newPriority');
  prioritySelect.replaceChildren();
  state.meta.priorities.forEach((priority) => {
    prioritySelect.append(new Option(`${priority.name} (${priority.level})`, String(priority.level)));
  });
  prioritySelect.value = '2';
}

/* ---------- Дашборд ---------- */

function renderDashboardStats(stats) {
  $('statActive').textContent = String(stats.active);
  $('statActiveHint').textContent = stats.activeWithoutBrigade > 0
    ? `Без бригады: ${stats.activeWithoutBrigade}`
    : 'Все активные вызовы переданы бригадам';

  $('statFree').textContent = String(stats.freeBrigades);
  $('statFreeTotal').textContent = `из ${stats.totalBrigades}`;
  $('statFreeHint').textContent = stats.freeBrigades > 0
    ? 'Готовы к немедленному выезду'
    : 'Свободных бригад нет';

  $('statAvg').textContent = stats.avgDoneMinutes === null || stats.avgDoneMinutes === undefined
    ? '—'
    : `${Math.round(stats.avgDoneMinutes)} мин`;
  $('statAvgHint').textContent = stats.done > 0
    ? `По ${stats.done} завершённым вызовам`
    : 'Завершённых вызовов пока нет';

  $('statDone').textContent = String(stats.done);
  $('statDoneHint').textContent = stats.canceled > 0
    ? `Отменено вызовов: ${stats.canceled}`
    : 'Отменённых вызовов нет';
}

function renderActiveCalls(calls) {
  const tbody = $('activeCallsBody');
  tbody.replaceChildren();

  if (calls.length === 0) {
    const tr = document.createElement('tr');
    tr.append(cell('table-empty', 'Активных вызовов нет'));
    tr.firstChild.colSpan = 5;
    tbody.append(tr);
    return;
  }

  calls.forEach((call) => {
    const tr = document.createElement('tr');
    tr.className = 'row-clickable';
    tr.dataset.openCall = String(call.id);

    const idButton = el('button', 'table-link cell-id', `№ ${call.id}`);
    idButton.type = 'button';
    idButton.dataset.openCall = String(call.id);
    const idStack = el('div', 'cell-stack');
    idStack.append(idButton, el('span', 'cell-sub', call.time));

    const address = el('div', 'cell-address');
    address.append(el('strong', null, call.address), el('small', null, call.reason));

    const priorityCell = cell(null, createBadge(`${call.priority} (${call.priorityId})`, priorityClass(call.priorityId)));
    const statusCell = cell(null, createBadge(call.status, statusClass(call.statusCode)));
    const brigadeCell = cell(
      call.brigadeNumber ? 'cell-nowrap' : 'cell-nowrap cell-muted',
      call.brigadeNumber ? `Бригада № ${call.brigadeNumber}` : 'Не назначена'
    );

    tr.append(cell(null, idStack), cell(null, address), priorityCell, statusCell, brigadeCell);
    tbody.append(tr);
  });
}

function renderDashboardBrigades(brigades) {
  const busy = brigades.filter((brigade) => brigade.activeCallId !== null);
  const free = brigades.filter((brigade) => brigade.statusCode === 'free');

  $('busyBrigadesSubtitle').textContent = `Заняты на вызовах: ${busy.length} из ${brigades.length}`;
  $('freeBrigadesList').textContent = free.length > 0
    ? `Свободны: ${free.map((brigade) => `№ ${brigade.number}`).join(', ')}`
    : 'Свободных бригад нет';

  const list = $('dashboardBrigades');
  list.replaceChildren();

  if (busy.length === 0) {
    list.append(el('li', 'mini-item', 'Нет бригад на вызовах'));
    return;
  }

  busy.forEach((brigade) => {
    const li = el('li', 'mini-item');
    const icon = el('span', `mini-item__icon ${miniIconClass(brigade.type)}`);
    icon.innerHTML = AMBULANCE_ICON;

    const body = el('div', 'mini-item__body');
    body.append(
      el('div', 'mini-item__title', `Бригада № ${brigade.number}`),
      el('div', 'mini-item__meta', `${brigade.type} · вызов № ${brigade.activeCallId}`)
    );

    li.append(icon, body, createBadge(brigade.statusName, statusClass(brigade.statusCode)));
    list.append(li);
  });
}

function eventText(event) {
  if (event.comment && event.comment !== 'Статус изменён') {
    return `Вызов № ${event.callId}: ${event.comment}`;
  }
  return `Вызов № ${event.callId}: статус «${event.statusName}»`;
}

function renderEvents(events) {
  const list = $('eventsList');
  list.replaceChildren();

  if (events.length === 0) {
    list.append(el('li', 'timeline__item', 'Событий пока нет'));
    return;
  }

  events.forEach((event) => {
    const li = el('li', `timeline__item ${timelineClass(event.statusCode)}`.trim());
    li.append(
      el('div', 'timeline__time', event.time || '—'),
      el('p', 'timeline__text', `${eventText(event)} · ${event.address}`)
    );
    list.append(li);
  });
}

async function loadDashboard() {
  try {
    const [stats, activeCalls, brigades, events] = await Promise.all([
      api('/api/stats'),
      api('/api/calls?status=active'),
      api('/api/brigades'),
      api('/api/events?limit=5')
    ]);

    renderDashboardStats(stats);
    $('activeCallsSubtitle').textContent =
      `Активных вызовов: ${stats.active} · без бригады: ${stats.activeWithoutBrigade}`;
    renderActiveCalls(activeCalls);
    renderDashboardBrigades(brigades);
    renderEvents(events);
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ---------- Журнал вызовов ---------- */

function buildCallsQuery() {
  const params = new URLSearchParams();
  if (state.callsFilter.status && state.callsFilter.status !== 'all') {
    params.set('status', state.callsFilter.status);
  }
  if (state.callsFilter.q) {
    params.set('q', state.callsFilter.q);
  }
  const query = params.toString();
  return query ? `/api/calls?${query}` : '/api/calls';
}

function renderCallsTable(calls) {
  const tbody = $('callsTableBody');
  tbody.replaceChildren();

  if (calls.length === 0) {
    const tr = document.createElement('tr');
    const empty = cell(
      'table-empty',
      'Вызовы не найдены. Измените фильтр или зарегистрируйте новый вызов.'
    );
    empty.colSpan = 8;
    tr.append(empty);
    tbody.append(tr);
    return;
  }

  calls.forEach((call) => {
    const tr = document.createElement('tr');

    const address = document.createElement('strong');
    address.textContent = call.address;

    const openButton = el('button', 'table-link', 'Открыть');
    openButton.type = 'button';
    openButton.dataset.openCall = String(call.id);

    tr.append(
      cell('cell-id', `№ ${call.id}`),
      cell('cell-time', call.time),
      cell('cell-address', address),
      cell(null, call.reason),
      cell(null, createBadge(`${call.priority} (${call.priorityId})`, priorityClass(call.priorityId))),
      cell(null, createBadge(call.status, statusClass(call.statusCode))),
      cell(
        call.brigadeNumber ? 'cell-nowrap' : 'cell-nowrap cell-muted',
        call.brigadeNumber ? `Бригада № ${call.brigadeNumber}` : 'Не назначена'
      ),
      cell(null, openButton)
    );
    tbody.append(tr);
  });
}

async function loadCallsView() {
  try {
    const calls = await api(buildCallsQuery());
    renderCallsTable(calls);
    $('callsCount').textContent = `Найдено вызовов: ${calls.length}`;

    const now = new Date();
    const hours = String(now.getHours()).padStart(2, '0');
    const minutes = String(now.getMinutes()).padStart(2, '0');
    $('callsUpdated').textContent = `Обновлено в ${hours}:${minutes}`;
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ---------- Бригады ---------- */

function assignmentClass(brigade) {
  if (brigade.activeCallId !== null) {
    return 'brigade__assignment--busy';
  }
  if (brigade.statusCode === 'free') {
    return 'brigade__assignment--free';
  }
  return 'brigade__assignment--off';
}

function createBrigadeCard(brigade) {
  const card = el('article', 'brigade card');

  const head = el('div', 'brigade__head');
  const identity = el('div', 'brigade__identity');
  const icon = el('span', `brigade__icon ${brigadeIconClass(brigade.type)}`);
  icon.innerHTML = AMBULANCE_ICON;

  const titleBox = document.createElement('div');
  titleBox.append(
    el('span', 'brigade__type', brigade.type),
    el('h2', 'brigade__name', `Бригада № ${brigade.number}`)
  );
  identity.append(icon, titleBox);
  head.append(identity, createBadge(brigade.statusName, statusClass(brigade.statusCode)));

  const crew = el('ul', 'crew');
  crew.setAttribute('aria-label', `Состав бригады № ${brigade.number}`);
  if (brigade.crew && brigade.crew.length > 0) {
    brigade.crew.forEach((member) => {
      const li = document.createElement('li');
      li.append(
        el('span', 'crew__role', member.roleLabel),
        el('span', 'crew__name', member.name)
      );
      crew.append(li);
    });
  } else {
    crew.append(el('li', 'muted', 'Состав не указан'));
  }

  const assignment = el('div', `brigade__assignment ${assignmentClass(brigade)}`);
  assignment.append(
    el('span', 'brigade__assignment-label', brigade.activeCallId !== null ? 'Текущий вызов' : 'Статус')
  );

  if (brigade.activeCallId !== null) {
    const paragraph = document.createElement('p');
    const callButton = el('button', null, `№ ${brigade.activeCallId}`);
    callButton.type = 'button';
    callButton.dataset.openCall = String(brigade.activeCallId);
    paragraph.append(
      callButton,
      ` · ${brigade.activeAddress}`,
      document.createElement('br'),
      el('span', null, brigade.activeStatusName || 'В работе')
    );
    assignment.append(paragraph);
  } else if (brigade.statusCode === 'free') {
    assignment.append(el('p', null, 'Свободна · готова к выезду'));
  } else {
    assignment.append(el('p', null, 'На базе · техническая неисправность'));
  }

  const foot = el('div', 'brigade__foot');
  const vehicle = el('span', 'brigade__vehicle');
  vehicle.innerHTML = AMBULANCE_ICON;
  vehicle.append(` ${brigade.vehicle}`);
  foot.append(vehicle, el('span', null, brigade.phone ? `Поз. ${brigade.phone}` : 'Смена 08:00–20:00'));

  card.append(head, crew, assignment, foot);
  return card;
}

function renderBrigades(brigades) {
  const freeCount = brigades.filter((brigade) => brigade.statusCode === 'free').length;
  const busyCount = brigades.filter((brigade) => brigade.activeCallId !== null).length;
  const offCount = brigades.filter((brigade) => brigade.statusCode === 'unavailable').length;

  $('brigadesTotal').textContent = String(brigades.length);
  $('brigadesFree').textContent = String(freeCount);
  $('brigadesBusy').textContent = String(busyCount);
  $('brigadesOff').textContent = String(offCount);

  const grid = $('brigadesGrid');
  grid.replaceChildren();
  brigades.forEach((brigade) => grid.append(createBrigadeCard(brigade)));
}

async function loadBrigadesView() {
  try {
    const brigades = await api('/api/brigades');
    renderBrigades(brigades);
  } catch (error) {
    showToast(error.message, 'error');
  }
}

/* ---------- Карточка вызова ---------- */

function detailItem(label, value, wide = false) {
  const item = el('div', wide ? 'detail-item detail-item--wide' : 'detail-item');
  const dt = el('dt', null, label);
  const dd = el('dd');
  if (value instanceof Node) {
    dd.append(value);
  } else {
    dd.textContent = value || '—';
  }
  item.append(dt, dd);
  return item;
}

function renderCallDialog(call) {
  $('callDialogTitle').textContent = `Вызов № ${call.id}`;
  $('callDialogEyebrow').textContent = `Карточка вызова · ${call.time}`;

  const body = $('callDialogBody');
  body.replaceChildren();

  const badges = el('div', 'detail-badges');
  badges.append(
    createBadge(call.status, statusClass(call.statusCode)),
    createBadge(`${call.priority} (${call.priorityId})`, priorityClass(call.priorityId))
  );

  const grid = el('dl', 'detail-grid');
  grid.append(
    detailItem('Адрес', call.address, true),
    detailItem('Повод вызова', call.reason),
    detailItem('Бригада', call.brigadeNumber ? `Бригада № ${call.brigadeNumber}` : 'Не назначена'),
    detailItem('Пациент', call.patientName || 'Не указан'),
    detailItem('Принят', formatDateTime(call.createdAt)),
    detailItem('Завершён', call.completedAt ? formatDateTime(call.completedAt) : '—'),
    detailItem('Примечание', call.notes || '—', true)
  );

  const historySection = el('section', 'dialog-section');
  historySection.append(el('h3', 'dialog-section__title', 'История статусов'));

  if (call.history && call.history.length > 0) {
    const timeline = el('ol', 'timeline');
    call.history.forEach((entry) => {
      const li = el('li', `timeline__item ${timelineClass(entry.statusCode)}`.trim());
      li.append(
        el('div', 'timeline__time', `${formatDateTime(entry.changedAt)} · ${entry.status}`),
        el('p', 'timeline__text', entry.comment || '—')
      );
      timeline.append(li);
    });
    historySection.append(timeline);
  } else {
    historySection.append(el('p', 'detail-note', 'Записей пока нет.'));
  }

  const actions = el('div', 'dialog-actions');
  if (call.actions && call.actions.length > 0) {
    call.actions.forEach((action) => {
      const button = el(
        'button',
        `btn ${action.kind === 'danger' ? 'btn--danger-ghost' : 'btn--primary'}`,
        action.label
      );
      button.type = 'button';
      button.dataset.statusAction = action.status;
      button.dataset.callId = String(call.id);
      actions.append(button);
    });
  } else {
    actions.append(el('p', 'detail-note', 'Вызов завершён или отменён — действий больше нет.'));
  }

  body.append(badges, grid, historySection, actions);
}

async function showCallDetail(id) {
  try {
    const call = await api(`/api/calls/${id}`);
    state.openCallId = call.id;
    renderCallDialog(call);
    openDialog($('callDialog'));
  } catch (error) {
    showToast(error.message, 'error');
  }
}

async function handleStatusAction(button) {
  const callId = Number(button.dataset.callId);
  const nextStatus = button.dataset.statusAction;
  const buttons = $('callDialogBody').querySelectorAll('button[data-status-action]');
  buttons.forEach((item) => {
    item.disabled = true;
  });

  try {
    const updated = await api(`/api/calls/${callId}/status`, {
      method: 'POST',
      body: { status: nextStatus }
    });
    showToast(`Вызов № ${callId}: статус «${updated.status}»`, 'success');
    renderCallDialog(updated);
    await loadCurrentView();
  } catch (error) {
    showToast(error.message, 'error');
    buttons.forEach((item) => {
      item.disabled = false;
    });
  }
}

/* ---------- Новый вызов ---------- */

function openNewCallDialog() {
  $('newCallForm').reset();
  if (state.meta) {
    $('newPriority').value = '2';
  }
  const errorBox = $('newCallError');
  errorBox.hidden = true;
  errorBox.textContent = '';
  openDialog($('newCallDialog'));
  setTimeout(() => $('newAddress').focus(), 30);
}

async function submitNewCall(event) {
  event.preventDefault();

  const address = $('newAddress').value.trim();
  const reasonId = Number($('newReason').value);
  const priorityId = Number($('newPriority').value);
  const notes = $('newNotes').value.trim();
  const errorBox = $('newCallError');

  if (!address) {
    errorBox.textContent = 'Укажите адрес вызова.';
    errorBox.hidden = false;
    $('newAddress').focus();
    return;
  }

  errorBox.hidden = true;
  errorBox.textContent = '';

  const submitButton = $('submitNewCall');
  const initialLabel = submitButton.textContent;
  submitButton.disabled = true;
  submitButton.textContent = 'Сохранение…';

  try {
    const created = await api('/api/calls', {
      method: 'POST',
      body: {
        address,
        reason_id: reasonId,
        priority_id: priorityId,
        notes
      }
    });

    closeDialog($('newCallDialog'));
    showToast(`Вызов № ${created.id} зарегистрирован`, 'success');

    // Показываем все вызовы, чтобы новый вызов был виден в журнале.
    state.callsFilter = { status: 'all', q: '' };
    $('statusFilter').value = 'all';
    $('callsSearch').value = '';
    await loadCurrentView();
  } catch (error) {
    errorBox.textContent = error.message;
    errorBox.hidden = false;
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = initialLabel;
  }
}

/* ---------- Маршрутизация и инициализация ---------- */

function currentRoute() {
  const hash = window.location.hash.replace(/^#\/?/, '').trim();
  return ['dashboard', 'calls', 'brigades'].includes(hash) ? hash : 'dashboard';
}

async function loadCurrentView() {
  if (state.route === 'dashboard') {
    await loadDashboard();
  } else if (state.route === 'calls') {
    await loadCallsView();
  } else if (state.route === 'brigades') {
    await loadBrigadesView();
  }
}

function renderRoute() {
  state.route = currentRoute();

  document.querySelectorAll('.view').forEach((view) => {
    view.hidden = view.dataset.view !== state.route;
  });

  document.querySelectorAll('.nav__link').forEach((link) => {
    const active = link.dataset.route === state.route;
    link.classList.toggle('is-active', active);
    if (active) {
      link.setAttribute('aria-current', 'page');
    } else {
      link.removeAttribute('aria-current');
    }
  });

  loadCurrentView();
}

function bindEvents() {
  window.addEventListener('hashchange', renderRoute);

  document.querySelectorAll('.js-new-call').forEach((button) => {
    button.addEventListener('click', openNewCallDialog);
  });

  // Открытие карточки вызова по клику на строку, ссылку или кнопку.
  document.addEventListener('click', (event) => {
    const trigger = event.target.closest('[data-open-call]');
    if (!trigger) {
      return;
    }
    event.preventDefault();
    showCallDetail(trigger.dataset.openCall);
  });

  $('closeCallDialog').addEventListener('click', () => closeDialog($('callDialog')));
  $('callDialog').addEventListener('click', (event) => {
    if (event.target === $('callDialog')) {
      closeDialog($('callDialog'));
    }
  });
  $('callDialogBody').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-status-action]');
    if (button) {
      handleStatusAction(button);
    }
  });

  $('closeNewCallDialog').addEventListener('click', () => closeDialog($('newCallDialog')));
  $('cancelNewCall').addEventListener('click', () => closeDialog($('newCallDialog')));
  $('newCallDialog').addEventListener('click', (event) => {
    if (event.target === $('newCallDialog')) {
      closeDialog($('newCallDialog'));
    }
  });
  $('newCallForm').addEventListener('submit', submitNewCall);

  let searchTimer = null;
  $('callsSearch').addEventListener('input', (event) => {
    state.callsFilter.q = event.target.value.trim();
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      if (state.route === 'calls') {
        loadCallsView();
      }
    }, 250);
  });

  $('statusFilter').addEventListener('change', (event) => {
    state.callsFilter.status = event.target.value;
    if (state.route === 'calls') {
      loadCallsView();
    }
  });

  $('resetFilters').addEventListener('click', () => {
    state.callsFilter = { status: 'all', q: '' };
    $('callsSearch').value = '';
    $('statusFilter').value = 'all';
    if (state.route === 'calls') {
      loadCallsView();
    }
  });
}

async function init() {
  bindEvents();

  try {
    await loadMeta();
  } catch (error) {
    showToast(`Не удалось загрузить справочники: ${error.message}`, 'error');
  }

  if (!window.location.hash) {
    window.history.replaceState(null, '', '#/dashboard');
  }
  renderRoute();
}

init();
