import asyncio
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from agno_observability_kit.integrations.acessilia import Monitor, origin, totals
from frontend.central import app


def job(n):
    return dict(task_id=f"{n:032x}", status="done", tempo_segundos=1.5, extensao=".pdf",
                pipeline="local", arquivo="PRIVATE", erro="PRIVATE", resultado_resumo="PRIVATE",
                extra={"token": "PRIVATE"})


def respond(request):
    return httpx.Response(200, json={
        "/api/v1/health": dict(status="ok", model_name="qwen", model_reachable=False, queue_size=0),
        "/v1/health": dict(status="healthy", version="1.0"),
        "/api/v1/stats": dict(total=12, sucesso=7, erros=2, tempo_medio_segundos=1.5),
        "/api/v1/history": [job(1), job(1)],
    }[request.url.path])


class CentralTests(unittest.IsolatedAsyncioTestCase):
    async def setup_monitor(self, handler, token="PRIVATE"):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.addAsyncCleanup(client.aclose)
        return Monitor(client, "https://core.test", "https://toolbox.test", token)

    async def test_shared_cache_and_scoped_credential(self):
        requests = []

        async def check(request):
            requests.append(request)
            await asyncio.sleep(0)
            self.assertEqual(request.method, "GET")
            if request.url.path in ("/api/v1/stats", "/api/v1/history"):
                self.assertEqual(request.url.host, "core.test")
                self.assertEqual(request.headers["Authorization"], "Bearer PRIVATE")
            else:
                self.assertNotIn("Authorization", request.headers)
            return respond(request)

        monitor = await self.setup_monitor(check)
        snapshots = await asyncio.gather(*(monitor.snapshot() for _ in range(12)))
        self.assertEqual(len(requests), 4)
        self.assertNotIn("PRIVATE", str(snapshots))
        self.assertEqual(len(snapshots[0]["history"]["data"]), 1)
        self.assertEqual(snapshots[0]["stats"]["data"]["total"], 12)
        self.assertFalse(snapshots[0]["core"]["data"]["reachable"])
        monitor.due["core"] = 0
        await monitor.snapshot()
        self.assertEqual(len(requests), 5)

    async def test_no_token_skips_protected_routes(self):
        def public(request):
            self.assertTrue(request.url.path.endswith("/health"))
            return respond(request)
        monitor = await self.setup_monitor(public, "")
        data = await monitor.snapshot()
        self.assertEqual(data["history"]["state"], "missing_token")
        self.assertEqual(data["stats"]["state"], "missing_token")

    async def test_errors_do_not_leak_or_turn_into_zeroes(self):
        def fail(request):
            self.assertIn(request.url.host, {"core.test", "toolbox.test"})
            if request.url.path == "/api/v1/stats":
                return httpx.Response(302, headers={"Location": "https://other.test/"})
            if request.url.path == "/api/v1/history":
                return httpx.Response(401, text="PRIVATE")
            if request.url.path == "/api/v1/health":
                raise httpx.ReadTimeout("PRIVATE")
            return httpx.Response(200, json={"status": "wrong"})
        data = await (await self.setup_monitor(fail)).snapshot()
        self.assertEqual(data["stats"]["code"], 302)
        self.assertEqual(data["history"]["code"], 401)
        self.assertEqual(data["core"]["state"], "unreachable")
        self.assertEqual(data["toolbox"]["state"], "invalid")
        self.assertNotIn("PRIVATE", str(data))
        self.assertNotIn("data", data["stats"])

    async def test_full_history_without_overlap(self):
        offset = 0

        def window(request):
            if request.url.path.endswith("/history"):
                return httpx.Response(200, json=[job(i + offset) for i in range(100)])
            return respond(request)

        monitor = await self.setup_monitor(window)
        self.assertFalse((await monitor.snapshot())["possible_gap"])
        offset = 100
        monitor.due.clear()
        self.assertTrue((await monitor.snapshot())["possible_gap"])

    def test_origin_and_metrics(self):
        for url in ("http://core.test", "https://secret@core.test", "https://core.test/?key=foo"):
            with self.assertRaises(ValueError):
                origin(url, authenticated=True)
        self.assertIsNone(totals(dict(total=2, sucesso=0, erros=1, tempo_medio_segundos=0))["mean"])
        with self.assertRaises(ValueError):
            totals(dict(total=2, sucesso=2, erros=1, tempo_medio_segundos=0))

    def test_unconfigured_server_is_offline(self):
        config = dict(ACESSILIA_CORE_URL="", ACESSILIA_TOOLBOX_URL="", ACESSILIA_OBSERVABILITY_TOKEN="")
        with patch.dict(os.environ, config), TestClient(app, base_url="http://127.0.0.1") as client:
            self.assertIn("Acessília", client.get("/").text)
            self.assertEqual(client.get("/assets/dashboard.js").status_code, 200)
            response = client.get("/api/snapshot")
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(response.json()["core"]["state"], "missing_url")
            self.assertEqual(client.get("/", headers={"host": "other.test"}).status_code, 400)
