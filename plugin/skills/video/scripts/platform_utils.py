#!/usr/bin/env python3
"""
跨平台环境探测与资源解析工具（Windows / macOS / Linux 通用）。

提供：
1. FFmpeg / FFprobe 路径自动发现（兼容 macOS Homebrew 非登录 shell PATH）
2. 中文字体跨平台探测与 LRU 缓存加载（Windows 微软雅黑 / macOS 苹方 / Linux Noto）
3. 无头 Chromium / Chrome / Edge 可执行文件探测
4. 媒体路径解析与一键 JSON 环境自检
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import ImageFont

_SYS = platform.system().lower()
IS_WINDOWS: bool = _SYS == "windows"
IS_MACOS: bool = _SYS == "darwin"
IS_LINUX: bool = _SYS == "linux"


def _first_existing(candidates: list[str | Path | None]) -> str | None:
    for item in candidates:
        if not item:
            continue
        p = Path(item).expanduser()
        if p.exists() and p.is_file():
            return str(p)
    return None


def find_ffmpeg() -> str:
    """查找 ffmpeg 可执行文件路径，兼容 macOS Homebrew 与 Windows。"""
    candidates: list[str | Path | None] = [
        os.environ.get("FFMPEG_BIN"),
        shutil.which("ffmpeg"),
    ]
    if IS_MACOS:
        candidates.extend([
            "/opt/homebrew/bin/ffmpeg",
            "/usr/local/bin/ffmpeg",
            "/opt/local/bin/ffmpeg",
        ])
    elif IS_WINDOWS:
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates.extend([
            r"C:\ffmpeg\bin\ffmpeg.exe",
            Path(local_app) / "Microsoft/WinGet/Links/ffmpeg.exe" if local_app else None,
        ])
    else:
        candidates.extend(["/usr/bin/ffmpeg", "/usr/local/bin/ffmpeg"])

    found = _first_existing(candidates)
    if found:
        return found

    hint = (
        "macOS 请运行: brew install ffmpeg"
        if IS_MACOS
        else "Windows 请运行: winget install Gyan.FFmpeg"
        if IS_WINDOWS
        else "请通过包管理器安装 ffmpeg"
    )
    raise FileNotFoundError(f"未找到 ffmpeg 可执行文件（{hint}），或设置环境变量 FFMPEG_BIN。")


def find_ffprobe() -> str:
    """查找 ffprobe 可执行文件路径，优先与 ffmpeg 同目录。"""
    candidates: list[str | Path | None] = [
        os.environ.get("FFPROBE_BIN"),
        shutil.which("ffprobe"),
    ]
    try:
        ff_dir = Path(find_ffmpeg()).parent
        exe_name = "ffprobe.exe" if IS_WINDOWS else "ffprobe"
        candidates.insert(1, ff_dir / exe_name)
    except FileNotFoundError:
        pass

    if IS_MACOS:
        candidates.extend([
            "/opt/homebrew/bin/ffprobe",
            "/usr/local/bin/ffprobe",
            "/opt/local/bin/ffprobe",
        ])
    elif IS_LINUX:
        candidates.extend(["/usr/bin/ffprobe", "/usr/local/bin/ffprobe"])

    found = _first_existing(candidates)
    if found:
        return found

    hint = (
        "macOS 请运行: brew install ffmpeg"
        if IS_MACOS
        else "Windows 请运行: winget install Gyan.FFmpeg"
        if IS_WINDOWS
        else "请安装 ffprobe"
    )
    raise FileNotFoundError(f"未找到 ffprobe 可执行文件（{hint}），或设置环境变量 FFPROBE_BIN。")


def find_cjk_font_paths(bold: bool = True) -> list[str]:
    """返回当前系统存在的中文字体路径列表（按推荐优先级排序）。"""
    raw_candidates: list[str | Path | None] = [
        os.environ.get("XHS_FONT_PATH"),
    ]

    if IS_WINDOWS:
        win_dir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if bold:
            raw_candidates.extend([
                win_dir / "msyhbd.ttc",
                win_dir / "msyh.ttc",
                win_dir / "simhei.ttf",
                win_dir / "Dengb.ttf",
                win_dir / "Deng.ttf",
            ])
        else:
            raw_candidates.extend([
                win_dir / "msyh.ttc",
                win_dir / "msyhbd.ttc",
                win_dir / "Deng.ttf",
                win_dir / "simhei.ttf",
            ])
    elif IS_MACOS:
        user_fonts = Path.home() / "Library/Fonts"
        raw_candidates.extend([
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc" if bold else "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/STHeiti Light.ttc",
            "/System/Library/Fonts/Supplemental/Songti.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
            user_fonts / "NotoSansSC-Bold.otf",
            user_fonts / "NotoSansSC-Regular.otf",
            user_fonts / "PingFang.ttc",
        ])
    else:
        raw_candidates.extend([
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
            "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
        ])

    existing: list[str] = []
    seen: set[str] = set()
    for item in raw_candidates:
        if not item:
            continue
        p = Path(item).expanduser()
        if p.exists() and p.is_file():
            s = str(p)
            if s not in seen:
                seen.add(s)
                existing.append(s)
    return existing


@lru_cache(maxsize=64)
def load_cjk_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """加载适配中文与英文混排的字体，带 LRU 缓存与 PingFang.ttc 字重索引兼容。"""
    for path in find_cjk_font_paths(bold=bold):
        name_lower = Path(path).name.lower()
        indices = (0,)
        if "pingfang" in name_lower and path.lower().endswith(".ttc"):
            # macOS PingFang.ttc 常见索引: 0=Regular, 1=Medium/Semibold（不同版本略有差异）
            indices = (1, 2, 0) if bold else (0, 1)
        elif "hiragino" in name_lower and path.lower().endswith(".ttc"):
            indices = (1, 0) if bold else (0,)

        for idx in indices:
            try:
                return ImageFont.truetype(path, size=size, index=idx)
            except (OSError, TypeError, ValueError):
                try:
                    return ImageFont.truetype(path, size=size)
                except OSError:
                    continue
    return ImageFont.load_default()


def find_chromium_executable(custom_path: str | None = None) -> str:
    """跨平台查找 Chrome / Chromium / Edge 无头浏览器可执行文件。"""
    candidates: list[str | Path | None] = [
        custom_path,
        os.environ.get("CHROME_BIN"),
    ]

    if IS_WINDOWS:
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates.extend([
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            Path(local_app) / "Google/Chrome/Application/chrome.exe" if local_app else None,
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ])
    elif IS_MACOS:
        candidates.extend([
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            Path.home() / "Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ])

    for cmd_name in ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge"):
        candidates.append(shutil.which(cmd_name))

    found = _first_existing(candidates)
    if found:
        return found

    raise FileNotFoundError(
        "未找到 Chrome / Edge / Chromium 可执行文件，请通过 --chrome 参数或环境变量 CHROME_BIN 指定路径。"
    )


def resolve_media_path(raw: str | Path, base_dir: Path) -> Path:
    """展开波浪号并解析绝对或相对媒体路径。"""
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p.resolve()
    return (base_dir / p).resolve()


def diagnose_environment() -> dict[str, Any]:
    """检查当前运行环境的音视频与渲染依赖状态。"""
    report: dict[str, Any] = {
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "is_windows": IS_WINDOWS,
        "is_macos": IS_MACOS,
        "is_linux": IS_LINUX,
        "tools": {},
    }

    for key, fn in (
        ("ffmpeg", find_ffmpeg),
        ("ffprobe", find_ffprobe),
        ("chromium", find_chromium_executable),
    ):
        try:
            report["tools"][key] = {"ok": True, "path": fn()}
        except Exception as exc:
            report["tools"][key] = {"ok": False, "error": str(exc)}

    fonts_bold = find_cjk_font_paths(bold=True)
    fonts_reg = find_cjk_font_paths(bold=False)
    report["tools"]["cjk_font"] = {
        "ok": bool(fonts_bold),
        "primary_bold": fonts_bold[0] if fonts_bold else None,
        "primary_regular": fonts_reg[0] if fonts_reg else None,
        "all_detected": fonts_bold,
    }
    report["ready"] = all(v.get("ok") for v in report["tools"].values())
    return report


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    diag = diagnose_environment()
    print(json.dumps(diag, ensure_ascii=False, indent=2))
    sys.exit(0 if diag["ready"] else 1)
