"""生成缺失的灵宠/商店占位 webp (开发期用, 不参与运行时).

用法:
    python3 scripts/gen_pet_placeholders.py
    python3 scripts/gen_pet_placeholders.py --force
"""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / "app" / "static" / "assets"
CREAM = (232, 242, 247)  # BGR
INK = (60, 70, 90)


def _draw(rel: str, w: int, h: int, label: str, force: bool) -> None:
    path = BASE / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not force:
        return
    img = np.full((h, w, 3), CREAM, np.uint8)
    cv2.rectangle(img, (8, 8), (w - 9, h - 9), (180, 190, 200), 3)
    size = max(16, min(w, h) // 8)
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, size / 32, 3)
    cv2.putText(
        img, label, ((w - tw) // 2, (h + th) // 2),
        cv2.FONT_HERSHEY_SIMPLEX, size / 32, INK, 3, cv2.LINE_AA,
    )
    cv2.imwrite(str(path), img, [cv2.IMWRITE_WEBP_QUALITY, 82])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    _draw("gems/gem.webp", 256, 256, "GEM", args.force)
    _draw("shop/merchant.webp", 512, 768, "MERCHANT", args.force)
    _draw("shop/chest_full.webp", 512, 512, "CHEST FULL", args.force)
    _draw("shop/chest_empty.webp", 512, 512, "CHEST EMPTY", args.force)
    _draw("items/energy_stone.webp", 256, 256, "ENERGY", args.force)
    _draw("items/divine_egg.webp", 256, 256, "DIVINE EGG", args.force)
    _draw("items/genesis_thunder.webp", 256, 256, "THUNDER", args.force)
    _draw("pets/fox/egg_stage_0.webp", 512, 512, "EGG", args.force)
    _draw("pets/fox/egg_ready.webp", 512, 512, "EGG READY", args.force)
    for i in range(1, 10):
        _draw(f"pets/fox/fox_tail_{i:02d}.webp", 512, 512, f"FOX {i} TAIL", args.force)


if __name__ == "__main__":
    main()
