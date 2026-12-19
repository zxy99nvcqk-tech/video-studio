---
name: video
description: 小红书与微信视频号 AI/软件产品实操宣发视频工坊（支持 2K 录屏教程、对标网感口播、Web/MG 动效零件、人像网点贴纸、关键词卡点音效、BGM 智能闪避与可视化侧边栏面板联动）。当用户输入「/video」「@video-studio」「打开视频工坊」「剪视频」「小红书和视频号双平台教程」「网感口播对标复刻」「人像网点贴纸」「动效零件组合拳」，或需要用 ChatCut 与代码引擎制作宣发成片时激活。
---

# `/video` · 视频工坊（Video Studio v3.0 · 跨平台插件版）

本插件整合了 **「真人温度口播 + ChatCut 0 积分精修母带 + 代码控制弹性推镜/动效卡点 + 双平台差异化封面与 2026 合规文案 + 侧边栏可视化验收台」**，原生兼容 **Windows 与 macOS**。

> **配套面板与参考手册**：
> - **可视化控制面板**：随时调用 MCP 工具 **`open_video_studio()`**（或在左侧栏/辅屏 `+` 菜单点击「视频工坊」）预览 `export` / `_直接发布` 封面与文案、运行分镜 QA 预检、制作人像网点贴纸与环境体检。
> - 音视频工艺、ChatCut 剪口癖与 v3.0 引擎参数：[references/workflow_playbook.md](./references/workflow_playbook.md)
> - 网感口播对标复刻 & Vibe Motion 动效零件组合拳：[references/motion_and_talking_head.md](./references/motion_and_talking_head.md)
> - 2026 平台合规新规与文案模板：[references/copywriting_compliance.md](./references/copywriting_compliance.md)
> - Windows ↔ macOS 跨平台迁移指南：[references/cross_platform_mac_guide.md](./references/cross_platform_mac_guide.md)
> - 跨平台环境探测：[scripts/platform_utils.py](./scripts/platform_utils.py)
> - 多画幅视频渲染引擎：[scripts/xhs_video_engine.py](./scripts/xhs_video_engine.py)
> - 人像/主体贴纸生成器：[scripts/cutout_sticker.py](./scripts/cutout_sticker.py)
> - 双平台封面生成器：[scripts/render_covers.py](./scripts/render_covers.py)

---

## 入口路由（按用户意图立即执行）

- **只看面板 / 看成片 / 跑体检**（“打开视频工坊 / 看视频面板”）：直接调用 `open_video_studio()` 在右侧辅屏打开可视化面板。
- **模式 A：2K 录屏实操双平台教程（主力）**（小红书 `16:9` + 视频号 `9:16` 三段式）：按下方标准 6 步工作流推进。
- **模式 B：网感口播 & 对标风格复刻**：读取 [references/motion_and_talking_head.md](./references/motion_and_talking_head.md)，先喂对标视频拆规则 → 出《视觉编排表》确认 → A/B-roll 交替 + `overlays` + `keyword_sfx` 毫秒卡点渲染。
- **模式 C：动效零件组合拳**：用 ChatCut MG 或 HyperFrames（优先 2D Canvas）单独生成 3 秒痛点钩子 / VS 对比卡 / 流程动画 MP4，再以 `"type": "external_clip"` 嵌回主 `storyboard.json`。

---

## 核心交付契约（每次启动前核对）

1. **账号定位铁律（AI 博主为主，落地领域为辅）**：始终坚持 **「AI 领域实操与工具教程博主」**（如“老张用 AI”）口吻，垂类场景仅作为落地演示案例；标题、正文与标签配比（4–5 个 AI 主赛道词置前 + 最多 1–2 个场景词置后）严格遵守 [references/copywriting_compliance.md](./references/copywriting_compliance.md)。
2. **双平台差异化标准**：
   - **小红书**：推荐 `16:9`（`1920×1080`, `30fps`）+ 独立 `3:4` 竖版大字封面（`1242×1660` PNG），单条推荐 2 分钟+ 中长教程；
   - **微信视频号**：`9:16` 三段式竖屏（`1080×1920`, `30fps`）+ 风格显著区隔的独立 `6:7` 封面（`1080×1260` PNG）。
3. **归档规范（macOS `~/Movies/Studio` 三段式“剪辑间” / Windows `_直接发布`）**：
   - **macOS 默认三段式规范**（**严禁将原始视频、剪辑工程或导出成片放进 `Projects/`**）：
     - **视频原始素材**：`~/Movies/Studio/recording/<名字+时间>/`（录屏、相机素材、下载原料，按剧集/主题建子目录）
     - **剪辑中的视频**：`~/Movies/Studio/editing/<名字+时间>/`（`storyboard.json`、`clean_wav/`、中间渲染与 QA 预览，完工即移交 `export`）
     - **成品视频（待发布）**：`~/Movies/Studio/export/<名字+时间>/`（发布后尽快整包移群晖并清理本地源）
   - **Windows 兼容规范**：落盘于 `F:\_内容生产\_视频制作\<项目名>\_直接发布\<项目>_第XX篇_<主题>_<YYYYMMDD>\`，与业务代码运行工作区解耦。
   - **成品包文件**：
     - 双平台：`小红书封面.png`、`小红书视频.mp4`、`视频号封面.png`、`视频号视频.mp4`、`字幕.srt`、`发布文案_小红书与视频号.md`；
     - 单小红书短视频：`小红书视频.mp4`（或 `小红书成片.mp4`）、`小红书封面.png`、`字幕.srt`、`发布文案_小红书.md`。
   - **Python 环境提示**：macOS 命令行运行脚本时优先使用 `VIDEO_STUDIO_PYTHON`（`/Users/qingfeng/Projects/cloud-ok/_工具制作/content-factory/.venv/bin/python3`），避免系统默认 Python 缺少 `Pillow`。

---

## 标准 6 步工作流

1. **策略排期与等长真人唠嗑撰稿（生成提词器）**：按 `3.8–4.0 字/秒` 反推字数，导出离线大字提词器 HTML（支持导出 `.webm`）。
2. **`.webm` 转码与 ChatCut 黄金四连人声精修（0 积分）**：
   - 浏览器 `.webm` 先用 FFmpeg 转为 `48kHz 16-bit PCM WAV`；
   - 导入 ChatCut 执行 `isolate_voice` → 云端转录 → `clean_script(only="fillers")` + `read_script`/`apply_script` 语义删修口误停顿 → `smooth_audio`，导出 `clean_wav/S01.wav...` 与校准后的逐字 `cues`。
3. **原片勘测、导演编排表与 `100px` 峰值帧预览**：
   - 用 `inspect_asset` 精确定位时间戳；如做网感包装先审《视觉编排表》（每 `2.0–3.5s` 换镜、特效卡关键词不卡句首）；需要人物贴纸时运行 `scripts/cutout_sticker.py`；
   - 编写相对路径 `storyboard.json` 后运行 `python scripts/xhs_video_engine.py --config <cfg.json> --mode preview`，核查 `qa_precheck.json`、`qa_sheet_*.png` 与 `qa_wechat_9x16.png`。
4. **卡点音效混音与流式无损双画幅渲染**：
   - 配置 `keyword_sfx` / `auto_keyword_sfx` / `sfx_events` 与 `bgm.ducking = true`，依次渲染 `16x9` 与 `9x16`；调整章节卡时加 `--reuse-non-chapter` 秒级重渲。
5. **双平台差异化封面 + 2026 合规文案**：
   - 运行 `scripts/render_covers.py` 生成区隔封面（严禁二维码与绝对化违禁词），按最终成片精确秒数写入 `📌 00:00` 章节目录。
6. **峰值帧 5 项红线 + 全片验片 + 归档与面板联动**：
   - 自检文字溢出/元素相撞/贴纸挡脸挡 UI/空白帧/露黑边；导出含原音轨 `480p` 审片副本并用 `read_file` 从头听看一遍；
   - 归档至 `~/Movies/Studio/export/<名字+时间>/`（Windows 为 `_直接发布\`）后，调用 **`open_video_studio(project="<项目名>", tab="releases")`** 在右侧辅屏刷新呈现给用户验收。
