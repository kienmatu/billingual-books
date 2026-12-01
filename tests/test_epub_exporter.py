"""Unit tests for src/exporters/epub_exporter.py."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.exporters.epub_exporter import export_epub


class TestEpubExporter(unittest.TestCase):
    def test_export_bilingual_epub_with_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            book_dir = Path(tmp) / "sample-book"
            (book_dir / "en").mkdir(parents=True)
            (book_dir / "vi").mkdir(parents=True)
            (book_dir / "assets").mkdir(parents=True)
            (book_dir / "meta.json").write_text(
                json.dumps({"title": "Sample Book", "author": "Author"}),
                encoding="utf-8",
            )
            buf = io.BytesIO()
            Image.new("RGB", (300, 450), (40, 80, 120)).save(buf, format="PNG")
            orig_cover = buf.getvalue()
            (book_dir / "assets" / "cover.png").write_bytes(orig_cover)
            (book_dir / "en" / "01-one.md").write_text(
                "# 1. One\n\n> *Poem*\n\n![Cover](../assets/cover.png)\n\nHello *world*.",
                encoding="utf-8",
            )
            (book_dir / "vi" / "01-one.md").write_text(
                "# 1. Một\n\n> *Thơ*\n\n![Bìa](../assets/cover.png)\n\nXin chào *thế giới*.",
                encoding="utf-8",
            )

            out_epub = book_dir / "bilingual" / "preview.epub"
            export_epub(book_dir, out_epub, mode="bilingual", chapters=["01"])
            self.assertTrue(out_epub.exists())

            with zipfile.ZipFile(out_epub, "r") as zf:
                names = zf.namelist()
                self.assertEqual(names[0], "mimetype")
                self.assertIn("OEBPS/cover.xhtml", names)
                self.assertIn("OEBPS/01-one-en.xhtml", names)
                self.assertIn("OEBPS/01-one-vi.xhtml", names)
                self.assertIn("OEBPS/assets/cover.png", names)
                opf = zf.read("OEBPS/content.opf").decode("utf-8")
                self.assertIn("<dc:title>Sample Book - song ngữ</dc:title>", opf)
                self.assertIn('properties="cover-image"', opf)
                self.assertNotEqual(zf.read("OEBPS/assets/cover.png"), orig_cover)
                en_xhtml = zf.read("OEBPS/01-one-en.xhtml").decode("utf-8")
                self.assertIn("<blockquote>", en_xhtml)
                self.assertIn('<img src="assets/cover.png"', en_xhtml)
                self.assertIn("<em>world</em>", en_xhtml)


if __name__ == "__main__":
    unittest.main()
