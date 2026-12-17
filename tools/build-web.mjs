// 은퇴할께요 — WebView 번들용 dist 폴더 생성
// 정적 HTML 프로젝트라 번들러 없이, 미니앱에 필요한 파일만 dist/로 복사한다.
// (docs/·screenshots/·tools/·README·robots·sitemap 은 미니앱 번들에서 제외)
import { cp, mkdir, rm, readdir, stat, readFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import path from "node:path";

const root = path.resolve(import.meta.dirname, "..");
const dist = path.join(root, "dist");

const FILES = ["index.html", "style.css", "page.css", "app.js", "about.html", "privacy.html"];
const DIRS = ["guide", "data"];   // data/etf.json — 페이지·번들 양쪽에 같은 기준 데이터를 넣는다

await rm(dist, { recursive: true, force: true });
await mkdir(dist, { recursive: true });

for (const file of FILES) {
  const src = path.join(root, file);
  if (!existsSync(src)) throw new Error(`missing file: ${file}`);
  await cp(src, path.join(dist, file));
}
for (const dir of DIRS) {
  const src = path.join(root, dir);
  if (!existsSync(src)) throw new Error(`missing dir: ${dir}`);
  await cp(src, path.join(dist, dir), { recursive: true });
}

// 결과 요약 — index.html이 최상위에 있어야 WebView 진입점이 된다.
if (!existsSync(path.join(dist, "index.html"))) throw new Error("dist/index.html missing");

// data/etf.json 은 스키마·기준일이 맞는 JSON이어야 한다 (깨진 데이터를 번들에 넣지 않는다)
const etfPath = path.join(dist, "data", "etf.json");
if (!existsSync(etfPath)) throw new Error("dist/data/etf.json missing");
const etfData = JSON.parse(await readFile(etfPath, "utf8"));
if (etfData.schema !== "retire-fit.etf/1") throw new Error(`data/etf.json schema 이상: ${etfData.schema}`);
if (!/^\d{4}-\d{2}-\d{2}$/.test(String(etfData.basisDate || ""))) {
  throw new Error(`data/etf.json basisDate 이상: ${etfData.basisDate}`);
}
if (!Array.isArray(etfData.etfs) || etfData.etfs.length < 8) {
  throw new Error(`data/etf.json etfs 부족: ${Array.isArray(etfData.etfs) ? etfData.etfs.length : "none"}`);
}
console.log(`data/etf.json 기준일 ${etfData.basisDate} · ${etfData.etfs.length}종`);

async function walk(dir, prefix = "") {
  const entries = await readdir(dir, { withFileTypes: true });
  let count = 0;
  let bytes = 0;
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      const sub = await walk(full, `${prefix}${entry.name}/`);
      count += sub.count;
      bytes += sub.bytes;
    } else {
      const info = await stat(full);
      count += 1;
      bytes += info.size;
      console.log(`  ${(info.size / 1024).toFixed(1).padStart(8)} KB  ${prefix}${entry.name}`);
    }
  }
  return { count, bytes };
}

console.log("dist/ 생성 완료");
const { count, bytes } = await walk(dist);
console.log(`합계 ${count}개 파일 · ${(bytes / 1024).toFixed(1)} KB`);
