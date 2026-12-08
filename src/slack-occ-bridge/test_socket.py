"""Exercise the real SDK against local fake Slack and agent endpoints."""

import asyncio
from contextlib import suppress
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from bridge import run
from test_bridge import event


class SocketTests(unittest.IsolatedAsyncioTestCase):
    async def test_socket_ack_duplicate_and_threaded_reply(self):
        calls = []
        acknowledgments = []
        delivered = asyncio.Event()
        app = web.Application()

        async def method(request):
            name = request.match_info["name"]
            if name == "auth.test":
                return web.json_response({"ok": True, "user_id": "U2", "team_id": "T1"})
            if name == "apps.connections.open":
                return web.json_response({"ok": True, "url": f"ws://{request.host}/socket"})
            if name == "chat.postMessage":
                calls.append(("reply", await request.json()))
                if len(acknowledgments) == 2:
                    delivered.set()
                return web.json_response({"ok": True, "ts": "1.3"})
            return web.json_response({"ok": False, "error": "unknown_method"})

        async def agent(request):
            self.assertEqual(request.headers.get("x-api-key"), "occ_test")
            calls.append(("chat", await request.json()))
            return web.json_response({"choices": [{"message": {"content": "hello from the agent"}}]})

        async def ws(request):
            conn = web.WebSocketResponse()
            await conn.prepare(request)
            await conn.send_json({"type": "hello"})
            for envelope in ("one", "two"):
                await conn.send_json({"type": "events_api", "envelope_id": envelope,
                                      "payload": event(thread_ts="1.1")})
            async for frame in conn:
                if frame.type.name == "TEXT":
                    acknowledgments.append(json.loads(frame.data)["envelope_id"])
                    if len(acknowledgments) == 2 and any(kind == "reply" for kind, _ in calls):
                        delivered.set()
            return conn

        app.router.add_route("*", "/api/{name}", method)
        app.router.add_post("/agents/agt_test/chat", agent)
        app.router.add_get("/socket", ws)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        host, port = runner.addresses[0]
        base = f"http://{host}:{port}"
        try:
            with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                "SLACK_TEAM_ID": "T1", "SLACK_CHANNEL_ID": "C1",
                "SLACK_API_URL": base + "/api/", "SLACK_BOT_TOKEN": "xoxb-test",
                "SLACK_APP_TOKEN": "xapp-test", "AGENT_CHAT_MODE": "occ",
                "AGENT_CHAT_TOKEN": "occ_test", "AGENT_CHAT_URL": base + "/agents/agt_test/chat",
                "BRIDGE_DB": str(Path(tmp) / "state.sqlite"),
            }, clear=True):
                service = asyncio.create_task(run())
                waiting = asyncio.create_task(delivered.wait())
                try:
                    done, _ = await asyncio.wait((service, waiting), timeout=8,
                                                 return_when=asyncio.FIRST_COMPLETED)
                    if service in done:
                        service.result()
                    self.assertTrue(delivered.is_set(), (calls, acknowledgments))
                finally:
                    waiting.cancel()
                    service.cancel()
                    with suppress(asyncio.CancelledError):
                        await waiting
                    with suppress(asyncio.CancelledError):
                        await service
            self.assertCountEqual(acknowledgments, ["one", "two"])
            self.assertEqual([kind for kind, _ in calls], ["chat", "reply"])
            self.assertEqual(calls[0][1]["messages"], [{"role": "user", "content": "hello"}])
            self.assertEqual(calls[1][1]["channel"], "C1")
            self.assertEqual(calls[1][1]["thread_ts"], "1.1")
            self.assertEqual(calls[1][1]["text"], "hello from the agent")
        finally:
            await runner.cleanup()
