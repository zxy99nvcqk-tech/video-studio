import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";

const state = {
  health: null,
  projects: [],
  selectedProject: "",
  detail: null,
  activeTab: "releases",
  composerMode: "mode_a",
  canMessage: false,
  busy: false,
  stickerResult: null,
  previewResults: {},
};

const app = new App({ name: "video-studio", version: "1.0.0" }, {});

function showToast(msg) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 2800);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function unwrapToolJson(result) {
  if (!result) return null;
  if (result.structuredContent) return result.structuredContent;
  const textBlock = (result.content || []).find((c) => c.type === "text" && c.text);
  if (textBlock) {
    try {
      return JSON.parse(textBlock.text);
    } catch {
      return { text: textBlock.text };
    }
  }
  return null;
}

function applyHostTheme(ctx) {
  if (!ctx) return;
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles && ctx.styles.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
}

async function copyText(text, label = "已复制") {
  try {
    await navigator.clipboard.writeText(text);
    showToast(label);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
    showToast(label);
  }
}

function renderHealth() {
  const host = document.getElementById("health-pills");
  if (!host) return;
  const h = state.health;
  if (!h) {
    host.innerHTML = '<span class="pill">环境检查中...</span>';
    return;
  }
  const tools = h.tools || {};
  const pills = [
    { label: `${h.os || "OS"}`, ok: true },
    { label: `FFmpeg ${tools.ffmpeg?.ok ? "就绪" : "缺失"}`, ok: !!tools.ffmpeg?.ok },
    { label: `Chrome ${tools.chromium?.ok ? "就绪" : "缺失"}`, ok: !!tools.chromium?.ok },
    { label: `字体 ${tools.cjk_font?.ok ? "就绪" : "缺失"}`, ok: !!tools.cjk_font?.ok },
    { label: `抠图: ${h.cutout_backend || "fallback"}`, ok: h.cutout_backend !== "circle_fallback" },
  ];
  host.innerHTML = pills
    .map((p) => `<span class="pill ${p.ok ? "ok" : "warn"}">${escapeHtml(p.label)}</span>`)
    .join("");
}

function renderComposer() {
  const notice = document.getElementById("global-notice");
  const btn = document.getElementById("btn-launch-prompt");
  const arg1 = document.getElementById("prompt-arg1");
  const arg2 = document.getElementById("prompt-arg2");
  if (notice) {
    notice.classList.toggle("hidden", state.canMessage);
  }
  if (btn) {
    btn.textContent = state.canMessage ? "⚡ 发送给 AI 开始剪辑" : "📋 复制 /video 指令";
  }

  document.querySelectorAll(".mode-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.mode === state.composerMode);
  });

  if (arg1 && arg2) {
    if (state.composerMode === "mode_a") {
      arg1.placeholder = "主题：例如 AI 书包期末冲刺工作流";
      arg2.placeholder = "录屏素材路径（可选，如 demo.mp4）";
    } else if (state.composerMode === "mode_b") {
      arg1.placeholder = "你的口播原片路径（如 talking.mp4）";
      arg2.placeholder = "对标参考视频路径（如 ref.mp4）";
    } else {
      arg1.placeholder = "动效零件主题：例如 3秒痛点钩子 / VS对比卡";
      arg2.placeholder = "目标 storyboard.json 路径（可选）";
    }
  }
}

function buildComposerPrompt() {
  const a1 = (document.getElementById("prompt-arg1")?.value || "").trim();
  const a2 = (document.getElementById("prompt-arg2")?.value || "").trim();
  const proj = state.selectedProject ? `当前项目「${state.selectedProject}」，` : "";
  if (state.composerMode === "mode_a") {
    return `/video 模式A：${proj}帮我制作小红书 16:9 与视频号 9:16 双平台实操教程视频。主题：${a1 || "<待补充主题>"}${a2 ? `；录屏素材：${a2}` : ""}。先输出口播稿与提词器，后续走 ChatCut 人声精修、关键词卡点音效与双画幅渲染。`;
  }
  if (state.composerMode === "mode_b") {
    return `/video 模式B：${proj}做一条网感口播对标包装。口播原片：${a1 || "<口播.mp4>"}；对标参考视频：${a2 || "<对标.mp4>"}。请先拆解对标视觉规则（替换为我的品牌色），输出《视觉编排表》让我确认后，再制作人像网点贴纸、关键词卡点红章与成片。`;
  }
  return `/video 模式C：${proj}用 2D 画布优先做一个高光动效零件（主题：${a1 || "3秒痛点钩子"}），渲完在峰值帧自检无碰撞溢出后，${a2 ? `作为 external_clip 嵌入 ${a2}` : "输出独立 MP4 零件"}。`;
}

function renderProjectsSidebar() {
  const titleEl = document.getElementById("workspace-title");
  if (titleEl && state.health?.workspace_root) {
    titleEl.textContent = `视频项目 (${state.health.workspace_root})`;
  }
  const host = document.getElementById("projects-list");
  if (!host) return;
  if (!state.projects.length) {
    host.innerHTML =
      '<div style="color:var(--color-text-secondary,#9db3ae);font-size:12px;">未扫描到项目文件夹。请确认工作区路径（如 <code>recording / editing / export</code>）下存在视频项目目录。</div>';
    return;
  }
  host.innerHTML = state.projects
    .map((p) => {
      const active = p.name === state.selectedProject ? "active" : "";
      return `
        <button class="proj-item ${active}" data-proj="${escapeHtml(p.name)}">
          <div class="proj-name">${escapeHtml(p.name)}</div>
          <div class="proj-meta">
            <span>成品 ${p.release_count}</span>
            <span>· 分镜 ${p.storyboard_count}</span>
            <span>· 视频 ${p.video_count}</span>
          </div>
        </button>`;
    })
    .join("");

  host.querySelectorAll(".proj-item").forEach((btn) => {
    btn.addEventListener("click", () => selectProject(btn.dataset.proj));
  });
}

function renderReleasesTab(detail) {
  const releases = detail?.releases || [];
  if (!releases.length) {
    return '<div class="card">当前项目暂未找到 <code>export / _直接发布</code> 成品目录。可在「分镜工程 &amp; QA 预检」查看草稿或用上方 <code>/video</code> 发起制作。</div>';
  }
  return `<div class="card-list">${releases
    .map((r, idx) => {
      const xhsMeta = r.xhs_video ? `小红书视频: ${r.xhs_video.size_mb} MB` : "缺小红书视频";
      const wcMeta = r.wechat_video ? `视频号视频: ${r.wechat_video.size_mb} MB` : "缺视频号视频";
      const srtMeta = r.srt ? `字幕: ${r.srt.name}` : "缺字幕";
      return `
        <div class="card">
          <div class="card-head">
            <div class="card-title">${escapeHtml(r.name)}</div>
            <div class="card-actions">
              ${r.copy_markdown ? `<button class="small primary" data-copy-idx="${idx}">📋 一键复制发布文案</button>` : ""}
              ${r.copy_path ? `<button class="small" data-open-path="${escapeHtml(r.copy_path)}">在辅屏打开文案</button>` : ""}
            </div>
          </div>
          <div class="meta-strip">
            <span>${escapeHtml(xhsMeta)}</span>
            <span>· ${escapeHtml(wcMeta)}</span>
            <span>· ${escapeHtml(srtMeta)}</span>
          </div>
          <div class="covers-grid">
            ${
              r.xhs_cover_data_uri
                ? `<div class="cover-box"><div class="cover-label">小红书封面 (3:4)</div><img src="${r.xhs_cover_data_uri}" alt="小红书封面" /></div>`
                : ""
            }
            ${
              r.wechat_cover_data_uri
                ? `<div class="cover-box"><div class="cover-label">视频号封面 (6:7)</div><img src="${r.wechat_cover_data_uri}" alt="视频号封面" /></div>`
                : ""
            }
          </div>
          ${r.copy_markdown ? `<pre class="copy-pre">${escapeHtml(r.copy_markdown)}</pre>` : ""}
        </div>`;
    })
    .join("")}</div>`;
}

function renderStoryboardsTab(detail) {
  const list = detail?.storyboards || [];
  if (!list.length) {
    return '<div class="card">当前项目未检测到 <code>*storyboard*.json</code> 或 <code>*_final.json</code> 分镜配置。</div>';
  }
  return `<div class="card-list">${list
    .map((sb) => {
      const live = state.previewResults[sb.config_path];
      const qaReport = live?.report || sb.qa_report;
      const sheetUri = live?.qa_sheet_uri || sb.qa_sheet_uri;
      const status = qaReport?.status || "未运行预检";
      const pillCls = status === "pass" ? "ok" : status === "未运行预检" ? "" : "warn";
      const badges = [
        `${sb.shot_count} 镜`,
        sb.ducking ? "BGM闪避" : "静态BGM",
        sb.has_keyword_sfx ? "关键词音效" : "",
        sb.has_overlays ? "动态贴纸" : "",
        sb.has_external_clip ? "外部动效" : "",
      ].filter(Boolean);
      const warns = (qaReport?.warnings || []).concat(qaReport?.issues || []);
      return `
        <div class="card">
          <div class="card-head">
            <div>
              <div class="card-title">${escapeHtml(sb.name)}</div>
              <div style="font-size:11px;color:var(--color-text-secondary,#9db3ae);">${escapeHtml(sb.rel_path)}</div>
            </div>
            <div class="card-actions">
              <span class="pill ${pillCls}">QA: ${escapeHtml(status)}</span>
              <button class="small amber" data-run-preview="${escapeHtml(sb.config_path)}">▶ 运行 Preview 预检</button>
              <button class="small" data-open-path="${escapeHtml(sb.config_path)}">查看 JSON</button>
            </div>
          </div>
          <div class="health-pills">
            ${badges.map((b) => `<span class="pill">${escapeHtml(b)}</span>`).join("")}
          </div>
          ${
            warns.length
              ? `<pre class="copy-pre">${escapeHtml(warns.join("\n"))}</pre>`
              : ""
          }
          ${
            sheetUri
              ? `<img class="qa-preview-img" src="${sheetUri}" alt="QA Preview Sheet" />`
              : ""
          }
        </div>`;
    })
    .join("")}</div>`;
}

function renderStickerTab(detail) {
  const assets = (detail?.raw_assets || []).filter((a) =>
    [".mp4", ".mov", ".png", ".jpg", ".jpeg"].includes(a.ext)
  );
  const firstAsset = assets[0]?.path || "";
  const st = state.stickerResult;
  return `
    <div class="card">
      <div class="card-head">
        <div class="card-title">人像 / 主体黑白网点贴纸工坊（跨平台一键抠图）</div>
      </div>
      <div class="meta-strip">
        <span>支持输入视频（自动抽帧）或图片；macOS 14+ 自动用 Apple Vision 零依赖抠图，Windows 可用 rembg 或圆形胸像兜底。</span>
      </div>
      ${
        assets.length
          ? `<div class="field">
              <label>从当前项目快速选素材填入</label>
              <select id="sticker-asset-pick">
                <option value="">-- 选择项目视频或图片 --</option>
                ${assets.map((a) => `<option value="${escapeHtml(a.path)}">${escapeHtml(a.rel_path)}</option>`).join("")}
              </select>
            </div>`
          : ""
      }
      <div class="sticker-form">
        <div class="field">
          <label>输入视频或图片路径</label>
          <input id="st-input" type="text" value="${escapeHtml(st?.input_path || firstAsset)}" placeholder="输入 .mp4 或 .png 绝对路径" />
        </div>
        <div class="field">
          <label>抽帧秒数</label>
          <input id="st-time" type="number" step="0.1" value="1.0" />
        </div>
        <div class="field">
          <label>风格</label>
          <select id="st-style">
            <option value="halftone">黑白网点 (halftone)</option>
            <option value="clean">原色白边 (clean)</option>
          </select>
        </div>
        <div class="field">
          <label>描边 px</label>
          <input id="st-stroke" type="number" value="14" />
        </div>
        <button id="btn-gen-sticker" class="primary" type="button">生成贴纸 PNG</button>
      </div>
      ${
        st
          ? `<div class="card" style="background:var(--color-background-primary,#0b1413);">
              <div class="card-head">
                <div class="card-title">生成完成 · backend=${escapeHtml(st.backend)}</div>
                <div class="card-actions">
                  <button class="small amber" id="btn-copy-overlay">复制 overlays JSON</button>
                  <button class="small" id="btn-copy-st-path">复制 PNG 路径</button>
                </div>
              </div>
              <div style="font-size:11.5px;color:var(--color-text-secondary,#9db3ae);word-break:break-all;">${escapeHtml(st.output_path)}</div>
              ${st.note ? `<div style="font-size:11.5px;color:#fbbf24;">${escapeHtml(st.note)}</div>` : ""}
              ${st.preview_data_uri ? `<div class="checkerboard"><img src="${st.preview_data_uri}" alt="sticker" /></div>` : ""}
              <pre class="copy-pre">${escapeHtml(st.overlay_snippet || "")}</pre>
            </div>`
          : ""
      }
    </div>`;
}

function renderEnvTab() {
  const h = state.health || {};
  const tools = h.tools || {};
  return `
    <div class="card-list">
      <div class="card">
        <div class="card-head">
          <div class="card-title">当前运行环境体检（platform_utils.py）</div>
          <button class="small" id="btn-recheck-env">重新检测</button>
        </div>
        <pre class="copy-pre">${escapeHtml(JSON.stringify({
          os: h.os,
          python_bin: h.python_bin,
          workspace_root: h.workspace_root,
          scripts_dir: h.scripts_dir,
          cutout_backend: h.cutout_backend,
          ffmpeg: tools.ffmpeg,
          ffprobe: tools.ffprobe,
          chromium: tools.chromium,
          cjk_font: tools.cjk_font?.primary_bold || tools.cjk_font,
        }, null, 2))}</pre>
      </div>
      <div class="card">
        <div class="card-title">迁移到 macOS 时的 3 步零痛点操作</div>
        <pre class="copy-pre">1. 把整个 plugins/video-studio/ 文件夹同步到 Mac 的 ~/.gemini/config/plugins/video-studio/（已自带打包好的 server.cjs 与 app.html，无需 npm install）。
2. 在 Mac 终端安装 FFmpeg 并确认有 Chrome：brew install ffmpeg && python3 -m pip install pillow
3. 重启或刷新插件后，直接打开左侧「视频工坊」查看环境体检显示 Ready 即可开剪（Mac 14+ 自带 Apple Vision 零依赖人像抠图）。</pre>
      </div>
    </div>`;
}

function bindTabEvents(detail) {
  document.querySelectorAll("[data-copy-idx]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = (detail?.releases || [])[Number(btn.dataset.copyIdx)];
      if (item?.copy_markdown) {
        copyText(item.copy_markdown, "已复制小红书与视频号发布文案");
      }
    });
  });

  document.querySelectorAll("[data-open-path]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const p = btn.dataset.openPath;
      if (!p) return;
      const uri = p.startsWith("/") ? `file://${p}` : `file:///${p.replace(/\\/g, "/")}`;
      try {
        const res = await app.request(
          {
            method: "com.google.antigravity/toggle-aux-pane",
            params: { tabType: "fileView", uri },
          }
        );
        if (res && res.isError) {
          copyText(p, "当前视图不支持辅屏打开，已复制文件路径");
        }
      } catch {
        copyText(p, "已复制文件路径");
      }
    });
  });

  document.querySelectorAll("[data-run-preview]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const cfgPath = btn.dataset.runPreview;
      if (!cfgPath || state.busy) return;
      state.busy = true;
      btn.textContent = "运行中...";
      btn.disabled = true;
      try {
        const res = await app.callServerTool({
          name: "app_run_preview",
          arguments: { config_path: cfgPath },
        });
        const data = unwrapToolJson(res);
        if (!data?.ok) {
          showToast(`预检失败: ${data?.error || "未知错误"}`);
        } else {
          state.previewResults[cfgPath] = data;
          showToast(`QA 预检完成: ${data.report?.status}`);
          renderWorkspace();
        }
      } finally {
        state.busy = false;
      }
    });
  });

  const pick = document.getElementById("sticker-asset-pick");
  if (pick) {
    pick.addEventListener("change", () => {
      const inp = document.getElementById("st-input");
      if (inp && pick.value) inp.value = pick.value;
    });
  }

  const genBtn = document.getElementById("btn-gen-sticker");
  if (genBtn) {
    genBtn.addEventListener("click", async () => {
      const inputPath = (document.getElementById("st-input")?.value || "").trim();
      if (!inputPath) {
        showToast("请先输入或选择视频/图片路径");
        return;
      }
      const timeSec = Number(document.getElementById("st-time")?.value || 1.0);
      const style = document.getElementById("st-style")?.value || "halftone";
      const stroke = Number(document.getElementById("st-stroke")?.value || 14);
      genBtn.disabled = true;
      genBtn.textContent = "生成中...";
      try {
        const res = await app.callServerTool({
          name: "app_make_sticker",
          arguments: { input_path: inputPath, time_sec: timeSec, style, stroke },
        });
        const data = unwrapToolJson(res);
        if (!data?.ok) {
          showToast(`生成失败: ${data?.error || "未知错误"}`);
        } else {
          state.stickerResult = { ...data, input_path: inputPath };
          showToast(`贴纸生成成功 (${data.backend})`);
          renderWorkspace();
        }
      } finally {
        genBtn.disabled = false;
        genBtn.textContent = "生成贴纸 PNG";
      }
    });
  }

  const copyOvBtn = document.getElementById("btn-copy-overlay");
  if (copyOvBtn && state.stickerResult?.overlay_snippet) {
    copyOvBtn.addEventListener("click", () =>
      copyText(state.stickerResult.overlay_snippet, "已复制 overlays JSON 片段")
    );
  }
  const copyStPathBtn = document.getElementById("btn-copy-st-path");
  if (copyStPathBtn && state.stickerResult?.output_path) {
    copyStPathBtn.addEventListener("click", () =>
      copyText(state.stickerResult.output_path, "已复制贴纸 PNG 路径")
    );
  }

  const recheckBtn = document.getElementById("btn-recheck-env");
  if (recheckBtn) {
    recheckBtn.addEventListener("click", async () => {
      const res = await app.callServerTool({ name: "app_check_health", arguments: {} });
      state.health = unwrapToolJson(res);
      renderHealth();
      renderWorkspace();
      showToast("环境状态已刷新");
    });
  }
}

function renderWorkspace() {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === state.activeTab);
  });

  const host = document.getElementById("tab-content");
  if (!host) return;

  if (state.activeTab === "env") {
    host.innerHTML = renderEnvTab();
    bindTabEvents(state.detail);
    return;
  }

  if (!state.selectedProject) {
    host.innerHTML =
      '<div class="card">请在左侧选择一个视频项目，或切换「环境与 Mac 迁移」查看系统体检。</div>';
    return;
  }

  if (!state.detail) {
    host.innerHTML = '<div class="card">正在加载项目素材与成品详情...</div>';
    return;
  }

  if (state.activeTab === "releases") {
    host.innerHTML = renderReleasesTab(state.detail);
  } else if (state.activeTab === "storyboards") {
    host.innerHTML = renderStoryboardsTab(state.detail);
  } else if (state.activeTab === "sticker") {
    host.innerHTML = renderStickerTab(state.detail);
  }
  bindTabEvents(state.detail);
}

async function selectProject(name) {
  state.selectedProject = name;
  state.detail = null;
  renderProjectsSidebar();
  renderWorkspace();
  if (!name) return;
  const res = await app.callServerTool({
    name: "app_get_project_detail",
    arguments: { project_name: name },
  });
  state.detail = unwrapToolJson(res);
  renderWorkspace();
}

async function refreshAll() {
  const [hRes, pRes] = await Promise.all([
    app.callServerTool({ name: "app_check_health", arguments: {} }),
    app.callServerTool({ name: "app_list_projects", arguments: {} }),
  ]);
  state.health = unwrapToolJson(hRes);
  const pData = unwrapToolJson(pRes) || {};
  state.projects = pData.projects || [];
  renderHealth();
  renderProjectsSidebar();
  if (state.selectedProject) {
    await selectProject(state.selectedProject);
  } else if (state.projects[0]) {
    await selectProject(state.projects[0].name);
  } else {
    renderWorkspace();
  }
}

function setupStaticHandlers() {
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.composerMode = btn.dataset.mode;
      renderComposer();
    });
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeTab = btn.dataset.tab;
      renderWorkspace();
    });
  });

  document.getElementById("btn-refresh")?.addEventListener("click", async () => {
    await refreshAll();
    showToast("已刷新项目列表与环境");
  });

  document.getElementById("btn-launch-prompt")?.addEventListener("click", async () => {
    const prompt = buildComposerPrompt();
    if (state.canMessage) {
      await app.sendMessage({
        role: "user",
        content: [{ type: "text", text: prompt }],
      });
      showToast("已将 /video 任务发送至当前对话");
    } else {
      await copyText(prompt, "已复制 /video 指令，可直接粘贴到对话发送");
    }
  });
}

// 严格按生命周期：先注册处理器，再 connect()
app.ontoolinput = () => {
  const host = document.getElementById("tab-content");
  if (host && !state.detail) {
    host.innerHTML = '<div class="card">正在扫描本地视频项目...</div>';
  }
};

app.ontoolresult = async (result) => {
  const data = unwrapToolJson(result);
  if (!data) return;
  if (data.health) state.health = data.health;
  if (Array.isArray(data.projects)) state.projects = data.projects;
  if (data.selected_tab) state.activeTab = data.selected_tab;
  const target = data.selected_project || state.projects[0]?.name || "";
  renderHealth();
  renderProjectsSidebar();
  if (target) {
    await selectProject(target);
  } else {
    renderWorkspace();
  }
};

app.onhostcontextchanged = (ctx) => applyHostTheme(ctx);
app.ontoolcancelled = () => showToast("工具调用已取消");

async function init() {
  setupStaticHandlers();
  await app.connect();
  applyHostTheme(app.getHostContext());
  const caps = app.getHostCapabilities() || {};
  state.canMessage = Boolean(caps.message);
  renderComposer();

  // 全局视图直开时不会触发 ontoolresult，主动拉取数据
  if (!state.health) {
    await refreshAll();
  }
}

init().catch((err) => {
  const host = document.getElementById("tab-content");
  if (host) {
    host.innerHTML = `<div class="card">初始化失败：${escapeHtml(err?.message || String(err))}</div>`;
  }
});
