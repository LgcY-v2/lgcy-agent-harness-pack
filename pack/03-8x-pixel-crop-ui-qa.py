"""Zero-dependency 8x hard-pixel crop, settle-diff, and blind A/B UI QA helper.

Implements the companion tooling for `03-8x-pixel-crop-ui-qa-protocol.md`:
- `crop`: nearest-neighbor Nx crop (default 8x) with zero bilinear blur
- `diff`: exact pixel delta + highlighted 8x side-by-side visual diff (rest vs +300ms settle or before/after)
- `blind`: unlabeled randomized A/B side-by-side 8x crop + JSON answer key for fresh blind review

Uses Pillow when installed (supports PNG/JPEG/WebP), and falls back to a built-in
stdlib 8-bit RGB/RGBA PNG codec when Pillow is unavailable.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import struct
import sys
import zlib

PNG_SIG = b"\x89PNG\r\n\x1a\n"


class ImageQAError(ValueError):
    """Raised on invalid coordinates, unsupported formats, or mismatched images."""


class RawRGBA:
    """Minimal in-memory RGBA image buffer (width x height x 4 bytes)."""

    def __init__(self, width: int, height: int, pixels: bytearray):
        if width <= 0 or height <= 0:
            raise ImageQAError(f"image dimensions must be positive, got {width}x{height}")
        if len(pixels) != width * height * 4:
            raise ImageQAError("pixel buffer size does not match width * height * 4")
        self.width = width
        self.height = height
        self.pixels = pixels


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _unfilter_scanlines(raw: bytes, width: int, height: int, bpp: int) -> bytearray:
    stride = width * bpp
    expected = height * (stride + 1)
    if len(raw) < expected:
        raise ImageQAError("truncated PNG IDAT payload")
    out = bytearray(height * stride)
    for y in range(height):
        row_in = y * (stride + 1)
        ftype = raw[row_in]
        row_out = y * stride
        prev_out = (y - 1) * stride
        for x in range(stride):
            val = raw[row_in + 1 + x]
            left = out[row_out + x - bpp] if x >= bpp else 0
            up = out[prev_out + x] if y > 0 else 0
            up_left = out[prev_out + x - bpp] if (y > 0 and x >= bpp) else 0
            if ftype == 0:
                recon = val
            elif ftype == 1:
                recon = (val + left) & 0xFF
            elif ftype == 2:
                recon = (val + up) & 0xFF
            elif ftype == 3:
                recon = (val + ((left + up) >> 1)) & 0xFF
            elif ftype == 4:
                recon = (val + _paeth(left, up, up_left)) & 0xFF
            else:
                raise ImageQAError(f"unsupported PNG filter type {ftype}")
            out[row_out + x] = recon
    return out


def _read_png_stdlib(path: Path) -> RawRGBA:
    data = path.read_bytes()
    if not data.startswith(PNG_SIG):
        raise ImageQAError(f"'{path}' is not a valid PNG file (install Pillow for other formats)")
    pos = len(PNG_SIG)
    width = height = bit_depth = color_type = interlace = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos : pos + 8])
        chunk = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
        raise ImageQAError(
            f"stdlib PNG reader supports non-interlaced 8-bit RGB/RGBA only "
            f"(got depth={bit_depth}, color_type={color_type}, interlace={interlace}); install Pillow for full support"
        )
    bpp = 4 if color_type == 6 else 3
    recon = _unfilter_scanlines(zlib.decompress(bytes(idat)), width, height, bpp)
    if bpp == 4:
        return RawRGBA(width, height, recon)
    rgba = bytearray(width * height * 4)
    for i in range(width * height):
        src = i * 3
        dst = i * 4
        rgba[dst : dst + 3] = recon[src : src + 3]
        rgba[dst + 3] = 255
    return RawRGBA(width, height, rgba)


def _png_chunk(ctype: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(ctype + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + ctype + payload + struct.pack(">I", crc)


def _write_png_stdlib(img: RawRGBA, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", img.width, img.height, 8, 6, 0, 0, 0)
    stride = img.width * 4
    raw = bytearray()
    for y in range(img.height):
        raw.append(0)
        row = y * stride
        raw.extend(img.pixels[row : row + stride])
    compressed = zlib.compress(bytes(raw), level=6)
    payload = PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", compressed) + _png_chunk(b"IEND", b"")
    path.write_bytes(payload)


def load_image(path: Path) -> RawRGBA:
    if not path.is_file():
        raise ImageQAError(f"image not found: '{path}'")
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            rgba = im.convert("RGBA")
            return RawRGBA(rgba.width, rgba.height, bytearray(rgba.tobytes()))
    except ImportError:
        return _read_png_stdlib(path)


def save_image(img: RawRGBA, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image  # type: ignore

        Image.frombytes("RGBA", (img.width, img.height), bytes(img.pixels)).save(path)
    except ImportError:
        _write_png_stdlib(img, path)


def parse_box(box_text: str | None, width: int, height: int) -> tuple[int, int, int, int]:
    if not box_text:
        return (0, 0, width, height)
    parts = [p.strip() for p in box_text.split(",")]
    if len(parts) != 4:
        raise ImageQAError(f"expected --box X,Y,W,H, got '{box_text}'")
    try:
        x, y, w, h = (int(p) for p in parts)
    except ValueError as exc:
        raise ImageQAError(f"--box values must be integers, got '{box_text}'") from exc
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
        raise ImageQAError(f"box ({x},{y},{w},{h}) is out of bounds for {width}x{height}")
    return (x, y, w, h)


def crop_rgba(img: RawRGBA, box: tuple[int, int, int, int]) -> RawRGBA:
    x, y, w, h = box
    out = bytearray(w * h * 4)
    src_stride = img.width * 4
    dst_stride = w * 4
    for row in range(h):
        src_start = (y + row) * src_stride + x * 4
        dst_start = row * dst_stride
        out[dst_start : dst_start + dst_stride] = img.pixels[src_start : src_start + dst_stride]
    return RawRGBA(w, h, out)


def scale_nearest(img: RawRGBA, scale: int) -> RawRGBA:
    if scale < 1 or scale > 32:
        raise ImageQAError("scale must be between 1 and 32")
    if scale == 1:
        return RawRGBA(img.width, img.height, bytearray(img.pixels))
    out_w = img.width * scale
    out_h = img.height * scale
    out = bytearray(out_w * out_h * 4)
    src_stride = img.width * 4
    dst_stride = out_w * 4
    for y in range(img.height):
        row_buf = bytearray(dst_stride)
        src_row = y * src_stride
        for x in range(img.width):
            px = img.pixels[src_row + x * 4 : src_row + x * 4 + 4]
            base = x * scale * 4
            for sx in range(scale):
                row_buf[base + sx * 4 : base + sx * 4 + 4] = px
        for sy in range(scale):
            dst_row = (y * scale + sy) * dst_stride
            out[dst_row : dst_row + dst_stride] = row_buf
    return RawRGBA(out_w, out_h, out)


def hstack(images: list[RawRGBA], gap: int = 8) -> RawRGBA:
    if not images:
        raise ImageQAError("no images to stack")
    height = max(im.height for im in images)
    width = sum(im.width for im in images) + gap * (len(images) - 1)
    # Neutral mid-gray divider so white and dark UI edges stay legible
    out = bytearray(b"\x20\x22\x28\xff" * (width * height))
    x_offset = 0
    for im in images:
        src_stride = im.width * 4
        for y in range(im.height):
            dst = (y * width + x_offset) * 4
            src = y * src_stride
            out[dst : dst + src_stride] = im.pixels[src : src + src_stride]
        x_offset += im.width + gap
    return RawRGBA(width, height, out)


def compute_diff(before: RawRGBA, after: RawRGBA, threshold: int = 4) -> tuple[dict, RawRGBA]:
    if (before.width, before.height) != (after.width, after.height):
        raise ImageQAError(
            f"image size mismatch: {before.width}x{before.height} vs {after.width}x{after.height}"
        )
    w, h = before.width, before.height
    vis = bytearray(w * h * 4)
    changed = 0
    max_delta = 0
    min_x, min_y, max_x, max_y = w, h, -1, -1

    for y in range(h):
        row = y * w * 4
        for x in range(w):
            i = row + x * 4
            dr = abs(before.pixels[i] - after.pixels[i])
            dg = abs(before.pixels[i + 1] - after.pixels[i + 1])
            db = abs(before.pixels[i + 2] - after.pixels[i + 2])
            da = abs(before.pixels[i + 3] - after.pixels[i + 3])
            delta = max(dr, dg, db, da)
            if delta > max_delta:
                max_delta = delta
            if delta >= threshold:
                changed += 1
                if x < min_x:
                    min_x = x
                if y < min_y:
                    min_y = y
                if x > max_x:
                    max_x = x
                if y > max_y:
                    max_y = y
                # Vivid magenta highlight for changed pixels
                vis[i : i + 4] = b"\xff\x1e\x8a\xff"
            else:
                # Dimmed reference pixel so spatial context stays readable
                vis[i] = after.pixels[i] // 3
                vis[i + 1] = after.pixels[i + 1] // 3
                vis[i + 2] = after.pixels[i + 2] // 3
                vis[i + 3] = 255

    total = w * h
    bbox = [min_x, min_y, max_x - min_x + 1, max_y - min_y + 1] if changed else None
    stats = {
        "width": w,
        "height": h,
        "threshold": threshold,
        "changed_pixels": changed,
        "changed_pct": round((changed / total) * 100.0, 4),
        "max_channel_delta": max_delta,
        "changed_bbox": bbox,
    }
    return stats, RawRGBA(w, h, vis)


def _cmd_crop(args: argparse.Namespace) -> int:
    img = load_image(Path(args.image))
    box = parse_box(args.box, img.width, img.height)
    cropped = scale_nearest(crop_rgba(img, box), args.scale)
    out_path = Path(args.output)
    save_image(cropped, out_path)
    print(json.dumps({"output": str(out_path), "box": list(box), "scale": args.scale, "size": [cropped.width, cropped.height]}))
    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    before_full = load_image(Path(args.before))
    after_full = load_image(Path(args.after))
    box = parse_box(args.box, before_full.width, before_full.height)
    before = crop_rgba(before_full, box)
    after = crop_rgba(after_full, box)
    stats, diff_img = compute_diff(before, after, threshold=args.threshold)
    stats["box"] = list(box)
    stats["scale"] = args.scale
    if args.output:
        panel = hstack([scale_nearest(before, args.scale), scale_nearest(after, args.scale), scale_nearest(diff_img, args.scale)])
        out_path = Path(args.output)
        save_image(panel, out_path)
        stats["output"] = str(out_path)
    print(json.dumps(stats, indent=2))
    return 0


def _cmd_blind(args: argparse.Namespace) -> int:
    before_full = load_image(Path(args.before))
    after_full = load_image(Path(args.after))
    box = parse_box(args.box, before_full.width, before_full.height)
    before = scale_nearest(crop_rgba(before_full, box), args.scale)
    after = scale_nearest(crop_rgba(after_full, box), args.scale)
    rng = random.Random(args.seed)
    swapped = bool(rng.randint(0, 1))
    left_img, right_img = (after, before) if swapped else (before, after)
    panel = hstack([left_img, right_img], gap=max(8, args.scale * 2))
    out_path = Path(args.output)
    save_image(panel, out_path)
    answer_key = {
        "output": str(out_path),
        "box": list(box),
        "scale": args.scale,
        "left": "after" if swapped else "before",
        "right": "before" if swapped else "after",
    }
    if args.key_out:
        Path(args.key_out).write_text(json.dumps(answer_key, indent=2), encoding="utf-8")
        print(json.dumps({"output": str(out_path), "key_out": args.key_out}))
    else:
        print(json.dumps(answer_key, indent=2))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pixel-qa", description="8x hard-pixel crop & settle-diff UI QA helper")
    sub = parser.add_subparsers(dest="action", required=True)

    p_crop = sub.add_parser("crop", help="extract an Nx nearest-neighbor crop")
    p_crop.add_argument("image")
    p_crop.add_argument("--box", default=None, help="X,Y,W,H crop region (defaults to full image)")
    p_crop.add_argument("--scale", type=int, default=8, help="nearest-neighbor zoom factor (default: 8)")
    p_crop.add_argument("-o", "--output", required=True, help="output PNG path")

    p_diff = sub.add_parser("diff", help="compare two frames and render side-by-side 8x pixel diff")
    p_diff.add_argument("before")
    p_diff.add_argument("after")
    p_diff.add_argument("--box", default=None, help="X,Y,W,H crop region")
    p_diff.add_argument("--scale", type=int, default=8, help="nearest-neighbor zoom factor (default: 8)")
    p_diff.add_argument("--threshold", type=int, default=4, help="minimum channel delta to count as changed")
    p_diff.add_argument("-o", "--output", default=None, help="optional side-by-side diff PNG path")

    p_blind = sub.add_parser("blind", help="create an unlabeled randomized A/B 8x crop pair for blind review")
    p_blind.add_argument("before")
    p_blind.add_argument("after")
    p_blind.add_argument("--box", default=None, help="X,Y,W,H crop region")
    p_blind.add_argument("--scale", type=int, default=8, help="nearest-neighbor zoom factor (default: 8)")
    p_blind.add_argument("--seed", type=int, default=None, help="optional RNG seed for deterministic pairing")
    p_blind.add_argument("-o", "--output", required=True, help="output unlabeled A/B PNG path")
    p_blind.add_argument("--key-out", default=None, help="optional path to write the A/B answer key JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.action == "crop":
            return _cmd_crop(args)
        if args.action == "diff":
            return _cmd_diff(args)
        if args.action == "blind":
            return _cmd_blind(args)
        return 1
    except ImageQAError as exc:
        print(f"pixel-qa: error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
