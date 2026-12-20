"""Интеграционные тесты веб-приложения «Скорая 03».

Запуск из папки webapp:
    python3 -m unittest discover -s tests -v

Тесты поднимают server.py на свободном порту с временной копией базы
lab8/ambulance.db и проходят полный сценарий: статика, чтение API,
создание вызова, смена статусов, автоназначение бригады, ошибки.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

WEBAPP_DIR = Path(__file__).resolve().parent.parent
SERVER_SCRIPT = WEBAPP_DIR / "server.py"
TEMPLATE_DB = WEBAPP_DIR.parent / "lab8" / "ambulance.db"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class WebappIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(prefix="ambulance-webapp-")
        cls.db_path = Path(cls.tmp.name) / "test.db"
        shutil.copyfile(TEMPLATE_DB, cls.db_path)
        cls.port = free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        env = os.environ.copy()
        env["AMBULANCE_DB"] = str(cls.db_path)
        cls.process = subprocess.Popen(
            [
                sys.executable,
                str(SERVER_SCRIPT),
                "--host",
                "127.0.0.1",
                "--port",
                str(cls.port),
            ],
            cwd=str(WEBAPP_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        deadline = time.time() + 8
        while time.time() < deadline:
            if cls.process.poll() is not None:
                raise RuntimeError("Сервер завершился до начала тестов")
            try:
                with urllib.request.urlopen(cls.base_url + "/api/stats", timeout=1) as response:
                    if response.status == 200:
                        return
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                time.sleep(0.1)
        raise RuntimeError("Сервер не запустился за 8 секунд")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.process.terminate()
        try:
            cls.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.process.kill()
        cls.tmp.cleanup()

    def request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict | list | None]:
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                raw = response.read().decode("utf-8")
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            try:
                raw = error.read().decode("utf-8")
            finally:
                error.close()
            return error.code, json.loads(raw) if raw else None

    def raw_get(self, path: str) -> tuple[int, str, str]:
        with urllib.request.urlopen(self.base_url + path, timeout=5) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read().decode("utf-8")

    # ---------- 1. Статика ----------

    def test_01_static_files(self) -> None:
        status, content_type, html = self.raw_get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn("Скорая 03", html)
        self.assertIn('src="app.js"', html)
        self.assertIn('href="styles.css"', html)

        status, content_type, js = self.raw_get("/app.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", content_type)
        self.assertIn("/api/calls", js)

        status, _, css = self.raw_get("/styles.css")
        self.assertEqual(status, 200)
        self.assertIn(".modal", css)

    # ---------- 2. Чтение API ----------

    def test_02_meta_and_stats(self) -> None:
        status, meta = self.request("GET", "/api/meta")
        self.assertEqual(status, 200)
        self.assertEqual(len(meta["statuses"]), 6)
        self.assertEqual(len(meta["priorities"]), 3)
        self.assertEqual(len(meta["reasons"]), 12)

        status, stats = self.request("GET", "/api/stats")
        self.assertEqual(status, 200)
        self.assertEqual(stats["total"], 12)
        self.assertEqual(stats["active"], 7)
        self.assertEqual(stats["new"], 2)
        self.assertEqual(stats["waiting"], 1)
        self.assertEqual(stats["enRoute"], 2)
        self.assertEqual(stats["onScene"], 2)
        self.assertEqual(stats["done"], 4)
        self.assertEqual(stats["canceled"], 1)
        self.assertEqual(stats["activeWithoutBrigade"], 3)
        self.assertEqual(stats["freeBrigades"], 3)
        self.assertEqual(stats["totalBrigades"], 8)
        self.assertEqual(stats["avgDoneMinutes"], 42.0)

    def test_03_calls_filters_and_search(self) -> None:
        status, calls = self.request("GET", "/api/calls")
        self.assertEqual(status, 200)
        self.assertEqual(len(calls), 12)
        self.assertEqual(calls[0]["id"], 1042)
        self.assertEqual(calls[0]["time"], "12:14")
        self.assertEqual(calls[0]["statusCode"], "on_scene")
        self.assertEqual(calls[0]["brigadeNumber"], 12)

        status, new_calls = self.request("GET", "/api/calls?status=new")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(c["id"] for c in new_calls), [1036, 1038])

        _, active = self.request("GET", "/api/calls?status=active")
        self.assertEqual(len(active), 7)
        self.assertNotIn("done", {c["statusCode"] for c in active})
        self.assertNotIn("canceled", {c["statusCode"] for c in active})

        _, found = self.request("GET", "/api/calls?status=all&q=" + urllib.parse.quote("ленина"))
        self.assertEqual([c["id"] for c in found], [1042])

        _, found = self.request("GET", "/api/calls?status=all&q=" + urllib.parse.quote("ДТП"))
        self.assertEqual([c["id"] for c in found], [1040])

        _, found = self.request("GET", "/api/calls?status=all&q=1041")
        self.assertEqual([c["id"] for c in found], [1041])

        _, found = self.request(
            "GET", "/api/calls?status=all&q=" + urllib.parse.quote("несуществующий")
        )
        self.assertEqual(found, [])

        status, error = self.request("GET", "/api/calls?status=unknown")
        self.assertEqual(status, 400)
        self.assertIn("статус", error["error"].lower())

    def test_04_call_detail_and_brigades(self) -> None:
        status, call = self.request("GET", "/api/calls/1042")
        self.assertEqual(status, 200)
        self.assertEqual(call["statusCode"], "on_scene")
        self.assertEqual(call["priority"], "Экстренный")
        self.assertEqual(call["patientName"], "Соколов П. А.")
        self.assertEqual([a["status"] for a in call["actions"]], ["done", "canceled"])
        self.assertEqual(len(call["history"]), 2)
        self.assertEqual(call["history"][0]["status"], "Новый")
        self.assertEqual(call["history"][-1]["status"], "На месте")

        status, error = self.request("GET", "/api/calls/9999")
        self.assertEqual(status, 404)
        self.assertIn("не найден", error["error"].lower())

        status, brigades = self.request("GET", "/api/brigades")
        self.assertEqual(status, 200)
        self.assertEqual(len(brigades), 8)
        by_number = {b["number"]: b for b in brigades}
        self.assertEqual(by_number[12]["statusCode"], "on_scene")
        self.assertEqual(by_number[12]["activeCallId"], 1042)
        self.assertEqual(len(by_number[12]["crew"]), 3)
        self.assertEqual(by_number[21]["statusCode"], "free")
        self.assertIsNone(by_number[21]["activeCallId"])
        self.assertEqual(by_number[30]["statusCode"], "unavailable")

        status, events = self.request("GET", "/api/events?limit=5")
        self.assertEqual(status, 200)
        self.assertEqual(len(events), 5)
        self.assertEqual(events[0]["callId"], 1042)
        self.assertEqual(events[0]["statusCode"], "on_scene")

    # ---------- 3. Создание вызова ----------

    def test_05_create_call_and_validation(self) -> None:
        status, created = self.request(
            "POST",
            "/api/calls",
            {
                "address": "  ул. Тестовая, 1  ",
                "reason_id": 6,
                "priority_id": 1,
                "notes": "Проверка из теста",
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["id"], 1043)
        self.assertEqual(created["address"], "ул. Тестовая, 1")
        self.assertEqual(created["reason"], "Травма ноги")
        self.assertEqual(created["priority"], "Экстренный")
        self.assertEqual(created["statusCode"], "new")
        self.assertIsNone(created["brigadeNumber"])
        self.assertEqual([a["status"] for a in created["actions"]], ["en_route", "canceled"])
        self.assertEqual(len(created["history"]), 1)
        self.assertEqual(created["history"][0]["comment"], "Вызов зарегистрирован через веб-приложение")

        _, stats = self.request("GET", "/api/stats")
        self.assertEqual(stats["total"], 13)
        self.assertEqual(stats["new"], 3)
        self.assertEqual(stats["active"], 8)
        self.assertEqual(stats["activeWithoutBrigade"], 4)

        for invalid_payload in (
            {"address": "   ", "reason_id": 6, "priority_id": 1},
            {"address": "ул. Без повода", "reason_id": 999, "priority_id": 1},
            {"address": "ул. Без приоритета", "reason_id": 6, "priority_id": 9},
        ):
            status, error = self.request("POST", "/api/calls", invalid_payload)
            self.assertEqual(status, 400)
            self.assertIn("error", error)

        _, stats_after = self.request("GET", "/api/stats")
        self.assertEqual(stats_after["total"], 13)

        status, _ = self.request("POST", "/api/calls", {"address": ""})
        self.assertEqual(status, 400)

    # ---------- 4. Смена статусов и автоназначение бригады ----------

    def test_06_status_flow_and_auto_assign(self) -> None:
        status, updated = self.request("POST", "/api/calls/1043/status", {"status": "en_route"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["statusCode"], "en_route")
        self.assertEqual(updated["brigadeNumber"], 18)  # первая свободная бригада
        self.assertEqual([a["status"] for a in updated["actions"]], ["on_scene", "canceled"])
        self.assertEqual(len(updated["history"]), 2)
        self.assertEqual(updated["history"][-1]["statusCode"], "en_route")

        _, stats = self.request("GET", "/api/stats")
        self.assertEqual(stats["freeBrigades"], 2)
        self.assertEqual(stats["enRoute"], 3)
        self.assertEqual(stats["activeWithoutBrigade"], 3)

        status, updated = self.request("POST", "/api/calls/1043/status", {"status": "on_scene"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["statusCode"], "on_scene")
        self.assertEqual(len(updated["history"]), 3)

        status, updated = self.request("POST", "/api/calls/1043/status", {"status": "done"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["statusCode"], "done")
        self.assertIsNotNone(updated["completedAt"])
        self.assertEqual(updated["actions"], [])
        self.assertEqual(len(updated["history"]), 4)

        _, stats = self.request("GET", "/api/stats")
        self.assertEqual(stats["done"], 5)
        self.assertEqual(stats["freeBrigades"], 3)  # бригада №18 освободилась

        _, brigades = self.request("GET", "/api/brigades")
        brigade18 = next(b for b in brigades if b["number"] == 18)
        self.assertEqual(brigade18["statusCode"], "free")

        status, error = self.request("POST", "/api/calls/1043/status", {"status": "en_route"})
        self.assertEqual(status, 400)
        self.assertIn("Нельзя перевести", error["error"])

        status, error = self.request("POST", "/api/calls/1043/status", {"status": "unknown"})
        self.assertEqual(status, 400)
        self.assertIn("Неизвестный статус", error["error"])

        status, error = self.request("POST", "/api/calls/1043/status", {})
        self.assertEqual(status, 400)

    def test_07_cancel_and_no_free_brigades(self) -> None:
        # Отмена нового вызова №1038
        status, updated = self.request("POST", "/api/calls/1038/status", {"status": "canceled"})
        self.assertEqual(status, 200)
        self.assertEqual(updated["statusCode"], "canceled")
        self.assertIsNotNone(updated["completedAt"])
        self.assertEqual(updated["actions"], [])

        # Новый вызов №1044: свободных бригад нет → 409
        status, created = self.request(
            "POST",
            "/api/calls",
            {"address": "ул. Без бригад, 5", "reason_id": 2, "priority_id": 1},
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["id"], 1044)

        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute("UPDATE brigades SET is_available = 0")
            conn.commit()
        finally:
            conn.close()

        status, error = self.request("POST", "/api/calls/1044/status", {"status": "en_route"})
        self.assertEqual(status, 409)
        self.assertIn("Нет свободных бригад", error["error"])

        _, detail = self.request("GET", "/api/calls/1044")
        self.assertEqual(detail["statusCode"], "new")
        self.assertIsNone(detail["brigadeNumber"])

        conn = sqlite3.connect(str(self.db_path))
        try:
            conn.execute("UPDATE brigades SET is_available = 1 WHERE number <> 30")
            conn.commit()
        finally:
            conn.close()

        status, updated = self.request("POST", "/api/calls/1044/status", {"status": "en_route"})
        self.assertEqual(status, 200)
        # После завершения вызова №1043 бригада №18 снова свободна и имеет меньший номер.
        self.assertEqual(updated["brigadeNumber"], 18)

    def test_08_errors_and_events(self) -> None:
        status, error = self.request("GET", "/api/unknown")
        self.assertEqual(status, 404)
        self.assertIn("error", error)

        status, events = self.request("GET", "/api/events?limit=20")
        self.assertEqual(status, 200)
        call_ids = {event["callId"] for event in events}
        self.assertIn(1043, call_ids)
        self.assertIn(1044, call_ids)
        self.assertTrue(any(e["callId"] == 1043 and e["statusCode"] == "done" for e in events))


if __name__ == "__main__":
    unittest.main()
