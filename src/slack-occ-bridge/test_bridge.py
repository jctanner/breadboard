import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock

from bridge import Inbox, Mention, endpoint, parse_mention, process_one


def event(**overrides):
    fields = dict(type="app_mention", channel="C1", text="<@U2> hello", ts="1.2", user="U1")
    fields.update(overrides)
    return {"type": "event_callback", "team_id": "T1", "event_id": "Ev1", "event": fields}


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    def test_filters_and_thread(self):
        self.assertEqual(parse_mention(event(thread_ts="1.1"), "T1", "C1", "U2"),
                         Mention("Ev1", "C1", "1.1", "hello"))
        for msg in (event(channel="C2"), event(bot_id="B1"), event(user="U2"),
                    event(subtype="message_changed"), event(text="<@U2> "),
                    event(text="no mention"), {**event(), "team_id": "T2"}):
            self.assertIsNone(parse_mention(msg, "T1", "C1", "U2"))

    def test_endpoint_rejects_embedded_credentials(self):
        for url in ("file:///tmp/x", "https://user:secret@slack/api", "https://slack/api?secret=x"):
            with self.assertRaises(ValueError):
                endpoint(url)

    async def test_dedupe_survives_restart_and_preserves_thread(self):
        m = Mention("Ev1", "C1", "1.1", "hello")
        chat, reply = AsyncMock(return_value="world"), AsyncMock()
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "state.db")
            with closing(Inbox(path)) as inbox:
                self.assertTrue(inbox.put(m))
                self.assertFalse(inbox.put(m))
            with closing(Inbox(path)) as inbox:
                self.assertTrue(await process_one(inbox, chat, reply))
            with closing(Inbox(path)) as inbox:
                self.assertFalse(inbox.put(m))
                self.assertFalse(await process_one(inbox, chat, reply))
                self.assertEqual(inbox.db.execute("SELECT state,text FROM inbox").fetchone(), ("done", ""))
        chat.assert_awaited_once_with(m)
        reply.assert_awaited_once_with(m, "world")

    async def test_does_not_replay_ambiguous_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "state.db")
            m = Mention("Ev1", "C1", "1.1", "hello")
            with closing(Inbox(path)) as inbox:
                inbox.put(m)
                self.assertEqual(inbox.claim(), m)
            with closing(Inbox(path)) as inbox:
                self.assertFalse(inbox.put(m))
                self.assertIsNone(inbox.claim())
                self.assertEqual(inbox.db.execute("SELECT state,text FROM inbox").fetchone(), ("uncertain", ""))

    async def test_timeout_does_not_retry(self):
        m = Mention("Ev1", "C1", "1.1", "hello")
        chat, reply = AsyncMock(side_effect=TimeoutError), AsyncMock()
        with closing(Inbox(":memory:")) as inbox:
            inbox.put(m)
            with self.assertLogs("slack-occ-bridge", level="WARNING"):
                self.assertTrue(await process_one(inbox, chat, reply))
            self.assertFalse(inbox.put(m))
            self.assertFalse(await process_one(inbox, chat, reply))
        chat.assert_awaited_once()
        reply.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
