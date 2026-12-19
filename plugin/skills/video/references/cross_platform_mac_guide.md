# Windows ↔ macOS 跨平台迁移与运行指南

`xiaohongshu-promo-studio` v3.0 起已全面消除 Windows 硬编码，同一套 Skill 目录与脚本可直接同步到 macOS（Apple Silicon M 系列 / Intel Mac）登录 Antigravity 无缝使用。

---

## 一、在 Mac 上首次启用（3 步搞定）

### 第 1 步：安装基础命令行依赖
在 macOS Terminal 中运行：
```bash
# 1. 安装 FFmpeg（含 ffprobe，且支持 sidechaincompress / alimiter）
brew install ffmpeg

# 2. 安装 Python Pillow（若未安装）
python3 -m pip install --upgrade pillow

# 3. 确认已安装 Google Chrome 或 Microsoft Edge（用于 render_covers.py 无头渲染）
ls "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
```

### 第 2 步：运行一键环境体检
将技能目录同步到 Mac 的 `~/.gemini/config/skills/xiaohongshu-promo-studio/` 后，运行：
```bash
python3 ~/.gemini/config/skills/xiaohongshu-promo-studio/scripts/platform_utils.py
```
确认输出 JSON 中 `"ready": true`，且 `ffmpeg`、`ffprobe`、`chromium`、`cjk_font` 四项 `"ok": true`。
- **注意**：`platform_utils.py` 会自动扫描 `/opt/homebrew/bin` 与 `/usr/local/bin`，即便在非登录 GUI Shell 中找不到 `PATH`，也能直接定位到 `ffmpeg`；字体会自动命中 `/System/Library/Fonts/PingFang.ttc`。

### 第 3 步（可选）：开启人像智能抠图
- **macOS 14 (Sonoma) 及以上**：`cutout_sticker.py` **无需安装任何额外 Python 库**，会自动调用苹果原生 `Vision` 框架（`VNGenerateForegroundInstanceMaskRequest`）完成发丝级主体抠图！
- 如系统版本低于 macOS 14 或希望统一算法，可安装：`python3 -m pip install rembg onnxruntime`。

---

## 二、工作区与 `storyboard.json` 路径规范

为了同一套项目文件在 Windows 和 Mac 间直接互相打开、零改路径：

| 逻辑角色 | Windows 默认位置 | macOS 推荐位置 | 便携最佳实践 |
| :--- | :--- | :--- | :--- |
| 视频原始素材 | `F:\_内容生产\_视频制作\<项目名>\` | `~/Movies/Studio/recording/<名字+时间>/`（严禁放进 `Projects`） | 录屏、相机素材、下载原料按剧集/主题建子目录 |
| 剪辑中的视频 | `F:\_内容生产\_视频制作\<项目名>\` | `~/Movies/Studio/editing/<名字+时间>/`（完工移 `export`） | `storyboard.json`、Clean WAV、BGM、中间渲染与 QA 预览 |
| 成品视频(待发布) | `F:\_内容生产\_视频制作\<项目名>\_直接发布\` | `~/Movies/Studio/export/<名字+时间>/`（发布后移群晖并清理本地源） | 双平台或单小红书成品包（成片、封面、字幕、文案） |
| `storyboard.json` 路径 | — | — | **尽量全部使用相对路径**（如 `"source_video": "raw/demo.mp4"`、`"audio_file": "clean_wav/S02.wav"`、`"path": "assets/bgm.mp3"`） |
| 产品代码运行区 | `D:\workbuddy运行环境\` / `F:\_产品制作\` | `~/Workspaces/` | 保持“视频归视频区、代码归工作区”，不在代码仓库里堆渲染成品 |

---

## 三、双平台能力差异对照表

| 模块 | Windows 表现 | macOS 表现 |
| :--- | :--- | :--- |
| **字体渲染** | 自动加载 `msyhbd.ttc`（微软雅黑粗体） | 自动加载 `PingFang.ttc`（苹方半粗/常规） |
| **封面无头渲染** | 自动探测 `Chrome` / `Edge` | 自动探测 `/Applications/Google Chrome.app` 等 |
| **人像贴纸抠图 (`cutout_sticker.py`)** | `rembg`（已安装时）或 `circle_fallback` 胸像徽章 | macOS 14+ 原生 Apple Vision 零依赖抠图（优先） |
| **ChatCut Desktop MCP** | Windows 版 ChatCut Desktop | macOS 版 ChatCut Desktop（MCP 工具名一致） |
| **内存防爆提醒** | 多核并发默认 `max_workers<=3` | 若用 8G 内存 Mac，跑 HyperFrames 动效务必用 2D 画布且一次只渲一条 |

---

## 四、macOS Zsh 快捷命令建议（按需选用）

如果希望在**专门的视频制作文件夹**内用命令行快速拉起全自动剪辑，可在 `~/.zshrc` 中加入（仅建议在独立视频目录使用，避免全自动误改业务代码仓库）：

```bash
# 查看视频环境自检
alias xhs-check='python3 ~/.gemini/config/skills/xiaohongshu-promo-studio/scripts/platform_utils.py'

# 可选：在独立视频项目文件夹快速启动高强度 Neon 剪辑（高权限模式，务必确认当前目录安全）
# alias neon='agy --model gemini-4-neon-high --dangerously-skip-permissions'
```
