"""Generate the macOS AppIcon.icns bundle icon for ReadView using Pillow and iconutil."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw


def _lerp(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def render_base_icon(size: int = 1024) -> Image.Image:
    """Render the 书问 Readview geometric squircle icon matching `docs/visual/brand/assets/readview-app-icon.svg`."""
    # Supersample at 2x for crisp antialiased strokes and corners
    ss = size * 2
    s = ss / 1024.0
    img = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))

    # 1. Vertical gradient background (#22594C -> #13352D) clipped to macOS Squircle
    grad = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    grad_draw = ImageDraw.Draw(grad)
    top_rgb = (34, 89, 76)   # #22594C
    bot_rgb = (19, 53, 45)   # #13352D
    x0, y0, x1, y1 = int(round(64 * s)), int(round(64 * s)), int(round(960 * s)), int(round(960 * s))
    radius = int(round(208 * s))
    for y in range(y0, y1 + 1):
        t = (y - y0) / max(1, (y1 - y0))
        color = (
            _lerp(top_rgb[0], bot_rgb[0], t),
            _lerp(top_rgb[1], bot_rgb[1], t),
            _lerp(top_rgb[2], bot_rgb[2], t),
            255,
        )
        grad_draw.line([(x0, y), (x1, y)], fill=color)

    mask = Image.new("L", (ss, ss), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # Subtle inner border highlight (clipped cleanly to the squircle silhouette)
    hl_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    hl_draw = ImageDraw.Draw(hl_layer)
    hl_draw.rounded_rectangle(
        (x0, y0, x1, y1),
        radius=radius,
        outline=(255, 255, 255, 36),
        width=max(2, int(round(8 * s))),
    )
    hl_layer.putalpha(Image.eval(hl_layer.getchannel("A"), lambda a: a))
    img = Image.alpha_composite(img, Image.composite(hl_layer, Image.new("RGBA", (ss, ss), (0, 0, 0, 0)), mask))

    # 2. Geometric book frame on 512x512 grid -> translate(128, 128) scale(1.5)
    def tx(x: float) -> float:
        return (128.0 + x * 1.5) * s

    def ty(y: float) -> float:
        return (128.0 + y * 1.5) * s

    paper = (250, 248, 243, 255)   # #FAF8F3
    amber = (212, 134, 47, 255)    # #D4862F
    sw_frame = max(2, int(round(24 * 1.5 * s)))
    sw_line = max(2, int(round(22 * 1.5 * s)))
    half = sw_frame / 2.0

    # Outer rounded frame rendered cleanly onto an RGBA layer, then punch the top-right viewfinder cutout
    frame_layer = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    fd = ImageDraw.Draw(frame_layer)
    outer_box = (tx(104) - half, ty(80) - half, tx(408) + half, ty(432) + half)
    fd.rounded_rectangle(
        outer_box,
        radius=int(round((32 + 12) * 1.5 * s)),
        outline=paper,
        width=sw_frame,
    )
    # Spine vertical line (x=166, y=80..432)
    fd.rectangle((tx(166) - half, ty(80), tx(166) + half, ty(432)), fill=paper)

    # Punch exact top-right viewfinder gaps:
    # - top gap: x in [332, 368] at y=80
    fd.rectangle((tx(332), ty(80) - sw_frame, tx(368), ty(80) + sw_frame), fill=(0, 0, 0, 0))
    # - right gap: y in [144, 176] at x=408
    fd.rectangle((tx(408) - sw_frame, ty(144), tx(408) + sw_frame, ty(176)), fill=(0, 0, 0, 0))

    # Three interior page lines (middle line is Warm Amber #D4862F)
    lh = sw_line / 2.0
    fd.rectangle((tx(220), ty(192) - lh, tx(352), ty(192) + lh), fill=paper)
    fd.rectangle((tx(220), ty(244) - lh, tx(352), ty(244) + lh), fill=amber)
    fd.rectangle((tx(220), ty(296) - lh, tx(312), ty(296) + lh), fill=paper)

    img = Image.alpha_composite(img, frame_layer)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def build_icns(output_icns: Path) -> None:
    """Create a .iconset directory and compile it to .icns using iconutil."""
    output_icns = output_icns.resolve()
    output_icns.parent.mkdir(parents=True, exist_ok=True)

    base = render_base_icon(1024)
    specs = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        iconset_dir = Path(tmpdir) / "AppIcon.iconset"
        iconset_dir.mkdir(parents=True, exist_ok=True)
        for filename, px in specs:
            resized = base if px == 1024 else base.resize((px, px), Image.Resampling.LANCZOS)
            resized.save(iconset_dir / filename, format="PNG")

        subprocess.run(
            ["iconutil", "-c", "icns", str(iconset_dir), "-o", str(output_icns)],
            check=True,
        )


def build_ico(output_ico: Path) -> None:
    """Create a multi-size Windows .ico file."""
    output_ico = output_ico.resolve()
    output_ico.parent.mkdir(parents=True, exist_ok=True)
    base = render_base_icon(1024)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(output_ico, format="ICO", sizes=sizes)


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python3 desktop/make_icon.py <output.icns|output.ico>", file=sys.stderr)
        return 2
    target = Path(sys.argv[1])
    if target.suffix.lower() == ".ico":
        build_ico(target)
    else:
        build_icns(target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
