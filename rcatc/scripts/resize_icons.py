#!/usr/bin/env python3
"""Make the client's icon files from rcatc/icon.png with Pillow, in place of ImageMagick.

rcatc-windows.yml used to install ImageMagick from Chocolatey and run `magick` in two steps. This script produces the
same files, at the same sizes and paths, so the build installs nothing but Pillow from PyPI (KICKOFF RRC-WIN2,
ruling 5). Each output, with the `magick` command it replaces:

  res mode (the "magick stuff" step, before the Flutter build), into --out-dir (./res):
    icon.ico           magick icon.png -define icon:auto-resize=256,128,96,64,48,40,32,24,20,16 icon.ico
    tray-icon.ico      magick icon.png -resize 32x32 tray-icon.ico
    32x32.png          magick icon.png -resize 32x32 32x32.png
    64x64.png          magick icon.png -resize 64x64 64x64.png
    128x128.png        magick icon.png -resize 128x128 128x128.png
    128x128@2x.png     magick icon.png -resize 256x256 128x128@2x.png

  assets mode (the "icon stuff" step, after the build), into --out-dir (./rustdesk/data/flutter_assets/assets):
    icon.svg           magick icon.png icon.svg   (an SVG that wraps the PNG at its own size, as base64)
    icon.png           magick icon.png -resize 48x48 icon.png

ICO entries are written as ImageMagick writes them: 32-bit BGRA bitmaps with an AND mask below 256 px, PNG at
256 px, in the order the sizes are listed. Every resize is Lanczos from the source, which must be square and at
least 256x256, so `-resize WxH` (fit within, keep aspect) and an exact WxH are the same thing.

Pillow is pinned in rcatc/scripts/requirements-icons.txt.

Usage:
    python resize_icons.py res    --source res/icon.png --out-dir res
    python resize_icons.py assets --source res/icon.png --out-dir rustdesk/data/flutter_assets/assets
"""

import argparse
import base64
import io
import os
import struct
import sys

from PIL import Image

ICO_SIZES = (256, 128, 96, 64, 48, 40, 32, 24, 20, 16)
MIN_SOURCE = 256


def load_source(path):
    im = Image.open(path)
    im.load()
    w, h = im.size
    if w != h:
        raise SystemExit(f"::error::{path} is {w}x{h}; the icon must be square.")
    if w < MIN_SOURCE:
        raise SystemExit(f"::error::{path} is {w}x{h}; the icon must be at least {MIN_SOURCE}x{MIN_SOURCE}.")
    return im.convert("RGBA")


def resized(src, size):
    if src.size == (size, size):
        return src.copy()
    return src.resize((size, size), Image.Resampling.LANCZOS)


def png_bytes(im):
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def bmp_entry(im):
    """A 32-bit icon DIB: BITMAPINFOHEADER (height doubled), bottom-up BGRA rows, then the 1-bit AND mask."""
    w, h = im.size
    pixels = im.tobytes("raw", "BGRA", 0, -1)  # rows bottom-up
    alpha = im.getchannel("A").tobytes("raw", "L", 0, -1)
    mask_stride = ((w + 31) // 32) * 4
    mask = bytearray(mask_stride * h)
    for y in range(h):
        row = alpha[y * w:(y + 1) * w]
        for x in range(w):
            if row[x] == 0:  # fully transparent pixels are masked, for consumers that ignore alpha
                mask[y * mask_stride + x // 8] |= 0x80 >> (x % 8)
    header = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0)
    return header + pixels + bytes(mask)


def ico_bytes(src, sizes):
    entries = []
    for s in sizes:
        im = resized(src, s)
        entries.append((s, png_bytes(im) if s >= 256 else bmp_entry(im)))
    out = io.BytesIO()
    out.write(struct.pack("<HHH", 0, 1, len(entries)))
    offset = 6 + 16 * len(entries)
    for s, data in entries:
        dim = 0 if s >= 256 else s
        out.write(struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    for _, data in entries:
        out.write(data)
    return out.getvalue()


def svg_bytes(src):
    w, h = src.size
    b64 = base64.b64encode(png_bytes(src)).decode("ascii")
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
        f'<svg version="1.1" xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
        f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
        f'  <image width="{w}" height="{h}" x="0" y="0" xlink:href="data:image/png;base64,{b64}"/>\n'
        "</svg>\n"
    ).encode("ascii")


def outputs(mode, src):
    """(file name, description, bytes) for each output of the mode."""
    if mode == "res":
        return [
            ("icon.ico", "ICO " + ",".join(str(s) for s in ICO_SIZES), ico_bytes(src, ICO_SIZES)),
            ("tray-icon.ico", "ICO 32", ico_bytes(src, (32,))),
            ("32x32.png", "PNG 32x32", png_bytes(resized(src, 32))),
            ("64x64.png", "PNG 64x64", png_bytes(resized(src, 64))),
            ("128x128.png", "PNG 128x128", png_bytes(resized(src, 128))),
            ("128x128@2x.png", "PNG 256x256", png_bytes(resized(src, 256))),
        ]
    return [
        ("icon.svg", f"SVG {src.width}x{src.height} wrapping the PNG", svg_bytes(src)),
        ("icon.png", "PNG 48x48", png_bytes(resized(src, 48))),
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("res", "assets"))
    parser.add_argument("--source", required=True, help="the square icon PNG, 256 px or larger")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args(argv)

    src = load_source(args.source)
    os.makedirs(args.out_dir, exist_ok=True)
    for name, desc, data in outputs(args.mode, src):
        path = os.path.join(args.out_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        print(f"{path}: {desc}, {len(data)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
