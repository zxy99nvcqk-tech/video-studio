import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFile, execFileSync } from "node:child_process";
import { promisify } from "node:util";
import { fileURLToPath } from "node:url";
import { z } from "zod";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  registerAppResource,
  registerAppTool,
  RESOURCE_MIME_TYPE,
} from "@modelcontextprotocol/ext-apps/server";

const execFileAsync = promisify(execFile);

const RUNTIME_DIR =
  typeof __dirname !== "undefined"
    ? __dirname
    : path.dirname(fileURLToPath(import.meta.url));

const DEFAULT_HTML_PATH =
  process.env.VIDEO_STUDIO_APP_HTML || path.join(RUNTIME_DIR, "app.html");

const APP_URI = "ui://video-studio/app.html";
const IS_WINDOWS = process.platform === "win32";
const IS_MACOS = process.platform === "darwin";

function resolveScriptsDir() {
  const candidates = [
    process.env.VIDEO_STUDIO_SCRIPTS_DIR,
    path.resolve(RUNTIME_DIR, "..", "..", "skills", "video", "scripts"),
    path.resolve(RUNTIME_DIR, "..", "..", "plugin", "skills", "video", "scripts"),
    path.join(
      os.homedir(),
      ".gemini",
      "config",
      "skills",
      "xiaohongshu-promo-studio",
      "scripts"
    ),
  ];
  for (const dir of candidates) {
    if (dir && fs.existsSync(path.join(dir, "platform_utils.py"))) {
      return dir;
    }
  }
  return candidates[1];
}

function findPythonBin() {
  if (process.env.VIDEO_STUDIO_PYTHON && fs.existsSync(process.env.VIDEO_STUDIO_PYTHON)) {
    return process.env.VIDEO_STUDIO_PYTHON;
  }
  const candidates = IS_WINDOWS
    ? ["python", "py"]
    : [
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/usr/bin/python3",
        "python3",
        "python",
      ];
  for (const bin of candidates) {
    try {
      if (path.isAbsolute(bin) && !fs.existsSync(bin)) continue;
      execFileSync(bin, ["--version"], { stdio: "ignore", timeout: 4000 });
      return bin;
    } catch {
      continue;
    }
  }
  return IS_WINDOWS ? "python" : "python3";
}

function getVideoWorkspaceRoot() {
  if (process.env.VIDEO_WORKSPACE_ROOT) {
    return path.resolve(process.env.VIDEO_WORKSPACE_ROOT);
  }
  if (IS_WINDOWS) {
    const winDefault = "F:\\_内容生产\\_视频制作";
    if (fs.existsSync(winDefault)) return winDefault;
  } else {
    const macCandidates = [
      path.join(os.homedir(), "Movies", "Studio"),
      path.join(os.homedir(), "ContentProduction", "VideoProjects"),
      path.join(os.homedir(), "Movies", "VideoProjects"),
    ];
    for (const c of macCandidates) {
      if (fs.existsSync(c)) return c;
    }
  }
  return path.join(os.homedir(), "Movies", "Studio");
}

function getStudioStageDirs(root) {
  return {
    recording: path.join(root, "recording"),
    editing: path.join(root, "editing"),
    export: path.join(root, "export"),
  };
}

function isStudioLayout(root) {
  if (!root || !fs.existsSync(root)) return false;
  const dirs = getStudioStageDirs(root);
  let count = 0;
  for (const dir of Object.values(dirs)) {
    try {
      if (fs.existsSync(dir) && fs.statSync(dir).isDirectory()) count += 1;
    } catch {
      // ignore
    }
  }
  return count >= 2;
}

function listDirFilesSafe(dirPath) {
  if (!dirPath || !fs.existsSync(dirPath)) return [];
  try {
    return fs
      .readdirSync(dirPath, { withFileTypes: true })
      .filter((d) => d.isFile() && !d.name.startsWith("."))
      .map((d) => d.name);
  } catch {
    return [];
  }
}

function listSubdirsSafe(dirPath, skipNames = SKIP_PROJECT_DIRS) {
  if (!dirPath || !fs.existsSync(dirPath)) return [];
  try {
    return fs
      .readdirSync(dirPath, { withFileTypes: true })
      .filter((d) => d.isDirectory() && !d.name.startsWith(".") && !skipNames.has(d.name))
      .map((d) => d.name);
  } catch {
    return [];
  }
}

function hasReleaseFiles(dirPath) {
  const files = listDirFilesSafe(dirPath);
  return files.some((name) => {
    const lower = name.toLowerCase();
    return (
      lower.endsWith(".mp4") ||
      lower.endsWith(".srt") ||
      lower.endsWith(".md") ||
      (lower.endsWith(".png") && (name.includes("封面") || lower.includes("cover")))
    );
  });
}

function pickFirstMatch(files, pkgDir, predicates) {
  for (const pred of predicates) {
    const hit = files.find(pred);
    if (hit) return path.join(pkgDir, hit);
  }
  return "";
}

function buildReleaseEntry(pkgDir, name) {
  const files = listDirFilesSafe(pkgDir);
  const xhsCoverPath = pickFirstMatch(files, pkgDir, [
    (f) => f === "小红书封面.png",
    (f) => f.includes("小红书") && /\.png$/i.test(f),
    (f) => /cover.*xhs.*\.png$/i.test(f),
  ]);
  const wcCoverPath = pickFirstMatch(files, pkgDir, [
    (f) => f === "视频号封面.png",
    (f) => f.includes("视频号") && /\.png$/i.test(f),
  ]);
  const wcVideoPath = pickFirstMatch(files, pkgDir, [
    (f) => f === "视频号视频.mp4",
    (f) => f.includes("视频号") && /\.mp4$/i.test(f),
  ]);
  const xhsVideoPath = pickFirstMatch(files, pkgDir, [
    (f) => f === "小红书视频.mp4",
    (f) => f === "小红书成片.mp4",
    (f) => f.includes("小红书") && /\.mp4$/i.test(f),
    (f) => !wcVideoPath && /\.mp4$/i.test(f),
  ]);
  const srtPath = pickFirstMatch(files, pkgDir, [
    (f) => f === "字幕.srt",
    (f) => /\.srt$/i.test(f),
  ]);
  const copyPath = pickFirstMatch(files, pkgDir, [
    (f) => f === "发布文案_小红书与视频号.md",
    (f) => f === "发布文案_小红书.md",
    (f) => f.includes("文案") && /\.md$/i.test(f),
    (f) => /\.md$/i.test(f),
  ]);

  return {
    name,
    dir: pkgDir,
    xhs_cover_data_uri: xhsCoverPath ? imageToDataUri(xhsCoverPath) : "",
    wechat_cover_data_uri: wcCoverPath ? imageToDataUri(wcCoverPath) : "",
    xhs_video: xhsVideoPath ? formatFileMeta(xhsVideoPath) : null,
    wechat_video: wcVideoPath ? formatFileMeta(wcVideoPath) : null,
    srt: srtPath ? formatFileMeta(srtPath) : null,
    copy_path: copyPath || "",
    copy_markdown: copyPath ? readTextSafe(copyPath, 24000) : "",
  };
}

function collectReleaseDirsInExport(expDir) {
  const dirs = [];
  if (!expDir || !fs.existsSync(expDir)) return dirs;
  if (hasReleaseFiles(expDir)) {
    dirs.push({ name: path.basename(expDir), dir: expDir });
  }
  for (const subName of listSubdirsSafe(expDir, new Set())) {
    const subDir = path.join(expDir, subName);
    if (subName === "_直接发布") {
      for (const pkgName of listSubdirsSafe(subDir, new Set())) {
        dirs.push({ name: pkgName, dir: path.join(subDir, pkgName) });
      }
    } else if (hasReleaseFiles(subDir)) {
      dirs.push({ name: subName, dir: subDir });
    }
  }
  return dirs;
}

function collectStoryboardsFromDir(dirPath, prefix = "") {
  if (!dirPath || !fs.existsSync(dirPath)) return [];
  const allFiles = walkFiles(dirPath, 4);
  const storyboards = [];
  for (const f of allFiles) {
    const bn = path.basename(f).toLowerCase();
    if (!bn.endsWith(".json")) continue;
    if (!bn.includes("storyboard") && !bn.includes("_final")) continue;
    const cfg = readJsonSafe(f);
    if (!cfg || !Array.isArray(cfg.shots)) continue;

    const shots = cfg.shots;
    const hasOverlays = shots.some(
      (s) =>
        (Array.isArray(s.overlays) && s.overlays.length > 0) ||
        (Array.isArray(s.visual_beats) &&
          s.visual_beats.some((b) => Array.isArray(b.overlays) && b.overlays.length > 0))
    );
    const hasExternalClip = shots.some(
      (s) =>
        s.type === "external_clip" ||
        (Array.isArray(s.visual_beats) && s.visual_beats.some((b) => b.type === "external_clip"))
    );
    const hasKeywordSfx = shots.some(
      (s) =>
        Boolean(
          s.keyword_sfx ||
            s.auto_keyword_sfx ||
            (Array.isArray(s.sfx_events) && s.sfx_events.length)
        )
    );

    const outDir = path.resolve(path.dirname(f), cfg.output_dir || "output_ep02");
    const qaJsonPath = path.join(outDir, "qa", "qa_precheck.json");
    const qaSheetPath = path.join(outDir, "qa", "qa_sheet_01.png");
    const qaWechatPath = path.join(outDir, "qa", "qa_wechat_9x16.png");
    const rel = path.relative(dirPath, f);

    storyboards.push({
      name: path.basename(f),
      rel_path: prefix ? path.join(prefix, rel) : rel,
      config_path: f,
      project_title: cfg.project_name || path.basename(f, ".json"),
      shot_count: shots.length,
      ducking: cfg.bgm ? cfg.bgm.ducking !== false : false,
      has_overlays: hasOverlays,
      has_external_clip: hasExternalClip,
      has_keyword_sfx: hasKeywordSfx,
      qa_report: readJsonSafe(qaJsonPath),
      qa_sheet_uri: imageToDataUri(qaSheetPath),
      qa_wechat_uri: imageToDataUri(qaWechatPath),
    });
  }
  return storyboards;
}

function collectRawAssetsFromDir(dirPath, prefix = "", limit = 40) {
  if (!dirPath || !fs.existsSync(dirPath)) return [];
  const allFiles = walkFiles(dirPath, 4);
  return allFiles
    .filter((f) => {
      if (f.includes("_直接发布") || f.includes("clips_16x9") || f.includes("clips_9x16")) {
        return false;
      }
      return /\.(mp4|mov|mkv|webm|wav|html)$/i.test(f);
    })
    .slice(0, limit)
    .map((f) => {
      const rel = path.relative(dirPath, f);
      return {
        name: path.basename(f),
        rel_path: prefix ? path.join(prefix, rel) : rel,
        path: f,
        ext: path.extname(f).toLowerCase(),
        ...formatFileMeta(f),
      };
    });
}

const SCRIPTS_DIR = resolveScriptsDir();
const PYTHON_BIN = findPythonBin();

function asJsonToolResult(obj) {
  return {
    content: [{ type: "text", text: JSON.stringify(obj, null, 2) }],
    structuredContent: obj,
  };
}

function readTextSafe(filePath, maxChars = 40000) {
  try {
    if (!fs.existsSync(filePath)) return "";
    const txt = fs.readFileSync(filePath, "utf8");
    return txt.length > maxChars ? txt.slice(0, maxChars) : txt;
  } catch {
    return "";
  }
}

function readJsonSafe(filePath, fallback = null) {
  try {
    if (!fs.existsSync(filePath)) return fallback;
    return JSON.parse(fs.readFileSync(filePath, "utf8"));
  } catch {
    return fallback;
  }
}

function imageToDataUri(filePath, maxBytes = 420 * 1024) {
  try {
    if (!fs.existsSync(filePath)) return "";
    const stat = fs.statSync(filePath);
    if (!stat.isFile()) return "";
    if (stat.size <= maxBytes) {
      const ext = path.extname(filePath).toLowerCase();
      const mime =
        ext === ".jpg" || ext === ".jpeg"
          ? "image/jpeg"
          : ext === ".webp"
            ? "image/webp"
            : "image/png";
      return `data:${mime};base64,${fs.readFileSync(filePath).toString("base64")}`;
    }
    // 超过体积上限时尝试用 Python Pillow 生成 960px 预览 JPEG（绝不卡死首屏或超 1MiB）
    const pyCode = [
      "import base64, io, sys; from PIL import Image",
      "im = Image.open(sys.argv[1]).convert('RGB')",
      "im.thumbnail((960, 960), Image.Resampling.LANCZOS)",
      "buf = io.BytesIO(); im.save(buf, format='JPEG', quality=80)",
      "print('data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode('ascii'))",
    ].join("; ");
    const out = execFileSync(PYTHON_BIN, ["-c", pyCode, filePath], {
      encoding: "utf8",
      timeout: 8000,
    });
    return out.trim();
  } catch {
    return "";
  }
}

function formatFileMeta(filePath) {
  try {
    const stat = fs.statSync(filePath);
    return {
      name: path.basename(filePath),
      path: filePath,
      size_mb: Number((stat.size / (1024 * 1024)).toFixed(2)),
      mtime_ms: stat.mtimeMs,
    };
  } catch {
    return null;
  }
}

function walkFiles(dirPath, maxDepth = 4, depth = 0, out = []) {
  if (depth > maxDepth || !fs.existsSync(dirPath)) return out;
  let entries = [];
  try {
    entries = fs.readdirSync(dirPath, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const ent of entries) {
    if (ent.name.startsWith(".") || ent.name === "node_modules" || ent.name === "__pycache__") {
      continue;
    }
    const full = path.join(dirPath, ent.name);
    if (ent.isDirectory()) {
      walkFiles(full, maxDepth, depth + 1, out);
    } else if (ent.isFile()) {
      out.push(full);
    }
  }
  return out;
}

function findDirectReleaseDirs(projectDir) {
  const dirs = [];
  function scan(cur, depth) {
    if (depth > 3 || !fs.existsSync(cur)) return;
    let entries = [];
    try {
      entries = fs.readdirSync(cur, { withFileTypes: true });
    } catch {
      return;
    }
    for (const ent of entries) {
      if (!ent.isDirectory() || ent.name.startsWith(".")) continue;
      const full = path.join(cur, ent.name);
      if (ent.name === "_直接发布") {
        dirs.push(full);
      } else {
        scan(full, depth + 1);
      }
    }
  }
  scan(projectDir, 0);
  return dirs;
}

const SKIP_PROJECT_DIRS = new Set(["tools", "00_voice_profile", "node_modules", "__pycache__"]);

function collectProjects() {
  const root = getVideoWorkspaceRoot();
  if (!fs.existsSync(root)) return [];

  if (isStudioLayout(root)) {
    const stageDirs = getStudioStageDirs(root);
    const names = new Set();
    for (const dir of Object.values(stageDirs)) {
      for (const name of listSubdirsSafe(dir)) {
        names.add(name);
      }
    }

    const projects = [];
    for (const name of names) {
      const recDir = path.join(stageDirs.recording, name);
      const editDir = path.join(stageDirs.editing, name);
      const expDir = path.join(stageDirs.export, name);

      const seenReleaseDirs = new Set();
      let releaseCount = 0;
      for (const entry of collectReleaseDirsInExport(expDir)) {
        if (!seenReleaseDirs.has(entry.dir)) {
          seenReleaseDirs.add(entry.dir);
          releaseCount += 1;
        }
      }
      for (const rp of findDirectReleaseDirs(editDir)) {
        for (const pkgName of listSubdirsSafe(rp, new Set())) {
          const pkgDir = path.join(rp, pkgName);
          if (!seenReleaseDirs.has(pkgDir)) {
            seenReleaseDirs.add(pkgDir);
            releaseCount += 1;
          }
        }
      }

      const workFiles = [...walkFiles(recDir, 3), ...walkFiles(editDir, 3)];
      const storyboardCount = workFiles.filter((f) => {
        const bn = path.basename(f).toLowerCase();
        return bn.endsWith(".json") && (bn.includes("storyboard") || bn.includes("_final"));
      }).length;
      const videoCount = workFiles.filter(
        (f) => /\.(mp4|mov|mkv|webm)$/i.test(f) && !f.includes("_直接发布")
      ).length;

      let mtimeMs = 0;
      let primaryPath = editDir;
      if (!fs.existsSync(primaryPath)) primaryPath = expDir;
      if (!fs.existsSync(primaryPath)) primaryPath = recDir;
      for (const d of [recDir, editDir, expDir]) {
        if (!fs.existsSync(d)) continue;
        try {
          mtimeMs = Math.max(mtimeMs, fs.statSync(d).mtimeMs);
        } catch {
          // ignore
        }
      }

      projects.push({
        name,
        path: primaryPath,
        release_count: releaseCount,
        storyboard_count: storyboardCount,
        video_count: videoCount,
        mtime_ms: mtimeMs,
      });
    }

    const looseVideos = listDirFilesSafe(stageDirs.recording).filter((f) =>
      /\.(mp4|mov|mkv|webm)$/i.test(f)
    );
    if (looseVideos.length > 0) {
      let mtimeMs = 0;
      for (const f of looseVideos) {
        try {
          mtimeMs = Math.max(mtimeMs, fs.statSync(path.join(stageDirs.recording, f)).mtimeMs);
        } catch {
          // ignore
        }
      }
      projects.push({
        name: "_未分组素材",
        path: stageDirs.recording,
        release_count: 0,
        storyboard_count: 0,
        video_count: looseVideos.length,
        mtime_ms: mtimeMs,
      });
    }

    projects.sort((a, b) => {
      if (b.release_count !== a.release_count) return b.release_count - a.release_count;
      if (b.storyboard_count !== a.storyboard_count) return b.storyboard_count - a.storyboard_count;
      return b.mtime_ms - a.mtime_ms;
    });
    return projects;
  }

  const projects = [];
  let entries = [];
  try {
    entries = fs.readdirSync(root, { withFileTypes: true });
  } catch {
    return [];
  }

  for (const ent of entries) {
    if (!ent.isDirectory()) continue;
    if (ent.name.startsWith(".") || ent.name.startsWith("_") || SKIP_PROJECT_DIRS.has(ent.name)) {
      continue;
    }
    const projPath = path.join(root, ent.name);
    const releaseParents = findDirectReleaseDirs(projPath);
    let releaseCount = 0;
    for (const rp of releaseParents) {
      try {
        releaseCount += fs
          .readdirSync(rp, { withFileTypes: true })
          .filter((d) => d.isDirectory()).length;
      } catch {
        // ignore
      }
    }
    const files = walkFiles(projPath, 3);
    const storyboardCount = files.filter((f) => {
      const bn = path.basename(f).toLowerCase();
      return bn.endsWith(".json") && (bn.includes("storyboard") || bn.includes("_final"));
    }).length;
    const rawVideos = files.filter((f) => /\.(mp4|mov|mkv)$/i.test(f) && !f.includes("_直接发布"));
    let mtimeMs = 0;
    try {
      mtimeMs = fs.statSync(projPath).mtimeMs;
    } catch {
      mtimeMs = 0;
    }
    projects.push({
      name: ent.name,
      path: projPath,
      release_count: releaseCount,
      storyboard_count: storyboardCount,
      video_count: rawVideos.length,
      mtime_ms: mtimeMs,
    });
  }

  projects.sort((a, b) => {
    if (b.release_count !== a.release_count) return b.release_count - a.release_count;
    if (b.storyboard_count !== a.storyboard_count) return b.storyboard_count - a.storyboard_count;
    return b.mtime_ms - a.mtime_ms;
  });
  return projects;
}

function collectHealth() {
  const workspaceRoot = getVideoWorkspaceRoot();
  const utilPath = path.join(SCRIPTS_DIR, "platform_utils.py");
  let diag = {
    os: process.platform,
    python: PYTHON_BIN,
    ready: false,
    tools: {},
  };
  if (fs.existsSync(utilPath)) {
    try {
      const out = execFileSync(PYTHON_BIN, [utilPath], {
        encoding: "utf8",
        timeout: 10000,
      });
      diag = JSON.parse(out.trim());
    } catch (err) {
      if (err && err.stdout) {
        try {
          diag = JSON.parse(String(err.stdout).trim());
        } catch {
          diag.error = String(err.message || err);
        }
      } else {
        diag.error = String(err.message || err);
      }
    }
  }

  let hasRembg = false;
  try {
    execFileSync(PYTHON_BIN, ["-c", "import rembg"], { stdio: "ignore", timeout: 4000 });
    hasRembg = true;
  } catch {
    hasRembg = false;
  }

  const studioLayout = isStudioLayout(workspaceRoot);
  return {
    ...diag,
    python_bin: PYTHON_BIN,
    scripts_dir: SCRIPTS_DIR,
    workspace_root: workspaceRoot,
    workspace_exists: fs.existsSync(workspaceRoot),
    studio_layout: studioLayout,
    ...(studioLayout ? { studio_dirs: getStudioStageDirs(workspaceRoot) } : {}),
    cutout_backend: IS_MACOS
      ? "apple_vision_or_rembg"
      : hasRembg
        ? "rembg"
        : "circle_fallback",
    has_rembg: hasRembg,
  };
}

function loadProjectDetail(projectName) {
  const root = getVideoWorkspaceRoot();
  if (!projectName) {
    return { error: "未指定项目名称" };
  }

  if (isStudioLayout(root)) {
    const stageDirs = getStudioStageDirs(root);
    if (projectName === "_未分组素材") {
      const rawAssets = listDirFilesSafe(stageDirs.recording)
        .filter((name) => /\.(mp4|mov|mkv|webm|wav)$/i.test(name))
        .slice(0, 40)
        .map((name) => {
          const full = path.join(stageDirs.recording, name);
          return {
            name,
            rel_path: path.join("recording", name),
            path: full,
            ext: path.extname(full).toLowerCase(),
            ...formatFileMeta(full),
          };
        });
      return {
        project: {
          name: projectName,
          path: stageDirs.recording,
          studio_dirs: stageDirs,
        },
        releases: [],
        storyboards: [],
        raw_assets: rawAssets,
      };
    }

    const recDir = path.join(stageDirs.recording, projectName);
    const editDir = path.join(stageDirs.editing, projectName);
    const expDir = path.join(stageDirs.export, projectName);
    if (!fs.existsSync(recDir) && !fs.existsSync(editDir) && !fs.existsSync(expDir)) {
      return { error: `未找到项目目录: ${projectName}` };
    }

    const releases = [];
    const seenDirs = new Set();
    for (const entry of collectReleaseDirsInExport(expDir)) {
      if (seenDirs.has(entry.dir)) continue;
      seenDirs.add(entry.dir);
      releases.push(buildReleaseEntry(entry.dir, entry.name));
    }
    for (const rp of findDirectReleaseDirs(editDir)) {
      for (const pkgName of listSubdirsSafe(rp, new Set())) {
        const pkgDir = path.join(rp, pkgName);
        if (seenDirs.has(pkgDir)) continue;
        seenDirs.add(pkgDir);
        releases.push(buildReleaseEntry(pkgDir, pkgName));
      }
    }
    releases.sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));

    const storyboards = [
      ...collectStoryboardsFromDir(editDir, "editing"),
      ...collectStoryboardsFromDir(recDir, "recording"),
    ];
    storyboards.sort((a, b) => a.name.localeCompare(b.name));

    const rawAssets = [
      ...collectRawAssetsFromDir(recDir, "recording", 40),
      ...collectRawAssetsFromDir(editDir, "editing", 40),
    ].slice(0, 40);

    let primaryPath = editDir;
    if (!fs.existsSync(primaryPath)) primaryPath = expDir;
    if (!fs.existsSync(primaryPath)) primaryPath = recDir;

    return {
      project: {
        name: projectName,
        path: primaryPath,
        studio_dirs: {
          recording: recDir,
          editing: editDir,
          export: expDir,
        },
      },
      releases,
      storyboards,
      raw_assets: rawAssets,
    };
  }

  const projPath = path.join(root, projectName);
  if (!fs.existsSync(projPath)) {
    return { error: `未找到项目目录: ${projPath}` };
  }

  const releases = [];
  for (const rp of findDirectReleaseDirs(projPath)) {
    let subDirs = [];
    try {
      subDirs = fs.readdirSync(rp, { withFileTypes: true }).filter((d) => d.isDirectory());
    } catch {
      subDirs = [];
    }
    for (const sub of subDirs) {
      releases.push(buildReleaseEntry(path.join(rp, sub.name), sub.name));
    }
  }
  releases.sort((a, b) => a.name.localeCompare(b.name, "zh-CN"));

  const storyboards = collectStoryboardsFromDir(projPath);
  storyboards.sort((a, b) => a.name.localeCompare(b.name));

  const rawAssets = collectRawAssetsFromDir(projPath, "", 40);

  return {
    project: {
      name: projectName,
      path: projPath,
    },
    releases,
    storyboards,
    raw_assets: rawAssets,
  };
}

function isInsideWorkspace(targetPath) {
  const root = path.resolve(getVideoWorkspaceRoot());
  const resolved = path.resolve(targetPath);
  const rel = path.relative(root, resolved);
  return Boolean(rel && !rel.startsWith("..") && !path.isAbsolute(rel));
}

const server = new McpServer({
  name: "video-studio",
  version: "1.0.0",
});

registerAppResource(
  server,
  "视频工坊控制面板 UI",
  APP_URI,
  {
    description: "小红书与微信视频号双平台 AI 视频工坊交互控制台",
    mimeType: RESOURCE_MIME_TYPE,
    _meta: {
      ui: {
        prefersBorder: false,
      },
    },
  },
  async () => {
    if (!fs.existsSync(DEFAULT_HTML_PATH)) {
      throw new Error(`UI bundle not found at ${DEFAULT_HTML_PATH}`);
    }
    const html = fs.readFileSync(DEFAULT_HTML_PATH, "utf8");
    return {
      contents: [
        {
          uri: APP_URI,
          mimeType: RESOURCE_MIME_TYPE,
          text: html,
        },
      ],
    };
  }
);

registerAppTool(
  server,
  "open_video_studio",
  {
    title: "视坊·教程口播V3",
    description:
      "打开「视坊·教程口播V3」可视化面板：浏览 export / _直接发布 成品封面与文案、运行分镜 QA 预检、生成人像网点贴纸及查看跨平台环境体检。",
    inputSchema: {
      project: z.string().optional().describe("Optional project folder name to focus"),
      tab: z
        .enum(["releases", "storyboards", "sticker", "env"])
        .optional()
        .describe("Optional tab to focus"),
    },
    _meta: {
      ui: {
        resourceUri: APP_URI,
      },
      "com.google.antigravity/ui": {
        entrypoints: [
          { type: "aux_pane", title: "视坊·教程口播V3" },
          { type: "global", title: "视坊·教程口播V3" },
        ],
      },
    },
  },
  async ({ project, tab } = {}) => {
    const health = collectHealth();
    const projects = collectProjects();
    const selected =
      (project || "").trim() || (projects[0] ? projects[0].name : "");
    const summary =
      `已打开视频工坊面板：发现 ${projects.length} 个视频项目` +
      (selected ? `，当前聚焦「${selected}」` : "") +
      `；环境状态：${health.ready ? "全部工具就绪" : "部分依赖缺失"} (${health.os})。`;
    return {
      content: [{ type: "text", text: summary }],
      structuredContent: {
        health,
        projects,
        selected_project: selected,
        selected_tab: tab || "",
      },
    };
  }
);

registerAppTool(
  server,
  "app_check_health",
  {
    title: "Check Video Environment",
    description: "Run platform_utils.py diagnostics for ffmpeg, ffprobe, chromium, fonts, and cutout backend.",
    inputSchema: {},
    _meta: {
      ui: { visibility: ["app"] },
    },
  },
  async () => asJsonToolResult(collectHealth())
);

registerAppTool(
  server,
  "app_list_projects",
  {
    title: "List Video Projects",
    description: "List video production project folders under the workspace root.",
    inputSchema: {},
    _meta: {
      ui: { visibility: ["app"] },
    },
  },
  async () => asJsonToolResult({ projects: collectProjects(), workspace_root: getVideoWorkspaceRoot() })
);

registerAppTool(
  server,
  "app_get_project_detail",
  {
    title: "Get Video Project Detail",
    description: "Load export / _直接发布 packages, storyboards, QA precheck results, and raw assets for a project.",
    inputSchema: {
      project_name: z.string(),
    },
    _meta: {
      ui: { visibility: ["app"] },
    },
  },
  async ({ project_name }) => asJsonToolResult(loadProjectDetail(project_name))
);

registerAppTool(
  server,
  "app_run_preview",
  {
    title: "Run Storyboard Preview QA",
    description: "Execute xhs_video_engine.py --mode preview on a storyboard JSON config.",
    inputSchema: {
      config_path: z.string(),
    },
    _meta: {
      ui: { visibility: ["app"] },
    },
  },
  async ({ config_path }) => {
    const resolved = path.resolve(config_path);
    if (!fs.existsSync(resolved)) {
      return asJsonToolResult({ ok: false, error: `配置文件不存在: ${resolved}` });
    }
    if (!isInsideWorkspace(resolved)) {
      return asJsonToolResult({ ok: false, error: `拒绝访问工作区外的配置路径: ${resolved}` });
    }
    const engineScript = path.join(SCRIPTS_DIR, "xhs_video_engine.py");
    try {
      const { stdout } = await execFileAsync(
        PYTHON_BIN,
        [engineScript, "--config", resolved, "--mode", "preview"],
        { cwd: path.dirname(resolved), timeout: 90000, encoding: "utf8" }
      );
      const report = JSON.parse(stdout.trim());
      const qaSheet0 = report.qa_sheets && report.qa_sheets[0] ? report.qa_sheets[0] : "";
      const qaWechat = qaSheet0 ? path.join(path.dirname(qaSheet0), "qa_wechat_9x16.png") : "";
      return asJsonToolResult({
        ok: true,
        report,
        qa_sheet_uri: qaSheet0 ? imageToDataUri(qaSheet0) : "",
        qa_wechat_uri: qaWechat ? imageToDataUri(qaWechat) : "",
      });
    } catch (err) {
      return asJsonToolResult({
        ok: false,
        error: err.stderr || err.message || String(err),
      });
    }
  }
);

registerAppTool(
  server,
  "app_make_sticker",
  {
    title: "Generate Halftone Cutout Sticker",
    description: "Run cutout_sticker.py on a video frame or image to produce a transparent PNG sticker.",
    inputSchema: {
      input_path: z.string(),
      output_path: z.string().optional(),
      time_sec: z.number().optional(),
      style: z.enum(["halftone", "clean"]).optional(),
      stroke: z.number().optional(),
    },
    _meta: {
      ui: { visibility: ["app"] },
    },
  },
  async ({ input_path, output_path, time_sec = 1.0, style = "halftone", stroke = 14 }) => {
    const inResolved = path.resolve(input_path);
    if (!fs.existsSync(inResolved)) {
      return asJsonToolResult({ ok: false, error: `输入文件不存在: ${inResolved}` });
    }
    const outResolved = output_path
      ? path.resolve(output_path)
      : path.join(
          path.dirname(inResolved),
          "stickers",
          `${path.basename(inResolved, path.extname(inResolved))}_${style}.png`
        );
    const script = path.join(SCRIPTS_DIR, "cutout_sticker.py");
    try {
      const { stdout, stderr } = await execFileAsync(
        PYTHON_BIN,
        [
          script,
          "--input",
          inResolved,
          "--output",
          outResolved,
          "--time",
          String(time_sec),
          "--style",
          style,
          "--stroke",
          String(stroke),
        ],
        { cwd: path.dirname(inResolved), timeout: 60000, encoding: "utf8" }
      );
      const previewUri = imageToDataUri(outResolved, 600 * 1024);
      const backendMatch = stdout.match(/backend=([^\s]+)/);
      const backend = backendMatch ? backendMatch[1] : "auto";
      return asJsonToolResult({
        ok: true,
        output_path: outResolved,
        backend,
        note: (stderr || "").trim(),
        preview_data_uri: previewUri,
        overlay_snippet: JSON.stringify(
          {
            kind: "image",
            path: outResolved,
            start: 0.4,
            end: 2.8,
            pos: [0.16, 0.70],
            scale: 0.22,
          },
          null,
          2
        ),
      });
    } catch (err) {
      return asJsonToolResult({
        ok: false,
        error: err.stderr || err.message || String(err),
      });
    }
  }
);

async function main() {
  const transport = new StdioServerTransport();
  await server.connect(transport);
}

main().catch((err) => {
  console.error("[video-studio] Fatal error:", err);
  process.exit(1);
});
