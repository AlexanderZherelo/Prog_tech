#!/usr/bin/env python3
"""Веб-приложение «Скорая 03»: статический фронтенд + JSON API + SQLite.

Запуск:
    python3 server.py                # http://127.0.0.1:8000
    python3 server.py --port 8080
    python3 server.py --reset        # пересоздать рабочую БД из lab8/ambulance.db

Зависимости: только стандартная библиотека Python 3.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import traceback
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATE_DB = BASE_DIR.parent / "lab8" / "ambulance.db"
DB_PATH = Path(os.environ.get("AMBULANCE_DB", str(BASE_DIR / "ambulance.db"))).resolve()

STATUS_LABELS = {
    "new": "Новый",
    "waiting": "Ожидает бригаду",
    "en_route": "На выезде",
    "on_scene": "На месте",
    "done": "Завершён",
    "canceled": "Отменён",
}

# Допустимые переходы статусов: (новый статус, подпись кнопки, вид кнопки)
TRANSITIONS = {
    "new": [
        ("en_route", "Взять в работу", "primary"),
        ("canceled", "Отменить вызов", "danger"),
    ],
    "waiting": [
        ("en_route", "Взять в работу", "primary"),
        ("canceled", "Отменить вызов", "danger"),
    ],
    "en_route": [
        ("on_scene", "Прибыл на место", "primary"),
        ("canceled", "Отменить вызов", "danger"),
    ],
    "on_scene": [
        ("done", "Завершить", "primary"),
        ("canceled", "Отменить вызов", "danger"),
    ],
    "done": [],
    "canceled": [],
}

CALL_SELECT = """
SELECT c.id, c.created_at, c.address, c.reason_id, r.name AS reason,
       c.priority_id, p.name AS priority_name, c.status_code, s.name AS status_name,
       c.brigade_id, b.number AS brigade_number, c.patient_id, pt.full_name AS patient_name,
       c.notes, c.completed_at
FROM calls c
JOIN reasons r ON r.id = c.reason_id
JOIN priorities p ON p.level = c.priority_id
JOIN call_statuses s ON s.code = c.status_code
LEFT JOIN brigades b ON b.id = c.brigade_id
LEFT JOIN patients pt ON pt.id = c.patient_id
"""

ROLE_LABELS = {"doctor": "Врач", "feldsher": "Фельдшер", "driver": "Водитель"}


class ApiError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function(
        "contains_ci",
        2,
        lambda haystack, needle: (needle or "").casefold() in (haystack or "").casefold(),
    )
    return conn


def ensure_database(reset: bool = False) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if reset or not DB_PATH.exists():
        if not TEMPLATE_DB.exists():
            raise RuntimeError(f"Не найден шаблон базы данных: {TEMPLATE_DB}")
        shutil.copyfile(TEMPLATE_DB, DB_PATH)


def row_to_call(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "createdAt": row["created_at"],
        "time": (row["created_at"] or "")[11:16],
        "address": row["address"],
        "reasonId": row["reason_id"],
        "reason": row["reason"],
        "priorityId": row["priority_id"],
        "priority": row["priority_name"],
        "statusCode": row["status_code"],
        "status": row["status_name"],
        "brigadeId": row["brigade_id"],
        "brigadeNumber": row["brigade_number"],
        "patientId": row["patient_id"],
        "patientName": row["patient_name"],
        "notes": row["notes"],
        "completedAt": row["completed_at"],
    }


def get_meta(conn: sqlite3.Connection) -> dict:
    return {
        "statuses": [
            {"code": r["code"], "name": r["name"]}
            for r in conn.execute("SELECT code, name FROM call_statuses ORDER BY rowid")
        ],
        "priorities": [
            {"level": r["level"], "name": r["name"]}
            for r in conn.execute("SELECT level, name FROM priorities ORDER BY level")
        ],
        "reasons": [
            {"id": r["id"], "name": r["name"]}
            for r in conn.execute("SELECT id, name FROM reasons ORDER BY id")
        ],
    }


def list_calls(conn: sqlite3.Connection, status: str, q: str) -> list[dict]:
    where = []
    params: list[object] = []

    if status == "active":
        where.append("c.status_code NOT IN ('done', 'canceled')")
    elif status and status != "all":
        if status not in STATUS_LABELS:
            raise ValueError("Неизвестный статус вызова.")
        where.append("c.status_code = ?")
        params.append(status)

    search = (q or "").strip()
    if search:
        where.append(
            "(instr(CAST(c.id AS TEXT), ?) > 0 "
            "OR contains_ci(c.address, ?) "
            "OR contains_ci(r.name, ?) "
            "OR contains_ci(COALESCE(pt.full_name, ''), ?) "
            "OR contains_ci(COALESCE(c.notes, ''), ?))"
        )
        params.extend([search, search, search, search, search])

    sql = CALL_SELECT
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY c.created_at DESC, c.id DESC"

    return [row_to_call(row) for row in conn.execute(sql, params)]


def get_call_detail(conn: sqlite3.Connection, call_id: int) -> dict | None:
    row = conn.execute(CALL_SELECT + " WHERE c.id = ?", (call_id,)).fetchone()
    if row is None:
        return None

    call = row_to_call(row)
    call["actions"] = [
        {"status": next_status, "label": label, "kind": kind}
        for next_status, label, kind in TRANSITIONS.get(call["statusCode"], [])
    ]
    call["history"] = [
        {
            "id": h["id"],
            "statusCode": h["status_code"],
            "status": h["status_name"],
            "changedAt": h["changed_at"],
            "comment": h["comment"],
        }
        for h in conn.execute(
            """
            SELECT h.id, h.status_code, s.name AS status_name, h.changed_at, h.comment
            FROM call_status_history h
            JOIN call_statuses s ON s.code = h.status_code
            WHERE h.call_id = ?
            ORDER BY h.changed_at, h.id
            """,
            (call_id,),
        )
    ]
    return call


def get_stats(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        """
        SELECT
          COUNT(*) AS total,
          COALESCE(SUM(CASE WHEN status_code = 'new' THEN 1 ELSE 0 END), 0) AS new_count,
          COALESCE(SUM(CASE WHEN status_code = 'waiting' THEN 1 ELSE 0 END), 0) AS waiting_count,
          COALESCE(SUM(CASE WHEN status_code = 'en_route' THEN 1 ELSE 0 END), 0) AS en_route_count,
          COALESCE(SUM(CASE WHEN status_code = 'on_scene' THEN 1 ELSE 0 END), 0) AS on_scene_count,
          COALESCE(SUM(CASE WHEN status_code = 'done' THEN 1 ELSE 0 END), 0) AS done_count,
          COALESCE(SUM(CASE WHEN status_code = 'canceled' THEN 1 ELSE 0 END), 0) AS canceled_count,
          COALESCE(SUM(CASE WHEN status_code NOT IN ('done', 'canceled') THEN 1 ELSE 0 END), 0) AS active_count,
          COALESCE(SUM(CASE WHEN brigade_id IS NULL AND status_code NOT IN ('done', 'canceled') THEN 1 ELSE 0 END), 0) AS active_without_brigade
        FROM calls
        """
    ).fetchone()

    free_brigades = conn.execute(
        """
        SELECT COUNT(*) FROM brigades b
        WHERE b.is_available = 1
          AND NOT EXISTS (
            SELECT 1 FROM calls c
            WHERE c.brigade_id = b.id
              AND c.status_code NOT IN ('done', 'canceled')
          )
        """
    ).fetchone()[0]

    total_brigades = conn.execute("SELECT COUNT(*) FROM brigades").fetchone()[0]
    avg_minutes = conn.execute(
        """
        SELECT ROUND(AVG((julianday(completed_at) - julianday(created_at)) * 24 * 60), 1)
        FROM calls
        WHERE status_code = 'done' AND completed_at IS NOT NULL
        """
    ).fetchone()[0]

    return {
        "total": row["total"],
        "active": row["active_count"],
        "new": row["new_count"],
        "waiting": row["waiting_count"],
        "enRoute": row["en_route_count"],
        "onScene": row["on_scene_count"],
        "done": row["done_count"],
        "canceled": row["canceled_count"],
        "activeWithoutBrigade": row["active_without_brigade"],
        "freeBrigades": free_brigades,
        "totalBrigades": total_brigades,
        "avgDoneMinutes": avg_minutes,
    }


def get_brigades(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT b.id, b.number, bt.name AS type, b.vehicle, b.phone, b.is_available
        FROM brigades b
        JOIN brigade_types bt ON bt.id = b.type_id
        ORDER BY b.number
        """
    ).fetchall()

    members: dict[int, list[dict]] = {}
    for m in conn.execute(
        """
        SELECT bm.brigade_id, st.id, st.full_name, st.role
        FROM brigade_members bm
        JOIN staff st ON st.id = bm.staff_id
        ORDER BY bm.brigade_id, bm.staff_id
        """
    ):
        members.setdefault(m["brigade_id"], []).append(
            {
                "id": m["id"],
                "name": m["full_name"],
                "role": m["role"],
                "roleLabel": ROLE_LABELS.get(m["role"], m["role"]),
            }
        )

    result = []
    for b in rows:
        active = conn.execute(
            """
            SELECT c.id, c.status_code, s.name AS status_name, c.address
            FROM calls c
            JOIN call_statuses s ON s.code = c.status_code
            WHERE c.brigade_id = ?
              AND c.status_code NOT IN ('done', 'canceled')
            ORDER BY c.created_at DESC, c.id DESC
            LIMIT 1
            """,
            (b["id"],),
        ).fetchone()

        if not b["is_available"]:
            status_code, status_name = "unavailable", "Недоступна"
        elif active is not None:
            status_code, status_name = active["status_code"], active["status_name"]
        else:
            status_code, status_name = "free", "Свободна"

        result.append(
            {
                "id": b["id"],
                "number": b["number"],
                "type": b["type"],
                "vehicle": b["vehicle"],
                "phone": b["phone"],
                "available": bool(b["is_available"]),
                "statusCode": status_code,
                "statusName": status_name,
                "activeCallId": active["id"] if active is not None else None,
                "activeAddress": active["address"] if active is not None else None,
                "activeStatusName": active["status_name"] if active is not None else None,
                "crew": members.get(b["id"], []),
            }
        )
    return result


def get_events(conn: sqlite3.Connection, limit: int = 8) -> list[dict]:
    limit = max(1, min(int(limit), 50))
    rows = conn.execute(
        """
        SELECT h.id, h.call_id, h.status_code, s.name AS status_name,
               h.changed_at, h.comment, c.address
        FROM call_status_history h
        JOIN call_statuses s ON s.code = h.status_code
        JOIN calls c ON c.id = h.call_id
        ORDER BY h.changed_at DESC, h.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "callId": r["call_id"],
            "statusCode": r["status_code"],
            "statusName": r["status_name"],
            "changedAt": r["changed_at"],
            "time": (r["changed_at"] or "")[11:16],
            "comment": r["comment"],
            "address": r["address"],
        }
        for r in rows
    ]


def parse_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def create_call(conn: sqlite3.Connection, payload: dict) -> dict:
    address = str(payload.get("address") or "").strip()
    if not address:
        raise ApiError(400, "Укажите адрес вызова.")
    if len(address) > 500:
        raise ApiError(400, "Адрес слишком длинный (максимум 500 символов).")

    reason_id = parse_int(payload.get("reason_id"))
    if reason_id is None or conn.execute("SELECT 1 FROM reasons WHERE id = ?", (reason_id,)).fetchone() is None:
        raise ApiError(400, "Выберите повод вызова из справочника.")

    priority_id = parse_int(payload.get("priority_id"))
    if priority_id is None or conn.execute("SELECT 1 FROM priorities WHERE level = ?", (priority_id,)).fetchone() is None:
        raise ApiError(400, "Выберите приоритет вызова из справочника.")

    notes = str(payload.get("notes") or "").strip()
    if len(notes) > 1000:
        raise ApiError(400, "Комментарий слишком длинный (максимум 1000 символов).")

    conn.execute("BEGIN IMMEDIATE")
    try:
        new_id = conn.execute("SELECT COALESCE(MAX(id), 1000) + 1 FROM calls").fetchone()[0]
        conn.execute(
            """
            INSERT INTO calls (id, address, reason_id, priority_id, status_code, notes)
            VALUES (?, ?, ?, ?, 'new', ?)
            """,
            (new_id, address, reason_id, priority_id, notes or None),
        )
        conn.execute(
            """
            INSERT INTO call_status_history (call_id, status_code, comment)
            VALUES (?, 'new', ?)
            """,
            (new_id, "Вызов зарегистрирован через веб-приложение"),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    detail = get_call_detail(conn, new_id)
    assert detail is not None
    return detail


def find_free_brigade(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT b.id, b.number
        FROM brigades b
        WHERE b.is_available = 1
          AND NOT EXISTS (
            SELECT 1 FROM calls c
            WHERE c.brigade_id = b.id
              AND c.status_code NOT IN ('done', 'canceled')
          )
        ORDER BY b.number
        LIMIT 1
        """
    ).fetchone()


def change_status(conn: sqlite3.Connection, call_id: int, target_status: str) -> dict:
    if target_status not in STATUS_LABELS:
        raise ApiError(400, "Неизвестный статус вызова.")

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "SELECT id, status_code, brigade_id FROM calls WHERE id = ?",
            (call_id,),
        ).fetchone()
        if row is None:
            raise ApiError(404, "Вызов не найден.")

        current = row["status_code"]
        allowed = {next_status for next_status, _, _ in TRANSITIONS.get(current, [])}
        if target_status not in allowed:
            raise ApiError(
                400,
                f"Нельзя перевести вызов из статуса «{STATUS_LABELS.get(current, current)}» "
                f"в «{STATUS_LABELS.get(target_status, target_status)}».",
            )

        brigade_id = row["brigade_id"]
        if target_status == "en_route" and brigade_id is None:
            free = find_free_brigade(conn)
            if free is None:
                raise ApiError(409, "Нет свободных бригад, чтобы взять вызов в работу.")
            brigade_id = free["id"]

        if target_status in ("done", "canceled"):
            conn.execute(
                """
                UPDATE calls
                SET status_code = ?, completed_at = datetime('now', 'localtime'), brigade_id = ?
                WHERE id = ?
                """,
                (target_status, brigade_id, call_id),
            )
        else:
            conn.execute(
                "UPDATE calls SET status_code = ?, brigade_id = ? WHERE id = ?",
                (target_status, brigade_id, call_id),
            )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    detail = get_call_detail(conn, call_id)
    assert detail is not None
    return detail


class Handler(SimpleHTTPRequestHandler):
    server_version = "AmbulanceWeb/1.0"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.handle_api("GET", parsed.path, parse_qs(parsed.query))
            return
        super().do_GET()

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/"):
            self.handle_api("POST", parsed.path, parse_qs(parsed.query))
            return
        self.send_json(404, {"error": "Метод не поддерживается."})

    def send_json(self, status: int, data: object) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ApiError(400, "Некорректная длина запроса.") from error
        if length <= 0:
            raise ApiError(400, "Ожидается JSON в теле запроса.")
        if length > 1_000_000:
            raise ApiError(413, "Слишком большой запрос.")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ApiError(400, "Некорректный JSON.") from error
        if not isinstance(data, dict):
            raise ApiError(400, "Ожидается JSON-объект.")
        return data

    def handle_api(self, method: str, path: str, query: dict) -> None:
        try:
            self.dispatch_api(method, path, query)
        except ApiError as error:
            self.send_json(error.status, {"error": error.message})
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self.send_json(500, {"error": "Внутренняя ошибка сервера."})

    def dispatch_api(self, method: str, path: str, query: dict) -> None:
        conn = connect()
        try:
            if method == "GET" and path == "/api/meta":
                self.send_json(200, get_meta(conn))
                return

            if method == "GET" and path == "/api/stats":
                self.send_json(200, get_stats(conn))
                return

            if method == "GET" and path == "/api/calls":
                status = (query.get("status", ["all"])[0] or "all").strip()
                q = query.get("q", [""])[0]
                try:
                    calls = list_calls(conn, status, q)
                except ValueError as error:
                    raise ApiError(400, str(error)) from error
                self.send_json(200, calls)
                return

            if method == "POST" and path == "/api/calls":
                payload = self.read_json()
                detail = create_call(conn, payload)
                self.send_json(201, detail)
                return

            match = re.fullmatch(r"/api/calls/(\d+)", path)
            if method == "GET" and match:
                detail = get_call_detail(conn, int(match.group(1)))
                if detail is None:
                    raise ApiError(404, "Вызов не найден.")
                self.send_json(200, detail)
                return

            match = re.fullmatch(r"/api/calls/(\d+)/status", path)
            if method == "POST" and match:
                payload = self.read_json()
                target = payload.get("status")
                if not isinstance(target, str):
                    raise ApiError(400, "Не указан новый статус.")
                detail = change_status(conn, int(match.group(1)), target)
                self.send_json(200, detail)
                return

            if method == "GET" and path == "/api/brigades":
                self.send_json(200, get_brigades(conn))
                return

            if method == "GET" and path == "/api/events":
                raw_limit = query.get("limit", ["8"])[0]
                try:
                    limit = int(raw_limit)
                except ValueError:
                    limit = 8
                self.send_json(200, get_events(conn, limit))
                return

            raise ApiError(404, "Метод API не найден.")
        finally:
            conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Веб-приложение «Скорая 03»")
    parser.add_argument("--host", default="127.0.0.1", help="Адрес прослушивания")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8000")),
        help="Порт (по умолчанию 8000)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Пересоздать рабочую БД из lab8/ambulance.db",
    )
    args = parser.parse_args()

    ensure_database(reset=args.reset)
    handler = partial(Handler, directory=str(STATIC_DIR))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Скорая 03: http://{args.host}:{args.port}")
    print(f"База данных: {DB_PATH}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nСервер остановлен.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
