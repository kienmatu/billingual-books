"""Unit tests for src/parsers/epub_parser.py using synthetic EPUB fixtures."""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.parsers.epub_parser import parse_epub_to_chapters, slugify


def _write_container(zf: zipfile.ZipFile, opf_path: str = "content.opf") -> None:
    zf.writestr(
        "META-INF/container.xml",
        f"""<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="{opf_path}" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>""",
    )


def _build_epub2_ncx(dest: Path) -> None:
    with zipfile.ZipFile(dest, "w") as zf:
        _write_container(zf)
        zf.writestr(
            "content.opf",
            """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="ch1" href="split_000.html" media-type="application/xhtml+xml"/>
  </manifest>
  <spine toc="ncx"><itemref idref="ch1"/></spine>
</package>""",
        )
        zf.writestr(
            "toc.ncx",
            """<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <navMap>
    <navPoint id="p1" playOrder="1">
      <navLabel><text>PART I The Journey</text></navLabel>
      <content src="split_000.html#part1"/>
      <navPoint id="c1" playOrder="2">
        <navLabel><text>1. The Notice Board</text></navLabel>
        <content src="split_000.html#ch1"/>
      </navPoint>
    </navPoint>
    <navPoint id="c2" playOrder="3">
      <navLabel><text>2. The Chief Rabbit</text></navLabel>
      <content src="split_000.html#ch2"/>
    </navPoint>
  </navMap>
</ncx>""",
        )
        zf.writestr(
            "split_000.html",
            """<html xmlns="http://www.w3.org/1999/xhtml"><body>
<p><a id="part1"></a>PART I</p><p>The Journey</p>
<p><a id="ch1"></a>1. The Notice Board</p>
<p><i>Line one of poem.</i></p>
<p><i>Line two of poem.</i></p>
<p><i>Aeschylus, Agamemnon</i></p>
<p>The   primroses   were <i>over</i>,</p><p>and the woods were quiet.</p>
<p><a id="ch2"></a>2. The Chief Rabbit</p>
<p>Hazel woke up.</p>
</body></html>""",
        )


def _build_epub3_nav(dest: Path) -> None:
    with zipfile.ZipFile(dest, "w") as zf:
        _write_container(zf, "OEBPS/content.opf")
        zf.writestr(
            "OEBPS/content.opf",
            """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
  <manifest>
    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
    <item id="s1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="s2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="s1"/><itemref idref="s2"/></spine>
</package>""",
        )
        zf.writestr(
            "OEBPS/nav.xhtml",
            """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<body>
  <nav epub:type="toc">
    <ol>
      <li><a href="ch1.xhtml">Chapter One: Dawn</a></li>
      <li><a href="ch2.xhtml">Chapter Two: Dusk</a></li>
    </ol>
  </nav>
</body>
</html>""",
        )
        zf.writestr("OEBPS/ch1.xhtml", "<html><body><h1>Chapter One: Dawn</h1><p>Morning.</p></body></html>")
        zf.writestr("OEBPS/ch2.xhtml", "<html><body><h1>Chapter Two: Dusk</h1><p>Evening.</p></body></html>")


def _build_spine_only(dest: Path) -> None:
    with zipfile.ZipFile(dest, "w") as zf:
        _write_container(zf)
        zf.writestr(
            "content.opf",
            """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <manifest>
    <item id="s1" href="p1.xhtml" media-type="application/xhtml+xml"/>
    <item id="s2" href="p2.xhtml" media-type="application/xhtml+xml"/>
    <item id="s3" href="p3.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="s1"/><itemref idref="s2"/><itemref idref="s3"/></spine>
</package>""",
        )
        zf.writestr("p1.xhtml", "<html><body><h1>Prologue</h1><p>Start.</p></body></html>")
        zf.writestr("p2.xhtml", "<html><body><h1>First</h1><p>Middle.</p></body></html>")
        zf.writestr("p3.xhtml", "<html><body><h1>Second</h1><p>End.</p></body></html>")


def _build_heading_single_file(dest: Path) -> None:
    with zipfile.ZipFile(dest, "w") as zf:
        _write_container(zf)
        zf.writestr(
            "content.opf",
            """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <manifest>
    <item id="book" href="book.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="book"/></spine>
</package>""",
        )
        zf.writestr(
            "book.xhtml",
            """<html><body>
<p>Dedication text.</p>
<h1>Chapter 1: Alpha</h1>
<p>First body.</p>
<h1>Chapter 2: Beta</h1>
<p>Second body.</p>
</body></html>""",
        )


class TestEpubParser(unittest.TestCase):
    def test_slugify(self) -> None:
        self.assertEqual(slugify("1. The Notice Board"), "the-notice-board")
        self.assertEqual(slugify("14. 'Like Trees in November\""), "like-trees-in-november")

    def test_epub2_ncx_and_epigraph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub_path = tmp_path / "sample.epub"
            out_dir = tmp_path / "en"
            _build_epub2_ncx(epub_path)

            files = parse_epub_to_chapters(epub_path, out_dir, include_front_matter=False)
            self.assertEqual([f.name for f in files], ["01-the-notice-board.md", "02-the-chief-rabbit.md"])
            ch1 = files[0].read_text(encoding="utf-8")
            self.assertIn("# PART I The Journey", ch1)
            self.assertIn("> *Line one of poem.*", ch1)
            self.assertIn("> — *Aeschylus, Agamemnon*", ch1)
            self.assertIn("The primroses were *over*, and the woods were quiet.", ch1)

    def test_epub3_nav(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub_path = tmp_path / "epub3.epub"
            out_dir = tmp_path / "en"
            _build_epub3_nav(epub_path)

            files = parse_epub_to_chapters(epub_path, out_dir, include_front_matter=False)
            self.assertEqual([f.name for f in files], ["01-chapter-one-dawn.md", "02-chapter-two-dusk.md"])
            self.assertIn("Morning.", files[0].read_text(encoding="utf-8"))

    def test_spine_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub_path = tmp_path / "spine.epub"
            out_dir = tmp_path / "en"
            _build_spine_only(epub_path)

            files = parse_epub_to_chapters(epub_path, out_dir)
            self.assertEqual([f.name for f in files], ["01-prologue.md", "02-first.md", "03-second.md"])

    def test_heading_fallback_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub_path = tmp_path / "heading.epub"
            out_dir = tmp_path / "en"
            _build_heading_single_file(epub_path)

            preview = parse_epub_to_chapters(epub_path, out_dir, dry_run=True)
            self.assertEqual([f.name for f in preview], ["00-front-matter.md", "01-chapter-1-alpha.md", "02-chapter-2-beta.md"])
            self.assertFalse(out_dir.exists())

            files = parse_epub_to_chapters(epub_path, out_dir)
            self.assertEqual(len(files), 3)
            self.assertIn("First body.", files[1].read_text(encoding="utf-8"))

    def test_preserves_images_figures_and_svg_structure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            epub_path = tmp_path / "illustrated.epub"
            out_dir = tmp_path / "book" / "en"
            with zipfile.ZipFile(epub_path, "w") as zf:
                _write_container(zf, "OEBPS/content.opf")
                zf.writestr(
                    "OEBPS/content.opf",
                    """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0">
  <manifest>
    <item id="s1" href="Text/ch1.xhtml" media-type="application/xhtml+xml"/>
  </manifest>
  <spine><itemref idref="s1"/></spine>
</package>""",
                )
                zf.writestr("OEBPS/Images/map.png", b"PNGDATA")
                zf.writestr("OEBPS/Images/cover.jpg", b"JPGDATA")
                zf.writestr(
                    "OEBPS/Text/ch1.xhtml",
                    """<html><body>
<h1>1. Illustrated</h1>
<figure>
  <img src="../Images/map.png" alt="Map of Down"/>
  <figcaption>Figure 1: The route</figcaption>
</figure>
<svg><image xlink:href="../Images/cover.jpg"/></svg>
</body></html>""",
                )

            files = parse_epub_to_chapters(epub_path, out_dir)
            md = files[0].read_text(encoding="utf-8")
            self.assertIn("![Map of Down](../assets/OEBPS/Images/map.png)", md)
            self.assertIn("*Figure 1: The route*", md)
            self.assertIn("![](../assets/OEBPS/Images/cover.jpg)", md)
            self.assertTrue((tmp_path / "book" / "assets" / "OEBPS" / "Images" / "map.png").exists())


if __name__ == "__main__":
    unittest.main()
