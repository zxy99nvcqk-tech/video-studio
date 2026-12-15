#!/usr/bin/env python3
"""
双平台差异化封面生成器（小红书 3:4 1242x1660 + 微信视频号 6:7 1080x1260）

设计约束：
1. 小红书封面各期排版、主色调、局部构图错峰设计（防同质化查重），不含任何二维码或2026违禁绝对词。
2. 微信视频号封面采用「暖白实操笔记卡片风（#F7F3EA）」，与小红书深色暗调系列彻底区分，全 6 期统一系列辨识度。
3. 支持跳过已定稿封面（例如默认不覆盖第 02 期小红书已锁定封面）。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List


_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from platform_utils import find_chromium_executable


def find_chrome(custom_path: str | None = None) -> str:
    """跨平台查找 Chrome / Edge / Chromium 可执行文件（兼容 Windows 与 macOS）。"""
    return find_chromium_executable(custom_path)


def render_html_to_png(chrome_exe: str, html_path: Path, out_png: Path, width: int, height: int) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    uri = html_path.resolve().as_uri()
    cmd = [
        chrome_exe,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        f"--window-size={width},{height}",
        f"--screenshot={str(out_png.resolve())}",
        uri,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0 or not out_png.exists():
        raise RuntimeError(f"Chrome 渲染失败 {out_png}: {res.stderr}")


COMMON_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: "PingFang SC", "Microsoft YaHei", "Hiragino Sans GB", "Noto Sans SC", system-ui, sans-serif;
  overflow: hidden;
  -webkit-font-smoothing: antialiased;
}
"""


def build_xhs_html(ep: str, crops_dir: Path, ep02_base: Path | None = None) -> str:
    """小红书 1242x1660 (3:4)：各期配色与排版各不相同，严控相似度与文字遮挡。"""
    if ep == "02":
        if not ep02_base or not ep02_base.exists():
            raise FileNotFoundError("生成第 02 期小红书封面需要提供有效的 --ep02-base 底图路径。")
        base_uri = ep02_base.resolve().as_uri()
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1242px; height: 1660px; position: relative;
  background: url("{base_uri}") 0 0 / 1242px 1660px no-repeat;
}}
.cover-pill {{
  position: absolute; left: 56px; top: 58px; height: 64px;
  padding: 0 28px 0 24px; border-radius: 999px;
  background: linear-gradient(90deg, #242429 0%, #2B262B 100%);
  border: 2px solid rgba(255, 255, 255, 0.22);
  display: inline-flex; align-items: center; gap: 14px;
  white-space: nowrap;
  box-shadow: 0 6px 18px rgba(0, 0, 0, 0.35);
}}
.cover-pill .dot {{
  width: 13px; height: 13px; border-radius: 50%;
  background: #34D399; box-shadow: 0 0 10px rgba(52, 211, 153, 0.75);
  flex-shrink: 0;
}}
.cover-pill span {{
  font-size: 27px; font-weight: 700; color: #E2E8F0; letter-spacing: 0.3px;
}}
</style></head><body>
  <div class="cover-pill"><i class="dot"></i><span>老张用AI · 用AI辅导孩子功课</span></div>
</body></html>"""

    c1 = (crops_dir / "crop_01_portal.png").resolve().as_uri()
    c2 = (crops_dir / "crop_02_chart.png").resolve().as_uri()
    c3 = (crops_dir / "crop_03_glows.png").resolve().as_uri()
    c4 = (crops_dir / "crop_04_plan.png").resolve().as_uri()
    c5 = (crops_dir / "crop_05_eng.png").resolve().as_uri()

    if ep == "00":
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1242px; height: 1660px;
  background: radial-gradient(circle at 20% 10%, #16324F 0%, #0B121C 58%, #070B11 100%);
  color: #F8FAFC; padding: 58px 54px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top-row {{ display: flex; justify-content: space-between; align-items: center; }}
.pill {{ background: rgba(56,189,248,0.14); border: 2px solid rgba(56,189,248,0.45); color: #7DD3FC; padding: 12px 26px; border-radius: 999px; font-size: 30px; font-weight: 700; }}
.badge-r {{ background: #FACC15; color: #0F172A; padding: 12px 28px; border-radius: 16px; font-size: 32px; font-weight: 900; }}
h1 {{ font-size: 98px; line-height: 1.14; font-weight: 900; letter-spacing: -1px; margin-top: 26px; }}
.hl {{ color: #FACC15; }}
.sub-strip {{
  margin-top: 24px; background: rgba(255,255,255,0.07); border-left: 8px solid #38BDF8;
  padding: 20px 28px; border-radius: 16px; font-size: 34px; font-weight: 700; color: #E2E8F0;
}}
.collage {{ position: relative; flex: 1; margin-top: 34px; }}
.card-main {{
  width: 100%; background: #FFF; border-radius: 26px; padding: 14px; border: 5px solid #FACC15;
  box-shadow: 0 28px 60px rgba(0,0,0,0.55); position: relative; z-index: 3;
}}
.card-main img {{ width: 100%; border-radius: 16px; display: block; }}
.tag-float {{
  position: absolute; top: 24px; right: 24px; background: #EF4444; color: #FFF;
  font-size: 28px; font-weight: 800; padding: 10px 22px; border-radius: 12px;
}}
.bottom-pair {{ display: flex; gap: 22px; margin-top: 22px; }}
.sub-card {{
  flex: 1; background: #FFF; border-radius: 22px; padding: 12px; border: 3px solid rgba(255,255,255,0.3);
  position: relative; overflow: hidden; height: 400px;
}}
.sub-card img {{ width: 100%; height: 100%; object-fit: cover; object-position: top; border-radius: 14px; }}
.sub-cap {{
  position: absolute; bottom: 14px; left: 14px; background: #0F172A; color: #FACC15;
  padding: 10px 20px; border-radius: 12px; font-size: 26px; font-weight: 800;
}}
</style></head><body>
<div>
  <div class="top-row">
    <div class="pill">老张用AI · 用AI辅导孩子功课</div>
    <div class="badge-r">5大实用技能</div>
  </div>
  <h1>没花钱买学习机<br><span class="hl">电脑搭1个全能书包</span></h1>
  <div class="sub-strip">错题体检 · 锁课本出题 · 英语点读 · 抗遗忘</div>
</div>
<div class="collage">
  <div class="card-main">
    <img src="{c2}" />
    <div class="tag-float">① 1分钟错因体检</div>
  </div>
  <div class="bottom-pair">
    <div class="sub-card"><img src="{c1}" /><div class="sub-cap">② 离线学习桌</div></div>
    <div class="sub-card"><img src="{c5}" /><div class="sub-cap">③ 0.8x英语听写</div></div>
  </div>
</div>
</body></html>"""

    if ep == "04":
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1242px; height: 1660px;
  background: radial-gradient(circle at 80% 15%, #3B1836 0%, #15101A 55%, #0B0910 100%);
  color: #FAF5FF; padding: 58px 54px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top-row {{ display: flex; justify-content: space-between; align-items: center; }}
.pill {{ background: rgba(251,146,60,0.18); border: 2px solid #FB923C; color: #FDBA74; padding: 12px 26px; border-radius: 14px; font-size: 30px; font-weight: 800; }}
.time-chip {{ background: #FACC15; color: #18181B; padding: 12px 28px; border-radius: 999px; font-size: 32px; font-weight: 900; }}
h1 {{ font-size: 98px; line-height: 1.14; font-weight: 900; margin-top: 28px; }}
.accent {{ color: #FB923C; }}
.two-days {{ display: flex; gap: 20px; margin-top: 26px; }}
.dbox {{
  flex: 1; background: rgba(255,255,255,0.06); border: 2px solid rgba(255,255,255,0.16);
  border-radius: 20px; padding: 20px 24px;
}}
.dbox b {{ display: block; font-size: 30px; color: #FACC15; margin-bottom: 6px; }}
.dbox span {{ font-size: 26px; color: #E2E8F0; line-height: 1.35; display: block; }}
.hero-wrap {{
  margin-top: 30px; flex: 1; background: #FFF; border-radius: 28px; padding: 16px;
  border: 5px solid #FB923C; box-shadow: 0 30px 64px rgba(0,0,0,0.6);
  display: flex; flex-direction: column; overflow: hidden;
}}
.hero-wrap img {{ width: 100%; flex: 1; object-fit: cover; object-position: top; border-radius: 16px; }}
.foot {{ margin-top: 14px; text-align: center; color: #94A3B8; font-size: 26px; font-weight: 600; }}
</style></head><body>
<div>
  <div class="top-row">
    <div class="pill">用AI辅导孩子功课 · 考前冲刺</div>
    <div class="time-chip">每天只要 60 分钟</div>
  </div>
  <h1>期末考前最后2天<br><span class="accent">别熬夜刷整张卷子</span></h1>
  <div class="two-days">
    <div class="dbox"><b>Day 1 · 攻坚日</b><span>紧盯3类高频坑，做完合电脑</span></div>
    <div class="dbox"><b>Day 2 · 保分日</b><span>审题隐藏条件 + 考场3条动作</span></div>
  </div>
</div>
<div class="hero-wrap">
  <img src="{c4}" />
</div>
<div class="foot">直接按错题账本自动生成 · 晚上8点后不做新题</div>
</body></html>"""

    if ep == "05":
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1242px; height: 1660px;
  background: radial-gradient(circle at 18% 12%, #0E3446 0%, #07141C 62%, #050B10 100%);
  color: #F0F9FF; padding: 56px 54px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top-row {{ display: flex; justify-content: space-between; align-items: center; }}
.pill {{ background: rgba(56,189,248,0.16); border: 2px solid #38BDF8; color: #BAE6FD; padding: 12px 26px; border-radius: 999px; font-size: 30px; font-weight: 700; }}
.badge-r {{ background: #38BDF8; color: #082F49; padding: 12px 28px; border-radius: 16px; font-size: 30px; font-weight: 900; }}
h1 {{ font-size: 96px; line-height: 1.15; font-weight: 900; margin-top: 24px; }}
.hl {{ color: #FACC15; }}
.sub-strip {{
  margin-top: 22px; background: rgba(14,165,233,0.14); border: 2px solid rgba(56,189,248,0.35);
  padding: 18px 26px; border-radius: 16px; font-size: 33px; font-weight: 700; color: #E0F2FE;
}}
.card-outer {{
  margin-top: 28px; flex: 1; background: #FFF; border-radius: 28px; padding: 18px;
  border: 5px solid #38BDF8; display: flex; flex-direction: column; gap: 14px; overflow: hidden;
}}
.callout-banner {{
  background: linear-gradient(90deg, #0284C7, #2563EB); color: #FFF;
  border-radius: 14px; padding: 14px 24px; font-size: 30px; font-weight: 800;
  display: flex; justify-content: space-between; align-items: center;
}}
.img-box {{ flex: 1; overflow: hidden; border-radius: 14px; border: 2px solid #E2E8F0; }}
.img-box img {{ width: 100%; height: 100%; object-fit: cover; object-position: top; display: block; }}
</style></head><body>
<div>
  <div class="top-row">
    <div class="pill">用AI辅导孩子功课 · 英语听写</div>
    <div class="badge-r">离线单词听写卡</div>
  </div>
  <h1>单词看着全认识<br><span class="hl">一听写就卡壳？</span></h1>
  <div class="sub-strip">标准原声 + 0.8x慢速点读 · 对词跳过，错词靶向回炉</div>
</div>
<div class="card-outer">
  <div class="callout-banner">
    <span>🎧 自带原声 &amp; 0.8x 慢速清晰听读</span>
    <span>只补不会的那几个词</span>
  </div>
  <div class="img-box"><img src="{c5}" /></div>
</div>
</body></html>"""

    if ep == "03":
        # 浅色极简白绿调：在主页九宫格中打破全深色同质化
        return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1242px; height: 1660px;
  background: linear-gradient(160deg, #F1F6F3 0%, #E3ECE7 100%);
  color: #0F2922; padding: 56px 54px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top-row {{ display: flex; justify-content: space-between; align-items: center; }}
.pill {{ background: #0F2922; color: #A7F3D0; padding: 12px 26px; border-radius: 14px; font-size: 30px; font-weight: 800; }}
.badge-r {{ background: #EA580C; color: #FFF; padding: 12px 26px; border-radius: 999px; font-size: 30px; font-weight: 800; }}
h1 {{ font-size: 94px; line-height: 1.15; font-weight: 900; margin-top: 24px; color: #0B1F1A; }}
.mark {{ background: #FDE047; padding: 0 14px; border-radius: 12px; }}
.sub-strip {{
  margin-top: 22px; background: #FFF; border: 2px solid #B6CEC3;
  padding: 18px 26px; border-radius: 18px; font-size: 32px; font-weight: 700; color: #1E463B;
}}
.shot-card {{
  margin-top: 26px; flex: 1; background: #FFF; border-radius: 28px; padding: 16px;
  border: 4px solid #0F766E; box-shadow: 0 24px 50px rgba(15,41,34,0.14);
  display: flex; flex-direction: column; overflow: hidden;
}}
.shot-card img {{ width: 100%; flex: 1; object-fit: cover; object-position: top; border-radius: 16px; }}
.legend {{ display: flex; gap: 18px; margin-top: 18px; }}
.leg {{ flex: 1; padding: 16px 20px; border-radius: 16px; font-size: 28px; font-weight: 800; text-align: center; }}
.g {{ background: #DCFCE7; color: #166534; border: 2px solid #86EFAC; }}
.o {{ background: #FFEDD5; color: #9A3412; border: 2px solid #FDBA74; }}
</style></head><body>
<div>
  <div class="top-row">
    <div class="pill">用AI辅导孩子功课 · 数学闭环</div>
    <div class="badge-r">告别红笔硬批改</div>
  </div>
  <h1>哪一步算错直接勾<br><span class="mark">3天后自动复盘</span></h1>
  <div class="sub-strip">先测后讲互动卡 · 提交秒出左绿右橙学情简报</div>
</div>
<div class="shot-card">
  <img src="{c3}" />
</div>
<div class="legend">
  <div class="leg g">左绿 · 已掌握亮点</div>
  <div class="leg o">右橙 · 待回炉错因</div>
</div>
</body></html>"""

    # ep == "01"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1242px; height: 1660px;
  background: radial-gradient(circle at 75% 18%, #3B2814 0%, #14110E 60%, #0C0A08 100%);
  color: #FFFBEB; padding: 56px 54px; display: flex; flex-direction: column; justify-content: space-between;
}}
.top-row {{ display: flex; justify-content: space-between; align-items: center; }}
.pill {{ background: rgba(245,158,11,0.18); border: 2px solid #F59E0B; color: #FCD34D; padding: 12px 26px; border-radius: 999px; font-size: 30px; font-weight: 800; }}
.badge-r {{ background: #10B981; color: #022C22; padding: 12px 26px; border-radius: 14px; font-size: 30px; font-weight: 900; }}
h1 {{ font-size: 96px; line-height: 1.15; font-weight: 900; margin-top: 24px; }}
.hl {{ color: #FBBF24; }}
.steps-row {{ display: flex; gap: 16px; margin-top: 26px; }}
.st {{
  flex: 1; background: rgba(255,255,255,0.06); border: 2px solid rgba(251,191,36,0.35);
  border-radius: 18px; padding: 18px 20px;
}}
.st b {{ display: block; color: #FBBF24; font-size: 28px; margin-bottom: 6px; }}
.st span {{ color: #E7E5E4; font-size: 25px; line-height: 1.35; display: block; }}
.hero-box {{
  margin-top: 28px; flex: 1; background: #FFF; border-radius: 26px; padding: 16px;
  border: 5px solid #FBBF24; box-shadow: 0 28px 60px rgba(0,0,0,0.6); overflow: hidden;
}}
.hero-box img {{ width: 100%; height: 100%; object-fit: cover; object-position: top; border-radius: 14px; }}
</style></head><body>
<div>
  <div class="top-row">
    <div class="pill">用AI辅导孩子功课 · 搭建篇</div>
    <div class="badge-r">纯本地 · 断网可用</div>
  </div>
  <h1>3步搭好AI书包<br><span class="hl">锁定课本不瞎编</span></h1>
  <div class="steps-row">
    <div class="st"><b>① 建3个文件夹</b><span>档案 · 收件箱 · 学习桌</span></div>
    <div class="st"><b>② 丢入课本PDF</b><span>自动认版本与目录页码</span></div>
    <div class="st"><b>③ 双击网页打开</b><span>隐私全留本机安全省心</span></div>
  </div>
</div>
<div class="hero-box"><img src="{c1}" /></div>
</body></html>"""


WECAHT_SPEC: Dict[str, dict] = {
    "02": {
        "tag": "用AI辅导孩子功课 · 第01篇",
        "tag_r": "老张用AI · 数学体检",
        "title1": "149道数学错题",
        "title2": "1分钟揪出3个真卡点",
        "accent": "#FDE047",
        "sub": "不是粗心 · 红标三星标出核心丢分源",
        "crop": "crop_02_chart.png",
        "badge_btm": "十大错因排行图 · 先补★3后缓★1",
    },
    "00": {
        "tag": "用AI辅导孩子功课 · 第02篇",
        "tag_r": "老张用AI · 5大玩法",
        "title1": "不用买几千块学习机",
        "title2": "5个本地AI陪读核心技能",
        "accent": "#A7F3D0",
        "sub": "错题体检 + 锁课本出题 + 英语点读 + 3天回炉",
        "crop": "crop_01_portal.png",
        "badge_btm": "资料全留本机 · 断网双击照样用",
    },
    "04": {
        "tag": "用AI辅导孩子功课 · 第03篇",
        "tag_r": "老张用AI · 考前冲刺",
        "title1": "期末考前最后2天",
        "title2": "每天60分钟精准专题计划",
        "accent": "#FED7AA",
        "sub": "拒绝熬夜刷整卷 · 附带考场3条防丢分动作",
        "crop": "crop_04_plan.png",
        "badge_btm": "Day 1 攻坚高频坑 · Day 2 专抓保分题",
    },
    "05": {
        "tag": "用AI辅导孩子功课 · 第04篇",
        "tag_r": "老张用AI · 英语听写",
        "title1": "单词看着书全认识",
        "title2": "一听写就卡壳怎么破",
        "accent": "#BAE6FD",
        "sub": "原声 + 0.8x慢速清晰听读 · 只练写错那几个词",
        "crop": "crop_05_eng.png",
        "badge_btm": "拒绝整单元罚抄 · 靶向回炉更省时间",
    },
    "03": {
        "tag": "用AI辅导孩子功课 · 第05篇",
        "tag_r": "老张用AI · 错题闭环",
        "title1": "告别红笔熬夜手动改卷",
        "title2": "分步采分 · 3天抗遗忘复盘",
        "accent": "#BBF7D0",
        "sub": "做完秒出左绿右橙学情简报 · 一键复制回传",
        "crop": "crop_03_glows.png",
        "badge_btm": "已掌握直接过 · 未掌握3天后自动重测",
    },
    "01": {
        "tag": "用AI辅导孩子功课 · 第06篇",
        "tag_r": "老张用AI · 零基础搭建",
        "title1": "电脑3步建好AI书包",
        "title2": "锁死人教版课本不超纲",
        "accent": "#FDE68A",
        "sub": "把电子课本与错题丢进收件箱 · 自动生成学习桌",
        "crop": "crop_01_portal.png",
        "badge_btm": "趣味情景改写例题 · 孩子主动点开做",
    },
}


def build_wechat_html(ep: str, crops_dir: Path) -> str:
    """微信视频号 1080x1260 (6:7)：暖白实操笔记风格（#F7F3EA），与小红书彻底区分。"""
    s = WECAHT_SPEC[ep]
    crop_uri = (crops_dir / s["crop"]).resolve().as_uri()
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{COMMON_CSS}
body {{
  width: 1080px; height: 1260px;
  background: linear-gradient(180deg, #FBF8F1 0%, #F2ECE0 100%);
  color: #18181B; padding: 48px 46px; display: flex; flex-direction: column; justify-content: space-between;
  border: 14px solid #E6DEC8;
}}
.top-row {{
  display: flex; justify-content: space-between; align-items: center; gap: 16px;
}}
.top-pill {{
  display: inline-block; background: #18181B; color: #FDE047;
  padding: 10px 22px; border-radius: 10px; font-size: 26px; font-weight: 800;
  white-space: nowrap;
}}
.top-tag-r {{
  display: inline-block; background: rgba(24,24,27,0.06); border: 2px solid #18181B; color: #18181B;
  padding: 8px 20px; border-radius: 10px; font-size: 25px; font-weight: 800;
  white-space: nowrap;
}}
h1 {{ margin-top: 22px; font-size: 76px; line-height: 1.18; font-weight: 900; color: #111827; }}
.hl-bar {{
  display: inline-block; background: {s["accent"]}; padding: 4px 14px; border-radius: 10px;
  margin-top: 8px;
}}
.sub {{ margin-top: 18px; font-size: 30px; font-weight: 700; color: #3F3F46; }}
.frame {{
  margin-top: 24px; flex: 1; background: #FFFFFF; border-radius: 22px; padding: 14px;
  border: 4px solid #18181B; box-shadow: 10px 10px 0px #18181B; overflow: hidden;
  display: flex; flex-direction: column;
}}
.frame img {{ width: 100%; flex: 1; object-fit: cover; object-position: top; border-radius: 12px; }}
.bottom-bar {{
  margin-top: 20px; background: #18181B; color: #FFF; border-radius: 14px;
  padding: 14px 24px; font-size: 28px; font-weight: 800; text-align: center;
}}
</style></head><body>
<div>
  <div class="top-row">
    <div class="top-pill">{s["tag"]}</div>
    <div class="top-tag-r">{s["tag_r"]}</div>
  </div>
  <h1>{s["title1"]}<br><span class="hl-bar">{s["title2"]}</span></h1>
  <div class="sub">{s["sub"]}</div>
</div>
<div class="frame">
  <img src="{crop_uri}" />
</div>
<div class="bottom-bar">{s["badge_btm"]}</div>
</body></html>"""


NAMES = {
    "00": "00_5大陪读用法合集",
    "01": "01_零基础搭建AI书包",
    "02": "02_149道数学错题归因",
    "03": "03_数学先测后练闭环",
    "04": "04_期末2天冲刺计划",
    "05": "05_英语单词听写诊断",
}


def main() -> int:
    ap = argparse.ArgumentParser(description="生成小红书(3:4)与微信视频号(6:7)双平台差异化封面")
    ap.add_argument("--assets-dir", required=True, help="包含 crop_*.png 素材的目录")
    ap.add_argument("--out-dir", required=True, help="封面输出目录")
    ap.add_argument("--episodes", nargs="*", default=["02", "00", "04", "05", "03", "01"])
    ap.add_argument("--skip-xhs", nargs="*", default=["02"], help="跳过小红书封面渲染的期数，传空即渲染全部")
    ap.add_argument("--ep02-base", default=None, help="第 02 期小红书封面底图路径（渲染 02 期时使用）")
    ap.add_argument("--chrome", default=None, help="Chrome/Edge 可执行文件路径")
    args = ap.parse_args()

    chrome = find_chrome(args.chrome)
    assets_dir = Path(args.assets_dir)
    out_dir = Path(args.out_dir)
    html_dir = out_dir / "_html_tmp"
    html_dir.mkdir(parents=True, exist_ok=True)
    skip_xhs = set(args.skip_xhs)
    ep02_base = Path(args.ep02_base) if args.ep02_base else None

    rendered: List[str] = []
    for ep in args.episodes:
        base = NAMES[ep]
        if ep not in skip_xhs:
            xhs_html = html_dir / f"xhs_{ep}.html"
            xhs_html.write_text(build_xhs_html(ep, assets_dir, ep02_base=ep02_base), encoding="utf-8")
            xhs_png = out_dir / f"{base}_小红书封面.png"
            render_html_to_png(chrome, xhs_html, xhs_png, 1242, 1660)
            rendered.append(str(xhs_png))

        wc_html = html_dir / f"wechat_{ep}.html"
        wc_html.write_text(build_wechat_html(ep, assets_dir), encoding="utf-8")
        wc_png = out_dir / f"{base}_视频号封面.png"
        render_html_to_png(chrome, wc_html, wc_png, 1080, 1260)
        rendered.append(str(wc_png))

    shutil.rmtree(html_dir, ignore_errors=True)
    print(f"OK: rendered {len(rendered)} covers -> {out_dir}")
    for p in rendered:
        print(" ", p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
