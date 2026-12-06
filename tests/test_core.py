"""Run: python -m unittest discover -s tests -v
These tests need no Discord and no network."""
import asyncio
import base64
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_tmp, "test.db")
os.environ["MASTER_KEY"] = base64.b64encode(os.urandom(32)).decode()
os.environ["DAILY_REQUEST_CAP"] = "3"

from core import charts, config, db, history, insights, keyguard, limits, models, personalities, vault  # noqa: E402
from core.splitter import split_message  # noqa: E402
from core.sse import AnthropicParser, parse_openai_line  # noqa: E402


class VaultTests(unittest.TestCase):
    def test_roundtrip(self):
        ct, nonce = vault.encrypt("sk-secret-123456", 1, "openai")
        self.assertNotIn(b"secret", ct)
        self.assertEqual(vault.decrypt(ct, nonce, 1, "openai"), "sk-secret-123456")

    def test_other_user_cannot_decrypt(self):
        ct, nonce = vault.encrypt("sk-secret-123456", 1, "openai")
        with self.assertRaises(Exception):
            vault.decrypt(ct, nonce, 2, "openai")

    def test_other_provider_cannot_decrypt(self):
        ct, nonce = vault.encrypt("sk-secret-123456", 1, "openai")
        with self.assertRaises(Exception):
            vault.decrypt(ct, nonce, 1, "groq")

    def test_tampering_detected(self):
        ct, nonce = vault.encrypt("sk-secret-123456", 1, "openai")
        bad = bytes([ct[0] ^ 1]) + ct[1:]
        with self.assertRaises(Exception):
            vault.decrypt(bad, nonce, 1, "openai")

    def test_nonce_is_random(self):
        _, n1 = vault.encrypt("x" * 20, 1, "openai")
        _, n2 = vault.encrypt("x" * 20, 1, "openai")
        self.assertNotEqual(n1, n2)

    def test_bad_master_key_rejected(self):
        old = config.MASTER_KEY_B64
        config.MASTER_KEY_B64 = "short"
        try:
            with self.assertRaises(RuntimeError):
                config.master_key()
        finally:
            config.MASTER_KEY_B64 = old


class ParserTests(unittest.TestCase):
    def test_openai_delta_usage_done(self):
        self.assertEqual(parse_openai_line('data: {"choices":[{"delta":{"content":"Hi"}}]}'), [("delta", "Hi")])
        self.assertEqual(
            parse_openai_line('data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":7}}'),
            [("usage", (5, 7))],
        )
        self.assertEqual(parse_openai_line("data: [DONE]"), [("done", None)])

    def test_openai_ignores_noise(self):
        self.assertEqual(parse_openai_line(""), [])
        self.assertEqual(parse_openai_line(": keep-alive"), [])
        self.assertEqual(parse_openai_line("data: not json"), [])
        self.assertEqual(parse_openai_line("data: 5"), [])

    def test_openai_error(self):
        self.assertEqual(parse_openai_line('data: {"error":{"message":"x"}}')[0][0], "error")

    def test_anthropic_stream(self):
        p = AnthropicParser()
        out = []
        for line in [
            'data: {"type":"message_start","message":{"usage":{"input_tokens":11}}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Hel"}}',
            'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"lo"}}',
            'data: {"type":"message_delta","usage":{"output_tokens":4}}',
            'data: {"type":"message_stop"}',
        ]:
            out += p.feed(line)
        self.assertEqual(out, [("delta", "Hel"), ("delta", "lo"), ("usage", (11, 4)), ("done", None)])


class SplitterTests(unittest.TestCase):
    def test_short_text_is_one_chunk(self):
        self.assertEqual(split_message("hello"), ["hello"])

    def test_chunks_respect_limit(self):
        text = "\n".join(f"line {i} " + "x" * 60 for i in range(200))
        chunks = split_message(text, 500)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= 500 for c in chunks))

    def test_code_fences_stay_balanced(self):
        code = "\n".join(f"    value_{i} = {i} * 2" for i in range(120))
        text = "Intro text\n```python\n" + code + "\n```\nOutro text"
        chunks = split_message(text, 600)
        self.assertGreater(len(chunks), 2)
        for c in chunks:
            fences = [l for l in c.splitlines() if l.strip().startswith("```")]
            self.assertEqual(len(fences) % 2, 0, c)
        self.assertTrue(chunks[1].startswith("```python"))

    def test_no_lines_lost(self):
        code = "\n".join(f"row {i}" for i in range(150))
        text = "```\n" + code + "\n```"
        chunks = split_message(text, 400)
        got = [l for c in chunks for l in c.splitlines() if not l.strip().startswith("```")]
        self.assertEqual(got, [f"row {i}" for i in range(150)])

    def test_single_huge_line_is_cut(self):
        chunks = split_message("a" * 5000, 1000)
        self.assertTrue(all(len(c) <= 1000 for c in chunks))
        self.assertEqual("".join(chunks), "a" * 5000)


class KeyguardTests(unittest.TestCase):
    def test_detects_common_key_shapes(self):
        self.assertTrue(keyguard.looks_like_secret("my key is sk-" + "a1B2" * 8))
        self.assertTrue(keyguard.looks_like_secret("gsk_" + "x" * 30))
        self.assertTrue(keyguard.looks_like_secret("AIza" + "y" * 35))
        self.assertTrue(keyguard.looks_like_secret("M" + "A" * 24 + "." + "B" * 6 + "." + "C" * 27))

    def test_ignores_normal_text(self):
        for text in ["hello there", "ask-anything is a cool site", "sk-short", "the task-force met",
                     "use /setup to add a key"]:
            self.assertFalse(keyguard.looks_like_secret(text), text)

    def test_reports_kind_not_content(self):
        kinds = keyguard.find_secret_kinds("sk-" + "z" * 30)
        self.assertEqual(kinds, ["openai-style key"])


class ChartTests(unittest.TestCase):
    def _parse(self, svg):
        import xml.etree.ElementTree as ET
        return ET.fromstring(svg)

    def test_line_chart_is_valid_svg(self):
        root = self._parse(charts.line_chart([1, 5, 3, 0, 8], ["a", "b"]))
        self.assertTrue(root.tag.endswith("svg"))
        self.assertEqual(len(root.findall(".//{http://www.w3.org/2000/svg}path")), 1)

    def test_bar_chart_has_one_bar_per_value(self):
        root = self._parse(charts.bar_chart([0, 2, 4], ["x", "y", "z"]))
        self.assertEqual(len(root.findall(".//{http://www.w3.org/2000/svg}rect")), 3)

    def test_empty_and_all_zero_do_not_crash(self):
        self._parse(charts.line_chart([]))
        self._parse(charts.line_chart([0, 0, 0]))
        self._parse(charts.bar_chart([0, 0]))

    def test_labels_are_escaped(self):
        svg = charts.bar_chart([1], ["<script>alert(1)</script>"])
        self.assertNotIn("<script>", svg)
        self._parse(svg)


class PersonalityTests(unittest.TestCase):
    def test_every_prompt_carries_the_discord_hint(self):
        for name in list(personalities.PRESETS) + ["custom", "unknown"]:
            self.assertIn("cannot display tables", personalities.get(name, "My own prompt"))
        self.assertTrue(personalities.get("custom", "My own prompt").startswith("My own prompt"))


class InsightsTests(unittest.IsolatedAsyncioTestCase):
    NOW = 1_700_000_000  # Tue 14 Nov 2023 22:13 UTC
    DAY = 86400

    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def _use(self, uid, ago_seconds, status="success", model="m1", i=10, o=20, lat=2000, now=None):
        await db.execute(
            "INSERT INTO usage(user_id, provider, model, input_tokens, output_tokens, status, latency_ms, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (uid, "openai", model, i, o, status, lat, (now or self.NOW) - ago_seconds))

    def test_sparkline(self):
        self.assertEqual(insights.sparkline([]), "")
        self.assertEqual(insights.sparkline([0, 0]), "▁▁")
        s = insights.sparkline([0, 4, 8])
        self.assertEqual((s[0], s[-1]), ("▁", "█"))

    def test_percentile(self):
        self.assertIsNone(insights.percentile([], 0.5))
        self.assertEqual(insights.percentile([1, 2, 3, 4, 5], 0.5), 3)
        self.assertEqual(insights.percentile([1, 2, 3, 4, 5], 0.95), 5)

    async def test_daily_counts_zero_filled_and_ordered(self):
        uid = 7001
        await self._use(uid, 0)
        await self._use(uid, 0)
        await self._use(uid, 2 * self.DAY)
        series = await insights.daily_counts(uid, 5, self.NOW)
        self.assertEqual(len(series), 5)
        self.assertEqual([d for d, _, _ in series], sorted(d for d, _, _ in series))
        counts = [n for _, n, _ in series]
        self.assertEqual(counts, [0, 0, 1, 0, 2])
        self.assertEqual(series[-1][2], 60)  # 2 requests x 30 tokens

    async def test_user_summary(self):
        uid = 7002
        for _ in range(3):
            await self._use(uid, 3600, model="big", lat=4000)
        await self._use(uid, 3600, status="failed", model="big", i=None, o=None, lat=1000)
        await self._use(uid, 5 * 3600, model="small")
        s = await insights.user_summary(uid, 30, self.NOW)
        self.assertEqual(s["requests"], 5)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["success_rate"], 80)
        self.assertEqual(s["top_model"], "openai/big")
        self.assertEqual(s["tokens"], 4 * 30)
        self.assertEqual(s["busiest_hour"], ((self.NOW - 3600) % self.DAY) // 3600)
        self.assertEqual(s["models"][0]["failed"], 1)

    async def test_empty_user_has_no_division_errors(self):
        s = await insights.user_summary(7003, 30, self.NOW)
        self.assertEqual((s["requests"], s["success_rate"], s["busiest_hour"], s["top_model"]), (0, None, None, None))
        self.assertEqual(insights.tips(s), ["No activity yet. Try `/chat` to get started."])

    async def test_streak(self):
        uid = 7004
        for d in (0, 1, 2):  # today, yesterday, day before
            await self._use(uid, d * self.DAY)
        series = await insights.daily_counts(uid, 14, self.NOW)
        self.assertEqual(insights.streak(series), 3)
        # no activity today yet, but yesterday and before count
        series2 = series[:-1] + [(series[-1][0], 0, 0)]
        self.assertEqual(insights.streak(series2), 2)

    async def test_tips_rules(self):
        uid = 7005
        for _ in range(6):
            await self._use(uid, 100, status="failed", lat=20000)
        await self._use(uid, 200, lat=20000)
        s = await insights.user_summary(uid, 30, self.NOW)
        tip_text = " ".join(insights.tips(s))
        self.assertIn("failed", tip_text)
        self.assertLessEqual(len(insights.tips(s)), 3)

    async def test_owner_summary_funnel_and_latency(self):
        now = 1_600_000_000  # separate window so other tests do not interfere
        for uid in (8001, 8002, 8003):
            await insights.record_event(uid, "setup_started", now - 1000)
        for uid in (8001, 8002):
            await insights.record_event(uid, "setup_completed", now - 900)
        await self._use(8001, 100, lat=1000, now=now)
        await self._use(8001, 100 + self.DAY, lat=3000, now=now)  # 8001 returns on another day
        await self._use(8002, 100, lat=5000, now=now)
        await self._use(8002, 100, status="failed", lat=100, now=now)
        s = await insights.owner_summary(7, now)
        self.assertEqual(s["funnel"], {"setup_started": 3, "setup_completed": 2, "chatted": 2, "returned": 1})
        self.assertEqual(s["requests"], 4)
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["error_rate"], 25.0)
        self.assertEqual(s["active_users"], 2)
        self.assertEqual(s["p50_ms"], 3000)
        self.assertEqual(s["by_provider"][0]["failed"], 1)

    def test_memory_reading_does_not_crash(self):
        m = insights.memory_mb()
        self.assertTrue(m is None or m > 0)


class DbTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def test_history_isolated_between_users(self):
        await history.add(1, "ch:1", "user", "alice secret")
        await history.add(2, "ch:1", "user", "bob message")
        a = await history.recent(1, "ch:1", 10)
        b = await history.recent(2, "ch:1", 10)
        self.assertEqual([m["content"] for m in a], ["alice secret"])
        self.assertEqual([m["content"] for m in b], ["bob message"])

    async def test_history_limit_order_and_user_first(self):
        for i in range(6):
            await history.add(5, "ch:9", "user" if i % 2 == 0 else "assistant", f"m{i}")
        got = await history.recent(5, "ch:9", 3)  # last 3 = assistant, user, assistant -> leading assistant dropped
        self.assertEqual(got[0]["role"], "user")
        self.assertEqual(got[-1]["content"], "m5")

    async def test_pop_and_clear(self):
        await history.add(7, "s", "user", "q")
        await history.add(7, "s", "assistant", "a")
        await history.pop_last(7, "s", "assistant")
        self.assertEqual(len(await history.recent(7, "s", 10)), 1)
        await history.clear(7, "s")
        self.assertEqual(await history.recent(7, "s", 10), [])

    async def test_key_row_stores_only_ciphertext(self):
        ct, nonce = vault.encrypt("sk-plain-text-key-1", 42, "openai")
        await db.execute(
            "INSERT INTO user_keys(user_id, provider, ciphertext, nonce, key_version, created_at) VALUES(?,?,?,?,?,?)",
            (42, "openai", ct, nonce, 1, 0),
        )
        with open(config.DB_PATH, "rb") as f:
            raw = f.read()
        wal = config.DB_PATH + "-wal"
        if os.path.exists(wal):
            with open(wal, "rb") as f:
                raw += f.read()
        self.assertNotIn(b"sk-plain-text-key-1", raw)

    async def test_daily_limit(self):
        for _ in range(3):
            await db.execute(
                "INSERT INTO usage(user_id, provider, model, status, created_at) VALUES(99,'openai','m','success',strftime('%s','now'))"
            )
        self.assertIn("Daily request limit", await limits.check(99))
        self.assertIsNone(await limits.check(100))


class StreamWiringTests(unittest.IsolatedAsyncioTestCase):
    """stream_to_discord() connected to the splitter (guide Part 12, feature A2)."""

    class FakeMsg:
        def __init__(self, content=None):
            self.content = content
            self.view = None

        async def edit(self, content=None, view=None, **kw):
            if content is not None:
                self.content = content
            if view is not None:
                self.view = view
            return self

    async def _stream(self, text, chunk=40, footer="\n-# openai/test"):
        from bot import chat as chat_mod
        msgs = [self.FakeMsg("Thinking...")]

        async def send(content, **kw):
            m = self.FakeMsg(content)
            msgs.append(m)
            return m

        async def agen():
            for i in range(0, len(text), chunk):
                yield "delta", text[i:i + chunk]
            yield "usage", (11, 22)

        out, usage, cur = await chat_mod.stream_to_discord(msgs[0], send, agen(), footer, None)
        return out, usage, msgs, cur, footer

    @staticmethod
    def _fences(content: str) -> int:
        return sum(1 for line in content.splitlines() if line.strip().startswith("```"))

    async def test_long_code_answer_is_split_with_balanced_fences(self):
        code = "\n".join(f"    value_{i} = {i} * 2" for i in range(150))
        text = "Intro text\n```python\n" + code + "\n```\nOutro text"
        out, usage, msgs, cur, footer = await self._stream(text)

        self.assertEqual(out, text)                       # nothing lost from the stream
        self.assertEqual(usage, (11, 22))
        self.assertGreater(len(msgs), 1)                  # it really split
        self.assertIs(cur, msgs[-1])                      # last message carries the answer
        for m in msgs:
            self.assertEqual(self._fences(m.content) % 2, 0, m.content[:120])
            self.assertLessEqual(len(m.content), 2000)    # Discord's cap
        joined = "".join(m.content for m in msgs)
        self.assertIn("value_149 = 149 * 2", joined)      # the code survived, in order
        self.assertLess(joined.index("value_0 = 0 * 2"), joined.index("value_149 = 149 * 2"))
        self.assertTrue(msgs[-1].content.endswith(footer))

    async def test_short_answer_stays_one_message(self):
        text = "Just a short reply."
        out, usage, msgs, cur, footer = await self._stream(text)
        self.assertEqual(out, text)
        self.assertEqual(usage, (11, 22))
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0].content, text + footer)


class ModelCatalogTests(unittest.IsolatedAsyncioTestCase):
    """A4: /model autocomplete catalog."""

    async def test_search_filters_case_insensitive(self):
        names = models.search("openai", "GPT-4O")
        self.assertIn("gpt-4o", names)
        self.assertTrue(all("gpt-4o" in n.lower() for n in names))

    def test_favorites_come_first(self):
        names = models.search("openai", "", ["my-favorite-model"])
        self.assertEqual(names[0], "my-favorite-model")

    def test_dedupe_and_limit(self):
        names = models.search("groq", "", ["llama-3.3-70b-versatile"], limit=3)
        self.assertEqual(names, list(dict.fromkeys(names)))
        self.assertLessEqual(len(names), 3)
        self.assertEqual(names[0], "llama-3.3-70b-versatile")  # favorite not duplicated

    def test_unknown_provider_returns_only_extra(self):
        self.assertEqual(models.search("nope-provider", "", ["x-model"]), ["x-model"])

    def test_every_listed_provider_has_a_catalog(self):
        from core import gateway
        for p in gateway.PROVIDERS:
            self.assertTrue(models.catalog(p), f"no catalog for {p}")

    async def test_favorites_read_from_db(self):
        await db.init()
        try:
            await db.execute(
                "INSERT INTO favorite_models(user_id, provider, model) VALUES(?,?,?)",
                (881, "openai", "gpt-4o-mini"),
            )
            favs = await models.favorites(881, "openai")
            self.assertEqual(favs, ["gpt-4o-mini"])
            self.assertEqual(await models.favorites(881, "groq"), [])
        finally:
            db.close()


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    """F4: monthly token budget warns at 80%, stops at 100%."""

    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def _set_budget(self, uid: int, budget: int) -> None:
        await db.execute(
            "INSERT INTO users(user_id, monthly_token_budget, created_at) VALUES(?,?,0) "
            "ON CONFLICT(user_id) DO UPDATE SET monthly_token_budget=excluded.monthly_token_budget",
            (uid, budget),
        )

    async def _spend(self, uid: int, tokens: int, created_at: int | None = None) -> None:
        await db.execute(
            "INSERT INTO usage(user_id, provider, model, input_tokens, output_tokens, status, created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (uid, "openai", "m", tokens, 0, "success", created_at or int(time.time())),
        )

    async def test_no_budget_means_no_warning(self):
        self.assertIsNone(await limits.warning(501))
        blocked, warn = await limits.budget_state(501)
        self.assertIsNone(blocked)
        self.assertIsNone(warn)

    async def test_warns_at_80_and_stops_at_100(self):
        uid = 502
        await self._set_budget(uid, 1000)
        await self._spend(uid, 850)
        blocked, warn = await limits.budget_state(uid)
        self.assertIsNone(blocked)
        self.assertIn("850", warn)
        self.assertIn("1,000", warn)
        await self._spend(uid, 150)  # now exactly 1000
        blocked, warn = await limits.budget_state(uid)
        self.assertIn("budget reached", blocked)
        self.assertIsNone(warn)

    async def test_month_tokens_counts_only_this_month(self):
        uid = 503
        await self._spend(uid, 999, created_at=limits.month_start() - 10)
        await self._spend(uid, 10)
        self.assertEqual(await limits.month_tokens(uid), 10)

    async def test_check_blocks_on_budget(self):
        uid = 504
        await self._set_budget(uid, 100)
        await self._spend(uid, 150)
        self.assertIn("budget reached", await limits.check(uid))


class ExportTests(unittest.IsolatedAsyncioTestCase):
    """A6: /export Markdown file."""

    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def test_export_formats_both_roles(self):
        await history.add(601, "ch:7", "user", "Hello there")
        await history.add(601, "ch:7", "assistant", "Hi!")
        text = await history.export_markdown(601, "ch:7")
        self.assertIn("**You:**", text)
        self.assertIn("**AI:**", text)
        self.assertIn("Hello there", text)
        self.assertIn("Hi!", text)
        self.assertLess(text.index("Hello there"), text.index("Hi!"))  # oldest first

    async def test_export_empty_scope(self):
        self.assertEqual(await history.export_markdown(602, "ch:nothing"), "")


class RetentionTests(unittest.IsolatedAsyncioTestCase):
    """F2: /retention and the daily purge."""

    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def _msg(self, uid: int, content: str, created_at: int) -> None:
        await db.execute(
            "INSERT INTO messages(user_id, scope, role, content, created_at) VALUES(?,?,?,?,?)",
            (uid, "ch:ret", "user", content, created_at),
        )

    async def test_purge_expired_respects_retention(self):
        now = int(time.time())
        await db.execute(
            "INSERT INTO users(user_id, retention_days, created_at) VALUES(701,7,0) "
            "ON CONFLICT(user_id) DO UPDATE SET retention_days=7"
        )
        await db.execute(
            "INSERT INTO users(user_id, retention_days, created_at) VALUES(702,0,0) "
            "ON CONFLICT(user_id) DO UPDATE SET retention_days=0"
        )
        old, fresh = now - 10 * 86400, now - 60
        for uid in (701, 702, 703):  # 703 has no users row at all
            await self._msg(uid, f"old-{uid}", old)
            await self._msg(uid, f"fresh-{uid}", fresh)
        removed = await history.purge_expired(now)
        self.assertEqual(removed, 1)  # only user 701's old message
        rows = await db.fetchall(
            "SELECT user_id, content FROM messages WHERE scope='ch:ret' AND content LIKE 'old-%' "
            "ORDER BY user_id"
        )
        self.assertEqual([r["user_id"] for r in rows], [702, 703])

    async def test_purge_user_now_and_forever(self):
        now = int(time.time())
        uid = 704
        await db.execute(
            "INSERT INTO users(user_id, retention_days, created_at) VALUES(?,7,0) "
            "ON CONFLICT(user_id) DO UPDATE SET retention_days=7",
            (uid,),
        )
        await self._msg(uid, "old", now - 30 * 86400)
        await self._msg(uid, "fresh", now - 60)
        self.assertEqual(await history.purge_user(uid, now), 1)
        self.assertEqual(len(await db.fetchall(
            "SELECT 1 FROM messages WHERE user_id=? AND scope='ch:ret'", (uid,))), 1)
        # forever: nothing is deleted
        await db.execute("UPDATE users SET retention_days=0 WHERE user_id=?", (uid,))
        await self._msg(uid, "ancient", now - 400 * 86400)
        self.assertEqual(await history.purge_user(uid, now), 0)


class RatingTests(unittest.IsolatedAsyncioTestCase):
    """A7: rating buttons record against the model that wrote the message."""

    async def asyncSetUp(self):
        await db.init()

    async def asyncTearDown(self):
        db.close()

    async def test_rate_and_rerate_latest_wins(self):
        from bot import chat as chat_mod
        await chat_mod.record_answer_meta(900001, 801, "openai", "gpt-4o-mini")
        got = await chat_mod.record_rating(801, 900001, 1)
        self.assertEqual(got, ("openai", "gpt-4o-mini"))
        await chat_mod.record_rating(801, 900001, -1)
        rows = await db.fetchall("SELECT rating FROM ratings WHERE user_id=801")
        self.assertEqual([r["rating"] for r in rows], [-1])

    async def test_rate_unknown_message_is_none(self):
        from bot import chat as chat_mod
        self.assertIsNone(await chat_mod.record_rating(802, 999999, 1))


class StreamStopTests(unittest.IsolatedAsyncioTestCase):
    """A9: the Stop button keeps the partial text and closes the HTTP stream."""

    class FakeMsg:
        def __init__(self, content=None):
            self.content = content
            self.view = None

        async def edit(self, content=None, view=None, **kw):
            if content is not None:
                self.content = content
            if view is not None:
                self.view = view
            return self

    async def test_stop_keeps_partial_and_closes_stream(self):
        from bot import chat as chat_mod
        stop = asyncio.Event()
        closed = {"done": False}

        async def agen():
            try:
                yield "delta", "First part. "
                stop.set()
                yield "delta", "never shown"
                yield "usage", (1, 2)
            finally:
                closed["done"] = True

        sent = []

        async def send(content, **kw):
            m = self.FakeMsg(content)
            sent.append(m)
            return m

        first = self.FakeMsg("Thinking...")
        out, usage, cur = await chat_mod.stream_to_discord(first, send, agen(), "\n-# f", None, stop)
        self.assertEqual(out, "First part. ")          # partial text kept for history
        self.assertIsNone(usage)                       # stream cut before usage arrived
        self.assertTrue(closed["done"])                # the HTTP request was closed
        self.assertIn("*(stopped)*", cur.content)
        self.assertIn("First part.", cur.content)

    async def test_no_stop_marker_when_not_stopped(self):
        from bot import chat as chat_mod

        async def agen():
            yield "delta", "All done."
            yield "usage", (11, 22)

        async def send(content, **kw):
            return self.FakeMsg(content)

        out, usage, cur = await chat_mod.stream_to_discord(
            self.FakeMsg("Thinking..."), send, agen(), "\n-# f", None, asyncio.Event()
        )
        self.assertEqual(out, "All done.")
        self.assertEqual(usage, (11, 22))
        self.assertNotIn("*(stopped)*", cur.content)
        self.assertTrue(cur.content.endswith("\n-# f"))


if __name__ == "__main__":
    unittest.main()
