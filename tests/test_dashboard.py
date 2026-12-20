import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient
from fastapi import WebSocketDisconnect

from server.behaviour.controller import BehaviourController
from server.core import config
from server.core.clock import WorldClock
from server.core.creature import Creature
from server.core.persistence import load_state, save_state
from server.core.session_lock import SimulationAlreadyRunning, simulation_lock
from server.dashboard.app import create_app
from server.dashboard.sharing import viewer_links, verify_protected_backend
from server.dashboard.state import StateHub
from server.dashboard.telemetry import TelemetryStore
from server.memory.recorder import MemoryRecorder
from server.memory.store import MemoryStore


class StateHubTests(unittest.TestCase):
    def test_snapshot_is_detached_and_history_is_bounded(self):
        hub = StateHub()
        clock, pip = WorldClock(), Creature()
        self.assertEqual(hub.snapshot()["type"], "status")
        hub.publish(clock, pip, None, None, None, "Waiting", 0)
        snapshot = hub.snapshot()
        self.assertEqual(snapshot["creature"]["location"], "Bedroom")
        self.assertEqual(snapshot["needs"]["energy"], 100)
        pip.energy = 50
        pip.location = "Garden"
        self.assertEqual(hub.snapshot()["needs"]["energy"], 100)
        snapshot["needs"]["energy"] = 0
        self.assertEqual(hub.snapshot()["needs"]["energy"], 100)
        for second in range(1, 200):
            clock.total_seconds += 60
            hub.publish(clock, pip, None, None, None, "Waiting", second)
        current = hub.snapshot()
        self.assertEqual(len(current["history"]), 180)
        self.assertEqual(current["creature"]["location"], "Garden")
        self.assertEqual(len(current["activity_log"]), 2)
        self.assertEqual(current["sequence"], 200)

    def test_single_writer_lock_prevents_second_simulation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "pip.json"
            with simulation_lock(path):
                with self.assertRaises(SimulationAlreadyRunning):
                    with simulation_lock(path):
                        pass
            # A normal exit releases the lock for the next session.
            with simulation_lock(path):
                pass


class DashboardTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.save = Path(directory.name) / "pip.json"
        self.database = self.save.with_suffix(".memory.sqlite3")
        override = patch.object(config, "SAVE_FILE", self.save)
        override.start()
        self.addCleanup(override.stop)

    def sample_memory(self):
        pip = Creature(hunger=100, location="Kitchen")
        BehaviourController(recorder=MemoryRecorder(28800)).advance(pip, 300)
        event = pip.memory.pending[0]
        store = MemoryStore(self.database)
        store.record([event])
        return pip, event, store

    def test_dashboard_routes_and_websocket(self):
        hub = StateHub()
        clock, pip = WorldClock(), Creature()
        hub.publish(clock, pip, None, None, None, "Waiting", 0)
        with TestClient(create_app(hub, start_simulation=False)) as client:
            self.assertEqual(client.get("/").status_code, 200)
            self.assertIn("Pip at a glance", client.get("/").text)
            self.assertEqual(client.get("/static/styles.css").status_code, 200)
            self.assertEqual(client.get("/static/app.js").status_code, 200)
            self.assertEqual(client.get("/api/state").json()["clock"]["day"], 1)
            with client.websocket_connect("/ws") as websocket:
                first = websocket.receive_json()
                pip.energy = 70
                hub.publish(clock, pip, None, None, None, "Waiting", 1)
                second = websocket.receive_json()
                self.assertGreater(second["sequence"], first["sequence"])
                self.assertEqual(second["needs"]["energy"], 70)

    def test_websocket_rejects_cross_origin_browser_connection(self):
        with TestClient(create_app(start_simulation=False)) as client:
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/ws", headers={"origin": "https://example.invalid"}):
                    pass

    def test_shared_api_requires_token_and_allows_pages_origin(self):
        hub = StateHub()
        hub.publish(WorldClock(), Creature(), None, None, None, "Waiting", 0)
        _, event, _ = self.sample_memory()
        origin = "https://anxietydev.github.io"
        token = "test-viewer-token"
        headers = {"Authorization": "Bearer " + token, "Origin": origin}
        with TestClient(create_app(
            hub, start_simulation=False, share_token=token, share_origin=origin
        )) as client:
            for route in ("/api/state", "/api/memory", "/api/memory/" + event.event_id):
                self.assertEqual(client.get(route).status_code, 401)
                self.assertEqual(client.get(route, headers={"Authorization": "Bearer wrong"}).status_code, 401)
                response = client.get(route, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["access-control-allow-origin"], origin)
            preflight = client.options("/api/state", headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            })
            self.assertEqual(preflight.status_code, 200)
            self.assertIn("authorization", preflight.headers["access-control-allow-headers"].lower())
            denied = client.options("/api/state", headers={
                "Origin": "https://example.invalid",
                "Access-Control-Request-Method": "GET",
            })
            self.assertEqual(denied.status_code, 400)

    def test_shared_websocket_authenticates_before_sending_state(self):
        hub = StateHub()
        hub.publish(WorldClock(), Creature(), None, None, None, "Waiting", 0)
        origin = "https://anxietydev.github.io"
        with TestClient(create_app(
            hub, start_simulation=False, share_token="test-viewer-token", share_origin=origin
        )) as client:
            with client.websocket_connect("/ws", headers={"origin": origin}) as websocket:
                websocket.send_json({"token": "wrong"})
                with self.assertRaises(WebSocketDisconnect) as error:
                    websocket.receive_json()
                self.assertEqual(error.exception.code, 4401)
            with client.websocket_connect("/ws", headers={"origin": origin}) as websocket:
                websocket.send_json({"token": "test-viewer-token"})
                self.assertEqual(websocket.receive_json()["type"], "snapshot")
            with self.assertRaises(WebSocketDisconnect):
                with client.websocket_connect("/ws", headers={"origin": "https://example.invalid"}):
                    pass

    def test_viewer_link_keeps_token_in_fragment(self):
        pages, direct = viewer_links(
            "https://anxietydev.github.io/PipTheCatAI/",
            "https://example-test.trycloudflare.com",
            "test-token",
        )
        parsed = urlparse(pages)
        self.assertEqual(parsed.query, "")
        self.assertEqual(parse_qs(parsed.fragment), {
            "api": ["https://example-test.trycloudflare.com"], "token": ["test-token"],
        })
        self.assertEqual(parse_qs(urlparse(direct).fragment), {"token": ["test-token"]})
        with self.assertRaises(ValueError):
            viewer_links("https://example.net/", "http://example.net", "test-token")

    def test_tunnel_preflight_rejects_unprotected_backend(self):
        with patch("server.dashboard.sharing.urlopen"):
            with self.assertRaisesRegex(RuntimeError, "not access-protected"):
                verify_protected_backend(8000, "test-token")

    def test_memory_endpoints_are_read_only_and_filterable(self):
        pip, event, store = self.sample_memory()
        previous = self.database.read_bytes()
        with TestClient(create_app(start_simulation=False)) as client:
            response = client.get("/api/memory", params={"action": "eat", "location": "Kitchen"})
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(data["episodes"][0]["event_id"], event.event_id)
            self.assertEqual(data["stats"]["episodes"], 1)
            self.assertTrue(data["facts"])
            self.assertTrue(data["associations"])
            self.assertEqual(client.get("/api/memory", params={"action": "play"}).json()["episodes"], [])
            detail = client.get("/api/memory/" + event.event_id)
            self.assertEqual(detail.json()["needs_after"]["hunger"], 40)
            self.assertEqual(client.get("/api/memory/missing").status_code, 404)
            self.assertEqual(client.get("/api/memory", params={"limit": 101}).status_code, 422)
        self.assertEqual(self.database.read_bytes(), previous)

    def test_missing_memory_database_does_not_create_one(self):
        with TestClient(create_app(start_simulation=False)) as client:
            self.assertEqual(client.get("/api/memory").status_code, 503)
        self.assertFalse(self.database.exists())

    def test_memory_pagination(self):
        pip, event, store = self.sample_memory()
        store.record([replace(event, event_id="second", world_seconds=event.world_seconds + 10)])
        with TestClient(create_app(start_simulation=False)) as client:
            first = client.get("/api/memory", params={"limit": 1}).json()
            second = client.get("/api/memory", params={"limit": 1, "offset": 1}).json()
            self.assertTrue(first["has_more"])
            self.assertFalse(second["has_more"])
            self.assertEqual(first["episodes"][0]["event_id"], "second")
            self.assertEqual(second["episodes"][0]["event_id"], event.event_id)

    def test_real_lifespan_advances_and_saves_simulation(self):
        save_state(WorldClock(), Creature())
        with (
            patch.dict("os.environ", {"PIP_LLM_ENABLED": "0"}),
            patch.object(config, "TIME_MULTIPLIER", 360),
            TestClient(create_app()) as client,
        ):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                first = client.get("/api/state").json()
                if first["type"] == "snapshot":
                    break
                time.sleep(0.05)
            self.assertEqual(first["type"], "snapshot")
            with client.websocket_connect("/ws") as websocket:
                first = websocket.receive_json()
                second = websocket.receive_json()
                self.assertGreater(second["creature"]["age_seconds"], first["creature"]["age_seconds"])
                self.assertEqual(second["clock"]["multiplier"], 360)
        clock, pip = load_state()
        self.assertGreater(pip.age_seconds, 0)
        self.assertAlmostEqual(clock.total_seconds - 28800, pip.age_seconds, places=5)
        self.assertTrue(self.database.exists())

    def test_owner_controls_and_read_only_viewers(self):
        save_state(WorldClock(), Creature())
        headers = {"Authorization": "Bearer viewer", "X-Pip-Owner": "owner"}
        route = "/api/developer/controls"
        with (
            patch.dict("os.environ", {"PIP_LLM_ENABLED": "0"}),
            TestClient(create_app(share_token="viewer", owner_token="owner"),
                       base_url="http://127.0.0.1:8000") as client,
        ):
            def wait_for(predicate):
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    data = client.get("/api/state", headers=headers).json()
                    if data["type"] == "snapshot" and predicate(data):
                        return data
                    time.sleep(0.05)
                self.fail("Expected simulation state did not arrive")

            wait_for(lambda data: True)
            self.assertEqual(client.post(route, json={"paused": True}, headers={"Authorization": "Bearer viewer"}).status_code, 403)
            self.assertEqual(client.post(route, json={"paused": True}, headers={**headers, "Origin": "https://example.invalid"}).status_code, 403)
            self.assertEqual(client.post(route, json={"paused": True}, headers={**headers, "Host": "public.example"}).status_code, 403)
            self.assertEqual(client.post(route, json={"multiplier": -1}, headers=headers).status_code, 422)
            self.assertEqual(client.post(route, json={"paused": True, "checkpoint": True}, headers=headers).status_code, 200)
            paused = wait_for(lambda data: data["runtime"]["paused"] and data["runtime"]["last_checkpoint"] is not None)
            time.sleep(0.25)
            still = client.get("/api/state", headers=headers).json()
            self.assertEqual(paused["clock"]["total_seconds"], still["clock"]["total_seconds"])
            self.assertEqual(paused["needs"], still["needs"])
            self.assertEqual(client.post("/api/developer/lessons", json={"activity": "puzzle", "location": "Garden"}, headers=headers).status_code, 422)
            lesson = client.post("/api/developer/lessons", json={"activity": "puzzle"}, headers=headers)
            self.assertEqual(lesson.status_code, 200)
            wait_for(lambda data: any(item["offer_id"] == lesson.json()["offer_id"] for item in data["learning"]["offers"]))
            self.assertEqual(client.get("/api/history").status_code, 401)
            self.assertTrue(client.get("/api/history", headers=headers).json())
            self.assertEqual(client.post(route, json={"paused": False, "multiplier": 360}, headers=headers).status_code, 200)
            resumed = wait_for(lambda data: not data["runtime"]["paused"] and data["clock"]["multiplier"] == 360)
            self.assertGreater(resumed["clock"]["total_seconds"], still["clock"]["total_seconds"])
        clock, pip = load_state()
        self.assertAlmostEqual(clock.total_seconds - 28800, pip.age_seconds, places=5)

    def test_history_persists_only_after_checkpoint(self):
        path = self.save.with_suffix(".telemetry.sqlite3")
        store = TelemetryStore(path)
        hub = StateHub(store)
        clock, pip = WorldClock(), Creature()
        hub.publish(clock, pip, None, None, None, "Waiting", 0)
        self.assertEqual(store.history(clock.total_seconds, 1), [])
        self.assertFalse(path.exists())
        clock.total_seconds += 900
        hub.publish(clock, pip, None, None, None, "Waiting", 1, checkpointed=True)
        previous = path.read_bytes()
        history = TelemetryStore(path).history(clock.total_seconds, 1)
        self.assertEqual(len(history), 2)
        self.assertEqual(history[-1]["world_seconds"], clock.total_seconds)
        self.assertEqual(path.read_bytes(), previous)


if __name__ == "__main__":
    unittest.main()
