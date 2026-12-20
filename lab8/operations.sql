-- Лабораторная работа №8. Пример изменения данных (транзакция)
-- Регистрация нового вызова и назначение на него свободной бригады № 21.
-- Запуск: sqlite3 ambulance.db < operations.sql

PRAGMA foreign_keys = ON;

BEGIN TRANSACTION;

INSERT INTO calls (id, created_at, address, reason_id, priority_id, status_code, patient_id, notes)
VALUES (1043, '2026-12-15 12:30:00', 'ул. Новая, 7, кв. 2', 6, 2, 'new', NULL, 'Травма ноги');

INSERT INTO call_status_history (call_id, status_code, changed_at, comment)
VALUES (1043, 'new', '2026-12-15 12:30:00', 'Вызов зарегистрирован');

-- Смена статуса автоматически попадёт в историю благодаря триггеру
UPDATE calls
SET brigade_id = 5, status_code = 'en_route'
WHERE id = 1043;

COMMIT;

-- Проверка результата
SELECT c.id, c.address, s.name AS status, b.number AS brigade
FROM calls c
JOIN call_statuses s ON s.code = c.status_code
LEFT JOIN brigades b ON b.id = c.brigade_id
WHERE c.id = 1043;

SELECT h.changed_at, s.name AS status, h.comment
FROM call_status_history h
JOIN call_statuses s ON s.code = h.status_code
WHERE h.call_id = 1043
ORDER BY h.changed_at, h.id;
