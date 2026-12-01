"""Export Markdown chapters (VI, EN, or Bilingual EN->VI) into an EPUB file.

Uses only the Python standard library. Produces a valid EPUB with ``mimetype``
stored uncompressed as the first ZIP entry, ``toc.ncx`` + ``nav.xhtml`` table
of contents, clean typography CSS, and bundled images from ``assets/``.
"""

from __future__ import annotations

import argparse
import html
import json
import mimetypes
import posixpath
import re
import sys
import uuid
import zipfile
from pathlib import Path
from typing import Iterable

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from src.utils.cover_watermark import (
    CORNER_POSITIONS,
    WATERMARK_STYLES,
    apply_cover_watermark,
)


CLASSIC_CSS = """body {
  line-height: 145%;
  margin: 0 5pt;
}
.book-header {
  font-size: 120%;
  font-weight: bold;
  margin: 0.4em 0 4px;
  text-transform: uppercase;
  text-align: center;
  color: #73562D;
  text-shadow: 0px 0px 1px rgba(0, 0, 0, 0.35);
}
.book-author {
  font-size: 85%;
  text-align: center;
  color: #8c8e6f;
  margin-bottom: 1.2em;
}
h1, h2, h3 {
  text-align: center;
  color: #666633;
  font-weight: bold;
  line-height: 1.3;
  margin: 1em 0 0.8em;
  text-shadow: 0px 0px 1px rgba(0, 0, 0, 0.25);
}
h1 {
  font-size: 135%;
  color: #73562D;
}
h2 {
  font-size: 120%;
}
h3 {
  font-size: 105%;
}
p {
  text-indent: 20pt;
  line-height: 145%;
  font-size: 100%;
  margin: 0.45em 0;
  text-align: justify;
}
blockquote {
  margin: 1em 1.2em 1.3em;
  padding: 0.2em 0 0.2em 1em;
  border-left: 2px solid #8c8e6f;
  font-style: italic;
  font-size: 92%;
  color: #4a4a3a;
}
blockquote p {
  text-indent: 0;
  line-height: 150%;
  margin: 0.25em 0;
  text-align: left;
}
hr {
  border: none;
  border-top: 1px solid #8c8e6f;
  margin: 1.6em auto;
  width: 35%;
}
a {
  color: #666633;
}
img {
  max-width: 100%;
  height: auto;
  display: block;
  margin: 1em auto;
}
"""

MODERN_CSS = """body {
  font-family: Georgia, "Times New Roman", serif;
  line-height: 1.65;
  margin: 1.2em;
  color: #1f2328;
}
.book-header {
  font-size: 90%;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  text-align: center;
  color: #57606a;
}
.book-author {
  font-size: 80%;
  text-align: center;
  color: #6e7781;
  margin-bottom: 1.2em;
}
h1, h2, h3 {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  line-height: 1.3;
  margin-top: 1.4em;
  margin-bottom: 0.6em;
}
blockquote {
  margin: 1.2em 1.5em;
  padding-left: 1em;
  border-left: 3px solid #d0d7de;
  color: #57606a;
}
blockquote p {
  margin: 0.3em 0;
}
p {
  margin: 0.8em 0;
  text-align: justify;
}
hr {
  border: none;
  border-top: 1px solid #d0d7de;
  margin: 1.8em auto;
  width: 40%;
}
img {
  max-width: 100%;
  height: auto;
  display: block;
  margin: 1em auto;
}
"""

STYLE_PRESETS = {
    "classic": CLASSIC_CSS,
    "modern": MODERN_CSS,
}


def _inline_md_to_html(text: str, image_mapper: dict[str, str] | None = None) -> str:
    """Convert inline Markdown (images, bold, italic) to safe XHTML."""
    # Handle images first so underscores/asterisks inside paths aren't mangled
    tokens: list[str] = []

    def save_img(match: re.Match[str]) -> str:
        alt = html.escape(match.group(1), quote=True)
        src = match.group(2).strip()
        if image_mapper is not None and src in image_mapper:
            src = image_mapper[src]
        placeholder = f"\x00IMG{len(tokens)}\x00"
        tokens.append(f'<img src="{html.escape(src, quote=True)}" alt="{alt}"/>')
        return placeholder

    with_tokens = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", save_img, text)
    escaped = html.escape(with_tokens)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    for idx, img_tag in enumerate(tokens):
        escaped = escaped.replace(f"\x00IMG{idx}\x00", img_tag)
    return escaped


def markdown_to_xhtml_body(
    md_text: str, image_mapper: dict[str, str] | None = None
) -> str:
    """Convert chapter Markdown into an XHTML body fragment."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        if not line.strip():
            i += 1
            continue

        if re.fullmatch(r"[-*_]{3,}", line.strip()):
            out.append("<hr/>")
            i += 1
            continue

        heading_match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading_match:
            level = len(heading_match.group(1))
            content = _inline_md_to_html(heading_match.group(2).strip(), image_mapper)
            out.append(f"<h{level}>{content}</h{level}>")
            i += 1
            continue

        if line.lstrip().startswith(">"):
            quote_lines: list[str] = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                q = re.sub(r"^\s*>\s?", "", lines[i])
                quote_lines.append(q)
                i += 1
            out.append("<blockquote>")
            for q in quote_lines:
                if q.strip():
                    out.append(f"  <p>{_inline_md_to_html(q.strip(), image_mapper)}</p>")
            out.append("</blockquote>")
            continue

        if line.lstrip().startswith("- "):
            out.append("<ul>")
            while i < len(lines) and lines[i].lstrip().startswith("- "):
                item = lines[i].lstrip()[2:].strip()
                out.append(f"  <li>{_inline_md_to_html(item, image_mapper)}</li>")
                i += 1
            out.append("</ul>")
            continue

        # Normal paragraph (may span consecutive non-empty lines)
        para_lines = [line.strip()]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not lines[i].lstrip().startswith(("#", ">", "- "))
            and not re.fullmatch(r"[-*_]{3,}", lines[i].strip())
        ):
            para_lines.append(lines[i].strip())
            i += 1
        joined = " ".join(para_lines)
        out.append(f"<p>{_inline_md_to_html(joined, image_mapper)}</p>")

    return "\n".join(out)


def _extract_heading_title(md_text: str, fallback: str) -> str:
    for line in md_text.splitlines():
        m = re.match(r"^#{1,2}\s+(.*)$", line.strip())
        if m:
            return m.group(1).strip()
    return fallback


def _wrap_xhtml(
    title: str,
    body_html: str,
    *,
    book_title: str = "",
    book_author: str = "",
    lang_label: str = "",
) -> str:
    header_html = ""
    if book_title:
        sub = f"{book_author} · {lang_label}".strip(" ·") if lang_label else book_author
        header_html = (
            f'<div class="book-header">{html.escape(book_title)}</div>\n'
            + (f'<div class="book-author">{html.escape(sub)}</div>\n' if sub else "")
        )
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="vi">\n'
        "<head>\n"
        f"  <title>{html.escape(title)}</title>\n"
        '  <link rel="stylesheet" type="text/css" href="styles.css"/>\n'
        "</head>\n"
        "<body>\n"
        f"{header_html}"
        f"{body_html}\n"
        "</body>\n"
        "</html>\n"
    )


def export_epub(
    book_dir: Path,
    output_path: Path,
    *,
    mode: str = "bilingual",
    style: str = "classic",
    chapters: list[str] | None = None,
    cover_path: Path | None = None,
    cover_badge_style: str | None = None,
    cover_badge_pos: str | None = None,
    cover_badge_label: str = "EN / VI",
) -> Path:
    """Package chapters from ``book_dir`` into an EPUB file at ``output_path``.

    Modes:
    * ``vi``: Vietnamese chapters from ``vi/``.
    * ``en``: English chapters from ``en/``.
    * ``bilingual``: For each translated chapter, emits English first then Vietnamese.
    """
    meta_path = book_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    badge_style = cover_badge_style if cover_badge_style is not None else str(meta.get("cover_badge_style", "stamp"))
    badge_pos = cover_badge_pos if cover_badge_pos is not None else str(meta.get("cover_badge_pos", "bottom-right"))
    book_title = str(meta.get("title", book_dir.name))
    book_author = str(meta.get("author", "Unknown"))
    if mode == "bilingual":
        epub_title = f"{book_title} - song ngữ"
    elif mode == "vi":
        epub_title = f"{book_title} (Tiếng Việt)"
    else:
        epub_title = book_title

    en_dir = book_dir / "en"
    vi_dir = book_dir / "vi"
    assets_dir = book_dir / "assets"

    if mode == "en":
        source_files = sorted(en_dir.glob("*.md"))
    else:
        source_files = sorted(vi_dir.glob("*.md"))

    if chapters:
        source_files = [
            p
            for p in source_files
            if any(p.name == c or p.name.startswith(f"{c}-") or p.stem == c for c in chapters)
        ]

    if not source_files:
        raise ValueError(f"No matching chapter files found for mode={mode} in {book_dir}")

    # Collect referenced images from assets/
    image_mapper: dict[str, str] = {}
    image_bytes: dict[str, bytes] = {}
    detected_cover_key: str | None = None
    if assets_dir.exists():
        for img_file in sorted(assets_dir.rglob("*")):
            if img_file.is_file():
                rel_from_assets = img_file.relative_to(assets_dir).as_posix()
                epub_img_path = f"assets/{rel_from_assets}"
                image_mapper[f"../assets/{rel_from_assets}"] = epub_img_path
                image_bytes[epub_img_path] = img_file.read_bytes()
                if detected_cover_key is None and img_file.stem.lower() == "cover":
                    detected_cover_key = epub_img_path

    if cover_path is not None and cover_path.exists():
        ext = cover_path.suffix.lower() or ".jpeg"
        detected_cover_key = f"assets/cover{ext}"
        image_bytes[detected_cover_key] = cover_path.read_bytes()

    if (
        detected_cover_key is not None
        and mode == "bilingual"
        and badge_style != "none"
        and badge_pos != "none"
    ):
        ext = posixpath.splitext(detected_cover_key)[1].lower()
        out_fmt = "PNG" if ext == ".png" else "JPEG"
        try:
            image_bytes[detected_cover_key] = apply_cover_watermark(
                image_bytes[detected_cover_key],
                style=badge_style,
                position=badge_pos,
                label=cover_badge_label,
                output_format=out_fmt,
            )
        except Exception:
            # Keep original cover bytes if image cannot be decoded (e.g. tiny stub in tests)
            pass

    # Build chapter entries: (id, filename_in_oebps, title, xhtml_content)
    chapter_items: list[tuple[str, str, str, str]] = []
    for idx, src_file in enumerate(source_files, start=1):
        if mode == "en":
            md = src_file.read_text(encoding="utf-8")
            title = _extract_heading_title(md, src_file.stem)
            body = markdown_to_xhtml_body(md, image_mapper)
            xhtml = _wrap_xhtml(
                title, body, book_title=book_title, book_author=book_author, lang_label="English"
            )
            chapter_items.append((f"ch{idx}", f"{src_file.stem}.xhtml", title, xhtml))
        elif mode == "vi":
            md = src_file.read_text(encoding="utf-8")
            title = _extract_heading_title(md, src_file.stem)
            body = markdown_to_xhtml_body(md, image_mapper)
            xhtml = _wrap_xhtml(
                title, body, book_title=book_title, book_author=book_author, lang_label="Tiếng Việt"
            )
            chapter_items.append((f"ch{idx}", f"{src_file.stem}.xhtml", title, xhtml))
        elif mode == "bilingual":
            en_file = en_dir / src_file.name
            vi_md = src_file.read_text(encoding="utf-8")
            vi_title = _extract_heading_title(vi_md, src_file.stem)
            if en_file.exists():
                en_md = en_file.read_text(encoding="utf-8")
                en_title = _extract_heading_title(en_md, src_file.stem)
                chapter_items.append(
                    (
                        f"ch{idx}_en",
                        f"{src_file.stem}-en.xhtml",
                        f"{en_title} (EN)",
                        _wrap_xhtml(
                            en_title,
                            markdown_to_xhtml_body(en_md, image_mapper),
                            book_title=book_title,
                            book_author=book_author,
                            lang_label="English",
                        ),
                    )
                )
            chapter_items.append(
                (
                    f"ch{idx}_vi",
                    f"{src_file.stem}-vi.xhtml",
                    f"{vi_title} (VI)",
                    _wrap_xhtml(
                        vi_title,
                        markdown_to_xhtml_body(vi_md, image_mapper),
                        book_title=book_title,
                        book_author=book_author,
                        lang_label="Tiếng Việt",
                    ),
                )
            )
        else:
            raise ValueError(f"Unsupported export mode: {mode}")

    css_text = STYLE_PRESETS.get(style)
    if css_text is None:
        raise ValueError(f"Unsupported style preset: {style}")

    book_uid = f"urn:uuid:{uuid.uuid4()}"

    # Build content.opf
    manifest_lines = [
        '    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
        '    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
        '    <item id="css" href="styles.css" media-type="text/css"/>',
    ]
    spine_lines: list[str] = []
    extra_xhtml: dict[str, str] = {}

    if detected_cover_key is not None:
        manifest_lines.append(
            '    <item id="cover-page" href="cover.xhtml" media-type="application/xhtml+xml"/>'
        )
        spine_lines.append('    <itemref idref="cover-page"/>')
        extra_xhtml["cover.xhtml"] = _wrap_xhtml(
            epub_title,
            f'<div style="text-align:center;margin:0;"><img src="{html.escape(detected_cover_key, quote=True)}" alt="Cover"/></div>',
        )

    for cid, fname, _, _ in chapter_items:
        manifest_lines.append(
            f'    <item id="{cid}" href="{fname}" media-type="application/xhtml+xml"/>'
        )
        spine_lines.append(f'    <itemref idref="{cid}"/>')

    cover_meta_line = ""
    for img_idx, epub_img_path in enumerate(image_bytes):
        mtype, _ = mimetypes.guess_type(epub_img_path)
        mtype = mtype or "image/jpeg"
        is_cover = epub_img_path == detected_cover_key
        item_id = "cover-img" if is_cover else f"img{img_idx}"
        props = ' properties="cover-image"' if is_cover else ""
        if is_cover:
            cover_meta_line = '    <meta name="cover" content="cover-img"/>\n'
        manifest_lines.append(
            f'    <item id="{item_id}" href="{epub_img_path}" media-type="{mtype}"{props}/>'
        )

    opf_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">\n'
        '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'    <dc:identifier id="uid">{book_uid}</dc:identifier>\n'
        f"    <dc:title>{html.escape(epub_title)}</dc:title>\n"
        f"    <dc:creator>{html.escape(book_author)}</dc:creator>\n"
        "    <dc:language>vi</dc:language>\n"
        f"{cover_meta_line}"
        "  </metadata>\n"
        "  <manifest>\n"
        + "\n".join(manifest_lines)
        + "\n  </manifest>\n"
        '  <spine toc="ncx">\n'
        + "\n".join(spine_lines)
        + "\n  </spine>\n"
        "</package>\n"
    )

    # Build toc.ncx
    nav_points = []
    for order, (cid, fname, title, _) in enumerate(chapter_items, start=1):
        nav_points.append(
            f'    <navPoint id="{cid}" playOrder="{order}">\n'
            f"      <navLabel><text>{html.escape(title)}</text></navLabel>\n"
            f'      <content src="{fname}"/>\n'
            "    </navPoint>"
        )
    ncx_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        f'  <head><meta name="dtb:uid" content="{book_uid}"/></head>\n'
        f"  <docTitle><text>{html.escape(epub_title)}</text></docTitle>\n"
        "  <navMap>\n"
        + "\n".join(nav_points)
        + "\n  </navMap>\n"
        "</ncx>\n"
    )

    # Build EPUB3 nav.xhtml
    nav_lis = [
        f'      <li><a href="{fname}">{html.escape(title)}</a></li>'
        for _, fname, title, _ in chapter_items
    ]
    nav_xhtml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">\n'
        "<head><title>Table of Contents</title></head>\n"
        "<body>\n"
        '  <nav epub:type="toc">\n'
        "    <h1>Mục lục</h1>\n"
        "    <ol>\n"
        + "\n".join(nav_lis)
        + "\n    </ol>\n"
        "  </nav>\n"
        "</body>\n"
        "</html>\n"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w") as zf:
        # mimetype MUST be first and uncompressed
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>\n'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
            "  <rootfiles>\n"
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n'
            "  </rootfiles>\n"
            "</container>\n",
            compress_type=zipfile.ZIP_DEFLATED,
        )
        zf.writestr("OEBPS/content.opf", opf_xml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/toc.ncx", ncx_xml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/nav.xhtml", nav_xhtml, compress_type=zipfile.ZIP_DEFLATED)
        zf.writestr("OEBPS/styles.css", css_text, compress_type=zipfile.ZIP_DEFLATED)
        for fname, xhtml in extra_xhtml.items():
            zf.writestr(f"OEBPS/{fname}", xhtml, compress_type=zipfile.ZIP_DEFLATED)
        for _, fname, _, xhtml in chapter_items:
            zf.writestr(f"OEBPS/{fname}", xhtml, compress_type=zipfile.ZIP_DEFLATED)
        for epub_img_path, data in image_bytes.items():
            zf.writestr(f"OEBPS/{epub_img_path}", data, compress_type=zipfile.ZIP_DEFLATED)

    return output_path


def main(argv: Iterable[str] | None = None) -> int:
    argp = argparse.ArgumentParser(description="Export translated/bilingual book to EPUB.")
    argp.add_argument("--book", required=True, type=Path, help="Book directory (e.g. books/watership-down)")
    argp.add_argument(
        "--mode",
        choices=["bilingual", "vi", "en"],
        default="bilingual",
        help="Export mode: bilingual (EN then VI per chapter, default), vi, or en",
    )
    argp.add_argument(
        "--style",
        choices=sorted(STYLE_PRESETS.keys()),
        default="classic",
        help="CSS style preset (default: classic)",
    )
    argp.add_argument(
        "--chapters",
        nargs="*",
        default=None,
        help="Optional chapter numbers or filenames (e.g. 01 02 03)",
    )
    argp.add_argument(
        "--cover",
        type=Path,
        default=None,
        help="Optional custom cover image path (defaults to assets/cover.*)",
    )
    argp.add_argument(
        "--cover-badge-style",
        choices=[*WATERMARK_STYLES, "none"],
        default=None,
        help="Watermark badge style on bilingual cover (defaults to meta.json or 'stamp')",
    )
    argp.add_argument(
        "--cover-badge-pos",
        choices=list(CORNER_POSITIONS),
        default=None,
        help="Corner position for bilingual cover watermark (defaults to meta.json or 'bottom-right')",
    )
    argp.add_argument(
        "--cover-badge-label",
        default="EN / VI",
        help="Text inside cover watermark badge (default: 'EN / VI')",
    )
    argp.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output .epub path (defaults to books/<slug>/bilingual/<slug>-<mode>.epub)",
    )
    args = argp.parse_args(list(argv) if argv is not None else None)

    out_path = args.output
    if out_path is None:
        slug = args.book.name
        out_path = args.book / "bilingual" / f"{slug}-{args.mode}.epub"

    result = export_epub(
        args.book,
        out_path,
        mode=args.mode,
        style=args.style,
        chapters=args.chapters,
        cover_path=args.cover,
        cover_badge_style=args.cover_badge_style,
        cover_badge_pos=args.cover_badge_pos,
        cover_badge_label=args.cover_badge_label,
    )
    print(f"Exported EPUB to {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
