import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pluginSrcDir = path.join(__dirname, "plugin");
const distDir = path.join(__dirname, "mcp_app", "dist");

const targetDir = path.join(os.homedir(), ".gemini", "config", "plugins", "video-studio");

function copyRecursive(src, dst) {
  if (!fs.existsSync(src)) {
    throw new Error(`源路径不存在: ${src}`);
  }
  const stat = fs.statSync(src);
  if (stat.isDirectory()) {
    fs.mkdirSync(dst, { recursive: true });
    for (const ent of fs.readdirSync(src)) {
      if (ent === "__pycache__" || ent === ".DS_Store") continue;
      copyRecursive(path.join(src, ent), path.join(dst, ent));
    }
  } else {
    fs.mkdirSync(path.dirname(dst), { recursive: true });
    fs.copyFileSync(src, dst);
  }
}

if (!fs.existsSync(path.join(distDir, "app.html")) || !fs.existsSync(path.join(distDir, "server.cjs"))) {
  throw new Error("请先运行 `node mcp_app/build.mjs` 生成 dist/app.html 与 dist/server.cjs");
}

if (fs.existsSync(targetDir)) {
  fs.rmSync(targetDir, { recursive: true, force: true });
}

copyRecursive(pluginSrcDir, targetDir);
copyRecursive(distDir, path.join(targetDir, "mcp_app", "dist"));

console.log(`[OK] Synced video-studio plugin -> ${targetDir}`);
