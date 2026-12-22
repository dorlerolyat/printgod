import unittest
import numpy as np
from PIL import Image, ImageDraw
from printgod.scroll import ScrollStitcher, match_scroll_delta


def _make_long_page(width: int = 360, body_h: int = 1600) -> Image.Image:
    """Create a synthetic textured document image with distinct rows."""
    rng = np.random.default_rng(42)
    arr = np.full((body_h, width, 3), 248, dtype=np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    for y in range(20, body_h - 30, 38):
        # Distinct colored bar + varied line lengths so every band is unique
        c = tuple(int(v) for v in rng.integers(30, 200, size=3))
        bar_w = int(rng.integers(90, width - 30))
        draw.rectangle([20, y, 20 + bar_w, y + 18], fill=c)
        draw.rectangle([20, y + 22, 20 + (bar_w // 2), y + 28], fill=(60, 60, 70))
    return img


def _slice_with_sticky(
    page: Image.Image,
    offset_y: int,
    view_h: int = 500,
    sticky_top: int = 50,
    sticky_bot: int = 40,
) -> Image.Image:
    w = page.width
    body_view = view_h - sticky_top - sticky_bot
    crop = page.crop((0, offset_y, w, offset_y + body_view))
    frame = Image.new("RGB", (w, view_h), (255, 255, 255))
    draw = ImageDraw.Draw(frame)
    # Fixed sticky header
    draw.rectangle([0, 0, w, sticky_top], fill=(24, 30, 44))
    draw.rectangle([16, 14, 140, 34], fill=(122, 162, 247))
    # Scrollable middle
    frame.paste(crop, (0, sticky_top))
    # Fixed sticky footer
    draw.rectangle([0, view_h - sticky_bot, w, view_h], fill=(32, 36, 48))
    return frame


class TestScrollStitcher(unittest.TestCase):
    def test_stitches_multiple_frames_with_sticky_bars(self):
        page = _make_long_page()
        offsets = [0, 220, 470, 710]
        stitcher = ScrollStitcher()

        for i, off in enumerate(offsets):
            f = _slice_with_sticky(page, off, view_h=500, sticky_top=50, sticky_bot=40)
            res = stitcher.add_frame(f)
            self.assertTrue(res["ok"], f"Frame {i} failed: {res}")

        self.assertEqual(stitcher.frame_count, 4)
        out = stitcher.build_image()
        self.assertIsNotNone(out)
        # Expected height = view_h (500) + total scroll (710) = 1210
        self.assertLessEqual(abs(out.height - 1210), 4)
        self.assertEqual(out.width, 360)

        # Undo pops the last frame cleanly
        self.assertTrue(stitcher.undo_last())
        self.assertEqual(stitcher.frame_count, 3)
        out2 = stitcher.build_image()
        self.assertLessEqual(abs(out2.height - (500 + 470)), 4)

    def test_rejects_unchanged_and_overscroll(self):
        page = _make_long_page()
        f0 = _slice_with_sticky(page, 0)
        f_same = _slice_with_sticky(page, 0)
        f_far = _slice_with_sticky(page, 900)  # zero overlap with f0 (body_view=410)

        self.assertEqual(match_scroll_delta(np.asarray(f0), np.asarray(f_same)).status, "unchanged")
        self.assertEqual(match_scroll_delta(np.asarray(f0), np.asarray(f_far)).status, "no_overlap")


if __name__ == "__main__":
    unittest.main()
