"""`/localai` isolated local SmolLM2 command: lazy, single-instance, fail-safe."""

import asyncio
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from bot import localai_cog
from bot.localai_cog import LocalAiCog


class FakeLlama:
    instances = 0
    fail_generate = False
    reply_text = "Hello from local SmolLM2."

    def __init__(self, model_path=None, **kwargs):
        type(self).instances += 1
        self.model_path = model_path
        self.kwargs = kwargs
        self.calls = 0

    def create_chat_completion(self, messages=None, **kwargs):
        self.calls += 1
        if type(self).fail_generate:
            raise RuntimeError("boom")
        return {
            "choices": [{"message": {"content": self.reply_text}}],
            "usage": {"completion_tokens": 7},
        }


def make_interaction():
    pending = SimpleNamespace(edit=AsyncMock())
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock(return_value=pending)),
    )
    return interaction, pending


class LocalAiTests(unittest.TestCase):
    def setUp(self):
        localai_cog._llm = None
        localai_cog._load_error = None
        localai_cog._infer_lock = threading.Lock()
        FakeLlama.instances = 0
        FakeLlama.fail_generate = False
        FakeLlama.reply_text = "Hello from local SmolLM2."
        self._tmpdir = tempfile.TemporaryDirectory()
        self.model_file = str(Path(self._tmpdir.name) / "model.gguf")
        Path(self.model_file).write_bytes(b"GGUF-fake-for-tests")
        env = patch.dict(
            os.environ, {"LOCALAI_MODEL_PATH": self.model_file}, clear=False
        )
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self._tmpdir.cleanup)
        self.cog = object.__new__(LocalAiCog)

    def run_cmd(self, prompt="Say hello"):
        interaction, pending = make_interaction()
        asyncio.run(LocalAiCog.localai_cmd.callback(self.cog, interaction, prompt))
        return interaction, pending

    def test_command_registered(self):
        cmd = LocalAiCog.localai_cmd
        self.assertEqual(cmd.name, "localai")
        self.assertIn("local", cmd.description.lower())

    def test_lazy_no_model_at_import_or_cog_init(self):
        self.assertIsNone(localai_cog._llm)
        self.assertEqual(FakeLlama.instances, 0)

    def test_missing_model_reports_unavailable_without_import(self):
        os.environ["LOCALAI_MODEL_PATH"] = "/nonexistent/model.gguf"
        with patch.object(localai_cog, "_import_llama_cpp") as imp:
            _, pending = self.run_cmd()
        imp.assert_not_called()
        content = pending.edit.await_args.kwargs["content"]
        self.assertIn("not found", content.lower())
        self.assertIsNone(localai_cog._llm)

    def test_missing_runtime_cached_failure(self):
        calls = []

        def boom():
            calls.append(1)
            raise ImportError("No module named llama_cpp")

        with patch.object(localai_cog, "_import_llama_cpp", side_effect=boom):
            _, pending1 = self.run_cmd()
            _, pending2 = self.run_cmd()
        self.assertEqual(len(calls), 1)  # cached, not retried every call
        for pending in (pending1, pending2):
            self.assertIn(
                "not available", pending.edit.await_args.kwargs["content"].lower()
            )

    def test_success_single_instance_reused_and_labeled(self):
        with patch.object(localai_cog, "_import_llama_cpp", return_value=FakeLlama):
            _, p1 = self.run_cmd("Say hello")
            _, p2 = self.run_cmd("Say hello again")
        self.assertEqual(FakeLlama.instances, 1)
        for pending in (p1, p2):
            content = pending.edit.await_args.kwargs["content"]
            self.assertIn("Local SmolLM2", content)
            self.assertIn("Hello from local SmolLM2.", content)
            self.assertLessEqual(len(content), 2000)
        # generation config guards
        self.assertEqual(FakeLlama.instances, 1)
        llm = localai_cog._llm
        self.assertEqual(llm.kwargs["n_ctx"], 512)
        self.assertEqual(llm.kwargs["n_threads"], 1)
        self.assertEqual(llm.kwargs["n_gpu_layers"], 0)

    def test_busy_rejection(self):
        with patch.object(localai_cog, "_import_llama_cpp", return_value=FakeLlama):
            localai_cog._infer_lock.acquire()
            try:
                _, pending = self.run_cmd("Say hello")
            finally:
                localai_cog._infer_lock.release()
        content = pending.edit.await_args.kwargs["content"]
        self.assertIn("already generating", content.lower())
        self.assertEqual(FakeLlama.instances, 0)

    def test_generation_error_contained_and_lock_released(self):
        FakeLlama.fail_generate = True
        with patch.object(localai_cog, "_import_llama_cpp", return_value=FakeLlama):
            _, pending = self.run_cmd()
            self.assertIn(
                "hit an error", pending.edit.await_args.kwargs["content"].lower()
            )
            self.assertTrue(localai_cog._infer_lock.acquire(blocking=False))
            localai_cog._infer_lock.release()
            FakeLlama.fail_generate = False
            _, pending2 = self.run_cmd()
            self.assertIn("Local SmolLM2", pending2.edit.await_args.kwargs["content"])

    def test_empty_and_overlong_prompts(self):
        with patch.object(localai_cog, "_import_llama_cpp", return_value=FakeLlama):
            interaction, _ = make_interaction()
            asyncio.run(LocalAiCog.localai_cmd.callback(self.cog, interaction, "   "))
            sent = interaction.followup.send.await_args.args[0]
            self.assertIn("something to respond", sent.lower())
            _, pending = self.run_cmd("x" * 1500)
            # overlong is rejected before the pending message is edited
            pending.edit.assert_not_awaited()
        self.assertEqual(FakeLlama.instances, 0)

    def test_output_truncated_to_discord_limit(self):
        FakeLlama.reply_text = "y" * 5000
        with patch.object(localai_cog, "_import_llama_cpp", return_value=FakeLlama):
            _, pending = self.run_cmd("Say lots")
        content = pending.edit.await_args.kwargs["content"]
        self.assertLessEqual(len(content), 2000)
        self.assertTrue(content.startswith("🤖"))

    def test_setup_respects_disabled_env(self):
        bot = SimpleNamespace(add_cog=AsyncMock())
        with patch.dict(os.environ, {"LOCALAI_DISABLED": "1"}, clear=False):
            asyncio.run(localai_cog.setup(bot))
        bot.add_cog.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
