-- Лабораторная работа №8. База данных «Скорая помощь»
-- СУБД: SQLite 3
-- Файл создаёт структуру БД: таблицы, ограничения, индексы, представление и триггер.

PRAGMA foreign_keys = ON;

DROP TRIGGER IF EXISTS trg_calls_status_history;
DROP VIEW IF EXISTS active_calls;

DROP TABLE IF EXISTS call_status_history;
DROP TABLE IF EXISTS calls;
DROP TABLE IF EXISTS brigade_members;
DROP TABLE IF EXISTS staff;
DROP TABLE IF EXISTS brigades;
DROP TABLE IF EXISTS brigade_types;
DROP TABLE IF EXISTS patients;
DROP TABLE IF EXISTS reasons;
DROP TABLE IF EXISTS priorities;
DROP TABLE IF EXISTS call_statuses;

-- Справочник статусов вызова
CREATE TABLE call_statuses (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

-- Справочник приоритетов (1 — экстренный, 3 — неотложный)
CREATE TABLE priorities (
  level INTEGER PRIMARY KEY CHECK (level BETWEEN 1 AND 3),
  name TEXT NOT NULL UNIQUE
);

-- Справочник поводов вызова
CREATE TABLE reasons (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

-- Справочник типов бригад
CREATE TABLE brigade_types (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);

-- Выездные бригады
CREATE TABLE brigades (
  id INTEGER PRIMARY KEY,
  number INTEGER NOT NULL UNIQUE CHECK (number > 0),
  type_id INTEGER NOT NULL REFERENCES brigade_types(id),
  vehicle TEXT NOT NULL,
  phone TEXT,
  is_available INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1))
);

-- Сотрудники: врач, фельдшер или водитель
CREATE TABLE staff (
  id INTEGER PRIMARY KEY,
  full_name TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('doctor', 'feldsher', 'driver')),
  phone TEXT
);

-- Состав бригады (связь многие-ко-многим)
CREATE TABLE brigade_members (
  brigade_id INTEGER NOT NULL REFERENCES brigades(id) ON DELETE CASCADE,
  staff_id INTEGER NOT NULL REFERENCES staff(id) ON DELETE CASCADE,
  PRIMARY KEY (brigade_id, staff_id)
);

-- Пациенты
CREATE TABLE patients (
  id INTEGER PRIMARY KEY,
  full_name TEXT NOT NULL,
  birth_date TEXT NOT NULL CHECK (date(birth_date) IS NOT NULL),
  gender TEXT NOT NULL CHECK (gender IN ('М', 'Ж')),
  phone TEXT
);

-- Вызовы
CREATE TABLE calls (
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  address TEXT NOT NULL,
  reason_id INTEGER NOT NULL REFERENCES reasons(id),
  priority_id INTEGER NOT NULL REFERENCES priorities(level),
  status_code TEXT NOT NULL REFERENCES call_statuses(code),
  patient_id INTEGER REFERENCES patients(id),
  brigade_id INTEGER REFERENCES brigades(id),
  notes TEXT,
  completed_at TEXT,
  CHECK (completed_at IS NULL OR completed_at >= created_at)
);

-- История изменения статусов вызова
CREATE TABLE call_status_history (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  call_id INTEGER NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
  status_code TEXT NOT NULL REFERENCES call_statuses(code),
  changed_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
  comment TEXT
);

-- Индексы для частых запросов
CREATE INDEX idx_calls_status ON calls(status_code);
CREATE INDEX idx_calls_brigade ON calls(brigade_id);
CREATE INDEX idx_calls_created_at ON calls(created_at);
CREATE INDEX idx_history_call ON call_status_history(call_id);

-- Представление: только активные вызовы
CREATE VIEW active_calls AS
SELECT
  c.id AS call_id,
  c.created_at,
  c.address,
  r.name AS reason,
  c.priority_id AS priority_level,
  p.name AS priority,
  c.status_code,
  s.name AS status,
  b.id AS brigade_id,
  b.number AS brigade_number
FROM calls c
JOIN reasons r ON r.id = c.reason_id
JOIN priorities p ON p.level = c.priority_id
JOIN call_statuses s ON s.code = c.status_code
LEFT JOIN brigades b ON b.id = c.brigade_id
WHERE c.status_code NOT IN ('done', 'canceled');

-- Триггер: автоматически пишет запись в историю при смене статуса вызова
CREATE TRIGGER trg_calls_status_history
AFTER UPDATE OF status_code ON calls
WHEN OLD.status_code <> NEW.status_code
BEGIN
  INSERT INTO call_status_history (call_id, status_code, changed_at, comment)
  VALUES (NEW.id, NEW.status_code, datetime('now', 'localtime'), 'Статус изменён');
END;
