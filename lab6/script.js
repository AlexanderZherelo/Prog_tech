// Лабораторная работа №6: JS + DOM.
// Данные хранятся в массиве объектов, интерфейс строится через DOM API.

const calls = [
  { id: 1042, time: '12:14', address: 'ул. Ленина, 14, кв. 25', reason: 'Боль в груди', priority: 1, status: 'new', brigade: 'Бригада № 12' },
  { id: 1041, time: '12:07', address: 'пр-т Мира, 5, кв. 8', reason: 'Затруднённое дыхание', priority: 1, status: 'progress', brigade: 'Бригада № 7' },
  { id: 1040, time: '11:52', address: 'ул. Гагарина, 17', reason: 'ДТП, несколько пострадавших', priority: 1, status: 'progress', brigade: 'Бригада № 14' },
  { id: 1038, time: '11:26', address: 'ул. Кирова, 9, кв. 61', reason: 'Высокая температура', priority: 3, status: 'new', brigade: 'Не назначена' },
  { id: 1035, time: '10:47', address: 'ул. Чехова, 21, кв. 7', reason: 'Боль в животе', priority: 2, status: 'done', brigade: 'Бригада № 21' },
  { id: 1031, time: '09:40', address: 'ул. Лесная, 8, кв. 15', reason: 'Аллергическая реакция', priority: 2, status: 'done', brigade: 'Не назначена' }
];

const PRIORITY_LABELS = { 1: 'Экстренный', 2: 'Срочный', 3: 'Неотложный' };
const PRIORITY_CLASSES = { 1: 'badge--red', 2: 'badge--amber', 3: 'badge--blue' };
const STATUS_LABELS = { new: 'Новый', progress: 'В работе', done: 'Завершён' };
const STATUS_CLASSES = { new: 'badge--blue', progress: 'badge--violet', done: 'badge--green' };

function createBadge(text, className) {
  const badge = document.createElement('span');
  badge.className = `badge ${className}`;
  badge.textContent = text;
  return badge;
}

function createCallCard(call) {
  const card = document.createElement('article');
  card.className = 'call-card';

  const head = document.createElement('div');
  head.className = 'call-card__head';

  const title = document.createElement('h3');
  title.className = 'call-card__title';
  title.textContent = `Вызов № ${call.id}`;

  head.append(title, createBadge(STATUS_LABELS[call.status], STATUS_CLASSES[call.status]));

  const address = document.createElement('p');
  address.className = 'call-card__address';
  address.textContent = call.address;

  const reason = document.createElement('p');
  reason.className = 'call-card__reason';
  reason.textContent = call.reason;

  const meta = document.createElement('div');
  meta.className = 'call-card__meta';

  const priority = createBadge(
    `${PRIORITY_LABELS[call.priority]} (${call.priority})`,
    PRIORITY_CLASSES[call.priority]
  );

  const brigade = document.createElement('span');
  brigade.textContent = call.brigade;

  const time = document.createElement('span');
  time.textContent = call.time;

  meta.append(priority, brigade, time);
  card.append(head, address, reason, meta);
  return card;
}

function renderStats() {
  const counts = { total: calls.length, new: 0, progress: 0, done: 0 };
  calls.forEach((call) => {
    counts[call.status] += 1;
  });

  document.getElementById('stat-total').textContent = counts.total;
  document.getElementById('stat-new').textContent = counts.new;
  document.getElementById('stat-progress').textContent = counts.progress;
  document.getElementById('stat-done').textContent = counts.done;
}

function renderCalls(list = calls) {
  const container = document.getElementById('calls-list');
  const fragment = document.createDocumentFragment();

  list.forEach((call) => fragment.append(createCallCard(call)));
  container.replaceChildren(fragment);

  document.getElementById('list-count').textContent = `Вызовов: ${list.length}`;
}

renderStats();
renderCalls();
