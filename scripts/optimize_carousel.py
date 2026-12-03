#!/usr/bin/env python3
"""Create lossless WebP delivery copies of the five approved JUKA hero PNGs.

Original PNG files are never modified or removed. The output is accepted only
when Pillow decodes it to exactly the same RGBA pixels as its source.
"""
from pathlib import Path
from PIL import Image, ImageChops
import sys

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
NAMES = [f"slide{i}" for i in range(1, 6)]


def main() -> int:
    failures = []
    for name in NAMES:
        source = STATIC / f"{name}.png"
        output = STATIC / f"{name}.webp"
        if not source.is_file():
            failures.append(f"Missing original: {source}")
            continue

        with Image.open(source) as original:
            rgba = original.convert("RGBA")
            rgba.save(output, "WEBP", lossless=True, quality=100, method=6)

        with Image.open(output) as converted:
            actual = converted.convert("RGBA")
            if actual.size != rgba.size or ImageChops.difference(rgba, actual).getbbox():
                failures.append(f"Pixel verification failed: {name}")
                output.unlink(missing_ok=True)
                continue

        before, after = source.stat().st_size, output.stat().st_size
        print(f"{name}: pixel-identical; PNG={before:,} bytes WebP={after:,} bytes")
    if failures:
        print("\n".join(failures), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
