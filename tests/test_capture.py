import unittest
from bs4 import BeautifulSoup
from PIL import Image, ImageDraw
from printgod.capture import (
    auto_trim,
    extract_recipe_from_soup,
    invert_dark_mode,
    parse_page_spec,
    whiteboard_clean,
)

SAMPLE_RECIPE_HTML = """
<html><head>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Recipe",
      "name": "Quick Garlic Pasta",
      "prepTime": "PT5M",
      "cookTime": "PT15M",
      "recipeYield": ["4 servings"],
      "recipeIngredient": ["1 lb spaghetti", "4 cloves garlic", "3 tbsp olive oil"],
      "recipeInstructions": [
        {"@type": "HowToStep", "text": "Boil salted water and cook pasta."},
        {"@type": "HowToStep", "text": "Saute sliced garlic in olive oil."}
      ]
    }
  ]
}
</script>
</head><body></body></html>
"""


class TestCapture(unittest.TestCase):
    def test_extract_recipe_jsonld(self):
        soup = BeautifulSoup(SAMPLE_RECIPE_HTML, "lxml")
        res = extract_recipe_from_soup(soup)
        self.assertIsNotNone(res)
        title, html_out = res
        self.assertEqual(title, "Quick Garlic Pasta")
        self.assertIn("5 min", html_out)
        self.assertIn("15 min", html_out)
        self.assertIn("1 lb spaghetti", html_out)
        self.assertIn("Boil salted water", html_out)

    def test_parse_page_spec(self):
        self.assertEqual(parse_page_spec("all", 4), [0, 1, 2, 3])
        self.assertEqual(parse_page_spec("1, 3-4", 5), [0, 2, 3])
        self.assertEqual(parse_page_spec("99", 2), [0])

    def test_image_transforms(self):
        img = Image.new("RGB", (100, 100), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([30, 30, 60, 60], fill=(10, 10, 10))
        trimmed = auto_trim(img)
        self.assertLess(trimmed.width, 60)
        self.assertLess(trimmed.height, 60)

        dark = Image.new("RGB", (20, 20), (15, 15, 15))
        inv = invert_dark_mode(dark)
        self.assertEqual(inv.getpixel((0, 0)), (240, 240, 240))

        wb = whiteboard_clean(Image.new("RGB", (20, 20), (240, 240, 240)))
        self.assertEqual(wb.getpixel((0, 0)), (255, 255, 255))


if __name__ == "__main__":
    unittest.main()
