"""Flexible book translator supporting chapter, paragraph, and batch modes.

Default mode is ``chapter`` (one API call per chapter). Use ``--mode paragraph``
for 1-by-1 paragraph translation or ``--mode batch --batch-size N`` to translate
groups of ``N`` blocks at a time with rolling context.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Iterable


DEFAULT_PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "translate_chapter.md"
STYLES_DIR = Path(__file__).resolve().parents[2] / "prompts" / "styles"


def load_style_preset(style_preset: str | None) -> str:
    """Load a style preset markdown file by name (in prompts/styles/) or file path."""
    if not style_preset:
        return ""
    candidate = Path(style_preset)
    if not candidate.exists():
        name = style_preset[:-3] if style_preset.endswith(".md") else style_preset
        candidate = STYLES_DIR / f"{name}.md"
    if not candidate.exists():
        available = sorted(p.stem for p in STYLES_DIR.glob("*.md")) if STYLES_DIR.exists() else []
        raise FileNotFoundError(
            f"Style preset '{style_preset}' not found. Available: {', '.join(available)}"
        )
    return candidate.read_text(encoding="utf-8").strip()


def load_dotenv(env_path: Path) -> None:
    """Load key=value pairs from ``.env`` into ``os.environ`` if not already set."""
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def split_markdown_blocks(text: str) -> list[str]:
    """Split Markdown text into logical blocks (headings, blockquotes, paragraphs)."""
    blocks: list[str] = []
    current: list[str] = []
    for line in text.splitlines():
        if line.strip() == "":
            if current:
                blocks.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return blocks


def chunk_blocks(blocks: list[str], mode: str, batch_size: int = 5) -> list[list[str]]:
    """Group Markdown blocks according to ``mode`` (chapter, paragraph, batch)."""
    if mode == "chapter":
        return ["\n\n".join(blocks)] if blocks else []
    if mode == "paragraph":
        return [[blk] for blk in blocks]
    if mode == "batch":
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        return [blocks[i : i + batch_size] for i in range(0, len(blocks), batch_size)]
    raise ValueError(f"Unsupported translation mode: {mode}")


def render_prompt(
    template: str,
    meta: dict,
    glossary: dict,
    source_text: str,
    prev_context: str | None = None,
    style_instructions: str = "",
) -> str:
    """Render the translation prompt template with book metadata and glossary."""
    context_section = ""
    if prev_context:
        context_section = (
            "## Ngữ cảnh đoạn vừa dịch trước đó (để giữ mạch văn & xưng hô)\n"
            f"{prev_context}\n"
        )
    style_section = f"{style_instructions}\n\n" if style_instructions else ""
    rendered = template
    rendered = rendered.replace("{{title}}", str(meta.get("title", "")))
    rendered = rendered.replace("{{author}}", str(meta.get("author", "")))
    rendered = rendered.replace("{{genre}}", str(meta.get("genre", "")))
    rendered = rendered.replace("{{tone}}", str(meta.get("tone", "")))
    rendered = rendered.replace("{{style_instructions}}", style_section)
    rendered = rendered.replace(
        "{{glossary}}", json.dumps(glossary, ensure_ascii=False, indent=2)
    )
    rendered = rendered.replace("{{context_section}}", context_section)
    rendered = rendered.replace("{{source_text}}", source_text)
    return rendered


def call_gemini_api(prompt: str, model: str, api_key: str) -> str:
    """Call Google Gemini generateContent REST API using stdlib urllib."""
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API error {exc.code}: {detail}") from exc

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Empty response from Gemini API: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def call_openai_api(prompt: str, model: str, api_key: str) -> str:
    """Call OpenAI Chat Completions REST API using stdlib urllib."""
    url = "https://api.openai.com/v1/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"OpenAI API error {exc.code}: {detail}") from exc

    return data["choices"][0]["message"]["content"].strip()


def default_llm_call(prompt: str, model_override: str | None = None) -> str:
    """Dispatch to Gemini or OpenAI based on configured environment variables."""
    model = model_override or os.environ.get("TRANSLATOR_MODEL", "gemini-2.5-flash")
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if gemini_key:
        return call_gemini_api(prompt, model, gemini_key)
    if openai_key:
        return call_openai_api(prompt, model, openai_key)
    raise RuntimeError(
        "No API key found. Set GEMINI_API_KEY or OPENAI_API_KEY in .env or environment."
    )


def translate_chapter_text(
    en_text: str,
    meta: dict,
    glossary: dict,
    template: str,
    llm_fn: Callable[[str], str],
    *,
    mode: str = "chapter",
    batch_size: int = 5,
    style_instructions: str = "",
) -> str:
    """Translate one chapter's Markdown text using ``chapter``, ``paragraph``, or ``batch``."""
    blocks = split_markdown_blocks(en_text)
    if not blocks:
        return ""

    if mode == "chapter":
        prompt = render_prompt(
            template, meta, glossary, en_text.strip(), style_instructions=style_instructions
        )
        return llm_fn(prompt).strip() + "\n"

    chunks = chunk_blocks(blocks, mode=mode, batch_size=batch_size)
    translated_parts: list[str] = []
    prev_context: str | None = None

    for chunk in chunks:
        assert isinstance(chunk, list)
        # Skip pure horizontal rules without wasting an API call
        if len(chunk) == 1 and re.fullmatch(r"[-*_]{3,}", chunk[0].strip()):
            translated_parts.append(chunk[0].strip())
            continue

        chunk_text = "\n\n".join(chunk)
        prompt = render_prompt(
            template,
            meta,
            glossary,
            chunk_text,
            prev_context=prev_context,
            style_instructions=style_instructions,
        )
        vi_chunk = llm_fn(prompt).strip()
        translated_parts.append(vi_chunk)
        # Keep the last ~500 chars of translated output as rolling context
        prev_context = vi_chunk[-500:]

    return "\n\n".join(translated_parts).rstrip() + "\n"


def select_chapter_files(
    en_dir: Path, chapters: list[str] | None = None
) -> list[Path]:
    """Select chapter files in ``en_dir`` matching optional prefixes/filenames."""
    all_files = sorted(p for p in en_dir.glob("*.md") if p.is_file())
    if not chapters:
        return all_files
    selected: list[Path] = []
    for p in all_files:
        if any(p.name == c or p.name.startswith(f"{c}-") or p.stem == c for c in chapters):
            selected.append(p)
    return selected


def translate_book(
    book_dir: Path,
    *,
    mode: str = "chapter",
    batch_size: int = 5,
    chapters: list[str] | None = None,
    model: str | None = None,
    style_preset: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    prompt_path: Path = DEFAULT_PROMPT_PATH,
    llm_fn: Callable[[str], str] | None = None,
) -> list[Path]:
    """Translate selected chapters in ``book_dir/en`` into ``book_dir/vi``."""
    en_dir = book_dir / "en"
    vi_dir = book_dir / "vi"
    meta_path = book_dir / "meta.json"
    glossary_path = book_dir / "glossary.json"

    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    glossary = (
        json.loads(glossary_path.read_text(encoding="utf-8"))
        if glossary_path.exists()
        else {}
    )
    resolved_preset = style_preset if style_preset is not None else meta.get("style_preset")
    style_instructions = load_style_preset(resolved_preset)
    template = prompt_path.read_text(encoding="utf-8")

    targets = select_chapter_files(en_dir, chapters)
    pending: list[tuple[Path, Path]] = []
    for en_file in targets:
        vi_file = vi_dir / en_file.name
        if vi_file.exists() and not force:
            continue
        pending.append((en_file, vi_file))

    if dry_run:
        return [vi_file for _, vi_file in pending]

    vi_dir.mkdir(parents=True, exist_ok=True)
    caller = llm_fn or (lambda prompt: default_llm_call(prompt, model_override=model))
    written: list[Path] = []

    for en_file, vi_file in pending:
        en_text = en_file.read_text(encoding="utf-8")
        vi_text = translate_chapter_text(
            en_text,
            meta,
            glossary,
            template,
            caller,
            mode=mode,
            batch_size=batch_size,
            style_instructions=style_instructions,
        )
        vi_file.write_text(vi_text, encoding="utf-8")
        written.append(vi_file)

    if meta_path.exists() and written:
        numbered_vi = [
            p for p in vi_dir.glob("*.md") if re.match(r"^(0[1-9]|[1-9]\d)-", p.name)
        ]
        meta["translated_chapters"] = len(numbered_vi)
        meta_path.write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    return written


def main(argv: Iterable[str] | None = None) -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    argp = argparse.ArgumentParser(
        description="Translate book chapters from en/ to vi/."
    )
    argp.add_argument(
        "--book", required=True, type=Path, help="Path to book directory (e.g. books/watership-down)"
    )
    argp.add_argument(
        "--mode",
        choices=["chapter", "paragraph", "batch"],
        default="chapter",
        help="Translation granularity: chapter (default), paragraph, or batch",
    )
    argp.add_argument(
        "--batch-size",
        type=int,
        default=5,
        help="Number of paragraphs/blocks per call when --mode=batch (default: 5)",
    )
    argp.add_argument(
        "--chapters",
        nargs="*",
        default=None,
        help="Optional chapter numbers or filenames (e.g. 02 03)",
    )
    argp.add_argument(
        "--model",
        default=None,
        help="Override LLM model (e.g. gemini-2.5-pro, gpt-4o); defaults to TRANSLATOR_MODEL in .env",
    )
    argp.add_argument(
        "--style-preset",
        default=None,
        help="Style preset name in prompts/styles/ (e.g. literary-fiction, modern-fiction, non-fiction) or .md path",
    )
    argp.add_argument(
        "--force", action="store_true", help="Overwrite existing vi/ files"
    )
    argp.add_argument(
        "--dry-run", action="store_true", help="Preview pending chapters without translating"
    )
    args = argp.parse_args(list(argv) if argv is not None else None)

    result = translate_book(
        args.book,
        mode=args.mode,
        batch_size=args.batch_size,
        chapters=args.chapters,
        model=args.model,
        style_preset=args.style_preset,
        force=args.force,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print(f"[dry-run] {len(result)} chapters pending ({args.mode} mode):")
        for f in result:
            print(f"  - {f.name}")
    else:
        print(f"Translated {len(result)} chapters into {args.book / 'vi'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
