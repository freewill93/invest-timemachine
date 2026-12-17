#!/usr/bin/env python3
"""은퇴할께요 — ETF 기준 데이터(GitHub Pages 정적 JSON + 내장 폴백) 검증

무엇을 검사하나요
  1) data/etf.json 스키마·범위·기준일·20종 정합성 (앱 카탈로그와 같은 id)
  2) 번들(dist/data/etf.json)에도 같은 파일이 들어갔는지 + 빌드 스크립트 반영
  3) 첫 화면은 네트워크 없이 즉시 렌더 (원격 차단 상태에서 내장 기본값)
  4) 원격 JSON 성공 → 기준일·수치·출처가 화면에 반영 (카드 값·히어로 평균 대조)
  5) 실패 케이스: 연결 실패(폴백) · 잘못된 JSON · 스키마 불일치 · 범위 초과 · 일부만 유효
  6) 타임아웃(4초) → 폴백 유지, 화면은 계속 동작
  7) 동적 코드 실행(eval/new Function) 없음

사용: python3 tools/verify-etf-data.py
"""
import functools
import http.server
import json
import os
import re
import socketserver
import sys
import threading
from pathlib import Path

os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.tools/sysroot/usr/lib/x86_64-linux-gnu")

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "etf.json"
DIST_DATA = ROOT / "dist" / "data" / "etf.json"
PORT = 8151
REMOTE = "https://freewill93.github.io/invest-timemachine/data/etf.json"
BASE = f"http://127.0.0.1:{PORT}"

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print(("✅ " if ok else "❌ ") + name + (f" — {detail}" if detail and not ok else ""))


def read_json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Quiet, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


# ---------- 1) 파일 검증 ----------
def static_checks():
    print("\n── 1) data/etf.json 스키마·범위 ─────────────")
    check("data/etf.json 존재", DATA.is_file())
    if not DATA.is_file():
        return None
    raw = DATA.read_text(encoding="utf-8")
    data = json.loads(raw)
    check("크기 100KB 이하 (모바일 fetch 부담 없음)", len(raw.encode()) < 100_000, f"{len(raw.encode())} bytes")
    check("schema = retire-fit.etf/1", data.get("schema") == "retire-fit.etf/1", str(data.get("schema")))
    basis = str(data.get("basisDate") or "")
    check("basisDate = YYYY-MM-DD", bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", basis)), basis)
    src = data.get("source") or {}
    check("source.name·url 존재", bool(src.get("name")) and str(src.get("url", "")).startswith("http"),
          json.dumps(src, ensure_ascii=False)[:120])
    rows = data.get("etfs") or []
    check("ETF 20종 수록", len(rows) == 20, str(len(rows)))
    ids = [r.get("id") for r in rows]
    check("id 중복 없음", len(set(ids)) == len(ids))
    app = (ROOT / "app.js").read_text(encoding="utf-8")
    block = app.split("var ETF_CATALOG = [", 1)[1].split("var ETF_PRESETS = [", 1)[0]
    catalog = set(re.findall(r"\{\s*id:\s*'([a-z0-9]+)'", block))
    check("앱 카탈로그 id와 일치 (20종)", set(ids) == catalog, f"json-only={set(ids) - catalog} app-only={catalog - set(ids)}")
    bad_range = [r["id"] for r in rows
                 if not (isinstance(r.get("yieldPct"), (int, float)) and 0 <= r["yieldPct"] <= 25)
                 or not (isinstance(r.get("growthPct"), (int, float)) and -15 <= r["growthPct"] <= 30)]
    check("모든 종목 yieldPct 0~25 · growthPct -15~30", not bad_range, str(bad_range))
    bad_price = [r["id"] for r in rows
                 if not (isinstance(r.get("price"), (int, float)) and r["price"] > 0)
                 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(r.get("priceAsOf") or ""))]
    check("모든 종목 기준가·가격 기준일 존재", not bad_price, str(bad_price))
    dates = sorted(str(r.get("priceAsOf")) for r in rows)
    check("basisDate = 종목 중 가장 최근 기준일", dates and basis == dates[-1], f"{basis} vs {dates[-1] if dates else '-'}")
    kr = [r for r in rows if r.get("market") == "KR"]
    us = [r for r in rows if r.get("market") == "US"]
    check("국내 8 · 미국 12 구성 유지", len(kr) == 8 and len(us) == 12, f"KR {len(kr)} · US {len(us)}")
    check("국내 종목은 KRW·.KS 심볼", all(r.get("currency") == "KRW" and str(r.get("symbol", "")).endswith(".KS") for r in kr))
    check("generatedAt = ISO 시각", bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00",
                                                     str(data.get("generatedAt") or ""))), str(data.get("generatedAt")))
    check("모델 설명(model) 포함", bool(data.get("model", {}).get("yieldPct")) and bool(data.get("model", {}).get("growthPct")))

    print("\n── 1-1) 갱신 스크립트 동작 (네트워크 없이 모의) ──")
    upd = load_updater()
    prev = {r["id"]: r for r in rows}
    fake = {"price": 100.0, "priceAsOf": "2026-12-17", "currency": "USD",
            "distTtm": 5.0, "distYieldPct": 20.0, "cagrYears": 10.0, "priceCagrPct": 25.0}
    upd.fetch_chart = lambda *a, **k: {}
    upd.read_chart = lambda payload: dict(fake)
    ok_payload, failed = upd.build(prev, 1.0, False)
    check("전 종목 성공 시 count 20 · stale 0", ok_payload["count"] == 20 and not ok_payload["stale"] and failed == 0)
    first = ok_payload["etfs"][0]
    check("분배율 20% → 15% 상한 · 성장률 25% → 18% 상한",
          first["yieldPct"] == 15.0 and first["growthPct"] == 18.0, str(first))
    check("원본 값(distYieldPct·priceCagrPct)도 함께 남김",
          first["distYieldPct"] == 20.0 and first["priceCagrPct"] == 25.0)
    check("basisDate = 종목 기준일", ok_payload["basisDate"] == "2026-12-17")

    def boom(*a, **k):
        raise RuntimeError("offline")
    upd.fetch_chart = boom
    fail_payload, failed_all = upd.build(prev, 1.0, False)
    stale_ids = [r["id"] for r in fail_payload["etfs"] if r.get("stale")]
    check("전 종목 실패 시 이전 값 유지(20종)", failed_all == 20 and len(stale_ids) == 20)
    check("이전 값 유지 시 기존 수치 그대로",
          fail_payload["etfs"][0]["yieldPct"] == prev["schd"]["yieldPct"], str(fail_payload["etfs"][0]))
    check("절반 이상 실패면 exit 1 (파일 미기록)", run_updater_dry(upd, boom) == 1)

    print("\n── 1-2) 번들·빌드 파이프라인 ────────────────")
    build = (ROOT / "tools" / "build-web.mjs").read_text(encoding="utf-8")
    check("build-web.mjs가 data 디렉터리를 dist로 복사", re.search(r'DIRS\s*=\s*\[[^\]]*"data"', build) is not None)
    check("build-web.mjs가 etf.json 스키마를 검사", "retire-fit.etf/1" in build)
    if DIST_DATA.is_file():
        check("dist/data/etf.json = data/etf.json", DIST_DATA.read_text(encoding="utf-8") == raw)
    else:
        check("dist/data/etf.json 존재 (npm run build:web 후)", False, "missing")

    print("\n── 1-3) 정적 안전성 ─────────────────────────")
    check("app.js에 eval( 없음", "eval(" not in app)
    check("app.js에 new Function( 없음", "new Function(" not in app)
    check("원격 URL = https + Pages 경로", f"'{REMOTE}'" in app, REMOTE)
    check("fetch 옵션 cache: 'no-store'", "cache: 'no-store'" in app)
    check("타임아웃 4초(ETF_DATA_TIMEOUT = 4000)", "ETF_DATA_TIMEOUT = 4000" in app)
    return data


# ---------- 2) 브라우저 케이스 ----------
def open_page(browser, ctx_hook=None, init=None):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                              is_mobile=True, has_touch=True, locale="ko-KR")
    if init:
        ctx.add_init_script(init)
    if ctx_hook:
        ctx_hook(ctx)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    return ctx, page, errors


def info(page):
    return page.evaluate("() => window.__ETF_DATA__ ? window.__ETF_DATA__.info() : null")


def card_nums(page):
    return page.evaluate("""() => Array.from(document.querySelectorAll('#e-catalog .etf-card')).map(c => ({
        id: c.dataset.etf,
        y: c.querySelectorAll('.etf-nums b')[0].firstChild.textContent.trim(),
        g: c.querySelectorAll('.etf-nums b')[1].firstChild.textContent.trim()
    }))""")


def note_text(page):
    return page.evaluate("""() => ({
        note: document.querySelector('#e-data-note').innerText.replace(/\\s+/g, ' ').trim(),
        disc: document.querySelector('#e-disclaimer').innerText.replace(/\\s+/g, ' ').trim(),
        live: document.querySelector('#e-data-note').classList.contains('is-live')
    })""")


def load_updater():
    import importlib.util
    spec = importlib.util.spec_from_file_location("update_etf_data", str(ROOT / "tools" / "update_etf_data.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_updater_dry(mod, fetch):
    """main()을 네트워크 없이 돌려 실패 처리·종료 코드만 확인한다"""
    import sys as _sys
    import contextlib
    import io
    saved_argv, saved_fetch = _sys.argv, mod.fetch_chart
    _sys.argv = ["update_etf_data.py", "--dry-run", "--out", "/tmp/retire-fit-etf-test.json", "--quiet"]
    mod.fetch_chart = fetch
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            return mod.main()
    finally:
        _sys.argv, mod.fetch_chart = saved_argv, saved_fetch


def pct(v):
    return ("%.1f" % v).replace(".0", "")


def fulfil(body, status=200):
    """route 핸들러 — Playwright는 (route, request) 두 인자를 넘긴다"""
    def handler(route, request=None):
        route.fulfill(status=status, content_type="application/json", body=body)
    return handler


def abort(route, request=None):
    route.abort()


def hang(route, request=None):
    """응답도 실패도 주지 않고 매달아 둔다 → 앱의 4초 타임아웃 확인용"""
    return None


def browser_cases(browser, data):
    by_id = {r["id"]: r for r in data["etfs"]}

    print("\n── 2) 원격 차단: 첫 화면 = 내장 기본값 ────────")
    ctx, page, errors = open_page(browser, init="window.__ETF_REMOTE__ = 'off';")
    requests = []
    page.on("request", lambda r: requests.append(r.url) if "etf.json" in r.url else None)
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_timeout(400)
    page.click('.seg-item[data-tab="etf"]')
    page.wait_for_timeout(300)
    st = info(page)
    check("원격 off → state 유지(요청 안 함)", st["state"] == "fallback" and not requests, f"{st} / {requests}")
    check("기준 문구 = 내장 기본값", "기준 2026.12" in note_text(page)["note"] and "앱 내장 기본값" in note_text(page)["note"],
          note_text(page)["note"])
    nums = {c["id"]: c for c in card_nums(page)}
    check("카드 20종 렌더", len(nums) == 20, str(len(nums)))
    check("SCHD = 내장 기본값 3.1% / 8.5%", nums["schd"]["y"] == "3.1%" and nums["schd"]["g"] == "8.5%",
          str(nums.get("schd")))
    check("페이지 에러 0건", not errors, str(errors[:3]))
    ctx.close()

    print("\n── 3) 원격 성공: 기준일·수치·출처 반영 ────────")
    payload = DATA.read_text(encoding="utf-8")
    ctx, page, errors = open_page(browser, ctx_hook=lambda c: c.route(REMOTE, fulfil(payload)))
    page.goto(BASE + "/index.html", wait_until="load")
    try:
        page.wait_for_function("() => window.__ETF_DATA__.info().state === 'remote'", timeout=6000)
        applied_ok = True
    except Exception as err:  # noqa: BLE001
        applied_ok = False
        print("   wait_for_function 실패:", err)
    page.click('.seg-item[data-tab="etf"]')
    page.wait_for_timeout(300)
    st = info(page)
    check("원격 JSON 반영(state=remote · 20종)", applied_ok and st["state"] == "remote" and st["applied"] == 20, str(st))
    check("기준일 = data/etf.json basisDate", st["basisDate"] == data["basisDate"], f"{st['basisDate']} vs {data['basisDate']}")
    nt = note_text(page)
    y, m, d = data["basisDate"].split("-")
    want_basis = f"기준 {y}.{m}.{d}"
    check("화면에 기준일 표시", want_basis in nt["note"], nt["note"])
    check("기준일이 한 줄로 표시(줄바꿈 없음)", nt["note"].count("\n") <= 1, nt["note"])
    check("화면에 출처(Yahoo Finance) 표시", "Yahoo Finance" in nt["note"] and "Yahoo Finance" in nt["disc"], nt["note"])
    check("반영 상태 표시(is-live)", nt["live"])
    nums = {c["id"]: c for c in card_nums(page)}
    bad = [i for i, r in by_id.items()
           if nums.get(i, {}).get("y") != pct(round(r["yieldPct"] * 10) / 10) + "%"
           or nums.get(i, {}).get("g") != pct(round(r["growthPct"] * 10) / 10) + "%"]
    check("카드 20종 수치가 JSON 값과 일치", not bad, str(bad[:5]))
    # 히어로 평균 = 프리셋 half(schd 40·voo 40·jepi 20) 비중 평균
    mix = 0.4 * by_id["schd"]["yieldPct"] + 0.4 * by_id["voo"]["yieldPct"] + 0.2 * by_id["jepi"]["yieldPct"]
    hero = page.inner_text(".etf-hero").replace("\n", " ")
    check("기본 조합 연 평균 배당률 = JSON 기준 %.2f%%" % mix, (pct(mix) + "%") in hero, hero[:120])
    # 기준일이 바뀌었으니 정렬도 새 값 기준
    page.click('#e-sort button[data-sort="yield"]')
    page.wait_for_timeout(200)
    first = page.locator("#e-catalog .etf-card").first.get_attribute("data-etf")
    top_y = max(by_id, key=lambda i: by_id[i]["yieldPct"])
    check("배당률 정렬 1위 = JSON 최고 배당 종목", first == top_y, f"{first} vs {top_y}")
    page.click('#e-sort button[data-sort="default"]')
    page.wait_for_timeout(150)
    page.click('#tab-etf [data-help="etf"]')
    page.wait_for_timeout(250)
    body = page.inner_text("#modal-body")
    want_help = f"{y}년 {int(m)}월 {int(d)}일 기준"
    check("? 도움말도 기준일을 따라감", want_help in body, body[-160:])
    page.click('#modal [data-close="1"]')
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    check("가로 오버플로 없음", overflow <= 0, f"overflow={overflow}")
    check("페이지 에러 0건 (원격 성공)", not errors, str(errors[:3]))
    ctx.close()

    print("\n── 4) 연결 실패 → 조용한 폴백 ─────────────────")
    ctx, page, errors = open_page(browser, ctx_hook=lambda c: c.route(REMOTE, abort))
    console = []
    page.on("console", lambda m: console.append(m.text) if m.type == "error" else None)
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_timeout(900)
    page.click('.seg-item[data-tab="etf"]')
    page.wait_for_timeout(250)
    st = info(page)
    nums = {c["id"]: c for c in card_nums(page)}
    check("연결 실패 → state=fallback", st["state"] == "fallback", str(st))
    check("내장 기본값 유지(SCHD 3.1%)", nums["schd"]["y"] == "3.1%", str(nums.get("schd")))
    check("기준 문구는 내장 기본값", "앱 내장 기본값" in note_text(page)["note"], note_text(page)["note"])
    check("페이지 에러 0건 (연결 실패)", not errors, str(errors[:3]))
    page.click('.seg-item[data-tab="free"]')
    page.wait_for_timeout(200)
    check("폴백 상태에서도 탭 전환 정상", page.locator("#tab-free").is_visible())
    ctx.close()

    print("\n── 5) 잘못된 JSON · 스키마 불일치 ─────────────")
    for label, body, want_state in (
        ("본문이 JSON이 아님", "<html>error</html>", "invalid"),
        ("schema 불일치", json.dumps({"schema": "retire-fit.etf/0", "basisDate": data["basisDate"],
                                      "etfs": data["etfs"]}), "invalid"),
        ("basisDate 없음", json.dumps({"schema": "retire-fit.etf/1", "etfs": data["etfs"]}), "invalid"),
        ("전 종목 범위 초과", json.dumps({"schema": "retire-fit.etf/1", "basisDate": data["basisDate"],
                                          "etfs": [{**r, "yieldPct": 999, "growthPct": 999} for r in data["etfs"]]}), "invalid"),
        ("유효 종목 7개뿐", json.dumps({"schema": "retire-fit.etf/1", "basisDate": data["basisDate"],
                                        "etfs": data["etfs"][:7]}), "invalid"),
    ):
        ctx, page, errors = open_page(browser, ctx_hook=lambda c, b=body: c.route(REMOTE, fulfil(b)))
        page.goto(BASE + "/index.html", wait_until="load")
        page.wait_for_timeout(800)
        st = info(page)
        nums = {c["id"]: c for c in card_nums(page)}
        check(f"{label} → {want_state} · 내장 기본값 유지",
              st["state"] == want_state and nums["schd"]["y"] == "3.1%", f"{st} / {nums.get('schd')}")
        check(f"{label} → 페이지 에러 없음", not errors, str(errors[:3]))
        ctx.close()

    print("\n── 6) 일부만 유효하면 유효한 종목만 반영 ──────")
    mixed = []
    for i, r in enumerate(data["etfs"]):
        mixed.append({**r, "yieldPct": 999} if i % 2 else r)   # 10종은 범위 초과
    mixed_body = json.dumps({"schema": "retire-fit.etf/1", "basisDate": data["basisDate"], "etfs": mixed})
    ctx, page, errors = open_page(browser, ctx_hook=lambda c: c.route(REMOTE, fulfil(mixed_body)))
    page.goto(BASE + "/index.html", wait_until="load")
    try:
        page.wait_for_function("() => window.__ETF_DATA__.info().state === 'remote'", timeout=6000)
    except Exception:  # noqa: BLE001
        pass
    st = info(page)
    page.wait_for_timeout(200)
    nums = {c["id"]: c for c in card_nums(page)}
    kept = data["etfs"][1]          # i=1 은 범위 초과 → 기본값 유지
    applied_first = data["etfs"][0]
    check("유효 10종만 반영(applied=10)", st["state"] == "remote" and st["applied"] == 10, str(st))
    check("유효 종목은 새 값", nums[applied_first["id"]]["y"] == pct(applied_first["yieldPct"]) + "%", str(nums.get(applied_first["id"])))
    check("범위 초과 종목은 내장 기본값 유지", nums[kept["id"]]["y"] == "2.9%", str(nums.get(kept["id"])))
    check("페이지 에러 0건 (부분 반영)", not errors, str(errors[:3]))
    ctx.close()

    print("\n── 7) 4초 타임아웃 → 폴백 유지 ────────────────")
    ctx, page, errors = open_page(browser, ctx_hook=lambda c: c.route(REMOTE, hang))
    page.goto(BASE + "/index.html", wait_until="load")
    page.wait_for_function("() => window.__ETF_DATA__.info().state !== 'loading'", timeout=8000)
    st = info(page)
    check("타임아웃 → timeout · 내장 기본값", st["state"] == "timeout", str(st))
    check("타임아웃 뒤에도 화면 정상", page.locator("#tab-free").is_visible() and page.locator(".brand").is_visible())
    check("페이지 에러 0건 (타임아웃)", not errors, str(errors[:3]))
    ctx.close()


def main():
    data = static_checks()
    if data is None:
        print("\nFAIL — data/etf.json 이 없어 브라우저 검증을 건너뜁니다")
        sys.exit(1)
    httpd = serve()
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
            browser_cases(browser, data)
            browser.close()
    finally:
        httpd.shutdown()

    print(f"\n결과: PASS {len(PASS)} · FAIL {len(FAIL)}")
    if FAIL:
        print("FAILED: " + ", ".join(FAIL))
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
