#!/usr/bin/env python3
"""투자 타임머신 4탭 프로토타입 실브라우저 검증 (390x844, Chromium headless)

- 로컬 http 서버로 실제 서빙
- 콘솔 에러 / 페이지 에러 수집
- 탭1: 연금(국민·개인)·주택연금 반영 목표 계산, 연금만으로 충족 엣지, What-If(4종) + 기존 3탭 전 경로 클릭 조작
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
def monthly_round(x):
    # JS Math.round
    return math.floor(x + 0.5)


def span(months):
    m = max(0, int(monthly_round(months)))
    y, mo = divmod(m, 12)
    if y <= 0:
        return "%d개월" % mo
    return "%d년" % y + (" %d개월" % mo if mo else "")


def wonk(n):
    v = int(monthly_round(n))
    if v < 10000:
        return "{:,}원".format(v)
    eok = v // 100000000
    man = int(monthly_round((v % 100000000) / 10000))
    if eok > 0:
        return "%d억" % eok + (" {:,}만원".format(man) if man > 0 else "원")
    return "{:,}만원".format(man)


def eokpct(v):
    return ("%.1f" % v).replace(".0", "")


def fparams(living, pension=0, housing=0, housing_on=False, rate=7, infl=True):
    """app.js fParams 와 같은 식 (연금 차감 후 목표)"""
    nominal = rate / 100.0
    annual = (1 + nominal) / (1 + INFL) - 1 if infl else nominal
    pen = pension + (housing if housing_on else 0)
    need = max(0, living - pen)
    return {
        "target": need * 12 * 25,
        "base": living * 12 * 25,
        "need": need,
        "pen": pen,
        "annual": annual,
        "r": (1 + annual) ** (1 / 12.0) - 1,
    }


def months_for(p, asset, monthly):
    """목표 도달 개월 수 (None = 60년 밖/도달 불가)"""
    target, r = p["target"], p["r"]
    if asset >= target:
        return 0.0
    if asset <= 0 and monthly <= 0:
        return None
    if r <= 0:
        return (target - asset) / monthly if monthly > 0 else None
    k = monthly / r
    ratio = (target + k) / (asset + k)
    if ratio <= 1:
        return 0.0
    return math.log(ratio) / math.log(1 + r)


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


def texts(page):
    return page.eval_on_selector_all(".whatif-card", "els => els.map(e => e.innerText.replace(/\\n/g, ' | '))")


def expect(page, sel, want, label):
    got = page.inner_text(sel)
    if got.strip() != want:
        fail("%s 불일치: 화면 %r ≠ 계산 %r" % (label, got.strip(), want))
        return False
    ok("%s = %s" % (label, want))
    return True


def housing_on(page):
    return page.evaluate("document.querySelector('#f-housing').classList.contains('is-on')")


def set_housing(page, want):
    if housing_on(page) != want:
        page.click("#f-housing")
        page.wait_for_timeout(200)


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
        has_text(page, "첫 화면", ["투자 타임머신", "경제적 자유까지", "자유설계", "적립식", "소비주식", "폭락생존",
                                   "국민·개인연금", "주택연금", "4% 인출 룰"])
        overflow(page, "탭1 첫 화면")
        blur(page)
        shot(page, "01-free-default.png")
        shot(page, "01b-free-default-full.png", full=True)
        shot(page, "02-free-hero.png", el=".free-hero")

        note("\n=== 1. 탭1 · 기본 세팅 (연금 150만 반영, 독립 재계산 대조) ===")
        p0 = fparams(4000000, pension=1500000, housing_on=False, rate=7, infl=True)
        m0 = months_for(p0, 50000000, 1000000)
        if p0["target"] != 750000000:
            fail("기본 목표가 7억 5,000만원이 아님 (계산 %s)" % p0["target"])
        else:
            ok("기본 목표 = (생활비 400만 − 연금 150만) × 12 × 25 = 7억 5,000만원 (기존 12억 → 4억 5,000만 감소)")
        expect(page, "#f-target", wonk(p0["target"]), "필요 목표 자산")
        expect(page, "#f-living-val", "월 400만원", "생활비 표시")
        expect(page, "#f-asset-val", "5,000만원", "현재 자산 표시")
        expect(page, "#f-monthly-val", "100만원", "매달 투자금 표시")
        expect(page, "#f-pension-val", "월 150만원", "국민·개인연금 표시")
        expect(page, "#f-period", "약 %s 후" % span(m0), "예상 달성 기간")
        badge = page.inner_text("#f-pension-badge").replace("\n", " / ")
        note("  배지: " + badge)
        if "연금 덕분에 목표 자산이 %s 줄었어요" % wonk(p0["base"] - p0["target"]) in badge:
            ok("연금 절감 배지 = 목표 %s 감소 (기존 %s → %s)" % (wonk(p0["base"] - p0["target"]), wonk(p0["base"]), wonk(p0["target"])))
        else:
            fail("연금 절감 배지 문구 이상: " + badge)
        if "37.5%" in badge:
            ok("연금 커버율 37.5%% 표기")
        else:
            fail("연금 커버율 표기 이상: " + badge)
        need = page.inner_text("#f-need")
        note("  계산 한 줄: " + need)
        if "생활비 400만원 − 연금 150만원 = 투자로 메울 월 250만원" in need:
            ok("차감 계산 한 줄 = 400 − 150 = 250만원")
        else:
            fail("차감 계산 표기 이상: " + need)
        sub = page.inner_text("#f-period-sub")
        note("  기간 부가설명: " + sub)
        if "%d년경" % (2026 + int(round(m0 / 12))) not in sub:
            fail("달성 연도 표기 이상: " + sub)
        else:
            ok("달성 예상 연도 = %d년경 (2026 + %.1f년)" % (2026 + int(round(m0 / 12)), m0 / 12))
        note("  명목 목표: " + page.inner_text("#f-target-sub"))
        pl = page.inner_text("#f-progress-lbl")
        rm = page.inner_text("#f-remain-lbl")
        note("  달성률: %s / %s" % (pl, rm))
        pct0 = 50000000 / 750000000 * 100
        if eokpct(pct0) + "%" in pl:
            ok("진행률 = 현재 %s%% 도달, 남은 금액 %s" % (eokpct(pct0), rm))
        else:
            fail("달성률 표시 이상: " + pl)
        pnote = page.inner_text("#f-rate-note")
        if "연 7%" in pnote and "실질 수익률 연 4.4%" in pnote:
            ok("수익률 설명 = " + pnote)
        else:
            fail("수익률 설명 이상: " + pnote)
        if page.evaluate("document.querySelector('#f-presets .preset.is-active').dataset.rate") == "7":
            ok("기본 프리셋 = 중립(연 7%)")
        else:
            fail("기본 프리셋이 중립이 아님")
        if housing_on(page) is False and page.inner_text("#f-housing-state") == "꺼짐":
            ok("주택연금 기본 = OFF (토글 꺼짐)")
        else:
            fail("주택연금 기본 상태가 OFF 가 아님")

        note("\n=== 2. 탭1 · 차트 (성장선 · 목표 점선 · 교차점) ===")
        ch = page.evaluate("""() => {
            const svg = document.querySelector('#f-chart');
            return {
              paths: svg.querySelectorAll('path').length,
              dashed: svg.querySelectorAll('line[stroke-dasharray]').length,
              circle: svg.querySelectorAll('circle').length,
              labels: Array.from(svg.querySelectorAll('text')).map(t => t.textContent),
              span: document.querySelector('#f-chart-span').textContent,
              box: svg.getBoundingClientRect().height
            };
        }""")
        note("  " + json.dumps(ch, ensure_ascii=False))
        if ch["paths"] >= 2 and ch["dashed"] >= 2 and ch["circle"] == 1:
            ok("성장 영역+라인, 목표 점선, 교차점 원 모두 렌더")
        else:
            fail("차트 구성 요소 누락 " + json.dumps(ch, ensure_ascii=False))
        if any("목표 " + wonk(p0["target"]) == t for t in ch["labels"]) and any(span(m0) == t for t in ch["labels"]):
            ok("차트 라벨 = 목표 %s + 달성 시점(%s)" % (wonk(p0["target"]), span(m0)))
        else:
            fail("차트 라벨 이상: " + str(ch["labels"]))
        if ch["box"] < 120:
            fail("차트 높이 부족 %s" % ch["box"])
        shot(page, "03-free-chart-crossing.png", el="#f-chart")

        note("\n=== 3. 탭1 · 연금 레버 (슬라이더 · ±10만 스텝퍼) ===")
        page.locator("#f-pension").fill("3000000")
        page.wait_for_timeout(220)
        p3 = fparams(4000000, pension=3000000, housing_on=False)
        m3 = months_for(p3, 50000000, 1000000)
        if expect(page, "#f-target", wonk(p3["target"]), "연금 300만 → 목표"):
            if p3["target"] == 300000000:
                ok("연금 300만 → 투자 충분액 100만 → 목표 3억원 (연금이 커지면 목표가 줄어듦)")
        expect(page, "#f-period", "약 %s 후" % span(m3), "연금 300만 → 달성 기간")
        page.locator('.step[data-lever="pension"][data-dir="-1"]').click()
        page.wait_for_timeout(180)
        expect(page, "#f-pension-val", "월 290만원", "연금 스텝퍼 −10만")
        page.locator('.step[data-lever="pension"][data-dir="1"]').click()
        page.locator('.step[data-lever="pension"][data-dir="1"]').click()
        page.wait_for_timeout(180)
        expect(page, "#f-pension-val", "월 310만원", "연금 스텝퍼 +20만")
        page.locator("#f-pension").fill("0")
        page.wait_for_timeout(220)
        expect(page, "#f-pension-val", "없음", "연금 0 → 표시")
        if "연금을 넣으면 목표가 줄어요" in page.inner_text("#f-pension-badge"):
            ok("연금 0이면 목표 12억원 · '연금을 넣으면 목표가 줄어요' 안내")
        else:
            fail("연금 0 배지 문구 이상: " + page.inner_text("#f-pension-badge"))
        if page.inner_text("#f-target") == wonk(1200000000):
            ok("연금 0 → 목표 %s (연금 미반영 기준선)" % wonk(1200000000))
        else:
            fail("연금 0 목표 이상: " + page.inner_text("#f-target"))
        overflow(page, "탭1 연금 0")
        shot(page, "04-free-pension-zero.png", el=".free-hero")

        note("\n=== 4. 탭1 · 주택연금 OFF → What-If 카드 클릭으로 ON 체험 ===")
        page.locator("#f-pension").fill("1500000")
        page.wait_for_timeout(200)
        if page.evaluate("document.querySelector('#f-housing-body').hidden") is True:
            ok("주택연금 OFF → 수령액 조절 영역 접힘(hidden)")
        else:
            fail("주택연금 OFF 인데 수령액 영역이 보임")
        cards = texts(page)
        for c in cards:
            note("  · " + c)
        if len(cards) != 4:
            fail("주택연금 OFF 인데 What-If 카드가 4개가 아님: %d" % len(cards))
        else:
            ok("What-If 카드 4종 (주택연금 OFF → 4번째 '주택연금 월 100만원 활용하면')")
        pH = fparams(4000000, pension=1500000, housing=1000000, housing_on=True)
        mH = months_for(pH, 50000000, 1000000)
        if "주택연금 월 100만원 활용하면" in cards[3] and "목표 -" + wonk(p0["target"] - pH["target"]) in cards[3]:
            ok("4번째 카드 = 주택연금 월 100만원 → 목표 -%s" % wonk(p0["target"] - pH["target"]))
        else:
            fail("주택연금 What-If 카드 이상: " + cards[3])
        if span(m0 - mH) + " 단축" in cards[3] and "약 " + span(mH) + " 후" in cards[3]:
            ok("주택연금 켜면 %s 단축 (약 %s 후) — 계산 일치" % (span(m0 - mH), span(mH)))
        else:
            fail("주택연금 단축 계산 불일치: %s (기대 %s 단축 · 약 %s 후)" % (cards[3], span(m0 - mH), span(mH)))
        shot(page, "04b-free-whatif-housing-card.png", el=".whatif")

        page.locator(".whatif-card").nth(3).click()
        page.wait_for_timeout(280)
        if housing_on(page) and page.inner_text("#f-housing-state") == "켜짐":
            ok("4번째 카드 클릭 → 주택연금 토글 ON")
        else:
            fail("주택연금 What-If 클릭 후 토글 ON 실패")
        if page.evaluate("document.querySelector('#f-housing-body').hidden") is False:
            ok("주택연금 ON → 수령액 슬라이더 펼쳐짐")
        else:
            fail("주택연금 ON 인데 수령액 슬라이더가 접혀 있음")
        if has_text_bool(page, "주택가격 약 4~5억 기준 월 100만원 수준, 55~60세 이후 수령 가정"):
            ok("주택연금 참고 안내 한 줄 표기")
        else:
            fail("주택연금 참고 안내 문구 없음")
        expect(page, "#f-target", wonk(pH["target"]), "주택연금 ON → 목표")
        if pH["target"] == 450000000:
            ok("주택연금 100만 ON → 월 150만 → 목표 4억 5,000만원 (기본 12억 대비 7억 5,000만 감소)")
        mH2 = months_for(pH, 50000000, 1000000)
        expect(page, "#f-period", "약 %s 후" % span(mH2), "주택연금 ON → 달성 기간")
        badgeH = page.inner_text("#f-pension-badge").replace("\n", " / ")
        note("  배지: " + badgeH)
        if "7억 5,000만원 줄었어요" in badgeH and "62.5%" in badgeH:
            ok("배지 = 목표 7억 5,000만원 감소 · 연금 커버 62.5%")
        else:
            fail("주택연금 ON 배지 이상: " + badgeH)
        if len(texts(page)) != 3:
            fail("주택연금 ON 이면 What-If 3종이어야 하는데 %d" % len(texts(page)))
        else:
            ok("주택연금 ON → What-If 3종 (주택연금 카드 사라짐)")
        overflow(page, "탭1 주택연금 ON")
        blur(page)
        shot(page, "04c-free-housing-on.png")
        shot(page, "04d-free-housing-on-full.png", full=True)
        shot(page, "04e-free-housing-card.png", el=".housing-card")

        note("\n=== 5. 탭1 · 엣지: 연금만으로 생활비 충족 ===")
        page.locator("#f-housing-amt").fill("2500000")
        page.wait_for_timeout(250)
        pC = fparams(4000000, pension=1500000, housing=2500000, housing_on=True)
        if pC["need"] != 0:
            fail("테스트 세팅 오류: need=%s" % pC["need"])
        expect(page, "#f-housing-val", "월 250만원", "주택연금 250만 표시")
        expect(page, "#f-target", "0원", "연금 >= 생활비 → 목표")
        expect(page, "#f-progress-lbl", "연금으로 충족", "진행 라벨")
        expect(page, "#f-period", "연금만으로 충족 🎉", "달성 기간 대신 충족 문구")
        expect(page, "#f-remain-lbl", "연금으로 전액 충당", "남은 금액")
        shot(page, "04f-free-covered-hero.png", el=".free-hero")
        pw = page.evaluate("parseFloat(document.querySelector('#f-progress').style.width)")
        if abs(pw - 100) < 0.01:
            ok("목표 0원 → 프로그레스 100%% (깨지지 않음)")
        else:
            fail("충족 상태 프로그레스 이상: %s" % pw)
        cv = page.evaluate("""() => {
            const svg = document.querySelector('#f-chart');
            return {texts: Array.from(svg.querySelectorAll('text')).map(t => t.textContent),
                    paths: svg.querySelectorAll('path').length,
                    nan: svg.innerHTML.indexOf('NaN') >= 0,
                    span: document.querySelector('#f-chart-span').textContent};
        }""")
        note("  차트: " + json.dumps(cv, ensure_ascii=False))
        if cv["paths"] >= 2 and not cv["nan"] and any("연금으로 충족" in t for t in cv["texts"]):
            ok("충족 상태 차트도 안전 (목표 0원 · 연금으로 충족, NaN 없음, 축 %s)" % cv["span"])
        else:
            fail("충족 상태 차트 이상: " + json.dumps(cv, ensure_ascii=False))
        cw = texts(page)
        note("  What-If: " + str(cw))
        if len(cw) == 1 and "목표 생활비를 월 50만원 올리면" in cw[0]:
            ok("충족 상태 What-If = '생활비 +50만 올려도 되나' 카드 1종")
        else:
            fail("충족 상태 What-If 이상: " + str(cw))
        pUp = fparams(4500000, pension=1500000, housing=2500000, housing_on=True)
        mUp = months_for(pUp, 50000000, 1000000)
        if "약 " + span(mUp) + " 후 달성" in cw[0]:
            ok("생활비 450만으로 올리면 여전히 목표 %s · 약 %s 후 (계산 일치)" % (wonk(pUp["target"]), span(mUp)))
        else:
            fail("충족 상태 What-If 계산 불일치: %s (기대 약 %s 후)" % (cw[0], span(mUp)))
        overflow(page, "탭1 연금만으로 충족")
        blur(page)
        shot(page, "04g-free-covered.png")
        shot(page, "04h-free-covered-full.png", full=True)

        note("\n=== 6. 탭1 · 엣지: 경계값 (연금 == 생활비, 연금 > 생활비) ===")
        page.locator("#f-housing-amt").fill("500000")
        page.locator("#f-pension").fill("4000000")
        page.wait_for_timeout(250)
        pEdge = fparams(4000000, pension=4000000, housing=500000, housing_on=True)
        expect(page, "#f-target", "0원", "연금 400만(주택 50만) → 목표")
        if "연금 월 450만원 ≥ 생활비 400만원" in page.inner_text("#f-pension-badge"):
            ok("연금 > 생활비 배지 = '연금만으로 생활비 충족! 🎉' (450만 ≥ 400만)")
        else:
            fail("연금 > 생활비 배지 이상: " + page.inner_text("#f-pension-badge"))
        set_housing(page, False)
        page.wait_for_timeout(200)
        pEq = fparams(4000000, pension=4000000)
        expect(page, "#f-target", "0원", "주택연금 OFF · 연금 400만 == 생활비 → 목표")
        if "포함" and page.inner_text("#f-housing-state") == "꺼짐":
            ok("주택연금 OFF 복귀 (연금 400만 == 생활비 400만, need 0)")
        page.locator("#f-living").fill("8000000")
        page.wait_for_timeout(250)
        pBig = fparams(8000000, pension=4000000)
        mBig = months_for(pBig, 50000000, 1000000)
        if expect(page, "#f-target", wonk(pBig["target"]), "생활비 800만 · 연금 400만 → 목표"):
            ok("생활비 800만 − 연금 400만 = 400만 → 목표 %s (독립 재계산 일치)" % wonk(pBig["target"]))
        expect(page, "#f-period", "약 %s 후" % span(mBig), "생활비 800만 → 기간")
        page.locator("#f-living").fill("2000000")
        page.locator("#f-pension").fill("2000000")
        page.wait_for_timeout(250)
        expect(page, "#f-target", "0원", "생활비 200만 == 연금 200만 (최소 생활비 경계) → 목표")
        page.locator("#f-pension").fill("1900000")
        page.wait_for_timeout(250)
        pTiny = fparams(2000000, pension=1900000)
        expect(page, "#f-target", wonk(pTiny["target"]), "연금 190만 → 목표 (10만 차이)")
        if pTiny["target"] == 30000000:
            ok("생활비 200만 − 연금 190만 = 10만 → 목표 3,000만원")
        overflow(page, "탭1 경계값")
        blur(page)

        note("\n=== 7. 탭1 · 기본값 복귀 + What-If 3종 계산·적용 ===")
        page.locator("#f-living").fill("4000000")
        page.locator("#f-pension").fill("1500000")
        page.locator("#f-monthly").fill("1000000")
        page.locator("#f-asset").fill("50000000")
        set_housing(page, True)
        page.locator("#f-housing-amt").fill("1000000")
        page.wait_for_timeout(200)
        set_housing(page, False)
        page.click('#f-presets .preset[data-rate="7"]')
        page.wait_for_timeout(280)
        m0b = months_for(p0, 50000000, 1000000)
        expect(page, "#f-target", wonk(p0["target"]), "복귀 후 목표")
        expect(page, "#f-period", "약 %s 후" % span(m0b), "복귀 후 기간")
        cards = texts(page)
        for c in cards:
            note("  · " + c)
        if len(cards) != 4:
            fail("What-If 카드 수 이상: %d" % len(cards))
        m_add = months_for(p0, 50000000, 1300000)
        p_rate = fparams(4000000, pension=1500000, rate=9)
        m_rate = months_for(p_rate, 50000000, 1000000)
        p_live = fparams(3500000, pension=1500000)
        m_live = months_for(p_live, 50000000, 1000000)
        expect_list = [
            ("매달 30만원 더 모으면", m_add, None),
            ("기대 수익률을 연 9%로 올리면", m_rate, None),
            ("목표 생활비를 월 50만원 낮추면", m_live, wonk(p0["target"] - p_live["target"])),
            ("주택연금 월 100만원 활용하면", mH, wonk(p0["target"] - pH["target"])),
        ]
        for got, (title, mm, extra) in zip(cards, expect_list):
            good = title in got and span(m0b - mm) + " 단축" in got and "약 " + span(mm) + " 후" in got
            if extra:
                good = good and ("목표 -" + extra) in got
            if good:
                ok("%s → %s 단축 · 약 %s 후%s" % (title, span(m0b - mm), span(mm), (" · 목표 -" + extra) if extra else ""))
            else:
                fail("What-If 계산 불일치: %r (기대 %s / %s 단축 / 약 %s 후)" % (got, title, span(m0b - mm), span(mm)))
        shot(page, "05-free-whatif.png", el=".whatif")

        note("\n--- What-If 적용 ---")
        page.locator(".whatif-card").nth(0).click()
        page.wait_for_timeout(250)
        expect(page, "#f-monthly-val", "130만원", "① 적용 → 매달 투자금")
        expect(page, "#f-period", "약 %s 후" % span(m_add), "① 적용 후 기간")
        page.locator(".whatif-card").nth(2).click()
        page.wait_for_timeout(250)
        if page.inner_text("#f-living-val") == "월 350만원" and page.inner_text("#f-target") == wonk(p_live["target"]):
            ok("③ 적용 → 생활비 350만원 · 목표 %s (연금 150만 차감 후)" % wonk(p_live["target"]))
        else:
            fail("③ 적용 후 값 이상: %s / %s" % (page.inner_text("#f-living-val"), page.inner_text("#f-target")))
        if p_live["target"] == 600000000:
            ok("생활비 350만 − 연금 150만 = 200만 → 목표 6억원")
        page.locator(".whatif-card").nth(3).click()
        page.wait_for_timeout(300)
        if housing_on(page):
            ok("④ 주택연금 카드 적용 → 토글 ON (생활비 350만 기준)")
        else:
            fail("④ 주택연금 카드 적용 실패")
        pBoth = fparams(3500000, pension=1500000, housing=1000000, housing_on=True)
        expect(page, "#f-target", wonk(pBoth["target"]), "생활비 350만 + 주택연금 ON → 목표")
        blur(page)
        shot(page, "05b-free-whatif-applied.png", full=True)
        set_housing(page, False)
        page.locator("#f-living").fill("4000000")
        page.wait_for_timeout(220)

        note("\n=== 8. 탭1 · 레버(생활비·자산·투자금)·프리셋·물가 토글 ===")
        page.locator("#f-living").fill("8000000")
        page.wait_for_timeout(200)
        p8 = fparams(8000000, pension=1500000)
        m8 = months_for(p8, 50000000, 1300000)
        if page.inner_text("#f-target") == wonk(p8["target"]) and page.inner_text("#f-period") == "약 %s 후" % span(m8):
            ok("생활비 800만 → 목표 %s · 약 %s 후" % (wonk(p8["target"]), span(m8)))
        else:
            fail("생활비 800만 반영 이상: %s / %s" % (page.inner_text("#f-target"), page.inner_text("#f-period")))
        page.locator('.step[data-lever="living"][data-dir="-1"]').click()
        page.wait_for_timeout(150)
        expect(page, "#f-living-val", "월 750만원", "생활비 스텝퍼 −")
        page.locator("#f-asset").fill("300000000")
        page.wait_for_timeout(200)
        expect(page, "#f-asset-val", "3억원", "현재 자산 3억원")
        page.locator('.step[data-lever="asset"][data-dir="1"]').click()
        page.wait_for_timeout(150)
        expect(page, "#f-asset-val", "3억 500만원", "자산 스텝퍼 +500만")
        page.locator("#f-monthly").fill("2000000")
        page.wait_for_timeout(200)
        pAll = fparams(7500000, pension=1500000)
        mAll = months_for(pAll, 305000000, 2000000)
        expect(page, "#f-period", "약 %s 후" % span(mAll), "세 레버 조합 기간")
        overflow(page, "탭1 레버 조작 후")
        blur(page)
        shot(page, "06-free-levers.png", full=True)

        note("\n--- 수익률 프리셋 / 물가 토글 ---")
        page.click('#f-presets .preset[data-rate="4"]')
        page.wait_for_timeout(180)
        p4 = fparams(7500000, pension=1500000, rate=4)
        m4 = months_for(p4, 305000000, 2000000)
        expect(page, "#f-period", "약 %s 후" % span(m4), "보수적 4%")
        page.click('#f-presets .preset[data-rate="10"]')
        page.wait_for_timeout(180)
        p10 = fparams(7500000, pension=1500000, rate=10)
        m10 = months_for(p10, 305000000, 2000000)
        expect(page, "#f-period", "약 %s 후" % span(m10), "적극 10%")
        if page.evaluate("document.querySelector('#f-presets .preset.is-active').dataset.rate") == "10":
            ok("프리셋 활성 표시 = 적극")
        else:
            fail("프리셋 활성 표시가 적극이 아님")

        before = page.inner_text("#f-period")
        page.click("#f-infl")
        page.wait_for_timeout(200)
        pOff = fparams(7500000, pension=1500000, rate=10, infl=False)
        mOff = months_for(pOff, 305000000, 2000000)
        off = page.inner_text("#f-period")
        if off == "약 %s 후" % span(mOff) and off != before:
            ok("물가 무시 토글 → %s (명목 계산, 기간 짧아짐)" % off)
        else:
            fail("물가 토글 결과 이상: %s (기대 약 %s 후)" % (off, span(mOff)))
        if "물가 무시" == page.inner_text("#f-infl") and "물가를 빼지 않고" in page.inner_text("#f-rate-note"):
            ok("토글 라벨·설명이 물가 무시 상태로 바뀜")
        else:
            fail("토글 상태 표기 이상: %s / %s" % (page.inner_text("#f-infl"), page.inner_text("#f-rate-note")))
        if page.inner_text("#f-target") == wonk(fparams(7500000, pension=1500000)["target"]):
            ok("물가 토글은 목표 금액(오늘 가치)을 바꾸지 않음")
        overflow(page, "탭1 물가 토글 off")
        blur(page)
        shot(page, "07-free-inflation-off.png", el=".rate-card")
        page.click("#f-infl")
        page.wait_for_timeout(200)
        if "물가 2.5% 반영" in page.inner_text("#f-infl") and page.inner_text("#f-period") == before:
            ok("물가 토글 복귀 → " + page.inner_text("#f-period"))
        else:
            fail("물가 토글 복귀 실패")

        note("\n=== 9. 탭1 → 탭2 연동 (이 월 투자금으로 과거 10년) ===")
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

        note("\n=== 10. 탭2 · 월급 적립식 (3금액 × 3기간) ===")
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

        note("\n=== 11. 탭3 · 소비 vs 주식 (4항목 × 4기간) ===")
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
        page.click("[data-share]")
        page.wait_for_timeout(350)
        ok("공유 모달: " + page.inner_text(".share-card .s-title"))
        shot(page, "11-spend-share.png")
        page.click(".modal-card [data-close]")
        page.wait_for_timeout(200)

        note("\n=== 12. 탭4 · 폭락장 생존 ===")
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

        note("\n=== 13. 탭 왕복 상태 유지 (연금·주택연금 포함) ===")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(220)
        if page.inner_text("#f-living-val") == "월 750만원" and page.inner_text("#f-pension-val") == "월 150만원":
            ok("탭1로 돌아와도 레버 상태 유지 (생활비 750만 · 연금 150만 · 주택연금 OFF)")
        else:
            fail("탭 왕복 후 탭1 상태 소실: %s / %s" % (page.inner_text("#f-living-val"), page.inner_text("#f-pension-val")))
        page.click("#f-housing")
        page.wait_for_timeout(220)
        if housing_on(page) and page.inner_text("#f-housing-state") == "켜짐":
            ok("주택연금 토글 ON 동작 (월 100만 반영)")
        else:
            fail("주택연금 토글 ON 실패")
        expect(page, "#f-target", wonk(fparams(7500000, pension=1500000, housing=1000000, housing_on=True)["target"]),
               "주택연금 ON 목표")
        overflow(page, "탭 왕복 + 주택연금 ON 후 탭1")
        blur(page)
        shot(page, "21-free-pension-state.png", full=True)
        page.click("#f-housing")
        page.wait_for_timeout(200)
        page.click('.seg-item[data-tab="crash"]')
        page.wait_for_timeout(200)
        if page.locator("[data-scenario]").count() == 3 or "등급" in page.inner_text("body"):
            ok("탭4 상태 유지")
        else:
            fail("탭 왕복 후 탭4 상태 소실")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(200)
        overflow(page, "탭 왕복 후 탭1")

        note("\n=== 14. 콘솔/페이지 에러 ===")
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


def has_text_bool(page, needle):
    return needle in page.inner_text("body")


if __name__ == "__main__":
    main()
