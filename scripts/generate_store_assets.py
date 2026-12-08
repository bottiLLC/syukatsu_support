# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# Windows Store アセット自動生成スクリプト (generate_store_assets.py)
# 外部依存なし（Python標準ライブラリ zlib, struct のみ）で Windows Store 準拠の PNG / ICO を生成します。

from __future__ import annotations

import argparse
import math
import struct
import zlib
from pathlib import Path
from typing import Final

DEFAULT_BG_COLOR: Final[tuple[int, int, int, int]] = (255, 255, 255, 255)
FALLBACK_BG_COLOR: Final[tuple[int, int, int, int]] = (44, 62, 80, 255)
FALLBACK_ACCENT_COLOR: Final[tuple[int, int, int, int]] = (22, 160, 133, 255)


def _encode_png_rgba(width: int, height: int, rgba: bytes | bytearray) -> bytes:
    """RGBA ピクセル配列から PNG バイナリをエンコードします。"""
    raw_scanlines = bytearray()
    stride = width * 4
    for y in range(height):
        raw_scanlines.append(0)  # Filter type 0 (None)
        start = y * stride
        raw_scanlines.extend(rgba[start : start + stride])

    def make_chunk(chunk_type: bytes, data: bytes) -> bytes:
        length = struct.pack(">I", len(data))
        crc = struct.pack(">I", zlib.crc32(chunk_type + data) & 0xFFFFFFFF)
        return length + chunk_type + data + crc

    png_header = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    ihdr_chunk = make_chunk(b"IHDR", ihdr_data)
    idat_chunk = make_chunk(b"IDAT", zlib.compress(bytes(raw_scanlines), level=9))
    iend_chunk = make_chunk(b"IEND", b"")
    return png_header + ihdr_chunk + idat_chunk + iend_chunk


def _paeth_predictor(a: int, b: int, c: int) -> int:
    """PNG フィルタタイプ 4 (Paeth) の予測値を計算します。"""
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def load_png_rgba(path: Path) -> tuple[int, int, bytearray]:
    """8-bit RGB/RGBA（非インタレース）の PNG ファイルを読み込み、RGBA バイト列を返します。"""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid PNG signature: {path}")

    pos = 8
    width = 0
    height = 0
    bit_depth = 0
    color_type = 0
    interlace = 0
    idat_chunks: list[bytes] = []

    while pos + 8 <= len(data):
        chunk_len = struct.unpack(">I", data[pos : pos + 4])[0]
        chunk_type = data[pos + 4 : pos + 8]
        chunk_data = data[pos + 8 : pos + 8 + chunk_len]
        pos += 12 + chunk_len

        if chunk_type == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filt, interlace = struct.unpack(">IIBBBBB", chunk_data)
        elif chunk_type == b"IDAT":
            idat_chunks.append(chunk_data)
        elif chunk_type == b"IEND":
            break

    if bit_depth != 8 or color_type not in (2, 6) or interlace != 0:
        raise ValueError(
            f"Unsupported PNG format (bit_depth={bit_depth}, color_type={color_type}, interlace={interlace}): {path}"
        )

    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = zlib.decompress(b"".join(idat_chunks))

    unfiltered = bytearray(height * stride)
    in_pos = 0
    for y in range(height):
        filter_type = raw[in_pos]
        in_pos += 1
        row_start = y * stride
        prev_row_start = (y - 1) * stride

        for x in range(stride):
            raw_val = raw[in_pos + x]
            a = unfiltered[row_start + x - bpp] if x >= bpp else 0
            b = unfiltered[prev_row_start + x] if y > 0 else 0
            c = unfiltered[prev_row_start + x - bpp] if (y > 0 and x >= bpp) else 0

            if filter_type == 0:
                val = raw_val
            elif filter_type == 1:
                val = (raw_val + a) & 0xFF
            elif filter_type == 2:
                val = (raw_val + b) & 0xFF
            elif filter_type == 3:
                val = (raw_val + ((a + b) >> 1)) & 0xFF
            elif filter_type == 4:
                val = (raw_val + _paeth_predictor(a, b, c)) & 0xFF
            else:
                raise ValueError(f"Unsupported PNG filter type {filter_type} in {path}")
            unfiltered[row_start + x] = val
        in_pos += stride

    if color_type == 6:
        return width, height, unfiltered

    rgba = bytearray(width * height * 4)
    for i in range(width * height):
        src_idx = i * 3
        dst_idx = i * 4
        rgba[dst_idx] = unfiltered[src_idx]
        rgba[dst_idx + 1] = unfiltered[src_idx + 1]
        rgba[dst_idx + 2] = unfiltered[src_idx + 2]
        rgba[dst_idx + 3] = 255
    return width, height, rgba


def trim_white_margin(
    width: int,
    height: int,
    rgba: bytes | bytearray,
    *,
    threshold: int = 245,
) -> tuple[int, int, bytearray]:
    """白背景余白をトリミングし、ロゴ本体の最小バウンディングボックスを返します。"""
    min_x = width
    min_y = height
    max_x = -1
    max_y = -1

    for y in range(height):
        row_offset = y * width * 4
        for x in range(width):
            idx = row_offset + x * 4
            r, g, b, a = rgba[idx], rgba[idx + 1], rgba[idx + 2], rgba[idx + 3]
            if a > 10 and (r < threshold or g < threshold or b < threshold):
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)

    if max_x < min_x or max_y < min_y:
        return width, height, bytearray(rgba)

    crop_w = max_x - min_x + 1
    crop_h = max_y - min_y + 1
    cropped = bytearray(crop_w * crop_h * 4)
    for y in range(crop_h):
        src_start = ((min_y + y) * width + min_x) * 4
        dst_start = y * crop_w * 4
        cropped[dst_start : dst_start + crop_w * 4] = rgba[src_start : src_start + crop_w * 4]
    return crop_w, crop_h, cropped


def resize_rgba(
    src_w: int,
    src_h: int,
    src_rgba: bytes | bytearray,
    dst_w: int,
    dst_h: int,
) -> bytearray:
    """エリア平均サンプリングを用いて RGBA 画像を高品質にリサイズします。"""
    if src_w == dst_w and src_h == dst_h:
        return bytearray(src_rgba)

    dst = bytearray(dst_w * dst_h * 4)
    scale_x = src_w / dst_w
    scale_y = src_h / dst_h

    for dy in range(dst_h):
        sy0 = dy * scale_y
        sy1 = (dy + 1) * scale_y
        iy0 = max(0, math.floor(sy0))
        iy1 = min(src_h - 1, math.floor(sy1))

        for dx in range(dst_w):
            sx0 = dx * scale_x
            sx1 = (dx + 1) * scale_x
            ix0 = max(0, math.floor(sx0))
            ix1 = min(src_w - 1, math.floor(sx1))

            acc_r = 0.0
            acc_g = 0.0
            acc_b = 0.0
            acc_a = 0.0
            total_w = 0.0

            for sy in range(iy0, iy1 + 1):
                wy = min(sy + 1.0, sy1) - max(float(sy), sy0)
                if wy <= 0.0:
                    continue
                row_offset = sy * src_w * 4
                for sx in range(ix0, ix1 + 1):
                    wx = min(sx + 1.0, sx1) - max(float(sx), sx0)
                    if wx <= 0.0:
                        continue
                    w = wx * wy
                    idx = row_offset + sx * 4
                    acc_r += src_rgba[idx] * w
                    acc_g += src_rgba[idx + 1] * w
                    acc_b += src_rgba[idx + 2] * w
                    acc_a += src_rgba[idx + 3] * w
                    total_w += w

            dst_idx = (dy * dst_w + dx) * 4
            if total_w > 0.0:
                dst[dst_idx] = min(255, max(0, round(acc_r / total_w)))
                dst[dst_idx + 1] = min(255, max(0, round(acc_g / total_w)))
                dst[dst_idx + 2] = min(255, max(0, round(acc_b / total_w)))
                dst[dst_idx + 3] = min(255, max(0, round(acc_a / total_w)))
    return dst


def _rounded_rect_alpha(x: int, y: int, width: int, height: int, radius: float) -> float:
    """角丸正方形バッジのアンチエイリアス付きアルファ値 (0.0..1.0) を計算します。"""
    cx = x + 0.5
    cy = y + 0.5
    inner_left = radius
    inner_right = width - radius
    inner_top = radius
    inner_bottom = height - radius

    dx = max(inner_left - cx, 0.0, cx - inner_right)
    dy = max(inner_top - cy, 0.0, cy - inner_bottom)
    dist = math.hypot(dx, dy) - radius
    if dist <= -0.75:
        return 1.0
    if dist >= 0.75:
        return 0.0
    return 0.5 - (dist / 1.5)


def render_logo_canvas(
    logo_w: int,
    logo_h: int,
    logo_rgba: bytes | bytearray,
    canvas_w: int,
    canvas_h: int,
    *,
    bg_color: tuple[int, int, int, int] = DEFAULT_BG_COLOR,
    padding_ratio: float = 0.14,
    rounded_badge: bool = False,
) -> bytes:
    """ロゴを指定キャンバスに中央配置し、PNG バイナリとして出力します。"""
    canvas = bytearray(canvas_w * canvas_h * 4)

    if rounded_badge:
        radius = max(2.0, min(canvas_w, canvas_h) * 0.20)
        for y in range(canvas_h):
            row_offset = y * canvas_w * 4
            for x in range(canvas_w):
                alpha_cov = _rounded_rect_alpha(x, y, canvas_w, canvas_h, radius)
                if alpha_cov > 0.0:
                    idx = row_offset + x * 4
                    canvas[idx] = bg_color[0]
                    canvas[idx + 1] = bg_color[1]
                    canvas[idx + 2] = bg_color[2]
                    canvas[idx + 3] = min(255, max(0, round(bg_color[3] * alpha_cov)))
    else:
        for i in range(canvas_w * canvas_h):
            idx = i * 4
            canvas[idx] = bg_color[0]
            canvas[idx + 1] = bg_color[1]
            canvas[idx + 2] = bg_color[2]
            canvas[idx + 3] = bg_color[3]

    avail_dim = max(1.0, min(canvas_w, canvas_h) * (1.0 - 2.0 * padding_ratio))
    scale = min(avail_dim / max(1, logo_w), avail_dim / max(1, logo_h))
    target_w = max(1, round(logo_w * scale))
    target_h = max(1, round(logo_h * scale))
    resized_logo = resize_rgba(logo_w, logo_h, logo_rgba, target_w, target_h)

    offset_x = (canvas_w - target_w) // 2
    offset_y = (canvas_h - target_h) // 2

    for ly in range(target_h):
        cy = offset_y + ly
        if not (0 <= cy < canvas_h):
            continue
        for lx in range(target_w):
            cx = offset_x + lx
            if not (0 <= cx < canvas_w):
                continue
            src_idx = (ly * target_w + lx) * 4
            dst_idx = (cy * canvas_w + cx) * 4
            sa = resized_logo[src_idx + 3] / 255.0
            if sa <= 0.0:
                continue
            da = canvas[dst_idx + 3] / 255.0
            out_a = sa + da * (1.0 - sa)
            if out_a <= 0.0:
                continue
            for c in range(3):
                val = (resized_logo[src_idx + c] * sa + canvas[dst_idx + c] * da * (1.0 - sa)) / out_a
                canvas[dst_idx + c] = min(255, max(0, round(val)))
            canvas[dst_idx + 3] = min(255, max(0, round(out_a * 255.0)))

    return _encode_png_rgba(canvas_w, canvas_h, canvas)


def create_png_image(
    width: int,
    height: int,
    bg_color: tuple[int, int, int, int] = FALLBACK_BG_COLOR,
    accent_color: tuple[int, int, int, int] = FALLBACK_ACCENT_COLOR,
) -> bytes:
    """ソースロゴ不在時に使用するフォールバック用ブランドロゴ PNG バイナリを生成します。"""
    rgba = bytearray(width * height * 4)
    center_x = width // 2
    center_y = height // 2
    emblem_radius = min(width, height) // 3

    for y in range(height):
        for x in range(width):
            dx = abs(x - center_x)
            dy = abs(y - center_y)
            idx = (y * width + x) * 4
            if (dx + dy) <= emblem_radius:
                rgba[idx : idx + 4] = bytes(accent_color)
            elif (dx + dy) <= emblem_radius + 2 and min(width, height) > 50:
                rgba[idx : idx + 4] = bytes((255, 255, 255, 220))
            else:
                rgba[idx : idx + 4] = bytes(bg_color)

    return _encode_png_rgba(width, height, rgba)


def create_ico_image(
    sizes: tuple[int, ...] = (16, 32, 48, 256),
    logo_data: tuple[int, int, bytearray] | None = None,
) -> bytes:
    """標準ライブラリのみで PNG 埋め込みマルチ解像度 ICO バイナリを生成します。"""
    if logo_data is not None:
        logo_w, logo_h, logo_rgba = logo_data
        png_images = [
            render_logo_canvas(logo_w, logo_h, logo_rgba, size, size, padding_ratio=0.14, rounded_badge=True)
            for size in sizes
        ]
    else:
        png_images = [create_png_image(size, size) for size in sizes]

    num_images = len(sizes)
    header = struct.pack("<HHH", 0, 1, num_images)
    offset = 6 + (16 * num_images)
    entries = bytearray()

    for size, png_data in zip(sizes, png_images, strict=True):
        width_byte = 0 if size >= 256 else size
        height_byte = 0 if size >= 256 else size
        entries.extend(
            struct.pack(
                "<BBBBHHII",
                width_byte,
                height_byte,
                0,
                0,
                1,
                32,
                len(png_data),
                offset,
            )
        )
        offset += len(png_data)

    return header + bytes(entries) + b"".join(png_images)


def generate_all_assets(target_dir: Path | None = None, source_logo: Path | None = None) -> None:
    """Windows Store 申請に必要な全解像度のアセットを出力します。"""
    if target_dir is None:
        target_dir = Path(__file__).resolve().parent.parent / "assets"
    if source_logo is None:
        source_logo = target_dir / "source_logo.png"

    target_dir.mkdir(parents=True, exist_ok=True)

    logo_data: tuple[int, int, bytearray] | None = None
    if source_logo.is_file():
        raw_w, raw_h, raw_rgba = load_png_rgba(source_logo)
        logo_data = trim_white_margin(raw_w, raw_h, raw_rgba)
        print(f"[INFO] Loaded source logo: {source_logo} (trimmed {logo_data[0]}x{logo_data[1]})")
    else:
        print(f"[WARNING] Source logo not found at {source_logo}; using fallback geometric emblem.")

    # (filename, width, height, padding_ratio, rounded_badge)
    assets_specs: list[tuple[str, int, int, float, bool]] = [
        ("StoreLogo.png", 50, 50, 0.14, False),
        ("Square44x44Logo.png", 44, 44, 0.14, False),
        ("Square150x150Logo.png", 150, 150, 0.16, False),
        ("Wide310x150Logo.png", 310, 150, 0.18, False),
        ("SplashScreen.png", 620, 300, 0.20, False),
        ("StoreLogo.scale-200.png", 100, 100, 0.14, False),
        ("Square44x44Logo.scale-200.png", 88, 88, 0.14, False),
        ("Square150x150Logo.scale-200.png", 300, 300, 0.16, False),
        ("Wide310x150Logo.scale-200.png", 620, 300, 0.18, False),
        ("SplashScreen.scale-200.png", 1240, 600, 0.20, False),
        ("Square44x44Logo.targetsize-16_altform-unplated.png", 16, 16, 0.14, True),
        ("Square44x44Logo.targetsize-24_altform-unplated.png", 24, 24, 0.14, True),
        ("Square44x44Logo.targetsize-32_altform-unplated.png", 32, 32, 0.14, True),
        ("Square44x44Logo.targetsize-48_altform-unplated.png", 48, 48, 0.14, True),
        ("Square44x44Logo.targetsize-256_altform-unplated.png", 256, 256, 0.14, True),
        ("Square44x44Logo.targetsize-16_altform-lightunplated.png", 16, 16, 0.14, True),
        ("Square44x44Logo.targetsize-24_altform-lightunplated.png", 24, 24, 0.14, True),
        ("Square44x44Logo.targetsize-32_altform-lightunplated.png", 32, 32, 0.14, True),
        ("Square44x44Logo.targetsize-48_altform-lightunplated.png", 48, 48, 0.14, True),
        ("Square44x44Logo.targetsize-256_altform-lightunplated.png", 256, 256, 0.14, True),
    ]

    for filename, w, h, padding_ratio, rounded_badge in assets_specs:
        file_path = target_dir / filename
        if logo_data is not None:
            data = render_logo_canvas(
                logo_data[0],
                logo_data[1],
                logo_data[2],
                w,
                h,
                padding_ratio=padding_ratio,
                rounded_badge=rounded_badge,
            )
        else:
            data = create_png_image(w, h)
        file_path.write_bytes(data)
        print(f"[GENERATED] {file_path.name} ({w}x{h}, {len(data)} bytes)")

    listing_dir = target_dir / "store_listing"
    listing_dir.mkdir(parents=True, exist_ok=True)
    listing_logo_path = listing_dir / "StoreListingLogo_300x300.png"
    if logo_data is not None:
        listing_data = render_logo_canvas(
            logo_data[0],
            logo_data[1],
            logo_data[2],
            300,
            300,
            padding_ratio=0.14,
            rounded_badge=False,
        )
    else:
        listing_data = create_png_image(300, 300)
    listing_logo_path.write_bytes(listing_data)
    print(f"[GENERATED] store_listing/{listing_logo_path.name} (300x300, {len(listing_data)} bytes)")

    ico_path = target_dir / "app.ico"
    ico_data = create_ico_image(logo_data=logo_data)
    ico_path.write_bytes(ico_data)
    print(f"[GENERATED] {ico_path.name} (16/32/48/256px, {len(ico_data)} bytes)")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """コマンドライン引数を解析します。"""
    parser = argparse.ArgumentParser(description="Windows Store アセット生成スクリプト")
    parser.add_argument(
        "--source",
        type=Path,
        default=None,
        help="ベースとなるロゴ PNG ファイルパス（既定: assets/source_logo.png）",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = parse_args()
    generate_all_assets(source_logo=args.source)
