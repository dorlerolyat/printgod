import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bs4 import BeautifulSoup

from printgod.capture import absolutize_urls, drop_clutter
from printgod.settings import load_settings, save_settings, settings_path
from printgod.theme import load_theme


class TestSettings(unittest.TestCase):
    def test_deep_merge_and_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": d}):
            self.assertEqual(load_settings(), {})
            save_settings({"ai": {"models": {"claude": "opus"}}})
            save_settings({"ai": {"models": {"codex": "gpt"}}, "printer": "HP"})
            self.assertEqual(
                load_settings(),
                {"ai": {"models": {"claude": "opus", "codex": "gpt"}}, "printer": "HP"},
            )
            settings_path().write_text("not json")
            self.assertEqual(load_settings(), {})


class TestTheme(unittest.TestCase):
    def test_reads_state_dir_and_prefers_accent(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"XDG_STATE_HOME": d}):
            path = Path(d) / "omarchy/current/theme/colors.toml"
            path.parent.mkdir(parents=True)
            path.write_text('background = "#ffffff"\nforeground = "#000000"\naccent = "#112233"\ncolor4 = "#445566"\n')
            theme = load_theme()
        self.assertEqual(theme["bg"], "#ffffff")
        self.assertEqual(theme["accent"], "#112233")
        self.assertEqual(theme["surface2"], "#e6e6e6")  # follows a light theme
        self.assertEqual(theme["accent_fg"], "#ffffff")


class TestUrls(unittest.TestCase):
    def test_relative_and_lazy_images(self):
        soup = BeautifulSoup(
            '<img src="/a.png"><img src="data:image/gif;base64,R0" data-src="b.png"><a href="/x">x</a>', "lxml"
        )
        absolutize_urls(soup, "https://e.com/p/q")
        self.assertEqual([i["src"] for i in soup.find_all("img")], ["https://e.com/a.png", "https://e.com/p/b.png"])
        self.assertEqual(soup.a["href"], "https://e.com/x")

    def test_drop_clutter_handles_nesting_and_keeps_page_wrapper(self):
        soup = BeautifulSoup(
            '<body class="has-sidebar"><p>Keep</p><div class="share"><p class="social"><b>Drop</b></p></div></body>', "lxml"
        )
        drop_clutter(soup)
        self.assertEqual(soup.get_text(), "Keep")


if __name__ == "__main__":
    unittest.main()
