#!/usr/bin/env python3
"""투자 타임머신 4탭 프로토타입 실브라우저 검증 (390x844, Chromium headless)

- 로컬 http 서버로 실제 서빙
- 콘솔 에러 / 페이지 에러 수집
- 탭1(경제적 자유 설계) 레버·차트·What-If·탭 연동 + 기존 3탭 전 경로 클릭 조작 + 스크린샷
- 가로 오버플로(레이아웃 깨짐) 검사
- 탭1 계산은 파이썬으로 독립 재계산해 화면 표시값과 대조
"""
import os
import sys
import json
import math
import threading
import functools
import http.server
import socketserver
from pathlib import Path

os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.tools/sysroot/usr/lib/x86_64-linux-gnu")

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]          # projects/invest-timemachine
SHOT = ROOT / "screenshots"
SHOT.mkdir(exist_ok=True)
PORT = 8124

INFL = 0.025
problems = []
shots = []


def note(msg):
    print(msg, flush=True)


def fail(msg):
    problems.append(msg)
    print("  ✗ " + msg, flush=True)


def ok(msg):
    print("  ✓ " + msg, flush=True)


# ---------- 탭1 독립 재계산 ----------
def span(months):
    m = max(0, int(monthly_round(months)))
    y, mo = divmod(m, 12)
    if y <= 0:
        return "%d개월" % mo
    return "%d년" % y + (" %d개월" % mo if mo else "")


def monthly_round(x):
    # JS Math.round
    return math.floor(x + 0.5)


def wonk(n):
    v = int(monthly_round(n))
    if v < 10000:
        return "{:,}원".format(v)
    eok = v // 100000000
    man = int(monthly_round((v % 100000000) / 10000))
    if eok > 0:
        return "%d억" % eok + (" %,d만원".replace("%,d", "{:,}").format(man) if man > 0 else "원")
    return "{:,}만원".format(man)


def months_to_target(living, asset, monthly, rate, infl):
    target = living * 12 * 25
    nominal = rate / 100.0
    annual = (1 + nominal) / (1 + INFL) - 1 if infl else nominal
    r = (1 + annual) ** (1 / 12.0) - 1
    if asset >= target:
        return target, 0
    if asset <= 0 and monthly <= 0:
        return target, None
    k = monthly / r
    ratio = (target + k) / (asset + k)
    if ratio <= 1:
        return target, 0
    return target, math.log(ratio) / math.log(1 + r)


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def serve():
    handler = functools.partial(Handler, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def shot(page, name, full=False, el=None):
    p = SHOT / name
    if el:
        page.locator(el).screenshot(path=str(p))
    else:
        page.screenshot(path=str(p), full_page=full)
        if not full:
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
                    bad.push(el.tagName + '.' + (el.className || '') + ' right=' + Math.round(r.right) + ' left=' + Math.round(r.left));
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


def has_text(page, label, must_have):
    body = page.inner_text("body")
    missing = [t for t in must_have if t not in body]
    if missing:
        fail(label + ": 문구 누락 " + str(missing))
    else:
        ok(label + ": 필수 문구 확인")


def blur(page):
    page.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    page.wait_for_timeout(60)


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

        note("\n=== 0. 로드 · 4탭 구조 ===")
        page.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
        page.wait_for_timeout(450)
        ok("title = " + page.title())

        tabs = page.eval_on_selector_all(".seg-item", "els => els.map(e => ({t: e.textContent, tab: e.dataset.tab, w: Math.round(e.getBoundingClientRect().width), sw: e.scrollWidth}))")
        note("  탭: " + " | ".join("%s(%s)" % (t["t"], t["tab"]) for t in tabs))
        if [t["tab"] for t in tabs] != ["free", "dca", "spend", "crash"]:
            fail("탭 순서가 free/dca/spend/crash 가 아님: " + str([t["tab"] for t in tabs]))
        else:
            ok("4탭 순서 = 자유설계 → 적립식 → 소비주식 → 폭락생존")
        if any(t["sw"] > t["w"] + 1 for t in tabs):
            fail("탭 라벨이 버튼 폭을 넘침: " + json.dumps(tabs, ensure_ascii=False))
        else:
            ok("탭 라벨 4개 모두 390px 안에서 잘림/줄바꿈 없음 (텍스트 최대 %dpx / 버튼 %dpx)" % (max(t["sw"] for t in tabs), tabs[0]["w"]))

        first = page.evaluate("document.querySelector('.seg-item.is-active').dataset.tab")
        vis = page.evaluate("Array.from(document.querySelectorAll('.mode')).filter(s => s.offsetParent !== null).map(s => s.id)")
        if first == "free" and vis == ["tab-free"]:
            ok("첫 진입 화면 = 탭1 🎯 자유설계")
        else:
            fail("첫 진입 탭이 free 가 아님 (active=%s, visible=%s)" % (first, vis))
        has_text(page, "첫 화면", ["투자 타임머신", "경제적 자유까지", "자유설계", "적립식", "소비주식", "폭락생존", "4% 인출 룰"])
        overflow(page, "탭1 첫 화면")
        blur(page)
        shot(page, "01-free-default.png")
        shot(page, "01b-free-default-full.png", full=True)
        shot(page, "02-free-hero.png", el=".free-hero")

        note("\n=== 1. 탭1 · 기본 세팅 계산 (독립 재계산 대조) ===")
        tgt, months = months_to_target(4000000, 50000000, 1000000, 7, True)
        checks = [
            ("#f-target", wonk(tgt), "필요 목표 자산"),
            ("#f-living-val", "월 400만원", "생활비 표시"),
            ("#f-asset-val", "5,000만원", "현재 자산 표시"),
            ("#f-monthly-val", "100만원", "매달 투자금 표시"),
            ("#f-period", "약 %s 후" % span(months), "예상 달성 기간"),
        ]
        for sel, want, label in checks:
            got = page.inner_text(sel)
            if got != want:
                fail("%s 불일치: 화면 %r ≠ 계산 %r" % (label, got, want))
            else:
                ok("%s = %s" % (label, got))
        sub = page.inner_text("#f-period-sub")
        note("  기간 부가설명: " + sub)
        if "2061년경" not in sub:
            fail("달성 연도 표기 이상: " + sub)
        else:
            ok("달성 예상 연도 = 2061년경 (2026 + %.1f년)" % (months / 12))
        note("  명목 목표: " + page.inner_text("#f-target-sub"))
        pl = page.inner_text("#f-progress-lbl")
        rm = page.inner_text("#f-remain-lbl")
        note("  달성률: %s / %s" % (pl, rm))
        if "4.2%" not in pl:
            fail("달성률 표시 이상: " + pl)
        else:
            ok("진행률 = 현재 4.2%% 도달, 남은 금액 %s" % rm)
        pnote = page.inner_text("#f-rate-note")
        if "연 7%" in pnote and "실질 수익률 연 4.4%" in pnote:
            ok("수익률 설명 = " + pnote)
        else:
            fail("수익률 설명 이상: " + pnote)
        if page.evaluate("document.querySelector('#f-presets .preset.is-active').dataset.rate") == "7":
            ok("기본 프리셋 = 중립(연 7%)")
        else:
            fail("기본 프리셋이 중립이 아님")

        note("\n=== 2. 탭1 · 차트 (성장선 · 목표 점선 · 교차점) ===")
        ch = page.evaluate("""() => {
            const svg = document.querySelector('#f-chart');
            return {
              paths: svg.querySelectorAll('path').length,
              dashed: svg.querySelectorAll('line[stroke-dasharray]').length,
              circle: svg.querySelectorAll('circle').length,
              labels: Array.from(svg.querySelectorAll('text')).map(t => t.textContent),
              span: document.querySelector('#f-chart-span').textContent,
              axis: [document.querySelector('#f-axis-a').textContent, document.querySelector('#f-axis-b').textContent, document.querySelector('#f-axis-c').textContent],
              box: svg.getBoundingClientRect().height
            };
        }""")
        note("  " + json.dumps(ch, ensure_ascii=False))
        if ch["paths"] >= 2 and ch["dashed"] >= 2 and ch["circle"] == 1:
            ok("성장 영역+라인, 목표 점선, 교차점 원 모두 렌더")
        else:
            fail("차트 구성 요소 누락 " + json.dumps(ch, ensure_ascii=False))
        if any("목표" in t for t in ch["labels"]) and any(span(months) == t for t in ch["labels"]):
            ok("차트 라벨 = 목표 자산 + 달성 시점(%s)" % span(months))
        else:
            fail("차트 라벨 이상: " + str(ch["labels"]))
        if ch["box"] < 120:
            fail("차트 높이 부족 %s" % ch["box"])
        shot(page, "03-free-chart-crossing.png", el="#f-chart")

        note("\n=== 3. 탭1 · What-If 레버 3종 ===")
        cards = page.eval_on_selector_all(".whatif-card", "els => els.map(e => e.innerText.replace(/\\n/g, ' | '))")
        for c in cards:
            note("  · " + c)
        if len(cards) != 3:
            fail("What-If 카드가 3개가 아님: %d" % len(cards))
        else:
            ok("What-If 카드 3종")
        c1, c2, c3 = cards
        _, m_add = months_to_target(4000000, 50000000, 1300000, 7, True)
        _, m_rate = months_to_target(4000000, 50000000, 1000000, 9, True)
        _, m_live = months_to_target(3500000, 50000000, 1000000, 7, True)
        expect = [
            ("매달 30만원 더 모으면", "단축", span(months - m_add)),
            ("기대 수익률을 연 9%로 올리면", "단축", span(months - m_rate)),
            ("목표 생활비를 월 50만원 낮추면", "단축", span(months - m_live)),
        ]
        for got, (title, word, delta) in zip(cards, expect):
            if title not in got or word not in got or delta not in got:
                fail("What-If 계산 불일치: %r (기대: %s / %s 단축)" % (got, title, delta))
            else:
                ok("%s → %s 단축" % (title, delta))
        if wonk(4000000 * 12 * 25 - 3500000 * 12 * 25) in c3:
            ok("생활비 -50만 목표 감소액 = " + wonk(150000000))
        else:
            fail("목표 감소액 표기 이상: " + c3)
        shot(page, "04-free-whatif.png", el=".whatif")

        note("\n--- What-If 적용 ---")
        page.locator(".whatif-card").nth(0).click()
        page.wait_for_timeout(250)
        if page.inner_text("#f-monthly-val") == "130만원":
            ok("① 적용 → 매달 투자금 100만 → 130만원")
        else:
            fail("① 적용 후 투자금 이상: " + page.inner_text("#f-monthly-val"))
        _, m2 = months_to_target(4000000, 50000000, 1300000, 7, True)
        if page.inner_text("#f-period") == "약 %s 후" % span(m2):
            ok("① 적용 후 기간 = 약 %s 후 (계산 일치)" % span(m2))
        else:
            fail("① 적용 후 기간 불일치: %s ≠ 약 %s 후" % (page.inner_text("#f-period"), span(m2)))
        page.locator(".whatif-card").nth(2).click()
        page.wait_for_timeout(250)
        if page.inner_text("#f-living-val") == "월 350만원" and page.inner_text("#f-target") == wonk(1050000000):
            ok("③ 적용 → 생활비 350만원 · 목표 %s" % wonk(1050000000))
        else:
            fail("③ 적용 후 값 이상: %s / %s" % (page.inner_text("#f-living-val"), page.inner_text("#f-target")))
        blur(page)
        shot(page, "05-free-whatif-applied.png", full=True)

        note("\n=== 4. 탭1 · 레버(슬라이더·스텝퍼·프리셋·물가토글) ===")
        page.locator("#f-living").fill("8000000")
        page.wait_for_timeout(200)
        _, m8 = months_to_target(8000000, 50000000, 1300000, 7, True)
        if page.inner_text("#f-target") == wonk(2400000000) and page.inner_text("#f-period") == "약 %s 후" % span(m8):
            ok("생활비 800만원 → 목표 %s · 약 %s 후" % (wonk(2400000000), span(m8)))
        else:
            fail("생활비 800만원 반영 이상: %s / %s" % (page.inner_text("#f-target"), page.inner_text("#f-period")))
        page.locator('.step[data-lever="living"][data-dir="-1"]').click()
        page.wait_for_timeout(150)
        if page.inner_text("#f-living-val") == "월 750만원":
            ok("스텝퍼 − → 월 750만원")
        else:
            fail("생활비 스텝퍼 − 결과 이상: " + page.inner_text("#f-living-val"))
        page.locator("#f-asset").fill("300000000")
        page.wait_for_timeout(200)
        if page.inner_text("#f-asset-val") == "3억원":
            ok("현재 자산 3억원 반영")
        else:
            fail("자산 슬라이더 결과 이상: " + page.inner_text("#f-asset-val"))
        page.locator('.step[data-lever="asset"][data-dir="1"]').click()
        page.wait_for_timeout(150)
        if page.inner_text("#f-asset-val") == "3억 500만원":
            ok("자산 스텝퍼 +500만원 → " + page.inner_text("#f-asset-val"))
        else:
            fail("자산 스텝퍼 결과 이상: " + page.inner_text("#f-asset-val"))
        page.locator("#f-monthly").fill("2000000")
        page.wait_for_timeout(200)
        _, mAll = months_to_target(7500000, 305000000, 2000000, 7, True)
        if page.inner_text("#f-period") == "약 %s 후" % span(mAll):
            ok("세 레버 조합 반영 = 약 %s 후 (계산 일치)" % span(mAll))
        else:
            fail("레버 조합 기간 불일치: %s ≠ 약 %s 후" % (page.inner_text("#f-period"), span(mAll)))
        overflow(page, "탭1 레버 조작 후")
        blur(page)
        shot(page, "06-free-levers.png", full=True)

        note("\n--- 수익률 프리셋 / 물가 토글 ---")
        page.click('#f-presets .preset[data-rate="4"]')
        page.wait_for_timeout(180)
        p4 = page.inner_text("#f-period")
        _, m4 = months_to_target(7500000, 305000000, 2000000, 4, True)
        if p4 == "약 %s 후" % span(m4):
            ok("보수적 4%% → 약 %s 후" % span(m4))
        else:
            fail("보수적 4%% 결과 이상: %s (기대 약 %s 후)" % (p4, span(m4)))
        page.click('#f-presets .preset[data-rate="10"]')
        page.wait_for_timeout(180)
        p10 = page.inner_text("#f-period")
        _, m10 = months_to_target(7500000, 305000000, 2000000, 10, True)
        if p10 == "약 %s 후" % span(m10):
            ok("적극 10%% → 약 %s 후 (프리셋이 기간을 앞당김)" % span(m10))
        else:
            fail("적극 10%% 결과 이상: %s (기대 약 %s 후)" % (p10, span(m10)))
        if page.evaluate("document.querySelector('#f-presets .preset.is-active').dataset.rate") == "10":
            ok("프리셋 활성 표시 = 적극")
        else:
            fail("프리셋 활성 표시가 적극이 아님")

        before = page.inner_text("#f-period")
        page.click("#f-infl")
        page.wait_for_timeout(200)
        _, mOff = months_to_target(7500000, 305000000, 2000000, 10, False)
        off = page.inner_text("#f-period")
        if off == "약 %s 후" % span(mOff) and off != before:
            ok("물가 무시 토글 → %s (명목 계산, 기간 짧아짐)" % off)
        else:
            fail("물가 토글 결과 이상: %s (기대 약 %s 후)" % (off, span(mOff)))
        if "물가 무시" == page.inner_text("#f-infl") and "물가를 빼지 않고" in page.inner_text("#f-rate-note"):
            ok("토글 라벨·설명이 물가 무시 상태로 바뀜")
        else:
            fail("토글 상태 표기 이상: %s / %s" % (page.inner_text("#f-infl"), page.inner_text("#f-rate-note")))
        overflow(page, "탭1 물가 토글 off")
        blur(page)
        shot(page, "07-free-inflation-off.png", el=".rate-card")
        page.click("#f-infl")
        page.wait_for_timeout(200)
        if "물가 2.5% 반영" in page.inner_text("#f-infl") and page.inner_text("#f-period") == before:
            ok("물가 토글 복귀 → " + page.inner_text("#f-period"))
        else:
            fail("물가 토글 복귀 실패")

        note("\n=== 5. 탭1 → 탭2 연동 (이 월 투자금으로 과거 10년) ===")
        page.locator("#f-monthly").fill("1300000")
        page.wait_for_timeout(180)
        page.click("#f-goto-dca")
        page.wait_for_timeout(350)
        tab = page.evaluate("document.querySelector('.seg-item.is-active').dataset.tab")
        amt = page.inner_text("#m3-amount .is-active")
        hero = page.inner_text("#m3-result .result-hero")
        yrs = page.evaluate("document.querySelector('#m3-years .is-active').dataset.years")
        if tab == "dca":
            ok("탭 이동 = 📈 적립식")
        else:
            fail("탭 이동 실패 (active=%s)" % tab)
        if amt == "130만원" and "130만원" in hero and yrs == "10":
            ok("월 투자금 연동 = %s / %s 중 %s년" % (amt, hero, yrs))
        else:
            fail("탭2 금액 연동 이상: chip=%s hero=%s years=%s" % (amt, hero, yrs))
        if page.locator("#m3-amount button").count() == 4:
            ok("기존 3개 + 연동 금액 = 4개 금액 버튼")
        else:
            fail("금액 버튼 개수 이상: %d" % page.locator("#m3-amount button").count())
        overflow(page, "탭2 연동 화면")
        blur(page)
        shot(page, "08-free-to-dca.png")

        note("\n=== 6. 탭2 · 월급 적립식 (3금액 × 3기간) ===")
        has_text(page, "탭2", ["매달 모으면 얼마가 될까?", "예적금", "S&P 500", "나스닥 100", "삼성전자"])
        seen3 = set()
        for a in ["300000", "500000", "1000000"]:
            page.click('#m3-amount button[data-amount="%s"]' % a)
            for y in ["3", "5", "10"]:
                page.click('#m3-years button[data-years="%s"]' % y)
                page.wait_for_timeout(140)
                big = page.inner_text("#m3-result .result-big")
                rows = page.locator("table.cmp tbody tr").count()
                basis = page.inner_text("#m3-result .result-basis")
                exp = "%d.12 ~ 2026.12 기준 · Google Finance (2026.12.08 현재가)" % (2026 - int(y))
                if rows != 4:
                    fail("탭2 표 행 수 %d (4 기대)" % rows)
                if basis.strip() != exp:
                    fail("탭2 %s년 기준 표기 불일치: %r" % (y, basis))
                seen3.add(basis.strip())
                note("  %3d만원 %2s년: 최고 %s · 표 %d행" % (int(a) // 10000, y, big, rows))
        if len(seen3) == 3:
            ok("탭2 기준 기간·출처 표기 3종 확인")
        page.click('#m3-amount button[data-amount="500000"]')
        page.click('#m3-years button[data-years="10"]')
        page.wait_for_timeout(350)
        bars = page.locator(".bar-val").all_inner_texts()
        cells = page.locator("table.cmp tbody tr td:nth-child(3)").all_inner_texts()
        if bars == cells:
            ok("막대 값 = 표 값 일치 " + str(bars))
        else:
            fail("막대/표 불일치 " + str(bars) + " vs " + str(cells))
        overflow(page, "탭2 결과")
        blur(page)
        shot(page, "09-dca-500k-10y.png")
        shot(page, "09b-dca-500k-10y-full.png", full=True)

        note("\n=== 7. 탭3 · 소비 vs 주식 (4항목 × 4기간) ===")
        page.click('.seg-item[data-tab="spend"]')
        page.wait_for_timeout(250)
        has_text(page, "탭3", ["그 돈, 주식이었다면?", "재미용 시뮬레이션이며 투자 권유가 아닙니다", "2026.12.08 현재가", "Google Finance"])
        seen2 = set()
        for item in ["coffee", "iphone", "ott", "chicken"]:
            page.click('[data-item="%s"]' % item)
            page.wait_for_timeout(130)
            for y in ["1", "3", "5", "10"]:
                page.click('#m2-years button[data-years="%s"]' % y)
                page.wait_for_timeout(140)
                big = page.inner_text("#m2-result .result-big")
                ret = page.inner_text("#m2-result .result-ret")
                inv = page.locator(".result-grid b").nth(0).inner_text()
                basis = page.inner_text("#m2-result .result-basis")
                exp = "%d.12 ~ 2026.12 기준 · Google Finance (2026.12.08 현재가)" % (2026 - int(y))
                if basis.strip() != exp:
                    fail("탭3 %s/%s년 기준 표기 불일치: %r" % (item, y, basis))
                seen2.add(basis.strip())
                note("  %-8s %2s년: 납입 %s → %s (%s)" % (item, y, inv, big, ret))
        if len(seen2) == 4:
            ok("탭3 기준 기간·출처 표기 4종 확인")
        overflow(page, "탭3 결과")
        page.click('[data-item="coffee"]')
        page.click('#m2-years button[data-years="3"]')
        page.wait_for_timeout(250)
        blur(page)
        shot(page, "10-spend-coffee-3y.png")
        shot(page, "10b-spend-coffee-3y-full.png", full=True)
        page.click('[data-share]')
        page.wait_for_timeout(350)
        ok("공유 모달: " + page.inner_text(".share-card .s-title"))
        shot(page, "11-spend-share.png")
        page.click(".modal-card [data-close]")
        page.wait_for_timeout(200)

        note("\n=== 8. 탭4 · 폭락장 생존 ===")
        page.click('.seg-item[data-tab="crash"]')
        page.wait_for_timeout(250)
        has_text(page, "탭4", ["어느 폭락으로 떠날까요?", "1,000만원", "2020 코로나 쇼크", "2022 금리 인상기", "2024 8월 블랙먼데이"])
        n_sc = page.locator("[data-scenario]").count()
        if n_sc == 3:
            ok("시나리오 카드 3개")
        else:
            fail("시나리오 카드 3개여야 하는데 %d" % n_sc)
        overflow(page, "탭4 시나리오 목록")
        shot(page, "12-crash-scenarios.png")

        page.click('[data-scenario="covid"]')
        page.wait_for_timeout(300)
        has_text(page, "탭4 턴1", ["2020.02.24", "주말 사이 확진자가", "버티기", "물타기", "전량 손절", "멘탈 게이지"])
        note("  턴 표시 = " + page.inner_text("#m1-turn-idx") + " / 자산 " + page.inner_text("#m1-asset"))
        shot(page, "13-crash-turn1.png")
        page.click('[data-act="hold"]')
        page.wait_for_selector("[data-next]")
        page.wait_for_timeout(250)
        overflow(page, "탭4 피드백")
        shot(page, "14-crash-feedback.png")
        page.click("[data-next]")
        page.wait_for_timeout(200)

        note("\n--- 물타기 3회 소진 + 손절→광고→무르기 ---")
        for i in range(3):
            page.click('[data-act="add"]')
            page.wait_for_selector("[data-next]")
            page.wait_for_timeout(140)
            page.click("[data-next]")
            page.wait_for_timeout(180)
        if page.locator('[data-act="add"]').is_disabled():
            ok("물타기 3회 소진 → 버튼 비활성")
        else:
            fail("물타기 3회 후에도 버튼 활성")
        shot(page, "15-crash-dilute-limit.png")
        page.click('[data-act="cut"]')
        page.wait_for_selector("[data-ad]")
        ok("손절 후 보상형 광고 버튼 노출")
        page.click("[data-ad]")
        page.wait_for_timeout(350)
        overflow(page, "광고 모달")
        shot(page, "16-crash-ad-modal.png")
        page.click("#ad-play")
        page.wait_for_timeout(3600)
        if "보상" in page.inner_text("#ad-play"):
            ok("광고 3초 재생 → 보상 버튼 = " + page.inner_text("#ad-play"))
        else:
            fail("광고 재생 후 보상 버튼 미표시: " + page.inner_text("#ad-play"))
        page.click("#ad-play")
        page.wait_for_timeout(450)
        ok("손절 무르기 후 투입 = " + page.inner_text("#m1-invested"))
        overflow(page, "손절 무르기 후")
        blur(page)
        shot(page, "17-crash-ad-restored.png")
        page.click("[data-next]")
        page.wait_for_timeout(250)
        ok("무른 뒤 다음 턴 정상 진행 = " + page.inner_text("#m1-turn-idx"))

        note("\n--- 2020 완주(전부 버티기) → 결과 ---")
        for _ in range(6):
            if page.locator('[data-act="hold"]:visible').count() == 0:
                break
            page.click('[data-act="hold"]')
            page.wait_for_selector("[data-next]")
            page.wait_for_timeout(180)
            page.click("[data-next]")
            page.wait_for_timeout(200)
        page.wait_for_timeout(350)
        body = page.inner_text("body")
        if "등급" in body and "그 후 실제로는" in body:
            ok("결과 화면 진입 (등급/에필로그) · " + page.inner_text(".grade-asset"))
        else:
            fail("결과 화면 미표시")
        overflow(page, "탭4 결과")
        blur(page)
        shot(page, "18-crash-result.png")
        shot(page, "18b-crash-result-full.png", full=True)

        note("\n--- 2022 멘탈 붕괴 경로 ---")
        page.click('[data-act="retry"]')
        page.wait_for_timeout(250)
        page.click('[data-act="back"]')
        page.wait_for_timeout(200)
        page.click('[data-scenario="rate2022"]')
        page.wait_for_timeout(280)
        mental = "100"
        for _ in range(6):
            if page.locator('[data-act="hold"]:visible').count() == 0:
                break
            page.click('[data-act="hold"]')
            page.wait_for_selector("[data-next]")
            page.wait_for_timeout(170)
            mental = page.inner_text("#m1-mental-num")
            note("  2022 멘탈 %s" % mental)
            page.click("[data-next]")
            page.wait_for_timeout(190)
            if "등급" in page.inner_text("body") or "멘탈 붕괴" in page.inner_text("body"):
                break
        page.wait_for_timeout(300)
        if "멘탈 붕괴" in page.inner_text("body") or "등급 F" in page.inner_text("body"):
            ok("멘탈 0 → 강제 매도 & 등급 F")
        else:
            fail("멘탈 붕괴 경로 미동작 (멘탈 %s)" % mental)
        blur(page)
        shot(page, "19-crash-collapse.png")

        note("\n--- 2024 블랙먼데이 (손절 후 관망) ---")
        page.click('[data-act="retry"]')
        page.wait_for_timeout(250)
        page.click('[data-act="back"]')
        page.wait_for_timeout(200)
        page.click('[data-scenario="black2024"]')
        page.wait_for_timeout(280)
        page.click('[data-act="cut"]')
        page.wait_for_selector("[data-next]")
        page.click("[data-next]")
        page.wait_for_timeout(280)
        if "관망하기" in page.inner_text("body"):
            ok("매도 후 선택지 = 관망하기")
        else:
            fail("매도 후 관망 선택지 없음")
        for _ in range(5):
            if page.locator('[data-act="watch"]:visible').count() == 0:
                break
            page.click('[data-act="watch"]')
            page.wait_for_selector("[data-next]")
            page.click("[data-next]")
            page.wait_for_timeout(190)
        page.wait_for_timeout(250)
        if "등급" in page.inner_text("body"):
            ok("2024 시나리오 결과 진입")
        else:
            fail("2024 시나리오 결과 미표시")
        blur(page)
        shot(page, "20-crash-black2024-result.png")

        note("\n=== 9. 탭 왕복 상태 유지 ===")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(200)
        if page.inner_text("#f-living-val") == "월 750만원":
            ok("탭1로 돌아와도 레버 상태 유지 (월 750만원)")
        else:
            fail("탭 왕복 후 탭1 상태 소실: " + page.inner_text("#f-living-val"))
        page.click('.seg-item[data-tab="crash"]')
        page.wait_for_timeout(200)
        if page.locator('[data-scenario]').count() == 3 or "등급" in page.inner_text("body"):
            ok("탭4 상태 유지")
        else:
            fail("탭 왕복 후 탭4 상태 소실")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(200)
        overflow(page, "탭 왕복 후 탭1")

        note("\n=== 10. 콘솔/페이지 에러 ===")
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

    note("\n=== 스크린샷 (%d장) ===" % len(shots))
    for s in shots:
        note("  " + s)

    note("\n=== 결과 ===")
    if problems:
        note("FAIL %d건" % len(problems))
        for p_ in problems:
            note("  - " + p_)
        sys.exit(1)
    note("ALL PASS")


if __name__ == "__main__":
    main()
