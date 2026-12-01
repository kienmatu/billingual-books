"""Flexible EPUB parser that splits an EPUB into formatted Markdown chapters.

Uses only the Python standard library (zipfile, xml.etree.ElementTree,
html.parser). Supports multiple EPUB layouts via ``--split-by``:

* ``auto`` (default): prefers EPUB2 ``toc.ncx`` or EPUB3 ``nav.xhtml`` when
  it contains multiple entries; falls back to ``spine`` (1 HTML file = 1
  chapter) when spine has multiple content files, or ``heading`` when the
  book is packed into 1-2 large HTML files without a TOC.
* ``toc``: split by ``toc.ncx`` or EPUB3 ``nav.xhtml`` anchors.
* ``spine``: treat each spine HTML file as a chapter.
* ``heading``: split concatenated HTML at ``<h1>``/``<h2>`` or a custom
  ``--heading-pattern`` regex.
"""

from __future__ import annotations

import argparse
import html
import os
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Iterable


@dataclass
class TocEntry:
    """Represents a navigation point from ``toc.ncx`` or EPUB3 ``nav.xhtml``."""

    title: str
    file_path: str
    anchor: str | None
    is_part: bool = False


@dataclass
class Block:
    """A parsed block-level element from chapter HTML."""

    kind: str  # 'p', 'h1'..'h6', 'blockquote', 'li', 'hr'
    text: str
    is_all_italic: bool = False


@dataclass
class ChapterSlice:
    """Represents a resolved chapter slice ready for formatting."""

    filename: str
    title: str
    part_title: str | None
    html_chunk: str
    source_file: str = ""


def slugify(text: str) -> str:
    """Convert a chapter title into a clean ASCII kebab-case slug."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii").lower()
    ascii_text = re.sub(r"^\d+\.\s*", "", ascii_text)
    ascii_text = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    return ascii_text or "chapter"


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _resolve_zip_path(base_file: str, href: str) -> str:
    base_dir = posixpath.dirname(base_file)
    joined = posixpath.join(base_dir, href) if base_dir else href
    return posixpath.normpath(joined)


class _BlockHTMLParser(HTMLParser):
    """Converts a fragment of chapter XHTML into structured ``Block`` items."""

    BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "li", "div", "figcaption"}
    ITALIC_TAGS = {"i", "em"}
    BOLD_TAGS = {"b", "strong"}

    def __init__(self, image_resolver: Callable[[str], str | None] | None = None) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[Block] = []
        self._image_resolver = image_resolver
        self._in_ignore = False
        self._current_tag: str | None = None
        self._parts: list[str] = []
        self._italic_depth = 0
        self._bold_depth = 0
        self._has_plain_text = False
        self._has_italic_text = False

    def _flush_block(self) -> None:
        if self._current_tag is None:
            return
        raw = "".join(self._parts)
        raw = re.sub(r"[ \t\r\n]+", " ", raw).strip()
        raw = re.sub(r"\*\s+\*", " ", raw)
        if raw:
            mapped_kind = "p" if self._current_tag == "figcaption" else self._current_tag
            if self._current_tag == "figcaption" and not (raw.startswith("*") and raw.endswith("*")):
                raw = f"*{raw}*"
                all_italic = True
            else:
                all_italic = self._has_italic_text and not self._has_plain_text
            self.blocks.append(
                Block(kind=mapped_kind, text=raw, is_all_italic=all_italic)
            )
        self._current_tag = None
        self._parts = []
        self._has_plain_text = False
        self._has_italic_text = False

    def _emit_image(self, src: str, alt: str) -> None:
        if not src or self._image_resolver is None:
            return
        resolved = self._image_resolver(src)
        if not resolved:
            return
        clean_alt = _collapse_ws(alt)
        md_img = f"![{clean_alt}]({resolved})"
        if self._current_tag is not None:
            self._parts.append(f" {md_img} ")
            self._has_plain_text = True
        else:
            self.blocks.append(Block(kind="p", text=md_img, is_all_italic=False))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag in {"head", "style", "script", "title"}:
            self._in_ignore = True
            return
        if self._in_ignore:
            return
        if tag == "hr":
            self._flush_block()
            self.blocks.append(Block(kind="hr", text="---"))
            return
        if tag in {"img", "image"}:
            src = attr_map.get("src") or attr_map.get("xlink:href") or attr_map.get("href") or ""
            alt = attr_map.get("alt") or ""
            self._emit_image(src, alt)
            return
        if tag == "br":
            if self._current_tag is not None:
                self._parts.append("\n")
            return
        if tag in self.BLOCK_TAGS:
            if self._current_tag is None:
                self._current_tag = tag if tag != "div" else "p"
                self._parts = []
                self._has_plain_text = False
                self._has_italic_text = False
            return
        if tag in self.ITALIC_TAGS:
            if self._current_tag is not None and self._italic_depth == 0:
                self._parts.append("*")
            self._italic_depth += 1
        elif tag in self.BOLD_TAGS:
            if self._current_tag is not None and self._bold_depth == 0:
                self._parts.append("**")
            self._bold_depth += 1

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"head", "style", "script", "title"}:
            self._in_ignore = False
            return
        if self._in_ignore:
            return
        if tag in self.ITALIC_TAGS:
            if self._italic_depth > 0:
                self._italic_depth -= 1
                if self._current_tag is not None and self._italic_depth == 0:
                    self._parts.append("*")
        elif tag in self.BOLD_TAGS:
            if self._bold_depth > 0:
                self._bold_depth -= 1
                if self._current_tag is not None and self._bold_depth == 0:
                    self._parts.append("**")
        elif tag in self.BLOCK_TAGS:
            mapped = tag if tag != "div" else "p"
            if self._current_tag == mapped:
                self._flush_block()

    def handle_data(self, data: str) -> None:
        if self._in_ignore:
            return
        text = html.unescape(data)
        if self._current_tag is None:
            if text.strip():
                self._current_tag = "p"
                self._parts = [text]
                self._has_plain_text = True
            return
        if text.strip():
            if self._italic_depth > 0:
                self._has_italic_text = True
            else:
                self._has_plain_text = True
        self._parts.append(text)


def _strip_outer_italics(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("*") and stripped.endswith("*") and stripped.count("*") == 2:
        return stripped[1:-1].strip()
    return stripped


def _looks_like_attribution(line: str) -> bool:
    clean = _strip_outer_italics(line)
    if not clean or len(clean) > 80:
        return False
    if "," in clean and not clean.endswith((".", "!", "?", ":", ";")):
        return True
    words = clean.split()
    alpha_words = [w for w in words if w and w[0].isalpha()]
    if (
        1 <= len(words) <= 5
        and alpha_words
        and all(w[0].isupper() or w.lower() in {"of", "the", "and", "de", "von"} for w in alpha_words)
        and not clean.endswith((".", "!", "?", ":", ";"))
    ):
        return True
    return False


def format_blocks_to_markdown(
    blocks: list[Block],
    chapter_title: str,
    part_title: str | None = None,
    merge_paragraphs: bool = True,
    format_epigraph: bool = True,
) -> str:
    """Format parsed HTML blocks into clean, readable Markdown."""
    lines: list[str] = []
    if part_title:
        lines.append(f"# {part_title}")
        lines.append("")
        lines.append(f"## {chapter_title}")
    else:
        lines.append(f"# {chapter_title}")
    lines.append("")

    idx = 0
    norm_chap = re.sub(r"[^a-z0-9]+", "", chapter_title.lower())
    while idx < len(blocks) and idx < 4:
        norm_blk = re.sub(r"[^a-z0-9]+", "", blocks[idx].text.lower())
        if norm_blk and (norm_blk == norm_chap or norm_blk in norm_chap):
            idx += 1
        else:
            break

    if format_epigraph:
        epigraph_lines: list[str] = []
        while idx < len(blocks) and blocks[idx].kind == "p" and blocks[idx].is_all_italic:
            epigraph_lines.append(_strip_outer_italics(blocks[idx].text))
            idx += 1

        if epigraph_lines:
            attribution: str | None = None
            if len(epigraph_lines) >= 2 and _looks_like_attribution(epigraph_lines[-1]):
                attribution = epigraph_lines.pop()
            for eline in epigraph_lines:
                lines.append(f"> *{eline}*")
            if attribution:
                lines.append(">")
                lines.append(f"> — *{attribution}*")
            lines.append("")

    merged_body: list[Block] = []
    while idx < len(blocks):
        blk = blocks[idx]
        text = blk.text.strip()
        if not text:
            idx += 1
            continue
        if (
            merge_paragraphs
            and merged_body
            and blk.kind == "p"
            and not blk.is_all_italic
            and merged_body[-1].kind == "p"
            and not merged_body[-1].is_all_italic
            and not re.fullmatch(r"[\*\-\s]{3,}", text)
            and not re.fullmatch(r"[\*\-\s]{3,}", merged_body[-1].text)
            and re.search(r"[a-z,;]\s*$", merged_body[-1].text)
            and re.match(r"^[a-z]", text)
        ):
            merged_body[-1] = Block(
                kind="p",
                text=f"{merged_body[-1].text} {text}",
                is_all_italic=False,
            )
        else:
            merged_body.append(Block(kind=blk.kind, text=text, is_all_italic=blk.is_all_italic))
        idx += 1

    for b_idx, blk in enumerate(merged_body):
        text = blk.text

        if blk.kind == "hr" or re.fullmatch(r"[\*\-\s]{3,}", text):
            lines.append("---")
            lines.append("")
            continue

        if blk.kind in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            level = int(blk.kind[1])
            lines.append(f"{'#' * max(2, level)} {text}")
            lines.append("")
        elif blk.kind == "li":
            lines.append(f"- {text}")
            if b_idx + 1 >= len(merged_body) or merged_body[b_idx + 1].kind != "li":
                lines.append("")
        elif blk.kind == "blockquote":
            for qline in text.splitlines():
                lines.append(f"> {qline.strip()}")
            lines.append("")
        else:
            if "\n" in text:
                for sub in text.splitlines():
                    sub = sub.strip()
                    if sub:
                        lines.append(sub)
                lines.append("")
            else:
                lines.append(text)
                lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _find_opf_path(zf: zipfile.ZipFile) -> str:
    container = ET.fromstring(zf.read("META-INF/container.xml"))
    for elem in container.iter():
        if elem.tag.endswith("rootfile") and "full-path" in elem.attrib:
            return elem.attrib["full-path"]
    raise ValueError("Could not find rootfile in META-INF/container.xml")


def _parse_opf(
    zf: zipfile.ZipFile, opf_path: str
) -> tuple[list[str], str | None, str | None]:
    """Return ``(spine_files, ncx_path, nav_path)`` from the OPF file."""
    opf = ET.fromstring(zf.read(opf_path))
    manifest: dict[str, tuple[str, str, str]] = {}
    for item in opf.iter():
        if item.tag.endswith("item") and "id" in item.attrib and "href" in item.attrib:
            manifest[item.attrib["id"]] = (
                _resolve_zip_path(opf_path, item.attrib["href"]),
                item.attrib.get("media-type", ""),
                item.attrib.get("properties", ""),
            )

    spine_files: list[str] = []
    ncx_id: str | None = None
    for elem in opf.iter():
        if elem.tag.endswith("spine"):
            ncx_id = elem.attrib.get("toc")
        elif elem.tag.endswith("itemref") and "idref" in elem.attrib:
            idref = elem.attrib["idref"]
            if idref in manifest:
                spine_files.append(manifest[idref][0])

    ncx_path: str | None = None
    if ncx_id and ncx_id in manifest:
        ncx_path = manifest[ncx_id][0]
    else:
        for path, mtype, _ in manifest.values():
            if mtype == "application/x-dtbncx+xml" or path.endswith(".ncx"):
                ncx_path = path
                break

    nav_path: str | None = None
    for path, _, props in manifest.values():
        if "nav" in props.split():
            nav_path = path
            break

    return spine_files, ncx_path, nav_path


def _is_part_label(label: str, part_pattern: str) -> bool:
    return bool(re.match(part_pattern, label, re.I))


def _parse_toc_ncx(
    zf: zipfile.ZipFile, ncx_path: str, part_pattern: str
) -> list[TocEntry]:
    ncx = ET.fromstring(zf.read(ncx_path))
    entries: list[TocEntry] = []

    def walk(parent: ET.Element) -> None:
        for child in parent:
            if not child.tag.endswith("navPoint"):
                continue
            label_text = ""
            src = ""
            has_nested = False
            for sub in child:
                if sub.tag.endswith("navLabel"):
                    for t in sub:
                        if t.tag.endswith("text") and t.text:
                            label_text = _collapse_ws(t.text)
                elif sub.tag.endswith("content") and "src" in sub.attrib:
                    src = sub.attrib["src"]
                elif sub.tag.endswith("navPoint"):
                    has_nested = True

            if src:
                fpath, anchor = src.split("#", 1) if "#" in src else (src, None)
                full_path = _resolve_zip_path(ncx_path, fpath)
                is_part = has_nested or _is_part_label(label_text, part_pattern)
                entries.append(
                    TocEntry(
                        title=label_text,
                        file_path=full_path,
                        anchor=anchor,
                        is_part=is_part,
                    )
                )
            walk(child)

    for elem in ncx:
        if elem.tag.endswith("navMap"):
            walk(elem)
            break
    return entries


def _parse_epub3_nav(
    zf: zipfile.ZipFile, nav_path: str, part_pattern: str
) -> list[TocEntry]:
    """Parse EPUB3 ``nav.xhtml`` (``epub:type="toc"``) into ``TocEntry`` list."""
    raw = zf.read(nav_path).decode("utf-8", errors="replace")
    root = ET.fromstring(raw)
    entries: list[TocEntry] = []

    def get_text(elem: ET.Element) -> str:
        return _collapse_ws("".join(elem.itertext()))

    def walk_ol(ol_elem: ET.Element) -> None:
        for li in ol_elem:
            if not li.tag.endswith("li"):
                continue
            anchor_elem = None
            sub_ol = None
            for child in li:
                if child.tag.endswith("a") and anchor_elem is None:
                    anchor_elem = child
                elif child.tag.endswith("ol"):
                    sub_ol = child
            if anchor_elem is not None and "href" in anchor_elem.attrib:
                href = anchor_elem.attrib["href"]
                label = get_text(anchor_elem)
                fpath, anchor = href.split("#", 1) if "#" in href else (href, None)
                full_path = _resolve_zip_path(nav_path, fpath)
                is_part = sub_ol is not None or _is_part_label(label, part_pattern)
                entries.append(
                    TocEntry(
                        title=label,
                        file_path=full_path,
                        anchor=anchor,
                        is_part=is_part,
                    )
                )
            if sub_ol is not None:
                walk_ol(sub_ol)

    for elem in root.iter():
        if elem.tag.endswith("nav"):
            epub_type = next(
                (v for k, v in elem.attrib.items() if k.endswith("type")), ""
            )
            if "toc" in epub_type.split() or not epub_type:
                for child in elem:
                    if child.tag.endswith("ol"):
                        walk_ol(child)
                        if entries:
                            return entries
    return entries


def _extract_body_html(raw_html: str) -> str:
    match = re.search(r"<body[^>]*>(.*)</body>", raw_html, flags=re.I | re.S)
    return match.group(1) if match else raw_html


def _extract_first_title(raw_html: str, fallback: str) -> str:
    for pat in (r"<h1[^>]*>(.*?)</h1>", r"<h2[^>]*>(.*?)</h2>", r"<title[^>]*>(.*?)</title>"):
        m = re.search(pat, raw_html, flags=re.I | re.S)
        if m:
            txt = _collapse_ws(re.sub(r"<[^>]+>", " ", html.unescape(m.group(1))))
            if txt:
                return txt
    return fallback


def _find_anchor_offset(body_html: str, anchor: str) -> int:
    pattern = re.compile(
        rf"<[a-z0-9]+[^>]*\b(?:id|name)\s*=\s*['\"]{re.escape(anchor)}['\"][^>]*>",
        re.I,
    )
    match = pattern.search(body_html)
    if not match:
        return -1
    before = body_html[: match.start()]
    last_open = max(before.rfind("<p"), before.rfind("<h"), before.rfind("<div"))
    last_close = max(before.rfind("</p>"), before.rfind("</h"), before.rfind("</div>"))
    if last_open > last_close:
        return last_open
    return match.start()


def _slice_by_toc(
    spine_files: list[str],
    spine_bodies: dict[str, str],
    toc_entries: list[TocEntry],
    include_front_matter: bool,
) -> list[ChapterSlice]:
    bodies: list[str] = []
    file_offsets: dict[str, tuple[int, int]] = {}
    cursor = 0
    for sp in spine_files:
        body = spine_bodies.get(sp)
        if body is None:
            continue
        file_offsets[sp] = (cursor, cursor + len(body))
        bodies.append(body)
        cursor += len(body)
    full_html = "".join(bodies)

    anchored: list[tuple[int, TocEntry]] = []
    for entry in toc_entries:
        span = file_offsets.get(entry.file_path)
        if span is None:
            continue
        base, end = span
        if entry.anchor:
            rel = _find_anchor_offset(full_html[base:end], entry.anchor)
            offset = base + rel if rel >= 0 else base
        else:
            offset = base
        anchored.append((offset, entry))

    anchored.sort(key=lambda x: x[0])

    chapters: list[tuple[int, int, str, str | None]] = []
    pending_part: str | None = None
    for i, (start, entry) in enumerate(anchored):
        end = anchored[i + 1][0] if i + 1 < len(anchored) else len(full_html)
        if entry.is_part and (end - start) < 800:
            pending_part = entry.title
            continue
        chapters.append((start, end, entry.title, pending_part))
        pending_part = None

    slices: list[ChapterSlice] = []
    if include_front_matter and anchored and anchored[0][0] > 0:
        front_html = full_html[: anchored[0][0]]
        if _collapse_ws(re.sub(r"<[^>]+>", " ", front_html)):
            slices.append(
                ChapterSlice(
                    filename="00-front-matter.md",
                    title="Front Matter",
                    part_title=None,
                    html_chunk=front_html,
                )
            )

    for idx, (start, end, title, part_title) in enumerate(chapters, start=1):
        slices.append(
            ChapterSlice(
                filename=f"{idx:02d}-{slugify(title)}.md",
                title=title,
                part_title=part_title,
                html_chunk=full_html[start:end],
            )
        )
    return slices


def _slice_by_spine(
    spine_files: list[str],
    spine_raw: dict[str, str],
    spine_bodies: dict[str, str],
    nav_path: str | None,
) -> list[ChapterSlice]:
    slices: list[ChapterSlice] = []
    idx = 1
    for sp in spine_files:
        if nav_path and sp == nav_path:
            continue
        body = spine_bodies.get(sp, "")
        if not _collapse_ws(re.sub(r"<[^>]+>", " ", body)):
            continue
        title = _extract_first_title(spine_raw.get(sp, ""), f"Chapter {idx}")
        slices.append(
            ChapterSlice(
                filename=f"{idx:02d}-{slugify(title)}.md",
                title=title,
                part_title=None,
                html_chunk=body,
            )
        )
        idx += 1
    return slices


def _slice_by_heading(
    spine_files: list[str],
    spine_bodies: dict[str, str],
    heading_pattern: str | None,
    include_front_matter: bool,
) -> list[ChapterSlice]:
    full_html = "".join(spine_bodies[sp] for sp in spine_files if sp in spine_bodies)
    matches: list[tuple[int, str]] = []
    if heading_pattern:
        tag_re = re.compile(r"<(?:h[1-3]|p)[^>]*>(.*?)</(?:h[1-3]|p)>", re.I | re.S)
        pat = re.compile(heading_pattern, re.I)
        for m in tag_re.finditer(full_html):
            text = _collapse_ws(re.sub(r"<[^>]+>", " ", html.unescape(m.group(1))))
            if pat.search(text):
                matches.append((m.start(), text))
    else:
        tag_re = re.compile(r"<h[12][^>]*>(.*?)</h[12]>", re.I | re.S)
        for m in tag_re.finditer(full_html):
            text = _collapse_ws(re.sub(r"<[^>]+>", " ", html.unescape(m.group(1))))
            if text:
                matches.append((m.start(), text))

    if not matches:
        return [
            ChapterSlice(
                filename="01-book.md",
                title="Book",
                part_title=None,
                html_chunk=full_html,
            )
        ]

    slices: list[ChapterSlice] = []
    if include_front_matter and matches[0][0] > 0:
        front_html = full_html[: matches[0][0]]
        if _collapse_ws(re.sub(r"<[^>]+>", " ", front_html)):
            slices.append(
                ChapterSlice(
                    filename="00-front-matter.md",
                    title="Front Matter",
                    part_title=None,
                    html_chunk=front_html,
                )
            )

    for idx, (start, title) in enumerate(matches, start=1):
        end = matches[idx][0] if idx < len(matches) else len(full_html)
        slices.append(
            ChapterSlice(
                filename=f"{idx:02d}-{slugify(title)}.md",
                title=title,
                part_title=None,
                html_chunk=full_html[start:end],
            )
        )
    return slices


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg"}


def _extract_images(zf: zipfile.ZipFile, assets_dir: Path) -> dict[str, Path]:
    """Extract all image files from the EPUB archive preserving folder structure."""
    extracted: dict[str, Path] = {}
    for info in zf.infolist():
        if info.is_dir():
            continue
        ext = posixpath.splitext(info.filename)[1].lower()
        if ext not in IMAGE_EXTENSIONS:
            continue
        norm_name = posixpath.normpath(info.filename).lstrip("/")
        dest = assets_dir / norm_name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(zf.read(info.filename))
        extracted[norm_name] = dest
    return extracted


def _make_image_resolver(
    extracted: dict[str, Path],
    output_dir: Path,
    source_files: list[str],
) -> Callable[[str], str | None]:
    """Resolve an HTML ``img src`` to a relative Markdown link pointing into ``assets/``."""
    by_basename: dict[str, Path] = {}
    for zip_path, disk_path in extracted.items():
        by_basename.setdefault(posixpath.basename(zip_path), disk_path)

    def resolve(src: str) -> str | None:
        clean_src = src.split("#", 1)[0].split("?", 1)[0].strip()
        if not clean_src or clean_src.startswith(("http://", "https://", "data:")):
            return None
        target: Path | None = None
        norm_direct = posixpath.normpath(clean_src).lstrip("/")
        if norm_direct in extracted:
            target = extracted[norm_direct]
        else:
            for sf in source_files:
                candidate = _resolve_zip_path(sf, clean_src).lstrip("/")
                if candidate in extracted:
                    target = extracted[candidate]
                    break
        if target is None:
            target = by_basename.get(posixpath.basename(clean_src))
        if target is None:
            return None
        return Path(os.path.relpath(target, output_dir)).as_posix()

    return resolve


def parse_epub_to_chapters(
    epub_path: Path,
    output_dir: Path,
    *,
    split_by: str = "auto",
    heading_pattern: str | None = None,
    part_pattern: str = r"^(part|book|section)\s+[ivxlcdm0-9]+\b",
    include_front_matter: bool = True,
    merge_paragraphs: bool = True,
    format_epigraph: bool = True,
    preserve_images: bool = True,
    dry_run: bool = False,
) -> list[Path]:
    """Extract chapters from ``epub_path`` and write Markdown files into ``output_dir``."""
    with zipfile.ZipFile(epub_path, "r") as zf:
        opf_path = _find_opf_path(zf)
        spine_files, ncx_path, nav_path = _parse_opf(zf, opf_path)

        names = set(zf.namelist())
        spine_raw: dict[str, str] = {}
        spine_bodies: dict[str, str] = {}
        for sp in spine_files:
            if sp in names:
                raw = zf.read(sp).decode("utf-8", errors="replace")
                spine_raw[sp] = raw
                spine_bodies[sp] = _extract_body_html(raw)

        toc_entries: list[TocEntry] = []
        if nav_path and nav_path in names:
            toc_entries = _parse_epub3_nav(zf, nav_path, part_pattern)
        if not toc_entries and ncx_path and ncx_path in names:
            toc_entries = _parse_toc_ncx(zf, ncx_path, part_pattern)

        strategy = split_by
        if strategy == "auto":
            if len(toc_entries) >= 2:
                strategy = "toc"
            elif len(spine_bodies) >= 3:
                strategy = "spine"
            else:
                strategy = "heading"

        if strategy == "toc":
            slices = _slice_by_toc(spine_files, spine_bodies, toc_entries, include_front_matter)
        elif strategy == "spine":
            slices = _slice_by_spine(spine_files, spine_raw, spine_bodies, nav_path)
        elif strategy == "heading":
            slices = _slice_by_heading(spine_files, spine_bodies, heading_pattern, include_front_matter)
        else:
            raise ValueError(f"Unsupported split_by mode: {split_by}")

        if dry_run:
            return [output_dir / s.filename for s in slices]

        output_dir.mkdir(parents=True, exist_ok=True)
        image_resolver: Callable[[str], str | None] | None = None
        if preserve_images:
            assets_dir = (
                output_dir.parent / "assets"
                if output_dir.name in {"en", "chapters"}
                else output_dir / "assets"
            )
            extracted_imgs = _extract_images(zf, assets_dir)
            if extracted_imgs:
                image_resolver = _make_image_resolver(extracted_imgs, output_dir, spine_files)

    written: list[Path] = []
    for s in slices:
        parser = _BlockHTMLParser(image_resolver=image_resolver)
        parser.feed(s.html_chunk)
        parser._flush_block()
        if not parser.blocks:
            continue
        md = format_blocks_to_markdown(
            parser.blocks,
            s.title,
            part_title=s.part_title,
            merge_paragraphs=merge_paragraphs,
            format_epigraph=format_epigraph,
        )
        out_file = output_dir / s.filename
        out_file.write_text(md, encoding="utf-8")
        written.append(out_file)

    return written


def main(argv: Iterable[str] | None = None) -> int:
    argp = argparse.ArgumentParser(description="Extract EPUB into formatted Markdown chapters.")
    argp.add_argument("--input", required=True, type=Path, help="Path to source .epub file")
    argp.add_argument("--output", required=True, type=Path, help="Output directory for en/ chapters")
    argp.add_argument(
        "--split-by",
        choices=["auto", "toc", "spine", "heading"],
        default="auto",
        help="How to detect chapter boundaries (default: auto)",
    )
    argp.add_argument(
        "--heading-pattern",
        default=None,
        help="Optional regex to match chapter headings when --split-by=heading",
    )
    argp.add_argument(
        "--part-pattern",
        default=r"^(part|book|section)\s+[ivxlcdm0-9]+\b",
        help="Regex to detect Part/Book dividers in TOC",
    )
    argp.add_argument("--no-front-matter", action="store_true", help="Skip content before first chapter")
    argp.add_argument("--no-merge-paragraphs", action="store_true", help="Disable PDF-split paragraph merging")
    argp.add_argument("--no-epigraph-blockquote", action="store_true", help="Keep leading italic paragraphs as plain text")
    argp.add_argument("--no-images", action="store_true", help="Do not extract images into assets/")
    argp.add_argument("--dry-run", action="store_true", help="Preview chapter filenames without writing files")
    args = argp.parse_args(list(argv) if argv is not None else None)

    files = parse_epub_to_chapters(
        args.input,
        args.output,
        split_by=args.split_by,
        heading_pattern=args.heading_pattern,
        part_pattern=args.part_pattern,
        include_front_matter=not args.no_front_matter,
        merge_paragraphs=not args.no_merge_paragraphs,
        format_epigraph=not args.no_epigraph_blockquote,
        preserve_images=not args.no_images,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print(f"[dry-run] Would extract {len(files)} files:")
        for f in files:
            print(f"  - {f.name}")
    else:
        print(f"Extracted {len(files)} files to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
