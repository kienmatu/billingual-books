"""Unit tests for src/translator/chapter_translator.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.translator.chapter_translator import (
    DEFAULT_PROMPT_PATH,
    split_markdown_blocks,
    translate_book,
    translate_chapter_text,
)


SAMPLE_MD = """# 1. The Notice Board

> *Line one.*
> — *Author*

First paragraph.

---

Second paragraph.

Third paragraph.
"""


class TestTranslator(unittest.TestCase):
    def test_chapter_mode_default_single_call(self) -> None:
        calls: list[str] = []

        def fake_llm(prompt: str) -> str:
            calls.append(prompt)
            return "# 1. Bảng Thông Báo\n\nNội dung đã dịch."

        template = DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
        out = translate_chapter_text(
            SAMPLE_MD, {"title": "Book"}, {}, template, fake_llm
        )
        self.assertEqual(len(calls), 1)
        self.assertIn("# 1. Bảng Thông Báo", out)

    def test_paragraph_mode_calls_per_block_and_skips_hr(self) -> None:
        calls: list[str] = []

        def fake_llm(prompt: str) -> str:
            calls.append(prompt)
            return f"[VI #{len(calls)}]"

        template = DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
        blocks = split_markdown_blocks(SAMPLE_MD)
        # Blocks: heading, blockquote, p1, ---, p2, p3 => 6 blocks, 5 LLM calls (--- skipped)
        self.assertEqual(len(blocks), 6)

        out = translate_chapter_text(
            SAMPLE_MD, {"title": "Book"}, {}, template, fake_llm, mode="paragraph"
        )
        self.assertEqual(len(calls), 5)
        self.assertIn("---", out)
        # Rolling context should appear in the second call
        self.assertIn("[VI #1]", calls[1])

    def test_batch_mode_groups_blocks(self) -> None:
        calls: list[str] = []

        def fake_llm(prompt: str) -> str:
            calls.append(prompt)
            return f"[BATCH #{len(calls)}]"

        template = DEFAULT_PROMPT_PATH.read_text(encoding="utf-8")
        out = translate_chapter_text(
            SAMPLE_MD,
            {"title": "Book"},
            {},
            template,
            fake_llm,
            mode="batch",
            batch_size=2,
        )
        # 6 blocks with batch_size=2 => 3 calls
        self.assertEqual(len(calls), 3)
        self.assertIn("[BATCH #1]", calls[1])
        self.assertIn("[BATCH #3]", out)

    def test_translate_book_idempotent_and_force(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            book_dir = Path(tmp) / "sample-book"
            (book_dir / "en").mkdir(parents=True)
            (book_dir / "vi").mkdir(parents=True)
            (book_dir / "meta.json").write_text(
                json.dumps({"title": "Sample", "translated_chapters": 1}),
                encoding="utf-8",
            )
            (book_dir / "glossary.json").write_text("{}", encoding="utf-8")
            (book_dir / "en" / "01-one.md").write_text("# 1. One\n\nHello.", encoding="utf-8")
            (book_dir / "en" / "02-two.md").write_text("# 2. Two\n\nWorld.", encoding="utf-8")
            (book_dir / "vi" / "01-one.md").write_text("# 1. Một\n\nXin chào.", encoding="utf-8")

            written = translate_book(
                book_dir,
                llm_fn=lambda p: "# 2. Hai\n\nThế giới.",
            )
            self.assertEqual([p.name for p in written], ["02-two.md"])
            # Existing 01-one.md was preserved
            self.assertIn("Xin chào.", (book_dir / "vi" / "01-one.md").read_text(encoding="utf-8"))
            meta = json.loads((book_dir / "meta.json").read_text(encoding="utf-8"))
            self.assertEqual(meta["translated_chapters"], 2)

    def test_style_preset_loaded_from_meta_or_arg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            book_dir = Path(tmp) / "styled-book"
            (book_dir / "en").mkdir(parents=True)
            (book_dir / "meta.json").write_text(
                json.dumps({"title": "Styled", "style_preset": "modern-fiction"}),
                encoding="utf-8",
            )
            (book_dir / "glossary.json").write_text("{}", encoding="utf-8")
            (book_dir / "en" / "01-one.md").write_text("# 1. One\n\nHello.", encoding="utf-8")

            captured: list[str] = []

            def capture_llm(prompt: str) -> str:
                captured.append(prompt)
                return "# 1. Một\n\nChào."

            translate_book(book_dir, llm_fn=capture_llm)
            self.assertIn("Preset: Modern Fiction", captured[0])

            captured.clear()
            translate_book(
                book_dir, style_preset="learner-aligned", force=True, llm_fn=capture_llm
            )
            self.assertIn("Preset: Learner-Aligned", captured[0])


if __name__ == "__main__":
    unittest.main()
