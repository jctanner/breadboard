"""Single-replica Socket Mode bridge from one Slack channel to one agent."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass
import hashlib
import logging
import os
from pathlib import Path
import signal
import sqlite3
import ssl
from urllib.parse import urlsplit

LOG = logging.getLogger("slack-occ-bridge")


@dataclass(frozen=True)
class Mention:
    event_id: str
    channel: str
    thread: str
    text: str

    @property
    def conversation(self) -> str:
        return hashlib.sha256(f"{self.channel}:{self.thread}".encode()).hexdigest()


def parse_mention(payload: dict, team: str, channel: str, bot: str) -> Mention | None:
    if payload.get("type") != "event_callback" or payload.get("team_id") != team:
        return None
    event = payload.get("event")
    if not isinstance(event, dict) or (
        event.get("type") != "app_mention"
        or event.get("channel") != channel
        or event.get("bot_id")
        or event.get("subtype")
        or not event.get("user")
        or event.get("user") == bot
    ):
        return None
    event_id = payload.get("event_id")
    thread = event.get("thread_ts") or event.get("ts")
    text = event.get("text")
    if not all(isinstance(v, str) and v for v in (event_id, thread, text)):
        return None
    tag = f"<@{bot}>"
    if tag not in text or not (text := text.replace(tag, "").strip()):
        return None
    return Mention(event_id, channel, thread, text)


class Inbox:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        with self.db:
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS inbox (
                    id TEXT PRIMARY KEY, channel TEXT NOT NULL, thread TEXT NOT NULL,
                    text TEXT NOT NULL, state TEXT NOT NULL
                )"""
            )
            # Neither the model API nor Slack provides an end-to-end idempotency
            # guarantee. A crash after claiming a turn leaves its outcome unknown.
            self.db.execute("UPDATE inbox SET state='uncertain', text='' WHERE state='running'")

    def close(self) -> None:
        self.db.close()

    def put(self, m: Mention) -> bool:
        with self.db:
            return self.db.execute(
                "INSERT OR IGNORE INTO inbox VALUES (?, ?, ?, ?, 'queued')",
                (m.event_id, m.channel, m.thread, m.text),
            ).rowcount == 1

    def claim(self) -> Mention | None:
        with self.db:
            row = self.db.execute(
                "SELECT id, channel, thread, text FROM inbox WHERE state='queued' ORDER BY rowid LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            self.db.execute("UPDATE inbox SET state='running' WHERE id=?", (row[0],))
        return Mention(*row)

    def finish(self, event_id: str, state: str) -> None:
        with self.db:
            self.db.execute("UPDATE inbox SET state=?, text='' WHERE id=?", (state, event_id))


async def process_one(
    inbox: Inbox,
    chat: Callable[[Mention], Awaitable[str]],
    reply: Callable[[Mention, str], Awaitable[None]],
) -> bool:
    m = inbox.claim()
    if m is None:
        return False
    try:
        text = await chat(m)
        await reply(m, text)
    except Exception as exc:
        # Do not log API exception bodies, tokens, prompts or completions.
        LOG.warning("turn failed or uncertain event_id=%s error=%s", m.event_id, type(exc).__name__)
        inbox.finish(m.event_id, "uncertain")
    else:
        LOG.info("reply posted event_id=%s", m.event_id)
        inbox.finish(m.event_id, "done")
    return True


def secret(name: str) -> str:
    filename = os.environ.get(f"{name}_FILE")
    if filename and name in os.environ:
        raise ValueError(f"set only one of {name} and {name}_FILE")
    value = (Path(filename).read_text() if filename else os.environ.get(name, "")).strip()
    if not value:
        raise ValueError(f"missing {name} or {name}_FILE")
    return value


def endpoint(value: str) -> str:
    parts = urlsplit(value)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.fragment
        or parts.query
    ):
        raise ValueError("expected an HTTP(S) endpoint without credentials, query or fragment")
    return value


async def run() -> None:
    import aiohttp
    from slack_sdk.socket_mode.aiohttp import SocketModeClient
    from slack_sdk.socket_mode.response import SocketModeResponse
    from slack_sdk.web.async_client import AsyncWebClient

    team = os.environ["SLACK_TEAM_ID"]
    channel = os.environ["SLACK_CHANNEL_ID"]
    slack_url = endpoint(os.environ["SLACK_API_URL"]).rstrip("/") + "/"
    chat_url = endpoint(os.environ["AGENT_CHAT_URL"])
    auth = os.environ["AGENT_CHAT_MODE"]
    agent_token = secret("AGENT_CHAT_TOKEN")
    match auth:
        case "occ":
            headers = {"x-api-key": agent_token}
            model = "openclaw"
        case "openclaw":
            headers = {"Authorization": f"Bearer {agent_token}"}
            model = "openclaw/default"
        case _:
            raise ValueError("AGENT_CHAT_MODE must be occ or openclaw")

    tls = ssl.create_default_context()
    if ca := os.environ.get("BRIDGE_CA_FILE"):
        tls.load_verify_locations(cafile=ca)
    slack = AsyncWebClient(
        token=secret("SLACK_BOT_TOKEN"), base_url=slack_url,
        ssl=tls, retry_handlers=[],
    )
    identity = await slack.auth_test()
    bot = identity.get("user_id")
    if identity.get("team_id") != team or not isinstance(bot, str) or not bot:
        raise ValueError("Slack bot identity does not match SLACK_TEAM_ID")
    socket = SocketModeClient(
        app_token=secret("SLACK_APP_TOKEN"), web_client=slack,
        auto_reconnect_enabled=True,
    )
    wake = asyncio.Event()
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stopped.set)

    with closing(Inbox(os.environ.get("BRIDGE_DB", "/data/inbox.sqlite3"))) as inbox:
        async def receive(client, request):
            if request.type == "events_api":
                m = parse_mention(request.payload, team, channel, bot)
                if m and inbox.put(m):
                    wake.set()
            if request.envelope_id:
                await client.send_socket_mode_response(
                    SocketModeResponse(envelope_id=request.envelope_id)
                )

        socket.socket_mode_request_listeners.append(receive)
        async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(ssl=tls),
            timeout=aiohttp.ClientTimeout(total=600, connect=10),
        ) as http:
            async def chat(m: Mention) -> str:
                async with http.post(
                    chat_url,
                    headers=headers,
                    json={"model": model, "stream": False, "user": m.conversation,
                          "messages": [{"role": "user", "content": m.text}]},
                    allow_redirects=False,
                ) as response:
                    if response.status != 200:
                        raise RuntimeError(f"agent HTTP {response.status}")
                    result = await response.json()
                    text = result["choices"][0]["message"]["content"]
                    if not isinstance(text, str) or not text.strip():
                        raise ValueError("agent response has no text")
                    return text

            async def reply(m: Mention, text: str) -> None:
                await slack.chat_postMessage(
                    channel=m.channel, thread_ts=m.thread,
                    text=text if len(text) <= 3900 else text[:3899] + "…",
                    mrkdwn=False, unfurl_links=False, unfurl_media=False,
                )

            async def work() -> None:
                while not stopped.is_set():
                    if await process_one(inbox, chat, reply):
                        continue
                    await wake.wait()
                    wake.clear()

            tasks = []
            try:
                await socket.connect()
                tasks = [asyncio.create_task(work()), asyncio.create_task(stopped.wait())]
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await socket.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(run())
    except Exception as exc:
        # Dependencies may attach headers or response bodies to exceptions.
        LOG.error("bridge stopped error=%s", type(exc).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
