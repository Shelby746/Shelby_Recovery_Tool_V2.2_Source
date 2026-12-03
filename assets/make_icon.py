"""Write the icon and logo files from ui.brand.

Run from the project root:

    python assets/make_icon.py"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
sys.path.insert(0, str(PROJECT))

from PySide6.QtGui import QImage  # noqa: E402

from ui import brand  # noqa: E402

ICON_DIR = ROOT / "icons"
LOGO_DIR = ROOT / "logo"
SIZES = (16, 24, 32, 48, 64, 96, 128, 256)


def to_pil(image: QImage) -> Image.Image:
    image = image.convertToFormat(QImage.Format_RGBA8888)
    data = bytes(image.constBits())
    return Image.frombytes("RGBA", (image.width(), image.height()), data)


def main() -> None:
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    LOGO_DIR.mkdir(parents=True, exist_ok=True)

    master = to_pil(brand.tile_image(256))
    frames = [to_pil(brand.tile_image(size)) for size in SIZES]
    master.save(
        ICON_DIR / "app.ico",
        format="ICO",
        sizes=[(size, size) for size in SIZES],
        append_images=frames[:-1],
    )
    master.save(ICON_DIR / "app.png")
    to_pil(brand.tile_image(512)).save(LOGO_DIR / "logo.png")
    to_pil(brand.mark_image(512)).save(LOGO_DIR / "mark_white.png")

    print(f"Wrote {ICON_DIR / 'app.ico'}")
    print(f"Wrote {ICON_DIR / 'app.png'}")
    print(f"Wrote {LOGO_DIR / 'logo.png'}")
    print(f"Wrote {LOGO_DIR / 'mark_white.png'}")


if __name__ == "__main__":
    main()
