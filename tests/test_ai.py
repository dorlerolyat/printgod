import unittest
from printgod.ai import build_command, parse_ai_response


class TestAi(unittest.TestCase):
    def test_build_command(self):
        c_cmd, c_stdin = build_command("claude", prompt="hi")
        self.assertEqual(c_cmd, ["claude", "-p", "hi", "--output-format", "text"])
        self.assertFalse(c_stdin)

        g_cmd, g_stdin = build_command("gemini", prompt="hi")
        self.assertEqual(g_cmd[0], "gemini")
        self.assertIn("--print=hi", g_cmd)
        self.assertFalse(g_stdin)

        x_cmd, x_stdin = build_command("codex")
        self.assertEqual(x_cmd[:2], ["codex", "exec"])
        self.assertTrue(x_stdin)

        o_cmd, o_stdin = build_command("ollama", "qwen2.5:7b")
        self.assertEqual(o_cmd, ["ollama", "run", "qwen2.5:7b"])
        self.assertTrue(o_stdin)

        with self.assertRaises(ValueError):
            build_command("unknown")

    def test_parse_ai_response_sanitizes(self):
        raw = '```json\n{"title": "Tacos", "html": "<h1>Tacos</h1><script>bad()</script>", "suggested_preset": "recipe", "suggested_columns": 2}\n```'
        res = parse_ai_response(raw)
        self.assertEqual(res["title"], "Tacos")
        self.assertEqual(res["suggested_preset"], "recipe")
        self.assertEqual(res["suggested_columns"], 2)
        self.assertIn("<h1>Tacos</h1>", res["html"])
        self.assertNotIn("<script", res["html"])


if __name__ == "__main__":
    unittest.main()
