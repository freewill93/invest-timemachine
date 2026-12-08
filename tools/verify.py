#!/usr/bin/env python3
"""투자 타임머신 프로토타입 실브라우저 검증 (390x844, Chromium headless)

- 로컬 http 서버로 실제 서빙
- 콘솔 에러 / 페이지 에러 수집
- 3모드 전 화면 클릭 조작 + 스크린샷
- 가로 오버플로(레이아웃 깨짐) 검사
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

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]          # projects/invest-timemachine
SHOT = ROOT / "screenshots"
SHOT.mkdir(exist_ok=True)
PORT = 8124

problems = []
shots = []


def note(msg):
    print(msg, flush=True)


def fail(msg):
    problems.append(msg)
    print("  ✗ " + msg, flush=True)


def ok(msg):
    print("  ✓ " + msg, flush=True)


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Handler, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def shot(page, name, full=False):
    p = SHOT / name
    page.screenshot(path=str(p), full_page=full)
    shots.append(str(p))
    note("  📸 " + name + (" (full)" if full else ""))


def overflow(page, label):
    """뷰포트를 넘는 요소가 있는지 검사"""
    res = page.evaluate(
        """() => {
            const w = window.innerWidth;
            const bad = [];
            document.querySelectorAll('body *').forEach(el => {
                const r = el.getBoundingClientRect();
                if (r.width === 0 && r.height === 0) return;
                if (r.right > w + 1.5 || r.left < -1.5) {
                    bad.push(el.tagName + '.' + (el.className||'') + ' right=' + Math.round(r.right) + ' left=' + Math.round(r.left));
                }
            });
            return { scrollW: document.documentElement.scrollWidth, innerW: w, bad: bad.slice(0, 6) };
        }"""
    )
    if res["scrollW"] > res["innerW"] + 1:
        fail(label + ": 가로 스크롤 발생 scrollWidth=" + str(res["scrollW"]))
    elif res["bad"]:
        fail(label + ": 뷰포트 밖 요소 " + json.dumps(res["bad"], ensure_ascii=False))
    else:
        ok(label + ": 레이아웃 오버플로 없음 (390px)")


def html_snapshot_ok(page, label, must_have):
    body = page.inner_text("body")
    missing = [t for t in must_have if t not in body]
    if missing:
        fail(label + ": 문구 누락 " + str(missing))
    else:
        ok(label + ": 필수 문구 확인")


def main():
    httpd = serve()
    console_errors = []
    page_errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--disable-dev-shm-usage"])
        ctx = browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=2,
            is_mobile=True,
            has_touch=True,
            locale="ko-KR",
            user_agent="Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0 Mobile Safari/537.36",
        )
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.type + ": " + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        note("\n=== 0. 로드 ===")
        page.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
        page.wait_for_timeout(400)
        title = page.title()
        ok("title = " + title)
        overflow(page, "첫 화면")
        html_snapshot_ok(page, "첫 화면", ["투자 타임머신", "폭락장 생존", "소비 vs 주식", "월급 적립식", "1,000만원"])
        n_sc = page.locator("[data-scenario]").count()
        ok(f"시나리오 카드 {n_sc}개") if n_sc == 3 else fail(f"시나리오 카드 3개여야 하는데 {n_sc}")
        shot(page, "01-mode1-scenarios.png")

        note("\n=== 1. 모드1 · 2020 코로나 완주(전부 버티기) ===")
        page.click('[data-scenario="covid"]')
        page.wait_for_timeout(350)
        html_snapshot_ok(page, "턴1", ["2020.02.24", "주말 사이 확진자가", "버티기", "물타기", "전량 손절", "멘탈 게이지"])
        v = page.inner_text("#m1-turn-idx")
        ok("턴 표시 = " + v) if v.startswith("1 /") else fail("턴 표시 이상: " + v)
        asset1 = page.inner_text("#m1-asset")
        ok("현재 자산 = " + asset1 + " / 수익률 " + page.inner_text("#m1-return"))
        shot(page, "02-mode1-turn1.png")

        for turn in range(6):
            page.click('[data-act="hold"]')
            page.wait_for_selector("[data-next]")
            page.wait_for_timeout(250)
            if turn == 0:
                overflow(page, "턴1 피드백")
                shot(page, "03-mode1-feedback.png")
            mental = page.inner_text("#m1-mental-num")
            page.click("[data-next]")
            page.wait_for_timeout(220)
            note(f"  turn {turn+1}: 멘탈 {mental} / 자산 {page.inner_text('#m1-asset') if turn < 5 else '-'}")

        page.wait_for_timeout(400)
        body = page.inner_text("body")
        if "등급" in body and "그 후 실제로는" in body:
            ok("결과 화면 진입 (등급/에필로그 표시)")
        else:
            fail("결과 화면 미표시")
        ok("결과 자산 = " + page.inner_text(".grade-asset"))
        overflow(page, "결과 화면")
        shot(page, "04-mode1-result.png")
        shot(page, "04b-mode1-result-full.png", full=True)

        note("\n=== 2. 모드1 · 물타기 3회 소진 + 손절→광고→무르기 ===")
        page.click('[data-act="retry"]')
        page.wait_for_timeout(300)
        for i in range(3):
            page.click('[data-act="add"]')
            page.wait_for_selector("[data-next]")
            page.wait_for_timeout(150)
            if i == 0:
                ok("물타기 후 투입 = " + page.inner_text("#m1-invested"))
            page.click("[data-next]")
            page.wait_for_timeout(200)
        add_btn = page.locator('[data-act="add"]')
        if add_btn.is_disabled():
            ok("물타기 3회 소진 → 버튼 비활성")
        else:
            fail("물타기 3회 후에도 버튼 활성")
        shot(page, "05-mode1-dilute-limit.png")

        page.click('[data-act="cut"]')
        page.wait_for_selector("[data-ad]")
        ok("손절 후 보상형 광고 버튼 노출")
        page.click("[data-ad]")
        page.wait_for_timeout(400)
        overflow(page, "광고 모달")
        shot(page, "06-mode1-ad-modal.png")
        ok("모달 문구 = " + page.inner_text(".modal-card h3"))
        page.click("#ad-play")
        page.wait_for_timeout(1200)
        ok("카운트다운 = " + page.inner_text("#ad-play"))
        page.wait_for_timeout(2400)
        ok("보상 버튼 = " + page.inner_text("#ad-play"))
        page.click("#ad-play")
        page.wait_for_timeout(500)
        restored = page.inner_text("#m1-invested")
        ok("손절 무르기 후 투입 = " + restored)
        shot(page, "07-mode1-ad-restored.png")
        page.click("[data-next]")
        page.wait_for_timeout(250)
        ok("무른 뒤 다음 턴 정상 진행 = " + page.inner_text("#m1-turn-idx"))

        note("\n=== 3. 모드1 · 멘탈 붕괴 경로 (2022 전부 버티기) ===")
        page.click('[data-act="back"]')
        page.wait_for_timeout(250)
        page.click('[data-scenario="rate2022"]')
        page.wait_for_timeout(300)
        for turn in range(5):
            page.click('[data-act="hold"]')
            page.wait_for_selector("[data-next]")
            page.wait_for_timeout(200)
            mental = page.inner_text("#m1-mental-num")
            page.click("[data-next]")
            page.wait_for_timeout(200)
            note(f"  2022 turn {turn+1}: 멘탈 {mental}")
            if int(mental) <= 0:
                break
        page.wait_for_timeout(400)
        body = page.inner_text("body")
        if "멘탈 붕괴" in body:
            ok("멘탈 0 → 강제 매도 & 등급 F 확인")
        else:
            fail("멘탈 붕괴 경로 미동작 (멘탈 " + mental + ")")
        shot(page, "08-mode1-collapse.png")

        note("\n=== 4. 모드1 · 2024 블랙먼데이 (손절 후 관망) ===")
        page.click('[data-act="menu"]')
        page.wait_for_timeout(250)
        page.click('[data-scenario="black2024"]')
        page.wait_for_timeout(300)
        page.click('[data-act="cut"]')
        page.wait_for_selector("[data-next]")
        page.click("[data-next]")
        page.wait_for_timeout(300)
        body = page.inner_text("body")
        if "관망하기" in body:
            ok("매도 후 선택지 = 관망하기")
        else:
            fail("매도 후 관망 선택지 없음")
        for _ in range(4):
            page.click('[data-act="watch"]')
            page.wait_for_selector("[data-next]")
            page.click("[data-next]")
            page.wait_for_timeout(220)
        page.wait_for_timeout(300)
        body = page.inner_text("body")
        if "등급" in body and "그 후 실제로는" in body:
            ok("2024 시나리오 결과 진입")
        else:
            fail("2024 시나리오 결과 미표시")
        shot(page, "09-mode1-black2024-result.png")

        note("\n=== 5. 모드2 · 4항목 × 4기간 ===")
        page.evaluate("document.querySelector('.seg-item[data-mode=\"2\"]').click()")
        page.wait_for_timeout(300)
        overflow(page, "모드2 첫 화면")
        html_snapshot_ok(page, "모드2", ["그 돈, 주식이었다면?", "재미용 시뮬레이션이며 투자 권유가 아닙니다", "2026.12.08 현재가", "Google Finance"])
        results2 = {}
        seen_basis = set()
        for item in ["coffee", "iphone", "ott", "chicken"]:
            page.click(f'[data-item="{item}"]')
            page.wait_for_timeout(150)
            for yrs in ["1", "3", "5", "10"]:
                page.click(f'#m2-years button[data-years="{yrs}"]')
                page.wait_for_timeout(160)
                big = page.inner_text("#m2-result .result-big")
                ret = page.inner_text("#m2-result .result-ret")
                inv = page.locator(".result-grid b").nth(0).inner_text()
                basis = page.inner_text("#m2-result .result-basis")
                results2[f"{item}/{yrs}y"] = (inv, big, ret)
                expected = f"{2026 - int(yrs)}.12 ~ 2026.12 기준 · Google Finance (2026.12.08 현재가)"
                if basis.strip() != expected:
                    fail(f"모드2 {item}/{yrs}년 기준 표기 불일치: {basis!r}")
                seen_basis.add(basis.strip())
                note(f"  {item:8s} {yrs:>2s}년: 납입 {inv:>8s} → {big:>8s} ({ret})")
        if len(seen_basis) == 4:
            ok("모드2 기준 기간·출처 표기 4종 확인")
        page.click('[data-item="coffee"]')
        page.click('#m2-years button[data-years="3"]')
        page.wait_for_timeout(250)
        overflow(page, "모드2 결과")
        shot(page, "10-mode2-coffee-3y.png")
        shot(page, "10b-mode2-coffee-3y-full.png", full=True)
        page.click('#m2-years button[data-years="10"]')
        page.wait_for_timeout(250)
        shot(page, "10c-mode2-coffee-10y.png")
        page.click('#m2-years button[data-years="3"]')
        page.wait_for_timeout(200)

        page.click('[data-share]')
        page.wait_for_timeout(350)
        ok("공유 모달: " + page.inner_text(".share-card .s-title"))
        shot(page, "11-mode2-share.png")
        page.click(".modal-card [data-close]")
        page.wait_for_timeout(250)

        note("\n=== 6. 모드3 · 3금액 × 3기간 ===")
        page.evaluate("document.querySelector('.seg-item[data-mode=\"3\"]').click()")
        page.wait_for_timeout(300)
        overflow(page, "모드3 첫 화면")
        html_snapshot_ok(page, "모드3", ["매달 모으면 얼마가 될까?", "예적금", "S&P 500", "나스닥 100", "삼성전자"])
        seen3 = set()
        for amt in ["300000", "500000", "1000000"]:
            page.click(f'#m3-amount button[data-amount="{amt}"]')
            for yrs in ["3", "5", "10"]:
                page.click(f'#m3-years button[data-years="{yrs}"]')
                page.wait_for_timeout(160)
                big = page.inner_text("#m3-result .result-big")
                rows = page.locator("table.cmp tbody tr").count()
                basis = page.inner_text("#m3-result .result-basis")
                if rows != 4:
                    fail(f"모드3 표 행 수 {rows} (4 기대)")
                expected = f"{2026 - int(yrs)}.12 ~ 2026.12 기준 · Google Finance (2026.12.08 현재가)"
                if basis.strip() != expected:
                    fail(f"모드3 {yrs}년 기준 표기 불일치: {basis!r}")
                seen3.add(basis.strip())
                note(f"  {int(amt)//10000:3d}만원 {yrs:>2s}년: 최고 {big:>8s} · 표 {rows}행")
        if len(seen3) == 3:
            ok("모드3 기준 기간·출처 표기 3종 확인")
        page.click('#m3-amount button[data-amount="500000"]')
        page.click('#m3-years button[data-years="10"]')
        page.wait_for_timeout(400)
        # 막대와 표의 평가액 일치 검사
        bars = page.locator(".bar-val").all_inner_texts()
        cells = page.locator("table.cmp tbody tr td:nth-child(3)").all_inner_texts()
        if bars == cells:
            ok("막대 값 = 표 값 일치 " + str(bars))
        else:
            fail("막대/표 불일치 " + str(bars) + " vs " + str(cells))
        overflow(page, "모드3 결과")
        shot(page, "12-mode3-500k-10y.png")
        shot(page, "12b-mode3-500k-10y-full.png", full=True)

        note("\n=== 7. 콘솔/페이지 에러 ===")
        if page_errors:
            for e in page_errors:
                fail("pageerror: " + e)
        else:
            ok("페이지 에러 0건")
        if console_errors:
            for e in console_errors:
                fail("console: " + e)
        else:
            ok("콘솔 에러 0건")

        browser.close()

    httpd.shutdown()

    note("\n=== 스크린샷 ===")
    for s in shots:
        note("  " + s)

    note("\n=== 결과 ===")
    if problems:
        note(f"FAIL {len(problems)}건")
        for p_ in problems:
            note("  - " + p_)
        sys.exit(1)
    note("ALL PASS")


if __name__ == "__main__":
    main()
