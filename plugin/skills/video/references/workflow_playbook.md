# 音视频制作工艺与 ChatCut 细节手册（防遗漏完整版）

## 一、口播撰稿与提词器规范
1. **字数-时长公式**：按 `3.8–4.0 字/秒` 计算正文总字数（含呼吸停顿）。例如：2 分钟视频约 `470–500` 字；分段录每段约 `150–250` 字，留足换气空隙。
2. **防分词与读音自查**：
   - 中文避免单字动词粘连前句尾字；
   - 英语产品/品牌名直呼原词（如 `WorkBuddy`、`PDF`、`DeepSeek`）；
   - 需要保留原片语音或界面发音的地方，在提词稿显式标注 `4 秒静音留白`，后期将原片对应片段音轨精确嵌入口播停顿间隙（做首尾 10ms fade 淡化）。
3. **网页提词器直录（`.webm` 修复）**：
   - 浏览器 `MediaRecorder(audio/webm;codecs=opus)` 录出的文件常见 `duration=N/A`；
   - 任何时候先批量执行 `ffmpeg -y -i in.webm -ar 48000 -ac 2 -sample_fmt s16 out.wav` 转为标准 48kHz PCM WAV 后，再做时长探测和导入 ChatCut。

---

## 二、ChatCut Desktop 人声精修黄金四连（0 积分本地闭环）
1. **导入素材**：用 `push_asset` 导入分段 WAV 到 `Assets/<期数>真声素材`；如需多段按顺序拼接精修，先 `manage_timelines` 新建时间线并将音频依次顺接放置到 `A1`（每段间隔预留约 0.5–1 秒）。
2. **人声增强降噪**：对 `A1` 全部音频片段调用 `isolate_voice`，有效消除房间混响、电脑风扇与轻度底噪。
3. **两段式清理口癖与口误**：
   - 第一层：`clean_script(only="fillers")` 自动切掉显性“呃 / 额 / um / uh”；
   - 第二层：`read_script` 逐段检查，配合 `apply_script` 进行语义精准删修：
     - 句首/句中多余语气词“啊”；
     - 口误重复、磕巴（如“大、大概率”、“这14道题”误读，“三年级”错读成“三岁”等）；
     - 过长气口停顿（保留 `0.3s–0.6s` 自然呼吸感，切除 `>1.0s` 死静音）以及录入时的桌椅磕碰杂音。
4. **切点无痕平滑**：全轨道执行 `smooth_audio`，在切点自动添加毫秒级交叉淡化（crossfade）与首尾淡入淡出。
5. **导出精修母带与逐字字幕**：
   - `export` 导出高精度音频或整条母带后，按片段边界切分为 `clean_wav/S01.wav`, `S02.wav`...；
   - 通过 `read_captions` / `trigger_transcript` 提取逐字时间戳 JSON，并将口播中常见的同音错字（如英文品牌名 `WorkBuddy`、学科专有名词“十大错因群”、“先减零头”、“锯木头段减一”等）人工校准为准确文本填入 `cues`。

---

## 三、代码控制视频渲染工艺（`xhs_video_engine.py` v3.0）
1. **跨平台依赖与自检**：
   - 运行前可随时执行 `python scripts/platform_utils.py` 一键检查 `ffmpeg`、`ffprobe`、`chromium` 与中文字体；
   - `storyboard.json` 中的 `source_video`、`audio_file`、`clip`、`bgm.path`、`overlays[].path` **优先使用相对于 `storyboard.json` 所在目录的相对路径**，实现 Windows 与 macOS 无缝互跑。
2. **舞台与清晰度设计红线**：
   - 主舞台固定 `2560×1440`（2K），居中或仿射推镜输出 `1920×1080`（16:9）与 `1080×1920`（9:16）；
   - **背景干净原则（重要避坑）**：Pillow 在 `RGB`/`RGBA` 画布上直接 `draw.line(..., fill=(255,255,255,16))` 会跳过 Alpha 混合而画出刺眼白实线，严重遮挡标题字！所有背景底板必须用 `_make_clean_emerald_backdrop` 制作沉稳深墨绿纯渐变 + 外缘微细线，文字后方**绝不铺设交叉网格**。
3. **转阶段章节卡（`chapter`）标准参数**：
   - 时长：**`2.4 秒`**（72 帧 @ 30fps），让观众完整看清本阶段标题与副标题；
   - 动效：`1.00x -> 1.06x` 全程三次贝塞尔柔缓微推，严禁中途急推把字裁出画外；
   - 音效：切入后 `0.08s` 触发 `-21dB` 柔和过滤白噪翻页 `whoosh`（可通过 `"sfx"` 或 `"sfx_events"` 自定义）。
4. **聚光灯（`spotlight`）、动态多镜（`visual_beats`）与外部动效零件（`external_clip`）**：
   - **小红书工具书型默认节奏**（详见 [xhs_reference_style.md](./xhs_reference_style.md)）：纯电脑录屏为主，每 `10–20s` 交替简洁文字卡；开头 `0–30s` 先展示成品结果再切 `1` 屏对比数据卡；全片对比数据卡控制在 `2–3` 屏，结尾回到总结数字表卡片直接收尾（无点赞关注/三连/片尾模板）；
   - **字幕样式选项（`subtitle_style`）**：在 `storyboard.json` 根级配置 `"subtitle_style": "outline"` 可启用工具书型 **底部居中白字黑边口播字幕**（无厚重底框，关键词默认绿色 `#4ADE80` 高亮，黑色描边清晰防糊）；不传或设为 `"box"` 时沿用原版深墨绿底框字幕，保持历史工程 100% 兼容；
   - 静态重要数据图用 `spotlight`：`rgba(0,0,0,112)` 压暗周围 + 橙色双层发光圆角框 + 顶部橙底白字胶囊标签 + 三段式缓动放大；
   - 网感口播模式（仅用户明确指定模式 B 时启用）可将同一段语音拆分成多个 `visual_beats`（支持 `video`、`spotlight`、`external_clip` 混编，每 `2.0–3.5s` 产生一次视觉变化）；
   - 若引入 HyperFrames 或 ChatCut MG 生成的独立动效片头/B-roll，可在 shot 或 beat 中配置 `"type": "external_clip"`：
     ```json
     {
       "type": "external_clip",
       "clip": "clips/hook_01.mp4",
       "fit_mode": "cover",
       "full_frame": false,
       "end_t": 2.8
     }
     ```
5. **动态卡点贴纸（`overlays`）与人像网点贴纸（`cutout_sticker.py`）**：
   - 支持在 shot 或 beat 内配置 `"overlays"`，入场自带弹簧过冲缓动（`ease_out_back`）并自动钳位防止贴出画幅：
     - `stamp`（商业杂志倾斜双框红章）、`badge`（圆角胶囊标签）、`callout`（左亮条浮窗卡）、`image`（透明 PNG 贴纸）；
     - 透明人像贴纸可用 `python scripts/cutout_sticker.py --input raw.mp4 --time 3.2 --output assets/me_sticker.png --style halftone` 一键从原片抽取并加黑白网点与白描边（macOS 14+ 自动调用 Apple Vision 零依赖抠图，Windows 可配 `rembg` 或自动降级为圆形胸像徽章）。
   - 示例片段：
     ```json
     "overlays": [
       {"kind": "stamp", "text": "直接卡壳", "start": 1.12, "end": 2.60, "pos": [0.74, 0.28], "rotate": -8},
       {"kind": "image", "path": "assets/me_sticker.png", "start": 0.40, "end": 2.90, "pos": [0.16, 0.70], "scale": 0.22}
     ]
     ```
6. **关键词毫秒卡点音效 & BGM 智能人声闪避（Ducking）**：
   - 引擎内置 6 种零版权合成音效：`whoosh`、`pop`、`stamp`（或 `thud`）、`ding`、`switch`、`type`，也支持传 `"file"` 加载外部音效；
   - 在 shot 上配置 `"keyword_sfx": {"卡壳": "stamp", "核心": "ding"}` 或 `"auto_keyword_sfx": "pop"`，会自动结合 `cues` 计算关键词出口的精确毫秒叠加音效（卡在关键词而非句首）；也可手动写 `"sfx_events": [{"at": 1.12, "type": "stamp"}]`；
   - 在根配置 `"bgm"` 中默认启用 `"ducking": true`（默认推荐音量 `0.14`），渲染时自动通过 FFmpeg `sidechaincompress` 在人声说话时压低 BGM、在气口与章节卡间隙自然回升。
7. **独立吸色隐私脱敏（`global_redact` & `redact`）**：
   - 对敏感区域（左侧历史会话、左下角用户名）分设矩形框，程序自动在框上方/邻近采样像素填充，避免生硬黑块；
   - 若某段 `beat` 切换到了全屏第三方工具（如 PDF 阅读器、浏览器独立页），务必在该 `beat` 上写 `"redact": []`，防止原工作台侧栏坐标误遮当前窗口内容！
8. **峰值帧预览、机器 QA 预检与增量复用**：
   - 运行 `--mode preview` 会将 `overlays` 叠加到对应峰值帧一并渲染进 `qa_sheet_*.png` 与 `qa_wechat_9x16.png`，同时在 `qa_precheck.json` 自动告警：**连续 3+ 同类镜头、单镜 >4.5s 无视觉变化、贴纸坐标越界**；
   - 渲染使用流式逐帧生成器避免高分辨率并发内存爆炸；
   - 仅调整章节卡时加 `--reuse-non-chapter` 秒级复用已验证的非章节片段。

---

## 四、Windows PowerShell 与 macOS Zsh 双平台命令行备忘
- **Windows PowerShell 5.1**：不支持 bash 风格的 `&&`，串联命令请用 `; if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }`；复杂 Python 单行脚本建议写为临时 `.py` 或使用 `@' ... '@` here-string。
- **macOS Zsh / Bash**：可使用 `&&` 串联，调用 Python 请使用 `python3`；若在终端直接调 `ffmpeg` 前先用 `python3 scripts/platform_utils.py` 确认环境状态。
- **跨平台通用原则**：尽量通过运行 `python` 脚本传递 `--config` 等显式路径，避免把系统专属命令（如 `screencapture`、Win32 注册表路径）写死在工作流步骤中。
