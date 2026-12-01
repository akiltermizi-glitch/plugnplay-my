"""Generate multi-size app.ico and web/admin logo.png from assets/logo_original.jpg."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT_DIR = Path(__file__).resolve().parent.parent
ORIG_LOGO = ROOT_DIR / "assets" / "logo_original.jpg"
OUT_ICO = ROOT_DIR / "assets" / "app.ico"
OUT_WEB_PNG = ROOT_DIR / "web" / "assets" / "logo.png"
OUT_ADMIN_PNG = ROOT_DIR / "admin" / "logo.png"


def make_circular_rgba(src_path: Path, size: int = 512) -> Image.Image:
    """Center-crop uploaded logo to square, resize cleanly, and apply circular alpha mask."""
    img = Image.open(src_path).convert("RGBA")
    w, h = img.size
    side = min(w, h)
    left = (w - side) // 2
    top = (h - side) // 2
    img = img.crop((left, top, left + side, top + side))

    # Slight trim (6%) to focus tightly on the dark circular badge
    trim = int(side * 0.055)
    img = img.crop((trim, trim, side - trim, side - trim))
    img = img.resize((size, size), Image.Resampling.LANCZOS)

    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((2, 2, size - 3, size - 3), fill=255)
    img.putalpha(mask)
    return img


def main() -> None:
    if not ORIG_LOGO.exists():
        raise SystemExit(f"Logo asal tidak dijumpai: {ORIG_LOGO}")

    OUT_ICO.parent.mkdir(parents=True, exist_ok=True)
    OUT_WEB_PNG.parent.mkdir(parents=True, exist_ok=True)
    OUT_ADMIN_PNG.parent.mkdir(parents=True, exist_ok=True)

    base = make_circular_rgba(ORIG_LOGO, 512)

    web_png = base.resize((256, 256), Image.Resampling.LANCZOS)
    web_png.save(OUT_WEB_PNG, format="PNG")

    admin_png = base.resize((128, 128), Image.Resampling.LANCZOS)
    admin_png.save(OUT_ADMIN_PNG, format="PNG")

    base.save(
        OUT_ICO,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )

    print(f"[OK] ICO  : {OUT_ICO} ({OUT_ICO.stat().st_size} bytes)")
    print(f"[OK] WEB  : {OUT_WEB_PNG} ({OUT_WEB_PNG.stat().st_size} bytes)")
    print(f"[OK] ADMIN: {OUT_ADMIN_PNG} ({OUT_ADMIN_PNG.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
