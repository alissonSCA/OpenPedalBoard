"""Gera openpedalboard.ico (Windows) e openpedalboard.icns (macOS) a partir dos PNGs do app.

Uso: python packaging/make_icons.py  (saída em packaging/build-icons/)
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "src" / "openpedalboard" / "gui" / "icons"
OUT = Path(__file__).resolve().parent / "build-icons"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    big = Image.open(ICONS / "openpedalboard-512.png").convert("RGBA")
    big.save(OUT / "openpedalboard.ico",
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    big.save(OUT / "openpedalboard.icns")
    big.resize((256, 256), Image.LANCZOS).save(OUT / "openpedalboard.png")
    print(f"Ícones gerados em {OUT}")


if __name__ == "__main__":
    main()
