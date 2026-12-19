#!/usr/bin/env python3
"""
Xiaohongshu & WeChat Channels Hybrid Video Engine (v3.0 Cross-Platform)

v3.0 核心升级（向后 100% 兼容 v2.x storyboard.json）：
  1. Windows / macOS / Linux 原生跨平台：通过 platform_utils 自动发现 ffmpeg、ffprobe 与中文字体。
  2. 关键词毫秒卡点音效 + 6 种免版权合成音效 (whoosh/pop/stamp/ding/switch/type) + 外部音效支持。
  3. BGM 智能人声闪避 (sidechaincompress)，人声起时自动压低背景乐，停顿处自然回升。
  4. 新增 `external_clip` 节拍类型：无缝接入 HyperFrames / ChatCut MG 动效成片或片头钩子。
  5. 新增 `overlays` 动态卡点贴纸/红章/浮窗/透明人像贴纸叠加层（弹簧入场缓动 + 安全区防溢出）。
  6. 升级 `--mode preview`：渲染 overlay 峰值帧并执行机器 QA 预检（连续同类镜头、超长单镜、越界坐标）。
"""

from __future__ import annotations

import argparse
import array
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterator

from PIL import Image, ImageDraw, ImageFilter, ImageFont

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from platform_utils import find_ffmpeg, find_ffprobe, load_cjk_font, resolve_media_path

STAGE_W, STAGE_H = 2560, 1440

ASPECT_SIZES = {
    "16x9": (1920, 1080),
    "3x4": (1080, 1440),
    "9x16": (1080, 1920),
}

THEME_BG = (12, 26, 25)  # #0C1A19 dark emerald-ink desk

_FFMPEG_CACHE: str | None = None
_FFPROBE_CACHE: str | None = None


def _ffmpeg() -> str:
    global _FFMPEG_CACHE
    if _FFMPEG_CACHE is None:
        _FFMPEG_CACHE = find_ffmpeg()
    return _FFMPEG_CACHE


def _ffprobe() -> str:
    global _FFPROBE_CACHE
    if _FFPROBE_CACHE is None:
        _FFPROBE_CACHE = find_ffprobe()
    return _FFPROBE_CACHE


def load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return load_cjk_font(size, bold=bold)


def run_cmd(cmd: list[str], capture: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        check=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def ffprobe_duration(media_path: Path) -> float:
    res = run_cmd([
        _ffprobe(), "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ])
    return float(res.stdout.strip())


def ffprobe_has_audio(media_path: Path) -> bool:
    try:
        res = run_cmd([
            _ffprobe(), "-v", "error",
            "-select_streams", "a:0",
            "-show_entries", "stream=codec_type",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ])
        return "audio" in res.stdout.lower()
    except Exception:
        return False


def ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * pow(t - 1.0, 3) + c1 * pow(t - 1.0, 2)


def parse_color(val: Any, default: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    if isinstance(val, (list, tuple)) and len(val) in (3, 4):
        if len(val) == 3:
            return (int(val[0]), int(val[1]), int(val[2]), 255)
        return (int(val[0]), int(val[1]), int(val[2]), int(val[3]))
    if isinstance(val, str):
        s = val.strip().lstrip("#")
        if len(s) == 6:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), 255)
        if len(s) == 8:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), int(s[6:8], 16))
    return default


def resolve_box(box: list[float], w: int, h: int) -> tuple[int, int, int, int]:
    x, y, bw, bh = box
    if max(box) <= 1.01:
        return int(round(x * w)), int(round(y * h)), int(round(bw * w)), int(round(bh * h))
    return int(round(x)), int(round(y)), int(round(bw)), int(round(bh))


def extract_source_frame(video_path: Path, time_sec: float, out_png: Path) -> Path:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    run_cmd([
        _ffmpeg(), "-y", "-loglevel", "error",
        "-ss", f"{max(0.0, time_sec):.3f}",
        "-i", str(video_path),
        "-frames:v", "1",
        str(out_png),
    ])
    return out_png


def fit_to_stage(img: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    iw, ih = img.size
    if (iw, ih) == (STAGE_W, STAGE_H):
        return img.convert("RGBA"), (0, 0, STAGE_W, STAGE_H)
    stage = Image.new("RGBA", (STAGE_W, STAGE_H), (*THEME_BG, 255))
    scale = min(STAGE_W / iw, STAGE_H / ih)
    sw, sh = int(round(iw * scale)), int(round(ih * scale))
    resized = img.convert("RGBA").resize((sw, sh), Image.Resampling.LANCZOS)
    ox = (STAGE_W - sw) // 2
    oy = (STAGE_H - sh) // 2
    stage.paste(resized, (ox, oy))
    return stage, (ox, oy, sw, sh)


def fit_image_to_box(img: Image.Image, target_size: tuple[int, int], fit_mode: str = "cover") -> Image.Image:
    tw, th = target_size
    iw, ih = img.size
    src = img.convert("RGB")
    if (iw, ih) == (tw, th):
        return src
    if fit_mode == "contain":
        scale = min(tw / iw, th / ih)
        nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
        resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (tw, th), THEME_BG)
        canvas.paste(resized, ((tw - nw) // 2, (th - nh) // 2))
        return canvas
    scale = max(tw / iw, th / ih)
    nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    cx, cy = (nw - tw) // 2, (nh - th) // 2
    return resized.crop((cx, cy, cx + tw, cy + th))


def apply_redactions(stage: Image.Image, redacts: list[list[float]], rect: tuple[int, int, int, int]) -> None:
    ox, oy, sw, sh = rect
    draw = ImageDraw.Draw(stage)
    for rbox in redacts:
        rx, ry, rw, rh = resolve_box(rbox, sw, sh)
        x0, y0 = ox + rx, oy + ry
        x1, y1 = min(STAGE_W - 1, x0 + rw), min(STAGE_H - 1, y0 + rh)
        sx = min(STAGE_W - 1, max(0, x0 + 6))
        sy = min(STAGE_H - 1, max(0, y0 - 4 if y0 >= 4 else y1 + 4))
        bg_color = stage.getpixel((sx, sy))
        draw.rectangle([x0, y0, x1, y1], fill=bg_color)


def _make_clean_emerald_backdrop(w: int, h: int, frame_margin: int = 54) -> Image.Image:
    """Create a calm, clean deep-emerald gradient backdrop without grid lines behind text."""
    base = Image.new("RGBA", (w, h), (*THEME_BG, 255))
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    cx, cy = w // 2, h // 2
    max_r = int(math.hypot(cx, cy))
    for step in range(28, 0, -1):
        frac = step / 28.0
        rx = int(max_r * frac * 0.72)
        ry = int(max_r * frac * 0.48)
        alpha = int(26 * (1.0 - frac) ** 1.4)
        if alpha > 0:
            draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(22, 68, 60, alpha))
    if frame_margin > 0 and w > frame_margin * 4 and h > frame_margin * 4:
        draw.rounded_rectangle(
            [frame_margin, frame_margin, w - frame_margin, h - frame_margin],
            radius=28,
            outline=(167, 243, 208, 28),
            width=2,
        )
    return Image.alpha_composite(base, overlay)


def build_chapter_stage(shot: dict[str, Any]) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Render clean, calm deep-emerald chapter divider card at 2560x1440."""
    img = _make_clean_emerald_backdrop(STAGE_W, STAGE_H, frame_margin=72)
    draw = ImageDraw.Draw(img)

    badge = shot.get("badge", "章节切换")
    title = shot.get("chapter_title", shot.get("label", ""))
    sub = shot.get("chapter_sub", "")

    b_font = load_font(44)
    bb = draw.textbbox((0, 0), badge, font=b_font)
    bw, bh = bb[2] - bb[0], bb[3] - bb[1]
    bx = (STAGE_W - bw - 56) // 2
    by = STAGE_H // 2 - 220
    draw.rounded_rectangle([bx, by, bx + bw + 56, by + bh + 28], radius=16, fill=(255, 212, 59, 255))
    draw.text((bx + 28, by + 11), badge, font=b_font, fill=(17, 19, 21, 255))

    t_font = load_font(124)
    tb = draw.textbbox((0, 0), title, font=t_font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    tx = (STAGE_W - tw) // 2
    ty = by + bh + 64
    draw.text((tx + 4, ty + 6), title, font=t_font, fill=(0, 0, 0, 180))
    draw.text((tx, ty), title, font=t_font, fill=(255, 255, 255, 255))

    if sub:
        s_font = load_font(48)
        sb = draw.textbbox((0, 0), sub, font=s_font)
        sw, _ = sb[2] - sb[0], sb[3] - sb[1]
        draw.text(((STAGE_W - sw) // 2, ty + th + 48), sub, font=s_font, fill=(167, 243, 208, 235))

    return img.convert("RGB"), (STAGE_W // 4, STAGE_H // 4, STAGE_W // 2, STAGE_H // 2)


def build_spotlight_stage(
    raw_img: Image.Image,
    highlight: list[float],
    redacts: list[list[float]],
    label: str = "",
    dim_alpha: int = 112,
    draw_box: bool = True,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    base_stage, img_rect = fit_to_stage(raw_img)
    apply_redactions(base_stage, redacts, img_rect)

    ox, oy, sw, sh = img_rect
    hx, hy, hw, hh = resolve_box(highlight, sw, sh)
    sx0, sy0 = ox + hx, oy + hy
    sx1, sy1 = min(STAGE_W, sx0 + hw), min(STAGE_H, sy0 + hh)

    if dim_alpha > 0:
        dim_overlay = Image.new("RGBA", (STAGE_W, STAGE_H), (0, 0, 0, dim_alpha))
        stage = Image.alpha_composite(base_stage, dim_overlay)
        if sx1 > sx0 and sy1 > sy0:
            stage.paste(base_stage.crop((sx0, sy0, sx1, sy1)), (sx0, sy0))
    else:
        stage = base_stage

    draw = ImageDraw.Draw(stage)
    if draw_box:
        for pad, alpha in ((8, 55), (4, 110)):
            draw.rounded_rectangle(
                [sx0 - pad, sy0 - pad, sx1 + pad, sy1 + pad],
                radius=16 + pad,
                outline=(255, 122, 24, alpha),
                width=4,
            )
        draw.rounded_rectangle(
            [sx0, sy0, sx1, sy1],
            radius=14,
            outline=(255, 132, 31, 255),
            width=6,
        )

    if label:
        font = load_font(34)
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pad_x, pad_y = 22, 12
        lx0 = max(24, min(sx0, STAGE_W - tw - pad_x * 2 - 24))
        ly0 = sy0 - th - pad_y * 2 - 14
        if ly0 < 24:
            ly0 = min(STAGE_H - th - pad_y * 2 - 24, sy1 + 14)
        draw.rounded_rectangle(
            [lx0, ly0, lx0 + tw + pad_x * 2, ly0 + th + pad_y * 2],
            radius=12,
            fill=(255, 122, 24, 245),
        )
        draw.text((lx0 + pad_x, ly0 + pad_y - 3), label, font=font, fill=(255, 255, 255, 255))

    return stage.convert("RGB"), (sx0, sy0, sx1 - sx0, sy1 - sy0)


def split_caption_chunks(text: str, max_chars: int = 18) -> list[str]:
    raw_clauses = [c.strip() for c in re.split(r"[，。！？；：、\n]+", text.strip()) if c.strip()]
    chunks: list[str] = []
    for cl in raw_clauses:
        if len(cl) <= max_chars:
            if chunks and len(chunks[-1]) + len(cl) <= max_chars - 2:
                chunks[-1] = chunks[-1] + " " + cl
            else:
                chunks.append(cl)
        else:
            tokens = re.findall(r"[A-Za-z0-9._-]+|\s+|.", cl)
            cur = ""
            for tk in tokens:
                if len(cur) + len(tk) <= max_chars:
                    cur += tk
                else:
                    if cur.strip():
                        chunks.append(cur.strip())
                    cur = tk.lstrip()
            if cur.strip():
                chunks.append(cur.strip())
    return chunks or [text.strip()]


def allocate_chunk_windows(chunks: list[str], dur: float) -> list[tuple[float, float, str]]:
    weights = [max(3, len(c)) for c in chunks]
    total_w = sum(weights)
    t_cur = 0.0
    out: list[tuple[float, float, str]] = []
    for ch, w in zip(chunks, weights):
        dt = dur * (w / total_w)
        out.append((t_cur, t_cur + dt, ch))
        t_cur += dt
    return out


def build_subtitle_overlay(
    size: tuple[int, int],
    text: str,
    keywords: list[str] | None = None,
    bottom_margin: int = 44,
    font_size: int = 46,
    style: str = "box",
) -> tuple[Image.Image, tuple[int, int]] | None:
    if not text.strip():
        return None
    fw, fh = size
    dummy = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d_dummy = ImageDraw.Draw(dummy)
    font = load_font(font_size)
    norm_style = (style or "box").strip().lower()
    is_outline = norm_style == "outline"
    stroke_w = 5 if is_outline else 0

    max_w = int(fw * 0.90)
    lines: list[str] = []
    cur = ""
    tokens = re.findall(r"[A-Za-z0-9._-]+|\s+|.", text.strip())
    for tk in tokens:
        test = cur + tk
        if d_dummy.textbbox((0, 0), test, font=font, stroke_width=stroke_w)[2] <= max_w:
            cur = test
        else:
            if cur.strip():
                lines.append(cur.strip())
            cur = tk.lstrip()
    if cur.strip():
        lines.append(cur.strip())
    if len(lines) > 2:
        lines = [lines[0], "".join(lines[1:])[:22] + "…"]

    line_heights, line_widths, line_y_offsets = [], [], []
    for ln in lines:
        bb = d_dummy.textbbox((0, 0), ln, font=font, stroke_width=stroke_w)
        line_widths.append(bb[2] - bb[0])
        line_heights.append(bb[3] - bb[1])
        line_y_offsets.append(bb[1])

    pad_x, pad_y, line_gap = (18, 12, 12) if is_outline else (34, 16, 10)
    box_w = max(line_widths) + pad_x * 2
    box_h = sum(line_heights) + line_gap * (len(lines) - 1) + pad_y * 2
    bx0 = (fw - box_w) // 2
    by0 = fh - box_h - bottom_margin

    strip = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip)
    if not is_outline:
        draw.rounded_rectangle(
            [0, 0, box_w - 1, box_h - 1],
            radius=16,
            fill=(10, 18, 17, 230),
            outline=(255, 212, 59, 64),
            width=2,
        )

    kws = sorted([k for k in (keywords or []) if k], key=len, reverse=True)
    main_fill = (255, 255, 255, 255) if is_outline else (248, 250, 252, 255)
    kw_fill = (74, 222, 128, 255) if is_outline else (255, 212, 59, 255)
    stroke_fill = (0, 0, 0, 255)

    y_cursor = pad_y
    for idx, ln in enumerate(lines):
        lw = line_widths[idx]
        x_cursor = (box_w - lw) // 2
        y_draw = (y_cursor - line_y_offsets[idx]) if is_outline else (y_cursor - 2)
        matched_kw = next((kw for kw in kws if kw in ln), None)
        if matched_kw:
            parts = ln.split(matched_kw)
            for p_i, part in enumerate(parts):
                if part:
                    if is_outline:
                        draw.text((x_cursor, y_draw), part, font=font, fill=main_fill, stroke_width=stroke_w, stroke_fill=stroke_fill)
                        x_cursor += int(round(draw.textlength(part, font=font)))
                    else:
                        draw.text((x_cursor, y_draw), part, font=font, fill=main_fill)
                        x_cursor += draw.textbbox((0, 0), part, font=font)[2]
                if p_i < len(parts) - 1:
                    if is_outline:
                        draw.text((x_cursor, y_draw), matched_kw, font=font, fill=kw_fill, stroke_width=stroke_w, stroke_fill=stroke_fill)
                        x_cursor += int(round(draw.textlength(matched_kw, font=font)))
                    else:
                        draw.text((x_cursor, y_draw), matched_kw, font=font, fill=kw_fill)
                        x_cursor += draw.textbbox((0, 0), matched_kw, font=font)[2]
        else:
            if is_outline:
                draw.text((x_cursor, y_draw), ln, font=font, fill=main_fill, stroke_width=stroke_w, stroke_fill=stroke_fill)
            else:
                draw.text((x_cursor, y_draw), ln, font=font, fill=main_fill)
        y_cursor += line_heights[idx] + line_gap

    return strip, (bx0, by0)


def compute_camera_window(
    t: float,
    dur: float,
    hl_rect: tuple[int, int, int, int],
    zoom_scale: float = 1.65,
    aspect_ratio: float = 16 / 9,
) -> tuple[float, float, float, float]:
    hx, hy, hw, hh = hl_rect
    cx_target = hx + hw / 2.0
    cy_target = hy + hh / 2.0

    if aspect_ratio < (STAGE_W / STAGE_H):
        base_h = float(STAGE_H)
        base_w = base_h * aspect_ratio
    else:
        base_w = float(STAGE_W)
        base_h = base_w / aspect_ratio

    if zoom_scale <= 1.10:
        mix = ease_in_out_cubic(t / max(0.2, dur))
        z = 1.0 + (max(1.0, zoom_scale) - 1.0) * mix
    else:
        max_zoom_w = base_w / max(hw * 1.15, 320)
        max_zoom_h = base_h / max(hh * 1.24, 240)
        target_zoom = max(1.06, min(zoom_scale, max_zoom_w, max_zoom_h, 2.40))

        if t <= 0.45:
            z = 1.0
            mix = 0.0
        elif t <= 1.65:
            mix = ease_in_out_cubic((t - 0.45) / 1.20)
            z = 1.0 + (target_zoom - 1.0) * mix
        else:
            mix = 1.0
            rem = max(0.001, dur - 1.65)
            drift = min(1.0, (t - 1.65) / rem)
            z = target_zoom * (1.0 + 0.04 * drift)

    win_w = base_w / z
    win_h = base_h / z

    clamped_cx = max(win_w / 2.0, min(STAGE_W - win_w / 2.0, cx_target))
    clamped_cy = max(win_h / 2.0, min(STAGE_H - win_h / 2.0, cy_target))

    cx = clamped_cx if aspect_ratio < 1.35 else (STAGE_W / 2.0) * (1.0 - mix) + clamped_cx * mix
    cy = clamped_cy if aspect_ratio < 1.35 else (STAGE_H / 2.0) * (1.0 - mix) + clamped_cy * mix

    x0 = max(0.0, min(STAGE_W - win_w, cx - win_w / 2.0))
    y0 = max(0.0, min(STAGE_H - win_h, cy - win_h / 2.0))
    return x0, y0, win_w, win_h


def render_affine_view(
    stage: Image.Image,
    win: tuple[float, float, float, float],
    target_size: tuple[int, int],
) -> Image.Image:
    x0, y0, win_w, win_h = win
    tw, th = target_size
    sx = win_w / tw
    sy = win_h / th
    return stage.transform(
        (tw, th),
        Image.Transform.AFFINE,
        (sx, 0.0, x0, 0.0, sy, y0),
        resample=Image.Resampling.BICUBIC,
    )


def build_9x16_header_template(cfg: dict[str, Any]) -> Image.Image:
    """Create clean persistent top gold headline + calm deep-emerald backdrop for 1080x1920."""
    w, h = ASPECT_SIZES["9x16"]
    canvas = _make_clean_emerald_backdrop(w, h, frame_margin=0).convert("RGB")
    draw = ImageDraw.Draw(canvas)
    draw.line([(20, 424), (w - 20, 424)], fill=(34, 72, 66), width=2)
    draw.line([(20, 1396), (w - 20, 1396)], fill=(34, 72, 66), width=2)

    header = cfg.get("wechat_header", {})
    tag = header.get("tag", "老张用AI · 实操")
    line1 = header.get("line1", "")
    line2 = header.get("line2", "")

    t_font = load_font(34)
    tb = draw.textbbox((0, 0), tag, font=t_font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    draw.rounded_rectangle([64, 118, 64 + tw + 44, 118 + th + 20], radius=12, fill=(255, 212, 59))
    draw.text((86, 126), tag, font=t_font, fill=(17, 19, 21))

    h_font = load_font(74)
    draw.text((64, 198), line1, font=h_font, fill=(255, 255, 255))
    draw.text((64, 294), line2, font=h_font, fill=(255, 212, 59))
    return canvas


def compose_aspect_frame(
    stage: Image.Image,
    t: float,
    dur: float,
    hl_rect: tuple[int, int, int, int],
    zoom_scale: float,
    aspect: str,
    header_9x16: Image.Image | None = None,
) -> Image.Image:
    out_w, out_h = ASPECT_SIZES[aspect]
    if aspect == "16x9":
        win = compute_camera_window(t, dur, hl_rect, zoom_scale, 16 / 9)
        return render_affine_view(stage, win, (out_w, out_h))
    if aspect == "3x4":
        win = compute_camera_window(t, dur, hl_rect, zoom_scale, 3 / 4)
        return render_affine_view(stage, win, (out_w, out_h))
    assert header_9x16 is not None
    frame = header_9x16.copy()
    band_w, band_h = 1040, 960
    win = compute_camera_window(t, dur, hl_rect, zoom_scale, band_w / band_h)
    band = render_affine_view(stage, win, (band_w, band_h))
    frame.paste(band, ((out_w - band_w) // 2, 430))
    return frame


def draw_ruler_grid(img: Image.Image, shot_id: str) -> Image.Image:
    out = img.convert("RGBA")
    overlay = Image.new("RGBA", out.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = load_font(18)
    w, h = out.size
    for x in range(0, w, 100):
        draw.line([(x, 0), (x, h)], fill=(0, 255, 220, 60), width=1)
        draw.text((x + 3, 4), str(x), font=font, fill=(0, 255, 220, 210))
    for y in range(0, h, 100):
        draw.line([(0, y), (w, y)], fill=(0, 255, 220, 60), width=1)
        draw.text((4, y + 2), str(y), font=font, fill=(0, 255, 220, 210))
    badge_font = load_font(32)
    draw.rounded_rectangle([w - 165, 16, w - 16, 68], radius=10, fill=(255, 80, 30, 230))
    draw.text((w - 150, 22), shot_id, font=badge_font, fill=(255, 255, 255, 255))
    return Image.alpha_composite(out, overlay).convert("RGB")


# ---------------------------------------------------------------------------
# 音效合成、外部音效加载与关键词毫秒卡点
# ---------------------------------------------------------------------------

_SFX_DEFAULT_DB = {
    "whoosh": -21.0,
    "pop": -16.0,
    "stamp": -14.0,
    "thud": -14.0,
    "ding": -17.0,
    "switch": -19.0,
    "type": -20.0,
}


def _mono_to_stereo_s16(mono: list[int]) -> array.array:
    stereo = array.array("h", [0] * (len(mono) * 2))
    stereo[0::2] = array.array("h", mono)
    stereo[1::2] = array.array("h", mono)
    return stereo


def generate_soft_whoosh_samples(sr: int, duration: float = 0.55, peak_db: float = -21.0) -> array.array:
    """Synthesize a gentle airy filtered-noise whoosh for chapter card transitions."""
    n = int(round(duration * sr))
    rng = random.Random(42)
    amp = 32767.0 * (10.0 ** (peak_db / 20.0))
    lp = 0.0
    prev = 0.0
    mono: list[int] = []
    for i in range(n):
        u = i / max(1, n - 1)
        env = math.sin(math.pi * u) ** 1.8
        alpha = 0.03 + 0.14 * math.sin(math.pi * u)
        white = rng.uniform(-1.0, 1.0)
        lp = lp + alpha * (white - lp)
        bp = lp - 0.96 * prev
        prev = lp
        val = int(max(-32767, min(32767, bp * env * amp * 2.4)))
        mono.append(val)
    return _mono_to_stereo_s16(mono)


def synthesize_sfx(sfx_type: str, sr: int = 44100, peak_db: float | None = None) -> array.array:
    """纯 Python 数学波形合成 6 种常见卡点音效（whoosh/pop/stamp/ding/switch/type）。"""
    kind = (sfx_type or "pop").strip().lower()
    db = peak_db if peak_db is not None else _SFX_DEFAULT_DB.get(kind, -17.0)
    amp = 32767.0 * (10.0 ** (db / 20.0))

    if kind == "whoosh":
        return generate_soft_whoosh_samples(sr, duration=0.55, peak_db=db)

    if kind == "pop":
        dur = 0.14
        n = int(round(dur * sr))
        mono: list[int] = []
        phase = 0.0
        for i in range(n):
            t = i / sr
            u = i / max(1, n - 1)
            freq = 320.0 + 580.0 * (u ** 0.7)
            phase += 2.0 * math.pi * freq / sr
            env = min(1.0, t / 0.008) * math.exp(-18.0 * t)
            mono.append(int(max(-32767, min(32767, math.sin(phase) * env * amp))))
        return _mono_to_stereo_s16(mono)

    if kind in ("stamp", "thud"):
        dur = 0.22
        n = int(round(dur * sr))
        rng = random.Random(7)
        mono = []
        phase = 0.0
        for i in range(n):
            t = i / sr
            freq = 180.0 * math.exp(-12.0 * t) + 48.0
            phase += 2.0 * math.pi * freq / sr
            body = math.sin(phase) * math.exp(-14.0 * t)
            click = rng.uniform(-1.0, 1.0) * math.exp(-160.0 * t) * 0.45
            env_attack = min(1.0, t / 0.003)
            val = (body + click) * env_attack * amp
            mono.append(int(max(-32767, min(32767, val))))
        return _mono_to_stereo_s16(mono)

    if kind == "ding":
        dur = 0.38
        n = int(round(dur * sr))
        mono = []
        for i in range(n):
            t = i / sr
            attack = min(1.0, t / 0.006)
            sig = (
                0.62 * math.sin(2.0 * math.pi * 1046.5 * t) * math.exp(-7.5 * t)
                + 0.28 * math.sin(2.0 * math.pi * 1568.0 * t) * math.exp(-9.5 * t)
                + 0.14 * math.sin(2.0 * math.pi * 2093.0 * t) * math.exp(-12.0 * t)
            )
            mono.append(int(max(-32767, min(32767, sig * attack * amp))))
        return _mono_to_stereo_s16(mono)

    if kind == "switch":
        dur = 0.18
        n = int(round(dur * sr))
        rng = random.Random(19)
        mono = []
        phase = 0.0
        prev = 0.0
        for i in range(n):
            t = i / sr
            u = i / max(1, n - 1)
            freq = 1250.0 - 830.0 * u
            phase += 2.0 * math.pi * freq / sr
            w = rng.uniform(-1.0, 1.0)
            hp = w - 0.85 * prev
            prev = w
            env = math.sin(math.pi * u) ** 1.4
            sig = (0.55 * math.sin(phase) + 0.45 * hp) * env
            mono.append(int(max(-32767, min(32767, sig * amp))))
        return _mono_to_stereo_s16(mono)

    # default: type (crisp click)
    dur = 0.06
    n = int(round(dur * sr))
    mono = []
    for i in range(n):
        t = i / sr
        env = min(1.0, t / 0.002) * math.exp(-65.0 * t)
        sig = math.sin(2.0 * math.pi * 2400.0 * t) * 0.7 + math.sin(2.0 * math.pi * 4100.0 * t) * 0.3
        mono.append(int(max(-32767, min(32767, sig * env * amp))))
    return _mono_to_stereo_s16(mono)


def load_external_sfx_samples(path: Path, sr: int = 44100, gain_db: float = 0.0) -> array.array:
    """通过 ffmpeg 将外部音效文件解码为 44.1kHz stereo s16 PCM 数组。"""
    proc = subprocess.run(
        [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-i", str(path),
            "-f", "s16le", "-acodec", "pcm_s16le",
            "-ar", str(sr), "-ac", "2", "-",
        ],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    arr = array.array("h")
    arr.frombytes(proc.stdout)
    if abs(gain_db) > 0.01:
        gain = 10.0 ** (gain_db / 20.0)
        for i in range(len(arr)):
            arr[i] = int(max(-32767, min(32767, arr[i] * gain)))
    return arr


def collect_keyword_sfx_events(shot: dict[str, Any], shot_dur: float) -> list[dict[str, Any]]:
    """根据 cues 与 keyword_sfx/auto_keyword_sfx 推算关键词出口毫秒卡点音效。"""
    kw_map: dict[str, str] = dict(shot.get("keyword_sfx") or {})
    auto_sfx = shot.get("auto_keyword_sfx")
    if isinstance(auto_sfx, str) and auto_sfx.strip():
        for kw in shot.get("highlight_keywords") or []:
            if kw and kw not in kw_map:
                kw_map[kw] = auto_sfx.strip()

    if not kw_map:
        return []

    events: list[dict[str, Any]] = []
    last_hit: dict[str, float] = {}
    cues = shot.get("cues") or []
    sorted_kws = sorted(kw_map.keys(), key=len, reverse=True)

    for cue in cues:
        text = str(cue.get("text", ""))
        c0 = float(cue.get("start", 0.0))
        c1 = min(shot_dur, float(cue.get("end", c0 + 0.5)))
        if not text or c1 <= c0:
            continue
        for kw in sorted_kws:
            idx = text.find(kw)
            if idx < 0:
                continue
            frac = idx / max(1, len(text))
            t_hit = max(0.0, min(max(0.0, shot_dur - 0.05), c0 + (c1 - c0) * frac))
            if kw in last_hit and (t_hit - last_hit[kw]) < 0.8:
                continue
            last_hit[kw] = t_hit
            events.append({"at": round(t_hit, 3), "type": kw_map[kw], "keyword": kw})
    return events


def mix_sfx_into_wav(wav_path: Path, sfx_events: list[dict[str, Any]], cfg_dir: Path, sr: int = 44100) -> None:
    """在 44.1kHz stereo PCM 域将多个卡点音效叠加进已存在的 WAV 文件。"""
    if not sfx_events:
        return
    with wave.open(str(wav_path), "rb") as wf:
        params = wf.getparams()
        raw_bytes = wf.readframes(wf.getnframes())
    base = array.array("h")
    base.frombytes(raw_bytes)
    total_len = len(base)

    for ev in sfx_events:
        t_at = float(ev.get("at", ev.get("time", 0.0)))
        if t_at < 0:
            continue
        offset = int(round(t_at * sr)) * 2
        if offset >= total_len:
            continue

        ext_file = ev.get("file")
        if ext_file:
            sfx_path = resolve_media_path(ext_file, cfg_dir)
            if not sfx_path.exists():
                raise FileNotFoundError(f"Missing SFX file: {sfx_path}")
            samples = load_external_sfx_samples(sfx_path, sr=sr, gain_db=float(ev.get("gain_db", 0.0)))
        else:
            samples = synthesize_sfx(
                str(ev.get("type", "pop")),
                sr=sr,
                peak_db=float(ev["peak_db"]) if "peak_db" in ev else None,
            )

        copy_n = min(len(samples), total_len - offset)
        for i in range(copy_n):
            mixed = base[offset + i] + samples[i]
            if mixed > 32767:
                mixed = 32767
            elif mixed < -32767:
                mixed = -32767
            base[offset + i] = mixed

    with wave.open(str(wav_path), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(base.tobytes())


# ---------------------------------------------------------------------------
# Overlays 动态卡点贴纸/红章/浮窗/透明人像叠加层
# ---------------------------------------------------------------------------

def _load_overlay_image(path: Path, max_w: int) -> Image.Image:
    im = Image.open(path).convert("RGBA")
    iw, ih = im.size
    if iw <= 0 or ih <= 0:
        return Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    scale = max_w / float(iw)
    nw = max(16, int(round(iw * scale)))
    nh = max(16, int(round(ih * scale)))
    return im.resize((nw, nh), Image.Resampling.LANCZOS)


def render_overlay_layer(overlay_spec: dict[str, Any], frame_size: tuple[int, int], cfg_dir: Path) -> Image.Image:
    """预渲染单个 overlay 贴纸为透明 RGBA 图层。"""
    fw, fh = frame_size
    kind = str(overlay_spec.get("kind", "badge")).strip().lower()
    text = str(overlay_spec.get("text", "")).strip()
    subtext = str(overlay_spec.get("subtext", "")).strip()

    if kind == "image":
        raw_p = overlay_spec.get("path") or overlay_spec.get("file")
        if not raw_p:
            raise ValueError("image overlay requires 'path' or 'file'")
        img_path = resolve_media_path(raw_p, cfg_dir)
        if not img_path.exists():
            raise FileNotFoundError(f"Missing overlay image: {img_path}")
        scale_ratio = float(overlay_spec.get("scale", 0.25))
        layer = _load_overlay_image(img_path, max(64, int(round(fw * scale_ratio))))
        rot = float(overlay_spec.get("rotate", 0.0))
        if abs(rot) > 0.1:
            layer = layer.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
        return layer

    if kind == "stamp":
        color = parse_color(overlay_spec.get("color"), (239, 68, 68, 255))
        bg = parse_color(overlay_spec.get("bg_color"), (255, 255, 255, 238))
        font_sz = int(overlay_spec.get("font_size", max(40, int(round(fw * 0.034)))))
        font = load_font(font_sz, bold=True)
        dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
        label = text or "重点"
        bb = dummy.textbbox((0, 0), label, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pad_x, pad_y = int(font_sz * 0.65), int(font_sz * 0.36)
        w, h = tw + pad_x * 2, th + pad_y * 2
        margin = 16
        canvas = Image.new("RGBA", (w + margin * 2, h + margin * 2), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle([margin, margin, margin + w, margin + h], radius=16, fill=bg, outline=color, width=8)
        draw.rounded_rectangle(
            [margin + 10, margin + 10, margin + w - 10, margin + h - 10],
            radius=10,
            outline=(color[0], color[1], color[2], 180),
            width=3,
        )
        draw.text((margin + pad_x - bb[0], margin + pad_y - bb[1]), label, font=font, fill=color)
        rot = float(overlay_spec.get("rotate", -8.0))
        if abs(rot) > 0.1:
            canvas = canvas.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
        return canvas

    if kind == "callout":
        accent = parse_color(overlay_spec.get("color"), (255, 212, 59, 255))
        bg = parse_color(overlay_spec.get("bg_color"), (11, 22, 21, 236))
        t_color = parse_color(overlay_spec.get("text_color"), (248, 250, 252, 255))
        s_color = parse_color(overlay_spec.get("sub_color"), (167, 243, 208, 240))
        t_sz = int(overlay_spec.get("font_size", max(32, int(round(fw * 0.025)))))
        s_sz = int(max(22, round(t_sz * 0.72)))
        t_font = load_font(t_sz, bold=True)
        s_font = load_font(s_sz, bold=False)
        dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
        tb = dummy.textbbox((0, 0), text or "要点提示", font=t_font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        sw, sh = (0, 0)
        sb = (0, 0, 0, 0)
        if subtext:
            sb = dummy.textbbox((0, 0), subtext, font=s_font)
            sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        pad_x, pad_y = 28, 20
        gap = 10 if subtext else 0
        w = max(tw, sw) + pad_x * 2 + 14
        h = th + (sh + gap if subtext else 0) + pad_y * 2
        pad_shadow = 18
        canvas = Image.new("RGBA", (w + pad_shadow * 2, h + pad_shadow * 2), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(canvas)
        sdraw.rounded_rectangle(
            [pad_shadow + 4, pad_shadow + 6, pad_shadow + w + 4, pad_shadow + h + 6],
            radius=18,
            fill=(0, 0, 0, 120),
        )
        canvas = canvas.filter(ImageFilter.GaussianBlur(radius=6))
        draw = ImageDraw.Draw(canvas)
        draw.rounded_rectangle(
            [pad_shadow, pad_shadow, pad_shadow + w, pad_shadow + h],
            radius=16,
            fill=bg,
            outline=(accent[0], accent[1], accent[2], 140),
            width=2,
        )
        draw.rounded_rectangle(
            [pad_shadow + 10, pad_shadow + 14, pad_shadow + 18, pad_shadow + h - 14],
            radius=4,
            fill=accent,
        )
        tx = pad_shadow + pad_x + 12
        ty = pad_shadow + pad_y
        draw.text((tx - tb[0], ty - tb[1]), text or "要点提示", font=t_font, fill=t_color)
        if subtext:
            draw.text((tx - sb[0], ty + th + gap - sb[1]), subtext, font=s_font, fill=s_color)
        return canvas

    # badge
    bg = parse_color(overlay_spec.get("bg_color"), (17, 24, 39, 240))
    fg = parse_color(overlay_spec.get("text_color"), (250, 204, 21, 255))
    border = parse_color(overlay_spec.get("color"), (250, 204, 21, 220))
    font_sz = int(overlay_spec.get("font_size", max(30, int(round(fw * 0.024)))))
    font = load_font(font_sz, bold=True)
    dummy = ImageDraw.Draw(Image.new("RGBA", (16, 16)))
    label = text or "HIGHLIGHT"
    bb = dummy.textbbox((0, 0), label, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad_x, pad_y = int(font_sz * 0.8), int(font_sz * 0.42)
    w, h = tw + pad_x * 2, th + pad_y * 2
    margin = 10
    canvas = Image.new("RGBA", (w + margin * 2, h + margin * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle([margin, margin, margin + w, margin + h], radius=h // 2, fill=bg, outline=border, width=3)
    draw.text((margin + pad_x - bb[0], margin + pad_y - bb[1]), label, font=font, fill=fg)
    rot = float(overlay_spec.get("rotate", 0.0))
    if abs(rot) > 0.1:
        canvas = canvas.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True)
    return canvas


def compile_overlays_for_shot(
    shot: dict[str, Any],
    beat_spans: list[tuple[int, int, dict[str, Any], Any, tuple[int, int, int, int]]],
    frame_size: tuple[int, int],
    cfg_dir: Path,
    fps: int,
    total_frames: int,
) -> list[dict[str, Any]]:
    """预编译 shot 级与 beat 级的所有 overlays。"""
    compiled: list[dict[str, Any]] = []

    def _add(ov: dict[str, Any], base_f: int, max_f: int) -> None:
        start_s = float(ov.get("start", 0.0))
        end_s = float(ov.get("end", max(start_s + 1.2, (max_f - base_f) / fps)))
        f0 = max(base_f, base_f + int(round(start_s * fps)))
        f1 = min(max_f, base_f + int(round(end_s * fps)))
        if f1 <= f0:
            return
        layer = render_overlay_layer(ov, frame_size, cfg_dir)
        pos = ov.get("pos", [0.5, 0.25])
        compiled.append({
            "f0": f0,
            "f1": f1,
            "layer": layer,
            "pos": (float(pos[0]), float(pos[1])),
            "enter_sec": float(ov.get("enter_sec", 0.22)),
            "exit_sec": float(ov.get("exit_sec", 0.14)),
        })

    for ov in shot.get("overlays") or []:
        _add(ov, 0, total_frames)

    for bf0, bf1, beat, _, _ in beat_spans:
        for ov in beat.get("overlays") or []:
            _add(ov, bf0, bf1)

    return compiled


def apply_overlays_to_frame(
    frame: Image.Image,
    compiled_overlays: list[dict[str, Any]],
    f_i: int,
    fps: int,
) -> Image.Image:
    """在指定帧上按弹性缩放 + 安全区定位叠加活跃的 overlays。"""
    active = [ov for ov in compiled_overlays if ov["f0"] <= f_i < ov["f1"]]
    if not active:
        return frame

    fw, fh = frame.size
    out = frame.convert("RGBA")
    for ov in active:
        t_in = (f_i - ov["f0"]) / fps
        t_rem = (ov["f1"] - f_i) / fps
        enter_s = max(0.05, ov["enter_sec"])
        exit_s = max(0.04, ov["exit_sec"])

        if t_in < enter_s:
            p = t_in / enter_s
            scale = 0.55 + 0.45 * ease_out_back(p)
            alpha_mul = min(1.0, p * 1.8)
        else:
            scale = 1.0
            alpha_mul = min(1.0, t_rem / exit_s) if t_rem < exit_s else 1.0

        layer: Image.Image = ov["layer"]
        lw, lh = layer.size
        sw = max(8, int(round(lw * scale)))
        sh = max(8, int(round(lh * scale)))
        if (sw, sh) != (lw, lh):
            cur = layer.resize((sw, sh), Image.Resampling.BILINEAR)
        else:
            cur = layer

        if alpha_mul < 0.999:
            cur = cur.copy()
            a_band = cur.getchannel("A").point(lambda v: int(v * alpha_mul))
            cur.putalpha(a_band)

        px, py = ov["pos"]
        cx = int(round(px * fw))
        cy = int(round(py * fh))
        x0 = max(12, min(fw - sw - 12, cx - sw // 2))
        y0 = max(12, min(fh - sh - 12, cy - sh // 2))
        out.paste(cur, (x0, y0), cur)

    return out.convert("RGB")


# ---------------------------------------------------------------------------
# 音频清单与音画渲染管线
# ---------------------------------------------------------------------------

def build_audio_manifest(cfg: dict[str, Any], cfg_dir: Path, out_dir: Path) -> list[dict[str, Any]]:
    """Build lossless 44.1kHz stereo WAV manifest from pre-cleaned ChatCut WAVs + SFX."""
    audio_out = out_dir / "audio_44k"
    audio_out.mkdir(parents=True, exist_ok=True)
    sr = 44100
    manifest: list[dict[str, Any]] = []
    srt_lines: list[str] = []
    cursor = 0.0
    srt_idx = 1

    for shot in cfg["shots"]:
        sid = shot["id"]
        stype = shot.get("type", "spotlight")
        wav_44k = audio_out / f"{sid}.wav"

        if stype == "chapter":
            dur = float(shot.get("duration", 2.4))
            n_frames = int(round(dur * sr))
            padded = array.array("h", [0] * (n_frames * 2))
            with wave.open(str(wav_44k), "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(padded.tobytes())

            chapter_sfx = list(shot.get("sfx_events") or [])
            default_sfx = shot.get("sfx", "whoosh")
            if default_sfx and not chapter_sfx:
                chapter_sfx = [{"at": min(0.08, max(0.0, (dur - 0.55) / 2.0)), "type": str(default_sfx)}]
            if chapter_sfx:
                mix_sfx_into_wav(wav_44k, chapter_sfx, cfg_dir, sr=sr)

            manifest.append({"id": sid, "type": "chapter", "duration": dur, "start": round(cursor, 3), "end": round(cursor + dur, 3), "file": str(wav_44k)})
            cursor += dur
            continue

        if stype == "external_clip" and not shot.get("audio_file"):
            raw_clip = shot.get("clip") or shot.get("video")
            if not raw_clip:
                raise ValueError(f"external_clip shot {sid} missing 'clip'/'video' or 'audio_file'")
            clip_path = resolve_media_path(raw_clip, cfg_dir)
            if not clip_path.exists():
                raise FileNotFoundError(f"Missing external_clip for {sid}: {clip_path}")
            dur = float(shot.get("duration") or ffprobe_duration(clip_path))
            use_clip_audio = bool(shot.get("use_clip_audio", True))
            if use_clip_audio and ffprobe_has_audio(clip_path):
                run_cmd([
                    _ffmpeg(), "-y", "-loglevel", "error",
                    "-t", f"{dur:.3f}", "-i", str(clip_path),
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                    "-ar", str(sr), "-ac", "2", "-sample_fmt", "s16",
                    str(wav_44k),
                ])
                dur = ffprobe_duration(wav_44k)
            else:
                n_frames = int(round(dur * sr))
                padded = array.array("h", [0] * (n_frames * 2))
                with wave.open(str(wav_44k), "wb") as wf:
                    wf.setnchannels(2)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    wf.writeframes(padded.tobytes())

            sfx_list = list(shot.get("sfx_events") or []) + collect_keyword_sfx_events(shot, dur)
            if sfx_list:
                mix_sfx_into_wav(wav_44k, sfx_list, cfg_dir, sr=sr)
            manifest.append({"id": sid, "type": stype, "duration": round(dur, 3), "start": round(cursor, 3), "end": round(cursor + dur, 3), "file": str(wav_44k)})
            cursor += dur
            print(f"[AUDIO] {sid} (external_clip): {dur:.3f}s", flush=True)
            continue

        src_audio = resolve_media_path(shot["audio_file"], cfg_dir)
        if not src_audio.exists():
            raise FileNotFoundError(f"Missing audio_file for {sid}: {src_audio}")

        explicit_sfx = list(shot.get("sfx_events") or [])
        has_kw_sfx = bool(shot.get("keyword_sfx") or shot.get("auto_keyword_sfx"))
        needs_rebuild = (
            bool(explicit_sfx)
            or has_kw_sfx
            or not (wav_44k.exists() and wav_44k.stat().st_size > 1000 and wav_44k.stat().st_mtime >= src_audio.stat().st_mtime)
        )
        if needs_rebuild:
            run_cmd([
                _ffmpeg(), "-y", "-loglevel", "error",
                "-i", str(src_audio),
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ar", str(sr), "-ac", "2", "-sample_fmt", "s16",
                str(wav_44k),
            ])
        dur = ffprobe_duration(wav_44k)

        all_sfx = explicit_sfx + collect_keyword_sfx_events(shot, dur)
        if all_sfx:
            mix_sfx_into_wav(wav_44k, all_sfx, cfg_dir, sr=sr)

        manifest.append({"id": sid, "type": stype, "duration": round(dur, 3), "start": round(cursor, 3), "end": round(cursor + dur, 3), "file": str(wav_44k)})

        cues = shot.get("cues")
        if cues:
            for cue in cues:
                c0 = max(0.0, float(cue["start"]))
                c1 = min(dur, float(cue["end"]))
                if c1 > c0 + 0.05:
                    srt_lines.append(f"{srt_idx}\n{fmt_srt(cursor + c0)} --> {fmt_srt(cursor + c1)}\n{cue['text']}\n")
                    srt_idx += 1
        elif shot.get("narration"):
            for t0, t1, ch in allocate_chunk_windows(split_caption_chunks(shot["narration"]), dur):
                srt_lines.append(f"{srt_idx}\n{fmt_srt(cursor + t0)} --> {fmt_srt(cursor + t1)}\n{ch}\n")
                srt_idx += 1
        cursor += dur
        sfx_note = f" (+{len(all_sfx)} sfx)" if all_sfx else ""
        print(f"[AUDIO] {sid}: {dur:.3f}s{sfx_note}", flush=True)

    (out_dir / "audio_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    srt_path = out_dir / f"{cfg['project_name']}.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    print(f"[OK] Built audio manifest ({cursor:.2f}s) & SRT: {srt_path}")
    return manifest


def fmt_srt(sec: float) -> str:
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def get_beats_for_shot(shot: dict[str, Any], default_dur: float) -> list[dict[str, Any]]:
    beats = shot.get("visual_beats")
    if beats:
        return beats
    return [shot]


def build_beat_stage(
    beat: dict[str, Any],
    cfg: dict[str, Any],
    cfg_dir: Path,
    cache_dir: Path,
    tag_name: str,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    btype = beat.get("type", "spotlight")
    if btype == "chapter":
        return build_chapter_stage(beat)
    src_video = resolve_media_path(beat.get("video", cfg["source_video"]), cfg_dir)
    t_sample = float(beat.get("src_time", (beat.get("src_in", 0.0) + beat.get("src_out", 2.0)) / 2.0))
    png = cache_dir / f"{tag_name}.png"
    extract_source_frame(src_video, t_sample, png)
    raw = Image.open(png)
    redacts = beat.get("redact", cfg.get("global_redact", []))
    hl = beat.get("highlight", [0.0, 0.0, 1.0, 1.0])
    if btype == "spotlight":
        return build_spotlight_stage(raw, hl, redacts, beat.get("label", ""), dim_alpha=112, draw_box=True)
    return build_spotlight_stage(raw, hl, redacts, "", dim_alpha=0, draw_box=False)


def iter_video_frames_elastic(video_path: Path, src_in: float, src_out: float, target_frames: int) -> Iterator[Image.Image]:
    src_dur = max(0.2, src_out - src_in)
    out_fps = target_frames / src_dur
    cmd = [
        _ffmpeg(), "-y", "-loglevel", "error",
        "-ss", f"{src_in:.3f}", "-t", f"{src_dur:.3f}",
        "-i", str(video_path),
        "-vf", f"fps={out_fps:.6f},scale={STAGE_W}:{STAGE_H}",
        "-frames:v", str(target_frames),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    frame_bytes = STAGE_W * STAGE_H * 3
    yielded = 0
    last_frame: Image.Image | None = None
    try:
        while yielded < target_frames:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            frame = Image.frombytes("RGB", (STAGE_W, STAGE_H), buf)
            last_frame = frame
            yield frame
            yielded += 1
        if last_frame is None:
            raise RuntimeError(f"Decoded 0 frames from {video_path}")
        while yielded < target_frames:
            yield last_frame
            yielded += 1
    finally:
        proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()
        proc.wait()


def iter_external_clip_frames(
    clip_path: Path,
    target_size: tuple[int, int],
    target_frames: int,
    fps: int,
    fit_mode: str = "cover",
    src_in: float = 0.0,
) -> Iterator[Image.Image]:
    """流式解码并缩放裁剪外部动效视频片段（HyperFrames / ChatCut MG）。"""
    tw, th = target_size
    if fit_mode == "contain":
        vf = (
            f"fps={fps},scale={tw}:{th}:force_original_aspect_ratio=decrease,"
            f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:color=#0C1A19"
        )
    else:
        vf = f"fps={fps},scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th}"

    cmd = [_ffmpeg(), "-y", "-loglevel", "error"]
    if src_in > 0.01:
        cmd.extend(["-ss", f"{src_in:.3f}"])
    cmd.extend([
        "-i", str(clip_path),
        "-vf", vf,
        "-frames:v", str(target_frames),
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ])
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdout is not None
    frame_bytes = tw * th * 3
    yielded = 0
    last_frame: Image.Image | None = None
    try:
        while yielded < target_frames:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            frame = Image.frombytes("RGB", (tw, th), buf)
            last_frame = frame
            yield frame
            yielded += 1
        if last_frame is None:
            raise RuntimeError(f"Decoded 0 frames from external_clip {clip_path}")
        while yielded < target_frames:
            yield last_frame
            yielded += 1
    finally:
        proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()
        proc.wait()


def mode_preview(cfg: dict[str, Any], cfg_dir: Path, out_dir: Path) -> None:
    qa_dir = out_dir / "qa"
    cache_dir = out_dir / "cache_frames"
    qa_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    issues: list[str] = []
    warnings: list[str] = []
    previews_16x9: list[Image.Image] = []
    previews_9x16: list[Image.Image] = []
    header_9x16 = build_9x16_header_template(cfg)
    fps = int(cfg.get("fps", 30))

    consecutive_type = ""
    consecutive_count = 0

    for shot in cfg["shots"]:
        sid = shot["id"]
        stype = shot.get("type", "spotlight")
        audio_raw = shot.get("audio_file")
        if audio_raw:
            audio_p = resolve_media_path(audio_raw, cfg_dir)
            if audio_p.exists():
                shot_dur = ffprobe_duration(audio_p)
            else:
                issues.append(f"{sid}: missing audio_file {audio_p}")
                shot_dur = float(shot.get("duration", 10.0))
        elif stype == "external_clip":
            clip_raw = shot.get("clip") or shot.get("video")
            if clip_raw and resolve_media_path(clip_raw, cfg_dir).exists():
                shot_dur = float(shot.get("duration") or ffprobe_duration(resolve_media_path(clip_raw, cfg_dir)))
            else:
                issues.append(f"{sid}: missing external_clip {clip_raw}")
                shot_dur = float(shot.get("duration", 3.0))
        else:
            shot_dur = float(shot.get("duration", 10.0))

        beats = get_beats_for_shot(shot, shot_dur)
        prev_t = 0.0
        for b_idx, beat in enumerate(beats):
            btype = beat.get("type", stype)
            btag = f"{sid}_b{b_idx + 1}" if len(beats) > 1 else sid
            end_t = float(beat.get("end_t", shot_dur))
            beat_dur = max(0.1, end_t - prev_t)
            mid_t = (prev_t + end_t) * 0.5
            prev_t = end_t

            if btype == consecutive_type:
                consecutive_count += 1
            else:
                consecutive_type = btype
                consecutive_count = 1
            if consecutive_count > 2 and btype != "chapter":
                warnings.append(f"{btag}: 连续 {consecutive_count} 个 '{btype}' 镜头未切换形态，建议交替 A/B-roll 或切镜")

            beat_overlays = list(beat.get("overlays") or [])
            shot_overlays = list(shot.get("overlays") or [])
            if btype != "chapter" and beat_dur > 4.5 and not beat_overlays and not shot_overlays:
                warnings.append(f"{btag}: 单镜时长 {beat_dur:.1f}s > 4.5s 且无 overlays，建议拆分 visual_beats 或加卡点贴纸")

            for ov in beat_overlays + shot_overlays:
                pos = ov.get("pos", [0.5, 0.25])
                if not (0.06 <= float(pos[0]) <= 0.94 and 0.06 <= float(pos[1]) <= 0.94):
                    warnings.append(f"{btag}: overlay '{ov.get('text', ov.get('kind'))}' pos={pos} 接近画面边缘，存在溢出风险")
                if str(ov.get("kind", "")).lower() == "image":
                    ov_p = ov.get("path") or ov.get("file")
                    if not ov_p or not resolve_media_path(ov_p, cfg_dir).exists():
                        issues.append(f"{btag}: missing overlay image {ov_p}")

            if btype == "external_clip":
                clip_raw = beat.get("clip") or beat.get("video")
                if not clip_raw:
                    issues.append(f"{btag}: missing external_clip 'clip'")
                    continue
                clip_p = resolve_media_path(clip_raw, cfg_dir)
                if not clip_p.exists():
                    issues.append(f"{btag}: missing external_clip {clip_p}")
                    continue
                clip_dur = ffprobe_duration(clip_p)
                t_sample = min(max(0.0, clip_dur * 0.5), float(beat.get("src_time", clip_dur * 0.5)))
                png = cache_dir / f"{btag}.png"
                extract_source_frame(clip_p, t_sample, png)
                raw_clip_img = Image.open(png)
                fit_mode = str(beat.get("fit_mode", "cover"))
                f16 = fit_image_to_box(raw_clip_img, ASPECT_SIZES["16x9"], fit_mode)
                full_frame_916 = bool(beat.get("full_frame", False))
                if full_frame_916:
                    f916 = fit_image_to_box(raw_clip_img, ASPECT_SIZES["9x16"], fit_mode)
                else:
                    f916 = header_9x16.copy()
                    band = fit_image_to_box(raw_clip_img, (1040, 960), fit_mode)
                    f916.paste(band, ((1080 - 1040) // 2, 430))
            else:
                if btype != "chapter":
                    src_raw = beat.get("video", cfg.get("source_video"))
                    if not src_raw:
                        issues.append(f"{btag}: missing source_video")
                        continue
                    src_v = resolve_media_path(src_raw, cfg_dir)
                    if not src_v.exists():
                        issues.append(f"{btag}: missing video {src_v}")
                        continue
                stage, hl_rect = build_beat_stage(beat, cfg, cfg_dir, cache_dir, btag)
                default_zoom = 1.06 if btype == "chapter" else 1.55
                zoom = float(beat.get("zoom_scale", default_zoom))
                f16 = compose_aspect_frame(stage, 2.2, 12.0, hl_rect, zoom, "16x9")
                f916 = compose_aspect_frame(stage, 2.2, 12.0, hl_rect, zoom, "9x16", header_9x16)

            # 预览峰值帧上的 overlays（让人工一眼排查挡脸、挡字、溢出）
            total_frames = max(1, int(round(shot_dur * fps)))
            mock_spans = [(0, total_frames, beat, None, (0, 0, 1, 1))]
            compiled_16 = compile_overlays_for_shot(shot, mock_spans, ASPECT_SIZES["16x9"], cfg_dir, fps, total_frames)
            if compiled_16:
                peak_f = (compiled_16[0]["f0"] + compiled_16[0]["f1"]) // 2
                f16 = apply_overlays_to_frame(f16, compiled_16, peak_f, fps)

            if btype != "chapter":
                cues = shot.get("cues", [])
                if cues:
                    best_cue = min(cues, key=lambda c: abs(((c["start"] + c["end"]) * 0.5) - mid_t))
                    sample_txt = best_cue["text"]
                elif shot.get("narration"):
                    sample_txt = split_caption_chunks(shot.get("narration", ""))[0]
                else:
                    sample_txt = ""
                if sample_txt:
                    sub_style = str(cfg.get("subtitle_style", "box"))
                    sub = build_subtitle_overlay((1920, 1080), sample_txt, shot.get("highlight_keywords", []), bottom_margin=44, font_size=46, style=sub_style)
                    if sub:
                        f16.paste(sub[0], sub[1], sub[0])
            previews_16x9.append(draw_ruler_grid(f16, btag))

            if b_idx == 0 and (btype in ("spotlight", "external_clip") or sid == "S02"):
                compiled_9 = compile_overlays_for_shot(shot, mock_spans, ASPECT_SIZES["9x16"], cfg_dir, fps, total_frames)
                if compiled_9:
                    peak_f9 = (compiled_9[0]["f0"] + compiled_9[0]["f1"]) // 2
                    f916 = apply_overlays_to_frame(f916, compiled_9, peak_f9, fps)
                if btype != "chapter":
                    cues = shot.get("cues", [])
                    sample_txt = cues[0]["text"] if cues else (split_caption_chunks(shot.get("narration", ""))[0] if shot.get("narration") else "")
                    if sample_txt:
                        sub_style = str(cfg.get("subtitle_style", "box"))
                        sub9 = build_subtitle_overlay((1080, 1920), sample_txt, shot.get("highlight_keywords", []), bottom_margin=240, font_size=48, style=sub_style)
                        if sub9:
                            f916.paste(sub9[0], sub9[1], sub9[0])
                previews_9x16.append(draw_ruler_grid(f916, btag))

    sheets: list[str] = []
    for i in range(0, len(previews_16x9), 4):
        batch = previews_16x9[i : i + 4]
        sheet = Image.new("RGB", (1920, 1080), (12, 14, 18))
        for j, tile in enumerate(batch):
            sheet.paste(tile.resize((960, 540), Image.Resampling.LANCZOS), ((j % 2) * 960, (j // 2) * 540))
        sp = qa_dir / f"qa_sheet_{i // 4 + 1:02d}.png"
        sheet.save(sp, quality=92)
        sheets.append(str(sp))

    if previews_9x16:
        w9 = len(previews_9x16)
        sheet9 = Image.new("RGB", (540 * w9, 960), (12, 14, 18))
        for j, tile in enumerate(previews_9x16):
            sheet9.paste(tile.resize((540, 960), Image.Resampling.LANCZOS), (j * 540, 0))
        sheet9.save(qa_dir / "qa_wechat_9x16.png", quality=92)

    status = "fail" if issues else ("warnings" if warnings else "pass")
    report = {
        "status": status,
        "shot_count": len(cfg["shots"]),
        "beat_previews": len(previews_16x9),
        "issues": issues,
        "warnings": warnings,
        "qa_sheets": sheets,
    }
    (qa_dir / "qa_precheck.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


def ffprobe_packet_frames(mp4_path: Path) -> int:
    try:
        res = run_cmd([
            _ffprobe(), "-v", "error",
            "-select_streams", "v:0",
            "-count_packets",
            "-show_entries", "stream=nb_read_packets",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(mp4_path),
        ])
        return int(res.stdout.strip())
    except Exception:
        return -1


def mode_render(
    cfg: dict[str, Any],
    cfg_dir: Path,
    out_dir: Path,
    aspect: str,
    final_output_path: Path | None = None,
    reuse_non_chapter: bool = False,
) -> Path:
    manifest = build_audio_manifest(cfg, cfg_dir, out_dir)
    manifest_map = {m["id"]: m for m in manifest}

    fps = int(cfg.get("fps", 30))
    out_w, out_h = ASPECT_SIZES[aspect]
    clips_dir = out_dir / f"clips_{aspect}"
    clips_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = out_dir / "cache_frames"
    cache_dir.mkdir(parents=True, exist_ok=True)
    header_9x16 = build_9x16_header_template(cfg) if aspect == "9x16" else None

    sr = 44100
    master_wav = out_dir / "master_voice.wav"
    specs: list[tuple[int, dict[str, Any], int, float]] = []
    cum_samples, prev_end_f = 0, 0
    with wave.open(str(master_wav), "wb") as mwf:
        mwf.setnchannels(2)
        mwf.setsampwidth(2)
        mwf.setframerate(sr)
        for idx, shot in enumerate(cfg["shots"], 1):
            sid = shot["id"]
            with wave.open(manifest_map[sid]["file"], "rb") as swf:
                n_s = swf.getnframes()
                mwf.writeframes(swf.readframes(n_s))
            cum_samples += n_s
            end_f = int(round((cum_samples / sr) * fps))
            specs.append((idx, shot, max(1, end_f - prev_end_f), n_s / sr))
            prev_end_f = end_f

    def _render_shot(spec: tuple[int, dict[str, Any], int, float]) -> Path:
        idx, shot, total_frames, dur = spec
        sid = shot["id"]
        stype = shot.get("type", "spotlight")
        clip_mp4 = clips_dir / f"{idx:02d}_{sid}_v.mp4"
        if reuse_non_chapter and stype != "chapter" and clip_mp4.exists() and ffprobe_packet_frames(clip_mp4) == total_frames:
            print(f"[Reuse {aspect}] {sid} ({total_frames}f)", flush=True)
            return clip_mp4

        raw_beats = get_beats_for_shot(shot, dur)
        beat_spans: list[tuple[int, int, dict[str, Any], Any, tuple[int, int, int, int]]] = []

        cursor_f = 0
        for b_idx, beat in enumerate(raw_beats):
            if b_idx == len(raw_beats) - 1:
                end_f = total_frames
            else:
                b_end_t = float(beat.get("end_t", dur))
                end_f = max(cursor_f + 1, min(total_frames, int(round(b_end_t * fps))))
            btype = beat.get("type", stype)
            if btype in ("video", "external_clip"):
                static_stage = None
                hl = beat.get("highlight", [0.0, 0.0, 1.0, 1.0])
                hl_rect = resolve_box(hl, STAGE_W, STAGE_H)
            else:
                btag = f"{sid}_b{b_idx + 1}" if len(raw_beats) > 1 else sid
                static_stage, hl_rect = build_beat_stage(beat, cfg, cfg_dir, cache_dir, btag)
            beat_spans.append((cursor_f, end_f, beat, static_stage, hl_rect))
            cursor_f = end_f

        compiled_overlays = compile_overlays_for_shot(shot, beat_spans, (out_w, out_h), cfg_dir, fps, total_frames)

        sub_windows: list[tuple[float, float, tuple[Image.Image, tuple[int, int]]]] = []
        if stype != "chapter":
            bm = 240 if aspect == "9x16" else 44
            fs = 48 if aspect != "16x9" else 46
            sub_style = str(cfg.get("subtitle_style", "box"))
            cues = shot.get("cues")
            if cues:
                for cue in cues:
                    ov = build_subtitle_overlay((out_w, out_h), cue["text"], shot.get("highlight_keywords", []), bottom_margin=bm, font_size=fs, style=sub_style)
                    if ov:
                        sub_windows.append((float(cue["start"]), float(cue["end"]), ov))
            elif shot.get("narration"):
                for t0, t1, ch in allocate_chunk_windows(split_caption_chunks(shot["narration"]), dur):
                    ov = build_subtitle_overlay((out_w, out_h), ch, shot.get("highlight_keywords", []), bottom_margin=bm, font_size=fs, style=sub_style)
                    if ov:
                        sub_windows.append((t0, t1, ov))

        ff_cmd = [
            _ffmpeg(), "-y", "-loglevel", "error",
            "-f", "rawvideo", "-vcodec", "rawvideo",
            "-s", f"{out_w}x{out_h}", "-pix_fmt", "rgb24", "-r", str(fps),
            "-i", "-", "-c:v", "libx264", "-preset", "fast",
            "-b:v", "4200k", "-maxrate", "5800k", "-bufsize", "8000k",
            "-pix_fmt", "yuv420p", "-an", str(clip_mp4),
        ]
        print(f"[Render {aspect}] {sid} ({dur:.2f}s, {total_frames}f, {len(beat_spans)} beat(s))...", flush=True)
        proc = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None and proc.stderr is not None
        errs: list[bytes] = []
        t_err = threading.Thread(target=lambda: errs.extend(iter(lambda: proc.stderr.read(4096), b"")), daemon=True)
        t_err.start()

        def _write_frame(f_i: int, frame: Image.Image) -> None:
            if compiled_overlays:
                frame = apply_overlays_to_frame(frame, compiled_overlays, f_i, fps)
            t_shot = f_i / fps
            for t0, t1, (strip, pos) in sub_windows:
                if t0 <= t_shot <= t1:
                    frame.paste(strip, pos, strip)
                    break
            proc.stdin.write(frame.tobytes())

        for bf0, bf1, beat, static_stage, hl_rect in beat_spans:
            btype = beat.get("type", stype)
            default_zoom = 1.06 if btype == "chapter" else 1.55
            zoom = float(beat.get("zoom_scale", default_zoom))
            redacts = beat.get("redact", cfg.get("global_redact", []))
            beat_frames = max(1, bf1 - bf0)
            beat_dur = max(0.2, beat_frames / fps)

            if btype == "external_clip":
                clip_p = resolve_media_path(beat.get("clip") or beat.get("video"), cfg_dir)
                fit_mode = str(beat.get("fit_mode", "cover"))
                src_in = float(beat.get("src_in", 0.0))
                full_916 = bool(beat.get("full_frame", False))
                if aspect == "9x16" and not full_916:
                    band_w, band_h = 1040, 960
                    frame_iter = iter_external_clip_frames(clip_p, (band_w, band_h), beat_frames, fps, fit_mode, src_in)
                    for local_i, band_frame in enumerate(frame_iter):
                        frame = header_9x16.copy()  # type: ignore[union-attr]
                        frame.paste(band_frame, ((out_w - band_w) // 2, 430))
                        _write_frame(bf0 + local_i, frame)
                else:
                    frame_iter = iter_external_clip_frames(clip_p, (out_w, out_h), beat_frames, fps, fit_mode, src_in)
                    for local_i, frame in enumerate(frame_iter):
                        _write_frame(bf0 + local_i, frame)
            elif btype == "video":
                src_v = resolve_media_path(beat.get("video", cfg["source_video"]), cfg_dir)
                frame_iter = iter_video_frames_elastic(src_v, float(beat["src_in"]), float(beat["src_out"]), beat_frames)
                for local_i, raw_frame in enumerate(frame_iter):
                    f_i = bf0 + local_i
                    t_local = local_i / fps
                    if redacts:
                        base = raw_frame.convert("RGBA")
                        apply_redactions(base, redacts, (0, 0, STAGE_W, STAGE_H))
                        stage = base.convert("RGB")
                    else:
                        stage = raw_frame
                    frame = compose_aspect_frame(stage, t_local, beat_dur, hl_rect, zoom, aspect, header_9x16)
                    _write_frame(f_i, frame)
            else:
                for f_i in range(bf0, bf1):
                    t_local = (f_i - bf0) / fps
                    frame = compose_aspect_frame(static_stage, t_local, beat_dur, hl_rect, zoom, aspect, header_9x16)
                    _write_frame(f_i, frame)

        proc.stdin.close()
        t_err.join()
        if proc.wait() != 0:
            raise RuntimeError(b"".join(errs).decode("utf-8", errors="replace"))
        return clip_mp4

    with ThreadPoolExecutor(max_workers=min(3, max(1, os.cpu_count() or 2))) as pool:
        clip_files = list(pool.map(_render_shot, specs))

    concat_txt = clips_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_files), encoding="utf-8")
    v_only = out_dir / f"{cfg['project_name']}_{aspect}_v.mp4"
    run_cmd([_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(v_only)])

    final_mp4 = final_output_path if final_output_path else (out_dir / f"{cfg['project_name']}_{aspect}_final.mp4")
    final_mp4.parent.mkdir(parents=True, exist_ok=True)
    bgm_cfg = cfg.get("bgm") or {}
    bgm_raw = str(bgm_cfg.get("path", "")).strip()
    bgm_path = resolve_media_path(bgm_raw, cfg_dir) if bgm_raw else None
    total_dur = cum_samples / sr
    if bgm_path and bgm_path.exists():
        ducking = bool(bgm_cfg.get("ducking", True))
        vol = float(bgm_cfg.get("volume", 0.14 if ducking else 0.095))
        fade_out_st = max(0.0, total_dur - 1.5)
        if ducking:
            fc = (
                f"[1:a]asplit=2[voice_main][voice_sc];"
                f"[2:a]aresample=44100,aformat=channel_layouts=stereo,volume={vol},"
                f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_st:.3f}:d=1.5[bgm_raw];"
                f"[bgm_raw][voice_sc]sidechaincompress=threshold=0.02:ratio=4.5:attack=40:release=450:makeup=1[bgm_ducked];"
                f"[voice_main][bgm_ducked]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[aout]"
            )
        else:
            fc = (
                f"[2:a]aresample=44100,aformat=channel_layouts=stereo,volume={vol},"
                f"afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_st:.3f}:d=1.5[bgm];"
                f"[1:a][bgm]amix=inputs=2:duration=first:normalize=0[aout]"
            )
        run_cmd([
            _ffmpeg(), "-y", "-loglevel", "error",
            "-i", str(v_only), "-i", str(master_wav), "-stream_loop", "-1", "-i", str(bgm_path),
            "-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(final_mp4),
        ])
    else:
        run_cmd([
            _ffmpeg(), "-y", "-loglevel", "error",
            "-i", str(v_only), "-i", str(master_wav),
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(final_mp4),
        ])
    v_only.unlink(missing_ok=True)
    print(f"[DONE] {final_mp4} ({final_mp4.stat().st_size / (1024*1024):.2f} MB)")
    return final_mp4


def main() -> None:
    parser = argparse.ArgumentParser(description="XHS & WeChat Channels Hybrid Video Engine v3.0")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--mode", required=True, choices=["preview", "render"])
    parser.add_argument("--aspect", choices=["16x9", "3x4", "9x16"], default="16x9")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--reuse-non-chapter", action="store_true")
    args = parser.parse_args()

    cfg_path = args.config.resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    out_dir = (cfg_path.parent / cfg.get("output_dir", "output_ep02")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.mode == "preview":
        mode_preview(cfg, cfg_path.parent, out_dir)
    elif args.mode == "render":
        mode_render(cfg, cfg_path.parent, out_dir, args.aspect, args.output, args.reuse_non_chapter)


if __name__ == "__main__":
    main()
