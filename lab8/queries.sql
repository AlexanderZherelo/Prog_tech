-- Лабораторная работа №8. Запросы к БД «Скорая помощь»
-- Запуск: sqlite3 -header -column ambulance.db < queries.sql

-- 1. Активные вызовы: приоритет, статус, бригада
SELECT
  call_id,
  substr(created_at, 12, 5) AS time,
  address,
  reason,
  priority,
  status,
  COALESCE('№ ' || brigade_number, 'не назначена') AS brigade
FROM active_calls
ORDER BY priority_level, created_at;

-- 2. Количество вызовов по статусам
SELECT
  s.name AS status,
  COUNT(c.id) AS calls
FROM call_statuses s
LEFT JOIN calls c ON c.status_code = s.code
GROUP BY s.code, s.name
ORDER BY calls DESC, s.name;

-- 3. Активные вызовы по приоритетам
SELECT
  p.level,
  p.name AS priority,
  COUNT(c.id) AS active_calls
FROM priorities p
LEFT JOIN calls c
  ON c.priority_id = p.level
 AND c.status_code NOT IN ('done', 'canceled')
GROUP BY p.level, p.name
ORDER BY p.level;

-- 4. Свободные бригады: доступны и не имеют активных вызовов
SELECT
  b.number AS brigade,
  bt.name AS type,
  b.vehicle
FROM brigades b
JOIN brigade_types bt ON bt.id = b.type_id
WHERE b.is_available = 1
  AND NOT EXISTS (
    SELECT 1
    FROM calls c
    WHERE c.brigade_id = b.id
      AND c.status_code NOT IN ('done', 'canceled')
  )
ORDER BY b.number;

-- 5. Загрузка бригад за смену
SELECT
  b.number AS brigade,
  bt.name AS type,
  COUNT(c.id) AS total_calls,
  COALESCE(SUM(CASE WHEN c.status_code NOT IN ('done', 'canceled') THEN 1 ELSE 0 END), 0) AS active_calls,
  COALESCE(SUM(CASE WHEN c.status_code = 'done' THEN 1 ELSE 0 END), 0) AS done_calls
FROM brigades b
JOIN brigade_types bt ON bt.id = b.type_id
LEFT JOIN calls c ON c.brigade_id = b.id
GROUP BY b.id, b.number, bt.name
ORDER BY active_calls DESC, total_calls DESC, b.number;

-- 6. Среднее время выполнения завершённого вызова (в минутах)
SELECT
  COUNT(*) AS done_calls,
  ROUND(AVG((julianday(completed_at) - julianday(created_at)) * 24 * 60), 1) AS avg_minutes
FROM calls
WHERE status_code = 'done'
  AND completed_at IS NOT NULL;

-- 7. Количество вызовов по поводам
SELECT
  r.name AS reason,
  COUNT(c.id) AS calls
FROM reasons r
JOIN calls c ON c.reason_id = r.id
GROUP BY r.id, r.name
ORDER BY calls DESC, r.name;

-- 8. Распределение вызовов по часам смены
SELECT
  substr(created_at, 12, 2) AS hour,
  COUNT(*) AS calls
FROM calls
GROUP BY hour
ORDER BY hour;

-- 9. Вызовы и данные пациентов
SELECT
  c.id AS call_id,
  p.full_name AS patient,
  p.gender,
  r.name AS reason,
  s.name AS status
FROM calls c
JOIN patients p ON p.id = c.patient_id
JOIN reasons r ON r.id = c.reason_id
JOIN call_statuses s ON s.code = c.status_code
ORDER BY c.created_at DESC;

-- 10. Состав каждой бригады
SELECT
  b.number AS brigade,
  bt.name AS type,
  GROUP_CONCAT(
    st.full_name || ' (' ||
    CASE st.role
      WHEN 'doctor' THEN 'врач'
      WHEN 'feldsher' THEN 'фельдшер'
      ELSE 'водитель'
    END || ')',
    ', '
  ) AS crew
FROM brigades b
JOIN brigade_types bt ON bt.id = b.type_id
JOIN brigade_members bm ON bm.brigade_id = b.id
JOIN staff st ON st.id = bm.staff_id
GROUP BY b.id, b.number, bt.name
ORDER BY b.number;

-- 11. История статусов вызова № 1042
SELECT
  h.changed_at,
  s.name AS status,
  h.comment
FROM call_status_history h
JOIN call_statuses s ON s.code = h.status_code
WHERE h.call_id = 1042
ORDER BY h.changed_at, h.id;

-- 12. Активные вызовы без назначенной бригады
SELECT
  c.id AS call_id,
  substr(c.created_at, 12, 5) AS time,
  c.address,
  p.name AS priority,
  s.name AS status
FROM calls c
JOIN priorities p ON p.level = c.priority_id
JOIN call_statuses s ON s.code = c.status_code
WHERE c.brigade_id IS NULL
  AND c.status_code NOT IN ('done', 'canceled')
ORDER BY p.level, c.created_at;
