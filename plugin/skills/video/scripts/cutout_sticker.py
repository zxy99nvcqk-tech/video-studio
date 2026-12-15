#!/usr/bin/env python3
"""
跨平台人像/主体贴纸生成器（支持 Windows 与 macOS）。

特性：
1. 自动识别输入是图片还是视频（视频按 --time 秒数用 ffmpeg 抽取高清帧）。
2. 自动选择抠图后端：
   - macOS 14+: 优先调用 Apple Vision 原生 Swift 抠图（零额外 Python 依赖）
   - 通用环境: 尝试使用 rembg 本地抠图（pip install rembg onnxruntime）
   - 兜底降级: 无外部抠图依赖时，生成居中胸像圆角徽章裁切（circle_fallback）并提示安装方式
3. 支持商业杂志黑白网点风（halftone）或高清原色（clean），自动加平滑白色贴纸描边与微阴影。
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from platform_utils import IS_MACOS, find_ffmpeg

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}

_MACOS_VISION_SWIFT = r"""
import Foundation
import Vision
import AppKit
import CoreImage

let args = CommandLine.arguments
guard args.count >= 3 else {
    fputs("Usage: cutout <input> <output>\n", stderr)
    exit(2)
}
let inputURL = URL(fileURLWithPath: args[1])
let outputURL = URL(fileURLWithPath: args[2])

guard #available(macOS 14.0, *) else {
    fputs("Requires macOS 14.0+ for VNGenerateForegroundInstanceMaskRequest\n", stderr)
    exit(3)
}

guard let ciInput = CIImage(contentsOf: inputURL) else {
    fputs("Failed to read input image\n", stderr)
    exit(4)
}

let handler = VNImageRequestHandler(ciImage: ciInput, options: [:])
let request = VNGenerateForegroundInstanceMaskRequest()
try handler.perform([request])

guard let result = request.results?.first else {
    fputs("No foreground subject detected\n", stderr)
    exit(5)
}

let maskedBuffer = try result.generateMaskedImage(
    ofInstances: result.allInstances,
    from: handler,
    croppedToInstancesExtent: true
)
let ciMasked = CIImage(cvPixelBuffer: maskedBuffer)
let ctx = CIContext()
guard let cgImg = ctx.createCGImage(ciMasked, from: ciMasked.extent) else {
    fputs("Failed to create CGImage\n", stderr)
    exit(6)
}
let rep = NSBitmapImageRep(cgImage: cgImg)
guard let pngData = rep.representation(using: .png, properties: [:]) else {
    fputs("Failed to encode PNG\n", stderr)
    exit(7)
}
try pngData.write(to: outputURL)
"""


def extract_frame_if_video(input_path: Path, time_sec: float, tmp_dir: Path) -> Path:
    if input_path.suffix.lower() not in VIDEO_EXTS:
        return input_path
    out_png = tmp_dir / "source_frame.png"
    subprocess.run(
        [
            find_ffmpeg(), "-y", "-loglevel", "error",
            "-ss", f"{max(0.0, time_sec):.3f}",
            "-i", str(input_path),
            "-frames:v", "1",
            str(out_png),
        ],
        check=True,
    )
    return out_png


def cutout_macos_vision(img_path: Path, out_png: Path) -> Image.Image:
    with tempfile.NamedTemporaryFile("w", suffix=".swift", delete=False, encoding="utf-8") as tf:
        tf.write(_MACOS_VISION_SWIFT)
        swift_file = Path(tf.name)
    try:
        res = subprocess.run(
            ["swift", str(swift_file), str(img_path), str(out_png)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if res.returncode != 0 or not out_png.exists():
            raise RuntimeError(res.stderr.strip() or f"swift exit {res.returncode}")
        return Image.open(out_png).convert("RGBA")
    finally:
        swift_file.unlink(missing_ok=True)


def cutout_rembg(img_path: Path) -> Image.Image:
    from rembg import remove  # type: ignore[import-not-found]

    raw_bytes = img_path.read_bytes()
    out_bytes = remove(raw_bytes)
    return Image.open(io.BytesIO(out_bytes)).convert("RGBA")


def cutout_circle_fallback(img_path: Path) -> Image.Image:
    """无外部抠图库时的兜底方案：裁出居中正方形胸像透明圆形贴纸。"""
    src = Image.open(img_path).convert("RGBA")
    w, h = src.size
    side = min(w, h)
    left = (w - side) // 2
    top = max(0, int((h - side) * 0.25))
    cropped = src.crop((left, top, left + side, top + side)).resize((720, 720), Image.Resampling.LANCZOS)

    mask = Image.new("L", (720, 720), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse([16, 16, 704, 704], fill=255)
    cropped.putalpha(mask)
    return cropped


def trim_transparent(im: Image.Image, pad: int = 8) -> Image.Image:
    bbox = im.getbbox()
    if not bbox:
        return im
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(im.width, bbox[2] + pad)
    y1 = min(im.height, bbox[3] + pad)
    return im.crop((x0, y0, x1, y1))


def apply_halftone_effect(rgba: Image.Image, dot_pitch: int = 8) -> Image.Image:
    """将前景转为高对比商业杂志黑白网点风格，保留原始 Alpha 通道。"""
    alpha = rgba.getchannel("A")
    gray = ImageOps.grayscale(rgba.convert("RGB"))
    gray = ImageEnhance.Contrast(gray).enhance(1.55)
    gray = ImageEnhance.Brightness(gray).enhance(1.06)

    w, h = gray.size
    dots = Image.new("L", (w, h), 245)
    draw = ImageDraw.Draw(dots)
    px = gray.load()
    max_r = dot_pitch * 0.52
    for y in range(0, h, dot_pitch):
        row_shift = (dot_pitch // 2) if ((y // dot_pitch) % 2 == 1) else 0
        for x in range(0, w, dot_pitch):
            sx = min(w - 1, x + row_shift)
            sy = min(h - 1, y)
            lum = px[sx, sy]
            darkness = 1.0 - (lum / 255.0)
            r = max_r * (darkness ** 0.78)
            if r >= 0.7:
                cx, cy = sx + dot_pitch // 2, sy + dot_pitch // 2
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=18)

    blended = Image.blend(gray, dots, 0.58).convert("RGBA")
    blended.putalpha(alpha)
    return blended


def add_sticker_stroke(rgba: Image.Image, stroke_px: int = 14) -> Image.Image:
    """为透明抠图主体添加平滑白色贴纸描边与轻微投影。"""
    trimmed = trim_transparent(rgba, pad=4)
    if stroke_px <= 0:
        return trimmed

    margin = stroke_px + 18
    cw = trimmed.width + margin * 2
    ch = trimmed.height + margin * 2
    padded = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    padded.paste(trimmed, (margin, margin), trimmed)

    alpha = padded.getchannel("A")
    k = stroke_px * 2 + 1
    dilated = alpha.filter(ImageFilter.MaxFilter(k)).filter(ImageFilter.GaussianBlur(radius=1.2))
    dilated = dilated.point(lambda v: 255 if v > 96 else int(v * 2.2))

    # 阴影层
    shadow_alpha = dilated.point(lambda v: int(v * 0.36))
    shadow = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    shadow_fill = Image.new("RGBA", (cw, ch), (10, 14, 18, 255))
    shadow.paste(shadow_fill, (4, 8), shadow_alpha)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=5))

    # 白色描边层
    outline = Image.new("RGBA", (cw, ch), (255, 255, 255, 255))
    outline.putalpha(dilated)

    comp = Image.alpha_composite(shadow, outline)
    comp = Image.alpha_composite(comp, padded)
    return trim_transparent(comp, pad=6)


def generate_sticker(
    input_path: Path,
    output_path: Path,
    time_sec: float = 0.0,
    style: str = "halftone",
    stroke: int = 14,
    backend: str = "auto",
) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        frame_path = extract_frame_if_video(input_path, time_sec, tmp_dir)

        used_backend = ""
        fg_rgba: Image.Image | None = None

        if backend in ("auto", "macos_vision") and IS_MACOS:
            try:
                fg_rgba = cutout_macos_vision(frame_path, tmp_dir / "vision_fg.png")
                used_backend = "macos_vision"
            except Exception as exc:
                if backend == "macos_vision":
                    raise RuntimeError(f"macOS Vision 抠图失败: {exc}") from exc

        if fg_rgba is None and backend in ("auto", "rembg"):
            try:
                fg_rgba = cutout_rembg(frame_path)
                used_backend = "rembg"
            except Exception as exc:
                if backend == "rembg":
                    raise RuntimeError(f"rembg 抠图失败（请确认已安装 pip install rembg onnxruntime）: {exc}") from exc

        if fg_rgba is None:
            fg_rgba = cutout_circle_fallback(frame_path)
            used_backend = "circle_fallback"
            print(
                "[WARN] 未检测到 macOS Vision(14+) 或 rembg，已使用 circle_fallback 圆形胸像贴纸。"
                " Windows 可运行 `pip install rembg onnxruntime` 启用智能人像抠图。",
                file=sys.stderr,
            )

        if style == "halftone":
            styled = apply_halftone_effect(fg_rgba)
        else:
            styled = fg_rgba

        final_sticker = add_sticker_stroke(styled, stroke_px=stroke)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        final_sticker.save(output_path, format="PNG")
        return used_backend


def main() -> int:
    ap = argparse.ArgumentParser(description="跨平台人像/主体贴纸生成器（Windows & macOS）")
    ap.add_argument("--input", required=True, type=Path, help="输入图片或视频路径")
    ap.add_argument("--output", required=True, type=Path, help="输出透明 PNG 贴纸路径")
    ap.add_argument("--time", type=float, default=0.5, help="输入为视频时的抽帧秒数（默认 0.5）")
    ap.add_argument("--style", choices=["halftone", "clean"], default="halftone", help="贴纸风格: halftone(黑白网点) | clean(原色)")
    ap.add_argument("--stroke", type=int, default=14, help="白色贴纸描边像素宽度（默认 14）")
    ap.add_argument("--backend", choices=["auto", "macos_vision", "rembg", "circle_fallback"], default="auto")
    args = ap.parse_args()

    in_p = args.input.expanduser().resolve()
    if not in_p.exists():
        raise FileNotFoundError(f"输入文件不存在: {in_p}")
    out_p = args.output.expanduser().resolve()

    used = generate_sticker(
        input_path=in_p,
        output_path=out_p,
        time_sec=args.time,
        style=args.style,
        stroke=args.stroke,
        backend=args.backend,
    )
    print(f"OK: backend={used} style={args.style} -> {out_p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
