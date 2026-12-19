import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const localNodeModules = path.join(__dirname, "node_modules");
const sharedNodeModules = path.resolve(
  __dirname,
  "..",
  "..",
  "content-factory",
  "mcp_app",
  "node_modules"
);

const nodePaths = [localNodeModules, sharedNodeModules].filter((p) => fs.existsSync(p));
const require = createRequire(import.meta.url);
let esbuild;
for (const np of nodePaths) {
  const candidate = path.join(np, "esbuild", "lib", "main.js");
  if (fs.existsSync(candidate)) {
    esbuild = require(candidate);
    break;
  }
}
if (!esbuild) {
  throw new Error("未找到 esbuild，请先安装或确保 content-factory/mcp_app/node_modules 存在。");
}

const cssPath = path.join(__dirname, "ui", "styles.css");
const jsPath = path.join(__dirname, "ui", "app.js");
const serverSrcPath = path.join(__dirname, "server.mjs");
const distDir = path.join(__dirname, "dist");
const outHtmlPath = path.join(distDir, "app.html");
const outServerPath = path.join(distDir, "server.cjs");

fs.mkdirSync(distDir, { recursive: true });

// 1. 构建单文件 UI HTML (< 1 MiB)
const css = fs.readFileSync(cssPath, "utf8");
const uiBundled = await esbuild.build({
  entryPoints: [jsPath],
  bundle: true,
  minify: true,
  format: "iife",
  write: false,
  platform: "browser",
  target: ["es2022"],
  nodePaths,
});

const uiJsCode = uiBundled.outputFiles[0].text;
const html = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>视频工坊 · Video Studio</title>
<style>${css}</style>
</head>
<body>
<div class="app-shell">
  <header class="topbar">
    <div class="brand">
      <div class="brand-badge"><span class="brand-dot"></span><span>视频工坊 · Video Studio</span></div>
      <div id="health-pills" class="health-pills"></div>
    </div>
    <div class="toolbar-actions">
      <button id="btn-refresh" type="button">刷新项目</button>
    </div>
  </header>

  <section id="composer-bar" class="composer-bar">
    <div class="composer-top">
      <div class="mode-switch" role="tablist" aria-label="视频制作模式切换">
        <button class="mode-btn active" type="button" data-mode="mode_a">模式A · 2K 录屏教程</button>
        <button class="mode-btn" type="button" data-mode="mode_b">模式B · 网感口播复刻</button>
        <button class="mode-btn" type="button" data-mode="mode_c">模式C · 动效零件</button>
      </div>
      <span class="composer-hint">小红书 16:9 + 视频号 9:16 双平台流水线</span>
    </div>
    <div class="composer-grid">
      <input id="prompt-arg1" type="text" placeholder="主题：例如 AI 书包期末冲刺工作流" />
      <input id="prompt-arg2" type="text" placeholder="录屏素材路径（可选，如 demo.mp4）" />
      <button id="btn-launch-prompt" class="amber" type="button">⚡ 发送给 AI 开始剪辑</button>
    </div>
  </section>

  <div id="global-notice" class="notice-bar hidden">
    当前为左侧栏全局独立视图（可直接浏览成品、复制发布文案、跑分镜 QA 预检、制作人像网点贴纸与环境体检）。如需发起 AI 全自动剪辑，可在任意对话输入 <code>/video</code> 或 <code>@video-studio</code>。
  </div>

  <div class="main-layout">
    <aside class="sidebar">
      <h3 id="workspace-title" class="sidebar-title">视频项目</h3>
      <div id="projects-list"></div>
    </aside>

    <main class="workspace">
      <div class="tabs">
        <button class="tab-btn active" type="button" data-tab="releases">成品 (export / _直接发布)</button>
        <button class="tab-btn" type="button" data-tab="storyboards">分镜 &amp; QA 预检</button>
        <button class="tab-btn" type="button" data-tab="sticker">人像网点贴纸</button>
        <button class="tab-btn" type="button" data-tab="env">环境与 Mac 迁移</button>
      </div>
      <div id="tab-content"></div>
    </main>
  </div>
</div>
<div id="toast" class="toast hidden"></div>
<script>${uiJsCode}</script>
</body>
</html>`;

fs.writeFileSync(outHtmlPath, html, "utf8");
const htmlBytes = Buffer.byteLength(html, "utf8");
if (htmlBytes >= 1024 * 1024) {
  throw new Error(`Bundled app.html too large: ${htmlBytes} bytes`);
}
console.log(`[OK] Built ${outHtmlPath} (${htmlBytes} bytes)`);

// 2. 构建零依赖跨平台单文件 MCP Server (dist/server.cjs)
await esbuild.build({
  entryPoints: [serverSrcPath],
  bundle: true,
  minify: false,
  format: "cjs",
  platform: "node",
  target: ["node18"],
  outfile: outServerPath,
  nodePaths,
  define: {
    "import.meta.url": "import_meta_url_placeholder",
  },
  banner: {
    js: "const import_meta_url_placeholder = require('node:url').pathToFileURL(__filename).href;",
  },
});
const serverBytes = fs.statSync(outServerPath).size;
console.log(`[OK] Built ${outServerPath} (${serverBytes} bytes)`);
