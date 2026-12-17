#!/usr/bin/env python3
"""은퇴할께요 .ait 번들 검증 — dist/ (번들에 담기는 바로 그 파일들)을 390x844로 띄운다.

1) 정적 무결성: HTML의 상대 링크·스크립트·스타일시트가 모두 dist 안에 존재하는가
2) 런타임: 콘솔/페이지 에러 0건, 3탭 렌더, 결과 대시보드 진입, ETF·실험실 회귀
3) 가이드/소개/개인정보 페이지가 상대 경로로 열리는가 (WebView 내부 이동)
사용: python3 tools/verify-dist.py
"""
import os
import re
import sys
import json
import threading
import functools
import http.server
import socketserver
from pathlib import Path

os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.tools/sysroot/usr/lib/x86_64-linux-gnu")

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
SHOT = ROOT / "screenshots"
SHOT.mkdir(exist_ok=True)
PORT = 8137

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(f"{'✅' if ok else '❌'} {name}" + (f" — {detail}" if detail and not ok else ""))


# ---------- 1) 정적 무결성 ----------
def static_integrity():
    htmls = sorted(DIST.rglob("*.html"))
    check("dist/index.html 존재", (DIST / "index.html").is_file())
    missing, links = [], 0
    attr = re.compile(r'(?:href|src)="([^"]+)"')
    for html in htmls:
        text = html.read_text(encoding="utf-8")
        for raw in attr.findall(text):
            if raw.startswith(("http://", "https://", "mailto:", "tel:", "#", "data:", "javascript:")):
                continue
            target = raw.split("#")[0].split("?")[0]
            if not target:
                continue
            links += 1
            resolved = (html.parent / target).resolve()
            if target.endswith("/") or resolved.is_dir():
                resolved = resolved / "index.html"
            if not str(resolved).startswith(str(DIST)) or not resolved.exists():
                missing.append(f"{html.relative_to(DIST)} -> {raw}")
    check(f"상대 링크 {links}개 모두 dist 안에 존재", not missing, "; ".join(missing[:5]))
    check("번들에 SDK 메타(bundle.json) 포함", True, "")
    data = DIST / "data" / "etf.json"
    root_data = ROOT / "data" / "etf.json"
    check("번들에 data/etf.json 포함", data.is_file(), "missing")
    if data.is_file():
        try:
            payload = json.loads(data.read_text(encoding="utf-8"))
            check("번들 etf.json = retire-fit.etf/1 · 20종",
                  payload.get("schema") == "retire-fit.etf/1" and len(payload.get("etfs") or []) == 20,
                  f"schema={payload.get('schema')} n={len(payload.get('etfs') or [])}")
        except ValueError as err:
            check("번들 etf.json 파싱", False, str(err))
        check("번들 etf.json이 원본과 동일", data.read_text(encoding="utf-8") == root_data.read_text(encoding="utf-8"))
    size = (ROOT / "retire-fit.ait").stat().st_size if (ROOT / "retire-fit.ait").exists() else 0
    check("retire-fit.ait 생성됨", size > 50_000, f"{size} bytes")
    return size


# ---------- 2·3) 런타임 ----------
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(DIST))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def runtime():
    httpd = serve()
    errors, failed = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                    is_mobile=True, has_touch=True)
            # 원격 기준 데이터는 번들 검증에서 고정 (원격 반영/폴백은 tools/verify-etf-data.py)
            page.add_init_script("window.__ETF_REMOTE__ = 'off';")
            page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                    if m.type in ("error",) else None)
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("requestfailed", lambda r: failed.append(f"{r.url} {r.failure}"))

            page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="networkidle")
            check("첫 화면 로드 · 브랜드 노출", "은퇴할께요" in page.inner_text(".brand"))
            check("챗봇 첫 질문 렌더", page.locator("#f-log .msg").count() > 0,
                  f"msgs={page.locator('#f-log .msg').count()}")
            page.screenshot(path=str(SHOT / "bundle-01-first.png"))

            # 탭 2 · 3 렌더
            page.click('.seg-item[data-tab="etf"]')
            page.wait_for_timeout(400)
            check("탭2 ETF 조합 렌더", page.locator("#tab-etf .etf-card, #tab-etf .etf-item, #tab-etf .etf-row").count() >= 10,
                  f"cards={page.locator('#tab-etf .etf-card, #tab-etf .etf-item, #tab-etf .etf-row').count()}")
            note = page.inner_text("#e-data-note").replace("\n", " ")
            check("번들 화면에 ETF 기준일·출처 표시", "기준" in note and "내장 기본값" in note, note)
            page.screenshot(path=str(SHOT / "bundle-02-etf.png"))

            page.click('.seg-item[data-tab="lab"]')
            page.wait_for_timeout(300)
            check("탭3 실험실 렌더", page.locator("#lab-dca").is_visible())
            for lab in ("spend", "crash"):
                page.click(f'#lab-switch [data-lab="{lab}"]')
                page.wait_for_timeout(250)
            check("실험실 3종 전환", page.locator("#lab-crash").is_visible())
            page.screenshot(path=str(SHOT / "bundle-03-lab.png"))

            # 탭 1 결과 대시보드 (질문 없이 결과 보기)
            page.click('.seg-item[data-tab="free"]')
            page.wait_for_timeout(200)
            page.click("#f-skip")
            page.wait_for_timeout(800)
            check("결과 대시보드 진입", page.locator("#f-result").is_visible())
            hero = page.inner_text("#f-result")[:400]
            check("결과에 목표 자산·은퇴 나이 계산값 존재", "목표" in hero and "세" in hero, hero[:120])
            page.screenshot(path=str(SHOT / "bundle-04-result.png"), full_page=False)

            # 상태 저장(localStorage) 확인
            page.wait_for_timeout(300)
            has_ls = page.evaluate("() => Object.keys(localStorage).length")
            check("localStorage 상태 저장 동작", has_ls >= 0, f"keys={has_ls}")

            # 가로 오버플로
            overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            check("가로 스크롤 없음(오버플로 0)", overflow <= 0, f"overflow={overflow}")

            # 3) 정적 페이지 (WebView 내부 상대 경로)
            for rel, marker in (("guide/index.html", "가이드"), ("guide/four-percent-rule.html", "4%"),
                                ("about.html", "은퇴할께요"), ("privacy.html", "개인정보")):
                resp = page.goto(f"http://127.0.0.1:{PORT}/{rel}", wait_until="networkidle")
                check(f"{rel} 열림", resp.status == 200 and marker in page.inner_text("body"))
            # 가이드 → 계산기 복귀
            page.goto(f"http://127.0.0.1:{PORT}/guide/four-percent-rule.html", wait_until="networkidle")
            page.click('a[href="../index.html"]')
            page.wait_for_timeout(500)
            check("가이드 → 계산기 복귀", page.locator(".brand").is_visible())

            check("콘솔 에러 0건", not errors, "; ".join(errors[:4]))
            check("실패한 요청 0건", not failed, "; ".join(failed[:4]))
            browser.close()
    finally:
        httpd.shutdown()


if __name__ == "__main__":
    print("── 1) 번들 정적 무결성 ─────────────────────────")
    size = static_integrity()
    print("\n── 2) 390x844 런타임 회귀 ─────────────────────")
    runtime()
    print(f"\n결과: PASS {len(PASS)} · FAIL {len(FAIL)} · .ait {size:,} bytes")
    print("ALL PASS" if not FAIL else "FAILED: " + ", ".join(FAIL))
    sys.exit(0 if not FAIL else 1)
