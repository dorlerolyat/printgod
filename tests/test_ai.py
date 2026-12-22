import json
import unittest
from unittest import mock

from printgod import ai
from printgod.ai import (
    build_command,
    parse_agy_models,
    parse_ai_response,
    parse_cli_output,
    pick_effort,
    restore_images,
    run_ai_zhuzh,
    stash_images,
)


class TestCommands(unittest.TestCase):
    """Model and effort must always be explicit, and tools always off."""

    def test_claude(self):
        argv, stdin = build_command("claude", "sonnet", "medium", "doc")
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(argv[argv.index("--effort") + 1], "medium")
        self.assertIn("--tools=", argv)
        self.assertIn("--safe-mode", argv)
        self.assertEqual(stdin, "doc")

    def test_codex(self):
        argv, stdin = build_command("codex", "gpt-x", "high", "doc")
        self.assertEqual(argv[argv.index("-m") + 1], "gpt-x")
        self.assertIn('model_reasoning_effort="high"', argv)
        self.assertIn("--skip-git-repo-check", argv)
        self.assertIn("shell_tool", argv)
        self.assertTrue(stdin.endswith("doc"))

    def test_gemini(self):
        argv, stdin = build_command("gemini", "gemini-x", "low", "doc")
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-x-low")
        lockdown = json.loads(argv[argv.index("--settings") + 1])
        self.assertEqual(lockdown["toolPermission"], "strict")
        self.assertIn("command(*)", lockdown["permissions"]["deny"])
        self.assertIsNone(stdin)
        argv, _ = build_command("gemini", "gemini-x", "", "doc")
        self.assertEqual(argv[argv.index("--model") + 1], "gemini-x")

    def test_unknown(self):
        with self.assertRaises(ValueError):
            build_command("unknown", "m", "", "doc")


class TestModels(unittest.TestCase):
    def test_parse_agy_models_groups_efforts(self):
        out = "Fetching...\ngemini-a-high\tGemini A (High)\ngemini-a-low\tGemini A (Low)\norch\tOrchestrator (Carbon)\n"
        models = parse_agy_models(out)
        self.assertEqual(models[0], {"id": "gemini-a", "label": "Gemini A", "efforts": ["low", "high"]})
        self.assertEqual(models[1], {"id": "orch", "label": "Orchestrator (Carbon)", "efforts": []})

    def test_pick_effort(self):
        self.assertEqual(pick_effort(["low", "medium", "high"], "high"), "high")
        self.assertEqual(pick_effort(["low", "medium", "high"], "gone"), "medium")
        self.assertEqual(pick_effort(["off", "on"], ""), "off")
        self.assertEqual(pick_effort([], "high"), "")


class TestCliOutput(unittest.TestCase):
    def test_claude_reports_main_model(self):
        raw = json.dumps({"result": "x", "modelUsage": {"helper": {"outputTokens": 2}, "main-1": {"outputTokens": 90}}})
        self.assertEqual(parse_cli_output("claude", raw), ("x", "main-1"))

    def test_errors_surface(self):
        with self.assertRaisesRegex(RuntimeError, "out of credits"):
            parse_cli_output("claude", json.dumps({"is_error": True, "result": "out of credits"}))
        nested = json.dumps({"error": {"message": "bad effort"}})
        with self.assertRaisesRegex(RuntimeError, "bad effort"):
            parse_cli_output("codex", json.dumps({"type": "turn.failed", "error": {"message": nested}}))

    def test_codex_answer(self):
        raw = json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "hi"}})
        self.assertEqual(parse_cli_output("codex", raw)[0], "hi")


class TestResponse(unittest.TestCase):
    def test_sanitizes(self):
        raw = '```json\n{"title": "Tacos", "html": "<h1>Tacos</h1><script>bad()</script>", "suggested_preset": "recipe", "suggested_columns": 2}\n```'
        res = parse_ai_response(raw)
        self.assertEqual(res["title"], "Tacos")
        self.assertEqual(res["suggested_preset"], "recipe")
        self.assertEqual(res["suggested_columns"], 2)
        self.assertIn("<h1>Tacos</h1>", res["html"])
        self.assertNotIn("<script", res["html"])

    def test_garbage_never_replaces_the_document(self):
        for raw in ('{"title": "x", "html": "<h1>cut off', "Sorry, I cannot help with that.", ""):
            with self.assertRaises(ValueError):
                parse_ai_response(raw)

    def test_images_round_trip_and_are_never_lost(self):
        a, b = "data:image/png;base64,AAAA", "data:image/png;base64,BBBB"
        slim, images = stash_images(f'<img src="{a}"><img src="{b}">')
        self.assertNotIn("base64", slim)
        self.assertEqual(restore_images(slim, images), f'<img src="{a}"><img src="{b}">')
        self.assertIn(b, restore_images('<img src="https://printgod.invalid/img-1">', images))

    def test_long_document_is_refused_not_truncated(self):
        with mock.patch.object(ai.shutil, "which", return_value="/bin/true"):
            res = run_ai_zhuzh("claude", "compact", "", "x" * (ai.MAX_CONTENT_CHARS + 1))
        self.assertFalse(res["ok"])
        self.assertIn("too long", res["error"])


if __name__ == "__main__":
    unittest.main()
