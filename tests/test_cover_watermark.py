"""Unit tests for src/utils/cover_watermark.py."""

from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.utils.cover_watermark import (
    CORNER_POSITIONS,
    WATERMARK_STYLES,
    apply_cover_watermark,
)


def _sample_cover_bytes() -> bytes:
    img = Image.new("RGB", (400, 600), (80, 110, 140))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


class TestCoverWatermark(unittest.TestCase):
    def test_all_styles_and_corners_produce_valid_images(self) -> None:
        raw = _sample_cover_bytes()
        for style in WATERMARK_STYLES:
            for pos in CORNER_POSITIONS:
                if pos == "none":
                    continue
                out = apply_cover_watermark(raw, style=style, position=pos)
                self.assertNotEqual(out, raw)
                decoded = Image.open(io.BytesIO(out))
                self.assertEqual(decoded.size, (400, 600))

    def test_none_returns_original_bytes(self) -> None:
        raw = _sample_cover_bytes()
        self.assertEqual(apply_cover_watermark(raw, style="none"), raw)
        self.assertEqual(apply_cover_watermark(raw, position="none"), raw)


if __name__ == "__main__":
    unittest.main()
