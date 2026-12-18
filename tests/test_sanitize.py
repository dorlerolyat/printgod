import unittest
from printgod.sanitize import sanitize_html


class TestSanitize(unittest.TestCase):
    def test_strips_scripts_and_events(self):
        raw = '<div onclick="alert(1)"><script>evil()</script><p>Hello</p><img src="javascript:alert(2)" onerror="x()"><iframe src="https://x"></iframe></div>'
        out = sanitize_html(raw)
        self.assertIn("Hello", out)
        self.assertNotIn("<script", out)
        self.assertNotIn("onclick", out)
        self.assertNotIn("onerror", out)
        self.assertNotIn("javascript:", out)
        self.assertNotIn("<iframe", out)
        self.assertNotIn("<img", out)

    def test_preserves_recipe_markup_and_data_images(self):
        raw = '<section class="pg-ingredients"><h2>Ingredients</h2><ul><li><label><input type="checkbox"> 2 eggs</label></li></ul><img src="data:image/png;base64,AAAA" alt="pic"><a href="https://example.com">link</a></section>'
        out = sanitize_html(raw)
        self.assertIn("pg-ingredients", out)
        self.assertIn('type="checkbox"', out)
        self.assertIn("data:image/png;base64,AAAA", out)
        self.assertIn("https://example.com", out)

    def test_drops_non_checkbox_inputs_and_unsafe_styles(self):
        raw = '<input type="text" value="x"><p style="color: red; background: url(https://track)">ok</p>'
        out = sanitize_html(raw)
        self.assertNotIn("<input", out)
        self.assertNotIn("url(", out)
        self.assertIn("ok", out)


if __name__ == "__main__":
    unittest.main()
