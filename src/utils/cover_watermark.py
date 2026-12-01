"""Add customizable bilingual (EN/VI) corner watermarks/badges to book cover images.

Supports 4 visual styles (``ribbon``, ``pill``, ``stamp``, ``glass``) and
4 corner positions (``bottom-right``, ``bottom-left``, ``top-right``, ``top-left``),
plus ``none`` to pass the original cover through untouched.
"""

from __future__ import annotations

import argparse
import io
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont


WATERMARK_STYLES = ("pill", "stamp", "ribbon", "glass")
CORNER_POSITIONS = ("bottom-right", "bottom-left", "top-right", "top-left", "none")

_FONT_CANDIDATES = [
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/SFCompact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            try:
                # index=1 on HelveticaNeue.ttc / Helvetica.ttc is Bold on macOS
                idx = 1 if path.endswith(".ttc") else 0
                return ImageFont.truetype(path, size=size, index=idx)
            except Exception:
                try:
                    return ImageFont.truetype(path, size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def _text_size(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont
) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return int(bbox[2] - bbox[0]), int(bbox[3] - bbox[1]), int(bbox[0]), int(bbox[1])


def _corner_coords(
    width: int,
    height: int,
    box_w: int,
    box_h: int,
    margin: int,
    position: str,
) -> tuple[int, int]:
    if position == "bottom-right":
        return width - box_w - margin, height - box_h - margin
    if position == "bottom-left":
        return margin, height - box_h - margin
    if position == "top-right":
        return width - box_w - margin, margin
    if position == "top-left":
        return margin, margin
    raise ValueError(f"Unsupported corner position: {position}")


def _draw_pill_or_stamp_or_glass(
    base: Image.Image,
    style: str,
    position: str,
    label: str,
) -> Image.Image:
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_size = max(16, int(min(w, h) * 0.045))
    font = _load_font(font_size)
    tw, th, bx0, by0 = _text_size(draw, label, font)

    pad_x = int(font_size * 0.92)
    pad_y = int(font_size * 0.52)
    margin = max(14, int(min(w, h) * 0.04))

    dot_space = int(font_size * 0.7) if style == "pill" else 0
    box_w = tw + pad_x * 2 + dot_space
    box_h = th + pad_y * 2
    x0, y0 = _corner_coords(w, h, box_w, box_h, margin, position)
    x1, y1 = x0 + box_w, y0 + box_h

    if style == "pill":
        radius = box_h // 2
        # Soft drop shadow
        draw.rounded_rectangle(
            [x0 + 2, y0 + 3, x1 + 2, y1 + 3], radius=radius, fill=(0, 0, 0, 95)
        )
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=radius,
            fill=(24, 24, 28, 220),
            outline=(212, 175, 55, 220),
            width=max(1, font_size // 12),
        )
        dot_r = max(3, font_size // 5)
        dot_cx = x0 + pad_x + dot_r
        dot_cy = y0 + box_h // 2
        draw.ellipse(
            [dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r],
            fill=(212, 175, 55, 255),
        )
        tx = x0 + pad_x + dot_space - bx0
        ty = y0 + (box_h - th) // 2 - by0
        draw.text((tx, ty), label, font=font, fill=(255, 255, 255, 250))

    elif style == "stamp":
        radius = max(4, font_size // 3)
        draw.rounded_rectangle(
            [x0 + 2, y0 + 3, x1 + 2, y1 + 3], radius=radius, fill=(0, 0, 0, 75)
        )
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=radius,
            fill=(247, 243, 233, 235),
            outline=(115, 86, 45, 240),
            width=max(2, font_size // 10),
        )
        tx = x0 + (box_w - tw) // 2 - bx0
        ty = y0 + (box_h - th) // 2 - by0
        draw.text((tx, ty), label, font=font, fill=(115, 86, 45, 255))

    elif style == "glass":
        radius = max(6, font_size // 2)
        draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=radius,
            fill=(20, 22, 26, 150),
            outline=(255, 255, 255, 165),
            width=max(1, font_size // 14),
        )
        tx = x0 + (box_w - tw) // 2 - bx0
        ty = y0 + (box_h - th) // 2 - by0
        draw.text((tx, ty), label, font=font, fill=(255, 255, 255, 235))

    return Image.alpha_composite(base.convert("RGBA"), overlay)


def _draw_ribbon(
    base: Image.Image,
    position: str,
    label: str,
) -> Image.Image:
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    band_size = max(115, int(min(w, h) * 0.35))
    ribbon_thick = max(30, int(band_size * 0.30))
    font_size = max(16, int(ribbon_thick * 0.56))
    font = _load_font(font_size)

    # Render horizontal ribbon strip on a larger canvas then rotate 45 deg
    strip_w = band_size * 2
    strip = Image.new("RGBA", (strip_w, ribbon_thick), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(strip)
    sdraw.rectangle([0, 0, strip_w, ribbon_thick], fill=(138, 46, 38, 238))
    # Thin gold trim lines along top & bottom edges
    trim = max(1, ribbon_thick // 16)
    sdraw.rectangle([0, trim, strip_w, trim * 2], fill=(235, 200, 120, 210))
    sdraw.rectangle(
        [0, ribbon_thick - trim * 2, strip_w, ribbon_thick - trim],
        fill=(235, 200, 120, 210),
    )

    tw, th, bx0, by0 = _text_size(sdraw, label, font)
    tx = (strip_w - tw) // 2 - bx0
    ty = (ribbon_thick - th) // 2 - by0
    sdraw.text((tx, ty), label, font=font, fill=(255, 250, 240, 255))

    angle_map = {
        "bottom-right": 45,
        "top-left": 45,
        "bottom-left": -45,
        "top-right": -45,
    }
    rotated = strip.rotate(angle_map[position], expand=True, resample=Image.Resampling.BICUBIC)
    rw, rh = rotated.size
    offset = int(band_size * 0.42)

    if position == "bottom-right":
        px, py = w - rw // 2 - offset, h - rh // 2 - offset
    elif position == "bottom-left":
        px, py = -rw // 2 + offset, h - rh // 2 - offset
    elif position == "top-right":
        px, py = w - rw // 2 - offset, -rh // 2 + offset
    elif position == "top-left":
        px, py = -rw // 2 + offset, -rh // 2 + offset
    else:
        raise ValueError(f"Unsupported corner position: {position}")

    overlay.alpha_composite(rotated, dest=(px, py))
    return Image.alpha_composite(base.convert("RGBA"), overlay)


def apply_cover_watermark(
    image_bytes: bytes,
    *,
    style: str = "stamp",
    position: str = "bottom-right",
    label: str = "EN / VI",
    output_format: str = "JPEG",
) -> bytes:
    """Apply a bilingual corner watermark to ``image_bytes`` and return encoded bytes."""
    if style == "none" or position == "none":
        return image_bytes
    if style not in WATERMARK_STYLES:
        raise ValueError(f"Unsupported watermark style: {style}")
    if position not in CORNER_POSITIONS:
        raise ValueError(f"Unsupported corner position: {position}")

    base = Image.open(io.BytesIO(image_bytes))
    if style == "ribbon":
        result = _draw_ribbon(base, position, label)
    else:
        result = _draw_pill_or_stamp_or_glass(base, style, position, label)

    buf = io.BytesIO()
    fmt = output_format.upper()
    if fmt in {"JPG", "JPEG"}:
        result.convert("RGB").save(buf, format="JPEG", quality=92)
    else:
        result.save(buf, format=fmt)
    return buf.getvalue()


def create_style_comparison_grid(
    cover_path: Path,
    output_dir: Path,
    *,
    position: str = "bottom-right",
    label: str = "EN / VI",
) -> tuple[list[Path], Path]:
    """Generate individual preview covers for all styles plus a 2x2 comparison grid."""
    output_dir.mkdir(parents=True, exist_ok=True)
    raw = cover_path.read_bytes()
    previews: list[Path] = []
    tiles: list[tuple[str, Image.Image]] = []

    for style in WATERMARK_STYLES:
        out_bytes = apply_cover_watermark(
            raw, style=style, position=position, label=label, output_format="PNG"
        )
        out_file = output_dir / f"cover-{style}-{position}.png"
        out_file.write_bytes(out_bytes)
        previews.append(out_file)
        tiles.append((style, Image.open(io.BytesIO(out_bytes)).convert("RGB")))

    # Build 2x2 grid with labels above each cover
    tile_w, tile_h = tiles[0][1].size
    pad = 28
    header_h = 36
    grid_w = tile_w * 2 + pad * 3
    grid_h = (tile_h + header_h) * 2 + pad * 3
    grid = Image.new("RGB", (grid_w, grid_h), (245, 244, 240))
    gdraw = ImageDraw.Draw(grid)
    title_font = _load_font(22)

    for idx, (style, tile_img) in enumerate(tiles):
        col = idx % 2
        row = idx // 2
        gx = pad + col * (tile_w + pad)
        gy = pad + row * (tile_h + header_h + pad)
        gdraw.text((gx, gy), f"Style: {style} ({position})", font=title_font, fill=(45, 45, 45))
        grid.paste(tile_img, (gx, gy + header_h))

    grid_path = output_dir / f"comparison-grid-{position}.png"
    grid.save(grid_path, format="PNG")
    return previews, grid_path


def main(argv: Iterable[str] | None = None) -> int:
    argp = argparse.ArgumentParser(description="Apply or preview bilingual cover watermarks.")
    argp.add_argument("--input", required=True, type=Path, help="Source cover image path")
    argp.add_argument("--output", required=True, type=Path, help="Output image or directory (with --preview-all)")
    argp.add_argument("--style", choices=[*WATERMARK_STYLES, "none"], default="stamp")
    argp.add_argument("--position", choices=list(CORNER_POSITIONS), default="bottom-right")
    argp.add_argument("--label", default="EN / VI")
    argp.add_argument("--preview-all", action="store_true", help="Generate all 4 styles + comparison grid into --output dir")
    args = argp.parse_args(list(argv) if argv is not None else None)

    if args.preview_all:
        previews, grid = create_style_comparison_grid(
            args.input, args.output, position=args.position, label=args.label
        )
        print(f"Generated {len(previews)} style previews and grid: {grid}")
        return 0

    ext = args.output.suffix.lower().lstrip(".")
    fmt = "PNG" if ext == "png" else "JPEG"
    out_bytes = apply_cover_watermark(
        args.input.read_bytes(),
        style=args.style,
        position=args.position,
        label=args.label,
        output_format=fmt,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(out_bytes)
    print(f"Wrote watermarked cover to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
