#!/usr/bin/env python3
"""투자 타임머신 4탭 프로토타입 실브라우저 검증 (390x844, Chromium headless)

- 로컬 http 서버로 실제 서빙
- 콘솔 에러 / 페이지 에러 수집
- 탭1: 슬라이더 제거 확인(input[type=range] 0개), 숫자 직접 입력 + 숫자 키패드(inputmode=numeric),
       숫자 외 문자 필터링 / 범위 이탈 인라인 안내 + 안전값 보정 / 빈 값 복원,
       ? 도움말 바텀시트 4종 열기·닫기, 상위 % 랭킹(10분위 선형 보간) 파이썬 독립 검산,
       연금·주택연금 반영 목표 계산, 연금만으로 충족 엣지, What-If 4종
- 기존 2~4탭 전 경로 클릭 조작
- 가로 오버플로(레이아웃 깨짐) 검사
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
MAN = 10000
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
def round_half_up(x):
    return math.floor(x + 0.5)


def span(months):
    m = max(0, int(round_half_up(months)))
    y, mo = divmod(m, 12)
    if y <= 0:
        return "%d개월" % mo
    return "%d년" % y + (" %d개월" % mo if mo else "")


def wonk(n):
    v = int(round_half_up(n))
    if v < 10000:
        return "{:,}원".format(v)
    eok = v // 100000000
    man = int(round_half_up((v % 100000000) / 10000))
    if eok > 0:
        return "%d억" % eok + (" {:,}만원".format(man) if man > 0 else "원")
    return "{:,}만원".format(man)


def won(n):
    v = int(round_half_up(n))
    a = abs(v)
    if a >= 100000000:
        return ("%.2f" % (v / 100000000.0)).rstrip("0").rstrip(".") + "억원"
    if a >= 10000:
        return "{:,}만원".format(int(round_half_up(v / 10000.0)))
    return "{:,}원".format(v)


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


# ---------- 상위 % 랭킹 독립 검산 (app.js RANK_BENCHMARK.lookup 과 동일 규칙) ----------
BANDS = [(90, 1210), (80, 5108), (70, 10296), (60, 16472), (50, 23860),
         (40, 33050), (30, 46180), (20, 69380), (10, 110020)]


def rank_label(asset_won):
    v = max(0, asset_won) / float(MAN)
    if v >= 110020:
        return "상위 10% 이내", 10.0, True
    if v < 1210:
        return "상위 90% 밖", 100.0, False
    for (p0, a0), (p1, a1) in zip(BANDS, BANDS[1:]):
        if a0 <= v < a1:
            pct = p0 + (v - a0) / float(a1 - a0) * (p1 - p0)
            if pct < 10:
                txt = ("%.1f" % pct).rstrip("0").rstrip(".")
            else:
                txt = str(int(round_half_up(pct)))
            return "상위 " + txt + "%", pct, False
    return "상위 10% 이내", 10.0, True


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
    page.wait_for_timeout(90)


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
        page.wait_for_timeout(220)


def set_money(page, key, value):
    """만원 단위 숫자를 직접 입력하고 blur로 확정"""
    sel = "#" + {"living": "f-living", "asset": "f-asset", "monthly": "f-monthly",
                 "pension": "f-pension", "housing": "f-housing-amt"}[key]
    page.fill(sel, str(value))
    blur(page)


def field_msg(page, key):
    sel = "#" + {"living": "f-living-msg", "asset": "f-asset-msg", "monthly": "f-monthly-msg",
                 "pension": "f-pension-msg", "housing": "f-housing-msg"}[key]
    loc = page.locator(sel)
    return page.inner_text(sel) if loc.is_visible() else ""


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
                                   "국민·개인연금", "주택연금", "4% 룰", "내 노후는 상위 몇 %?"])
        overflow(page, "탭1 첫 화면")
        blur(page)
        shot(page, "01-free-default.png")
        shot(page, "01b-free-default-full.png", full=True)
        shot(page, "02-free-hero.png", el=".free-hero")

        note("\n=== 1. 탭1 · 숫자 직접 입력 (슬라이더 제거 확인) ===")
        n_range = page.evaluate("document.querySelectorAll('input[type=range]').length")
        if n_range == 0:
            ok("input[type=range] 0개 — 슬라이더 완전 제거")
        else:
            fail("슬라이더가 %d개 남아 있음" % n_range)
        fields = page.eval_on_selector_all(
            "#tab-free input.num:not(.num-age)",
            "els => els.map(e => ({id: e.id, type: e.type, im: e.getAttribute('inputmode'), pat: e.getAttribute('pattern'), val: e.value}))")
        note("  입력 필드: " + json.dumps(fields, ensure_ascii=False))
        if len(fields) != 5:
            fail("금액 입력 필드가 5개가 아님: %d" % len(fields))
        else:
            ok("금액 입력 필드 5개 (생활비·자산·투자금·연금·주택연금)")
        bad_attr = [f["id"] for f in fields if f["type"] != "text" or f["im"] != "numeric" or f["pat"] != "[0-9]*"]
        if bad_attr:
            fail("숫자 키패드/숫자 전용 속성 누락: " + str(bad_attr))
        else:
            ok("전부 type=text · inputmode=numeric · pattern=[0-9]* (터치 시 숫자 키패드)")
        if [f["val"] for f in fields] == ["400", "5,000", "100", "150", "100"]:
            ok("기본값 = 생활비 400 / 자산 5,000 / 투자금 100 / 연금 150 / 주택연금 100 (만원)")
        else:
            fail("기본값 이상: " + str([f["val"] for f in fields]))

        note("\n=== 2. 탭1 · 기본 세팅 (연금 150만 반영, 독립 재계산 대조) ===")
        p0 = fparams(4000000, pension=1500000, housing_on=False, rate=7, infl=True)
        m0 = months_for(p0, 50000000, 1000000)
        if p0["target"] != 750000000:
            fail("기본 목표가 7억 5,000만원이 아님 (계산 %s)" % p0["target"])
        else:
            ok("기본 목표 = (생활비 400만 − 연금 150만) × 12 × 25 = 7억 5,000만원")
        expect(page, "#f-target", wonk(p0["target"]), "필요 목표 자산")
        expect(page, "#f-period", "약 %s 후" % span(m0), "예상 달성 기간")
        badge = page.inner_text("#f-pension-badge").replace("\n", " / ")
        note("  배지: " + badge)
        if "연금 덕분에 목표가 %s 줄었어요" % wonk(p0["base"] - p0["target"]) in badge:
            ok("연금 절감 배지 = 목표 %s 감소 (연금 미반영 %s → %s)" % (wonk(p0["base"] - p0["target"]), wonk(p0["base"]), wonk(p0["target"])))
        else:
            fail("연금 절감 배지 문구 이상: " + badge)
        if "생활비 400만원 − 연금 150만원 = 월 250만원 부족" in badge and "37.5% 충당" in badge:
            ok("차감 계산 + 커버율 = 400 − 150 = 250만원 부족 · 연금이 37.5% 충당")
        else:
            fail("차감 계산/커버율 표기 이상: " + badge)
        sub = page.inner_text("#f-period-sub")
        note("  기간 부가설명: " + sub)
        if "%d년경" % (2026 + int(round_half_up(m0 / 12))) not in sub:
            fail("달성 연도 표기 이상: " + sub)
        else:
            ok("달성 예상 연도 = %d년경 (2026 + %.1f년)" % (2026 + int(round_half_up(m0 / 12)), m0 / 12))
        note("  명목 목표: " + page.inner_text("#f-target-sub"))
        pl = page.inner_text("#f-progress-lbl")
        rm = page.inner_text("#f-remain-lbl")
        pct0 = 50000000 / 750000000 * 100
        pct0_txt = ("%.1f" % pct0).replace(".0", "")
        if pct0_txt + "%" in pl:
            ok("진행률 = 현재 %s%% 도달, 남은 금액 %s" % (pct0_txt, rm))
        else:
            fail("달성률 표시 이상: " + pl)
        pnote = page.inner_text("#f-rate-note")
        if "실질 수익률 연 4.4%" in pnote:
            ok("수익률 한 줄 = " + pnote)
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
        if page.evaluate("document.querySelector('#f-housing-body').hidden") is True:
            ok("주택연금 OFF → 수령액 입력 접힘(hidden)")
        else:
            fail("주택연금 OFF 인데 수령액 입력이 보임")
        shot(page, "22-free-numfields.png", el="#f-plan-card")

        note("\n=== 3. 탭1 · 숫자 타이핑 · 유효성 검증 ===")
        page.fill("#f-living", "")
        page.locator("#f-living").press_sequentially("1a2b3c")
        page.wait_for_timeout(200)
        v = page.input_value("#f-living")
        if v == "123":
            ok("숫자 외 문자 자동 필터링: '1a2b3c' → '123'")
        else:
            fail("숫자 필터링 실패: %r" % v)
        set_money(page, "living", 400)
        expect(page, "#f-target", wonk(p0["target"]), "필터 테스트 후 400만원 복귀 → 목표")

        page.fill("#f-living", "9999")
        page.wait_for_timeout(200)
        msg = field_msg(page, "living")
        note("  범위 초과 인라인 안내: " + repr(msg))
        if "3,000만원 사이로 입력해 주세요" in msg and "50만원 ~" in msg:
            ok("최대(3,000만원) 초과 시 인라인 안내 표시")
        else:
            fail("범위 초과 안내 없음/이상: %r" % msg)
        if page.inner_text("#f-target") == wonk(p0["target"]):
            ok("범위 밖 값은 계산에 반영되지 않음 (목표 유지)")
        else:
            fail("범위 밖 값이 계산에 반영됨: " + page.inner_text("#f-target"))
        if page.evaluate("document.querySelector('#f-living').closest('.numfield').classList.contains('is-error')"):
            ok("입력 박스 오류 상태(빨간 테두리) 표시")
        else:
            fail("입력 박스 오류 상태 표시 없음")
        shot(page, "23-free-validation.png", el="#f-plan-card")
        blur(page)
        page.wait_for_timeout(200)
        v = page.input_value("#f-living")
        msg = field_msg(page, "living")
        pBig = fparams(30000000, pension=1500000)
        if v == "3,000":
            ok("blur 시 안전값 보정: 9,999 → '3,000'만원")
        else:
            fail("blur 안전값 보정 실패: %r" % v)
        if "범위를 벗어나 3,000만원으로 맞췄어요" in msg:
            ok("보정 안내: " + msg)
        else:
            fail("보정 안내 이상: %r" % msg)
        expect(page, "#f-target", wonk(pBig["target"]), "3,000만원 반영 목표")
        if not page.evaluate("document.querySelector('#f-living').closest('.numfield').classList.contains('is-error')"):
            ok("보정 후 오류 상태 해제")
        else:
            fail("보정 후에도 오류 상태 남음")

        page.fill("#f-living", "20")
        blur(page)
        page.wait_for_timeout(150)
        msg = field_msg(page, "living")
        if page.input_value("#f-living") == "50" and "50만원으로 맞췄어요" in msg:
            ok("최소(50만원) 미만 보정: 20 → 50만원 · " + msg)
        else:
            fail("최소 미만 보정 실패: %r / %r" % (page.input_value("#f-living"), msg))
        expect(page, "#f-target", "0원", "생활비 50만 < 연금 150만 → 목표 0원")

        set_money(page, "living", 400)
        page.fill("#f-living", "")
        blur(page)
        page.wait_for_timeout(150)
        msg = field_msg(page, "living")
        if page.input_value("#f-living") == "400" and "값이 비어 있어 400만원으로 되돌렸어요" in msg:
            ok("빈 값 blur → 마지막 값 복원: 400만원 · " + msg)
        else:
            fail("빈 값 복원 실패: %r / %r" % (page.input_value("#f-living"), msg))
        expect(page, "#f-target", wonk(p0["target"]), "복원 후 목표")

        note("\n--- ± 스텝퍼 (보조) ---")
        page.click('.step[data-lever="living"][data-dir="1"]')
        page.wait_for_timeout(180)
        if page.input_value("#f-living") == "450":
            ok("생활비 + 스텝퍼 → 450만원")
        else:
            fail("스텝퍼 + 실패: %r" % page.input_value("#f-living"))
        expect(page, "#f-target", wonk(fparams(4500000, pension=1500000)["target"]), "(450 − 150) × 12 × 25 목표")
        page.click('.step[data-lever="living"][data-dir="-1"]')
        page.wait_for_timeout(180)
        expect(page, "#f-target", wonk(p0["target"]), "스텝퍼 − 복귀 목표")
        page.click('.step[data-lever="monthly"][data-dir="1"]')
        page.wait_for_timeout(150)
        if page.input_value("#f-monthly") == "110":
            ok("매달 투자금 스텝퍼 → 110만원")
        else:
            fail("투자금 스텝퍼 실패: %r" % page.input_value("#f-monthly"))
        page.click('.step[data-lever="monthly"][data-dir="-1"]')
        page.wait_for_timeout(150)
        if page.input_value("#f-monthly") == "100":
            ok("매달 투자금 스텝퍼 − → 100만원")
        else:
            fail("투자금 스텝퍼 − 실패: %r" % page.input_value("#f-monthly"))
        overflow(page, "탭1 검증·스텝퍼 후")

        note("\n=== 3b. 탭1 · 가구 구성 · 나이 → 권장 생활비 ===")
        prof = page.evaluate("""() => ({
            sum: document.querySelector('#f-profile-sum').textContent,
            hh: Array.from(document.querySelectorAll('#f-household .hh')).map(b => ({id: b.dataset.hh, on: b.classList.contains('is-active'), t: b.textContent, w: Math.round(b.getBoundingClientRect().width), sw: b.scrollWidth})),
            age: document.querySelector('#f-age').value,
            ageAttr: {im: document.querySelector('#f-age').getAttribute('inputmode'), pat: document.querySelector('#f-age').getAttribute('pattern'), type: document.querySelector('#f-age').type},
            min: document.querySelector('#f-rec-min').textContent,
            proper: document.querySelector('#f-rec-proper').textContent,
            band: document.querySelector('#f-rec-band').textContent,
            note: document.querySelector('#f-age-note').textContent,
            hint: document.querySelector('#f-living-hint').textContent,
            ctx: document.querySelector('#f-hero-ctx').textContent
        })""")
        note("  " + json.dumps(prof, ensure_ascii=False))
        if prof["ctx"] == "부부 2인 · 만 40세 · 월 생활비 400만원 기준":
            ok("히어로 조건 줄 = " + prof["ctx"])
        else:
            fail("히어로 조건 줄 이상: " + prof["ctx"])
        if len(prof["hh"]) == 4 and [h["id"] for h in prof["hh"]] == ["single", "couple", "three", "four"]:
            ok("가구 구성 4종 (1인 가구·부부 2인·3인 가족·4인 이상)")
        else:
            fail("가구 구성 칩 이상: " + json.dumps(prof["hh"], ensure_ascii=False))
        if any(h["sw"] > h["w"] + 1 for h in prof["hh"]):
            fail("가구 칩 라벨이 버튼 폭을 넘침: " + json.dumps(prof["hh"], ensure_ascii=False))
        else:
            ok("가구 칩 4개 모두 한 줄에 들어감 (최대 %dpx / 버튼 %dpx)" % (max(h["sw"] for h in prof["hh"]), prof["hh"][0]["w"]))
        if prof["hh"][1]["on"] and prof["sum"] == "부부 2인 · 만 40세":
            ok("기본 조건 = 부부 2인 · 만 40세")
        else:
            fail("기본 가구/나이 이상: %r / %r" % (prof["hh"], prof["sum"]))
        if prof["age"] == "40" and prof["ageAttr"]["im"] == "numeric" and prof["ageAttr"]["pat"] == "[0-9]*" and prof["ageAttr"]["type"] == "text":
            ok("나이 입력 = type=text · inputmode=numeric · pattern=[0-9]* · 기본 40세")
        else:
            fail("나이 입력 속성 이상: " + json.dumps(prof["ageAttr"], ensure_ascii=False))
        if prof["min"] == "248만원" and prof["proper"] == "350만원" and prof["band"] == "활동기":
            ok("부부 2인 권장 = 최소 248만원 · 적정 350만원 (활동기)")
        else:
            fail("기본 권장값 이상: %r / %r / %r" % (prof["min"], prof["proper"], prof["band"]))
        if "국민연금 개시(만 65세)까지 25년" in prof["note"]:
            ok("나이 안내 = " + prof["note"])
        else:
            fail("나이 안내 이상: " + prof["note"])
        shot(page, "26-free-profile.png", el="#f-profile")

        for hh, name, mn, pr in [("single", "1인 가구", 136, 192), ("three", "3인 가족", 310, 420),
                                 ("four", "4인 이상", 360, 480), ("couple", "부부 2인", 248, 350)]:
            page.click('#f-household .hh[data-hh="%s"]' % hh)
            page.wait_for_timeout(200)
            got = page.evaluate("""() => ({
                min: document.querySelector('#f-rec-min').textContent,
                proper: document.querySelector('#f-rec-proper').textContent,
                title: document.querySelector('#f-rec-title').textContent,
                sum: document.querySelector('#f-profile-sum').textContent,
                hint: document.querySelector('#f-living-hint').textContent,
                rows: Array.from(document.querySelectorAll('#f-rank .rl')).map(e => e.innerText.replace(/\\n/g, ' | '))
            })""")
            if got["min"] == won(mn * MAN) and got["proper"] == won(pr * MAN) \
                    and name in got["title"] and got["sum"] == name + " · 만 40세":
                ok("%s 권장 = 최소 %s · 적정 %s (요약·안내 문구 연동)" % (name, got["min"], got["proper"]))
            else:
                fail("%s 권장값 이상: %s" % (name, json.dumps(got, ensure_ascii=False)))
            if ("월 " + won(mn * MAN)) in got["rows"][1] and ("월 " + won(pr * MAN)) in got["rows"][2]:
                ok("  └ 상위 %% 카드 최소/적정 줄도 %s 기준으로 갱신" % name)
            else:
                fail("  └ 상위 % 카드 생활비 줄 미반영: " + str(got["rows"]))
            if won(mn * MAN) in got["hint"] and won(pr * MAN) in got["hint"]:
                ok("  └ 생활비 입력 아래 권장 안내 = " + got["hint"])
            else:
                fail("  └ 생활비 권장 안내 이상: " + got["hint"])

        note("\n--- 권장 생활비 원터치 적용 ---")
        page.locator('#f-rec .rec-chip[data-rec="proper"]').click()
        page.wait_for_timeout(260)
        pRec = fparams(3500000, pension=1500000)
        if page.input_value("#f-living") == "350":
            ok("‘적정 350만원 적용’ → 목표 생활비 입력 350만원")
        else:
            fail("권장 적용 후 생활비 입력 이상: %r" % page.input_value("#f-living"))
        expect(page, "#f-target", wonk(pRec["target"]), "권장 적용 후 목표")
        if page.evaluate("document.querySelector('#f-rec .rec-chip[data-rec=\"proper\"]').classList.contains('is-applied')"):
            ok("적용된 칩 = ‘적용됨’ 상태 표시")
        else:
            fail("적용 칩 상태 표시 없음")
        page.locator('#f-rec .rec-chip[data-rec="min"]').click()
        page.wait_for_timeout(240)
        if page.input_value("#f-living") == "248":
            ok("‘최소 248만원 적용’ → 248만원 · 목표 %s" % page.inner_text("#f-target"))
        else:
            fail("최소 권장 적용 실패: %r" % page.input_value("#f-living"))
        expect(page, "#f-target", wonk(fparams(2480000, pension=1500000)["target"]), "최소 권장 적용 목표")
        set_money(page, "living", 400)
        page.wait_for_timeout(150)

        note("\n--- 나이 보정(만 75세 이상 ×0.85) + 은퇴 나이 ---")
        page.fill("#f-age", "75")
        blur(page)
        page.wait_for_timeout(250)
        a75 = page.evaluate("""() => ({
            min: document.querySelector('#f-rec-min').textContent,
            proper: document.querySelector('#f-rec-proper').textContent,
            band: document.querySelector('#f-rec-band').textContent,
            recNote: document.querySelector('#f-rec-note').textContent,
            retire: document.querySelector('#f-retire').textContent,
            warn: document.querySelector('#f-retire').classList.contains('is-warn'),
            note: document.querySelector('#f-age-note').textContent,
            sum: document.querySelector('#f-profile-sum').textContent
        })""")
        note("  " + json.dumps(a75, ensure_ascii=False))
        mn75 = int(math.floor(248 * 0.85 + 0.5))
        pr75 = int(math.floor(350 * 0.85 + 0.5))
        if a75["min"] == won(mn75 * MAN) and a75["proper"] == won(pr75 * MAN) and a75["band"] == "만 75세 이상":
            ok("만 75세 → 권장 최소 %s · 적정 %s (활동기 ×0.85)" % (a75["min"], a75["proper"]))
        else:
            fail("75세 보정 이상: %s" % json.dumps(a75, ensure_ascii=False))
        if "나이 보정 적용" in a75["recNote"] and a75["sum"] == "부부 2인 · 만 75세":
            ok("보정 근거 문구·요약 갱신 = " + a75["recNote"])
        else:
            fail("보정 근거/요약 이상: %r / %r" % (a75["recNote"], a75["sum"]))
        if a75["retire"] == "만 101세에야 은퇴 — 너무 늦어요" and a75["warn"]:
            ok("나이 75세 → 은퇴 시점 경고 = " + a75["retire"])
        else:
            fail("75세 은퇴 경고 이상: %r / warn=%s" % (a75["retire"], a75["warn"]))
        overflow(page, "탭1 만 75세")
        shot(page, "27-free-age75.png", el="#f-profile")

        page.fill("#f-age", "30")
        blur(page)
        page.wait_for_timeout(250)
        retAge = int(math.floor(30 + m0 / 12))
        a30 = page.evaluate("""() => ({
            retire: document.querySelector('#f-retire').textContent,
            bridge: document.querySelector('#f-bridge').textContent,
            bridgeShown: !document.querySelector('#f-bridge').hidden,
            note: document.querySelector('#f-age-note').textContent
        })""")
        if a30["retire"] == "만 %d세에 은퇴 가능" % retAge:
            ok("나이 30세 → %s (%.1f년 후)" % (a30["retire"], m0 / 12))
        else:
            fail("은퇴 나이 계산 불일치: %r (기대 만 %d세)" % (a30["retire"], retAge))
        if a30["bridgeShown"] and ("그 전 %d년" % (65 - retAge)) in a30["bridge"]:
            ok("국민연금 개시 전 공백 경고 = " + a30["bridge"])
        else:
            fail("연금 공백 경고 이상: %s" % json.dumps(a30, ensure_ascii=False))
        if "국민연금 개시(만 65세)까지 35년" in a30["note"]:
            ok("나이 안내 갱신 = " + a30["note"])
        else:
            fail("나이 안내 미갱신: " + a30["note"])
        overflow(page, "탭1 만 30세")
        shot(page, "28-free-age30-bridge.png", el=".free-hero")

        page.fill("#f-age", "90")
        page.wait_for_timeout(200)
        msg = page.inner_text("#f-age-msg")
        if msg == "20~75세 사이로 입력해 주세요" and page.evaluate("document.querySelector('#f-age').closest('.numfield').classList.contains('is-error')"):
            ok("나이 90세 입력 중 인라인 오류 = " + msg)
        else:
            fail("나이 범위 오류 안내 이상: %r" % msg)
        blur(page)
        page.wait_for_timeout(220)
        if page.input_value("#f-age") == "75" and "만 75세로 맞췄어요" in page.inner_text("#f-age-msg"):
            ok("blur 시 75세로 보정 + 안내")
        else:
            fail("나이 보정 실패: %r / %r" % (page.input_value("#f-age"), page.inner_text("#f-age-msg")))
        page.fill("#f-age", "")
        blur(page)
        page.wait_for_timeout(200)
        if page.input_value("#f-age") == "75" and "되돌렸어요" in page.inner_text("#f-age-msg"):
            ok("빈 나이 → 직전 값 복원 (" + page.inner_text("#f-age-msg") + ")")
        else:
            fail("빈 나이 복원 실패: %r" % page.input_value("#f-age"))
        page.click('[data-agestep="-1"]')
        page.wait_for_timeout(180)
        if page.input_value("#f-age") == "74":
            ok("나이 스텝퍼 − → 74세")
        else:
            fail("나이 스텝퍼 실패: %r" % page.input_value("#f-age"))
        page.click('[data-agestep="1"]')
        page.wait_for_timeout(180)

        page.fill("#f-age", "40")
        blur(page)
        page.click('#f-household .hh[data-hh="couple"]')
        page.wait_for_timeout(260)
        expect(page, "#f-target", wonk(p0["target"]), "기본 조건 복귀 목표")
        expect(page, "#f-retire", "만 66세에 은퇴 가능", "기본 은퇴 나이")
        if page.evaluate("document.querySelector('#f-bridge').hidden"):
            ok("은퇴 나이 ≥ 65세 → 연금 공백 경고 숨김")
        else:
            fail("공백 경고가 남아 있음")

        note("\n=== 4. 탭1 · ? 도움말 바텀시트 4종 ===")
        want = {
            "living": ("목표 생활비", "오늘 물가(현재가치) 기준으로 입력하세요"),
            "target": ("4% 룰 · 목표 자산", "연 부족분 × 25배"),
            "pension": ("연금 · 주택연금", "국민연금은 만 65세부터 나옵니다"),
            "rank": ("상위 % 비교 기준", "2025 국가데이터처 가계금융복지조사"),
            "profile": ("가구·나이와 권장 생활비", "1인 가구 최소 136만·적정 192만원"),
        }
        for key, (title, body) in want.items():
            page.click('[data-help="%s"]' % key)
            page.wait_for_timeout(260)
            shown = page.evaluate("!document.querySelector('#modal').hidden")
            sheet = page.evaluate("document.querySelector('#modal').classList.contains('is-sheet')")
            h3 = page.inner_text("#modal-body h3")
            body_txt = page.inner_text("#modal-body")
            if shown and sheet and h3 == title and body in body_txt:
                ok("? '%s' → 바텀시트 열림 · 제목/본문 확인" % key)
            else:
                fail("? '%s' 도움말 이상 (shown=%s sheet=%s h3=%r)" % (key, shown, sheet, h3))
            if key == "rank":
                overflow(page, "도움말 바텀시트")
                shot(page, "24-free-help-sheet.png")
            page.click(".modal-card [data-close]")
            page.wait_for_timeout(200)
            if page.evaluate("document.querySelector('#modal').hidden"):
                ok("'%s' 도움말 닫기 버튼 → 닫힘" % key)
            else:
                fail("'%s' 도움말 닫기 실패" % key)
        page.click('[data-help="living"]')
        page.wait_for_timeout(200)
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        if page.evaluate("document.querySelector('#modal').hidden"):
            ok("도움말 ESC 키로 닫힘")
        else:
            fail("도움말 ESC 닫기 실패")
        if page.evaluate("document.querySelector('#modal').classList.contains('is-sheet')") is False:
            ok("닫은 뒤 바텀시트 클래스 해제 (다른 모달은 중앙 카드)")
        else:
            fail("닫은 뒤 is-sheet 클래스가 남음")

        note("\n=== 5. 탭1 · 내 노후는 상위 몇 %? (독립 검산) ===")
        bars = page.eval_on_selector_all("#f-rank .rl", "els => els.map(e => e.innerText.replace(/\\n/g, ' | '))")
        note("  생활비 비교: " + str(bars))
        if len(bars) == 4 and "내 연금" in bars[0] and "최소 생활비" in bars[1] and "적정 생활비" in bars[2] and "내 목표" in bars[3]:
            ok("생활비 4줄 비교 = 내 연금 150 · 최소 248 · 적정 350 · 내 목표")
        else:
            fail("생활비 비교 줄 이상: " + str(bars))
        if "월 150만원" in bars[0] and "월 248만원" in bars[1] and "월 350만원" in bars[2] and "월 400만원" in bars[3]:
            ok("부부 2인 기준값(최소 248/적정 350만원) + 내 연금 150 + 내 목표 400만원 표기")
        else:
            fail("생활비 값 표기 이상: " + str(bars))
        verdict = page.inner_text("#f-rank .rk-verdict")
        exp_verdict = "부부 2인 적정생활비(월 350만원)보다 월 50만원 높아요"
        if verdict.strip() == exp_verdict:
            ok("생활비 위치 문장 = " + verdict)
        else:
            fail("생활비 위치 문장 이상: %r (기대 %r)" % (verdict, exp_verdict))

        def check_rank(asset, label):
            got_now = page.inner_text("#f-rank-now")
            want_now, pct, capped = rank_label(asset)
            goal_asset = max(p0["target"], asset)
            got_goal = page.inner_text("#f-rank-goal")
            want_goal, gpct, _ = rank_label(goal_asset)
            if got_now == want_now and got_goal == want_goal:
                ok("%s · 자산 %s → 지금 %s (%.1f%%) / 목표 %s → %s (%.1f%%)" %
                   (label, wonk(asset), got_now, pct, wonk(goal_asset), got_goal, gpct))
            else:
                fail("%s 순위 불일치: 지금 %r≠%r · 목표 %r≠%r" % (label, got_now, want_now, got_goal, want_goal))

        check_rank(50000000, "기본(5,000만원)")
        if page.inner_text("#f-rank-now-asset").strip() == "5,000만원":
            ok("지금 배지 금액 = 5,000만원")
        else:
            fail("지금 배지 금액 이상: " + page.inner_text("#f-rank-now-asset"))
        if page.inner_text("#f-rank-goal-asset").strip() == wonk(p0["target"]):
            ok("목표 배지 금액 = %s" % wonk(p0["target"]))
        else:
            fail("목표 배지 금액 이상: " + page.inner_text("#f-rank-goal-asset"))
        if "가구 순자산(부동산 포함) 기준" in page.inner_text("#f-rank .rk-note"):
            ok("순자산 기준 주의 문구 표시")
        else:
            fail("순자산 기준 주의 문구 누락")
        shot(page, "25-free-rank-card.png", el=".rank-card")

        for asset in [0, 12100000, 100000000, 238600000, 500000000, 1100200000]:
            set_money(page, "asset", asset // MAN)
            page.wait_for_timeout(150)
            check_rank(asset, "자산 %s" % wonk(asset))
        set_money(page, "asset", 1180000)   # 11.8억 → 상위 10% 이내 + KB 1% 안내
        page.wait_for_timeout(180)
        now_lbl = page.inner_text("#f-rank-now")
        note("  11.8억: %s / 목표 %s" % (now_lbl, page.inner_text("#f-rank-goal")))
        if now_lbl == "상위 10% 이내" and "10억원 이상 가구는 약 1% 수준" in page.inner_text("#f-rank .rk-note"):
            ok("11억 20만원 이상 → '상위 10% 이내' + KB 부자보고서 1% 안내")
        else:
            fail("상위 10% 이내 처리 이상: %s / %s" % (now_lbl, page.inner_text("#f-rank .rk-note")))
        set_money(page, "asset", 5000)
        page.wait_for_timeout(150)
        check_rank(50000000, "자산 복귀(5,000만원)")

        note("\n--- 연금으로 100% 충당: 랭킹 카드 분기 ---")
        set_money(page, "pension", 400)
        page.wait_for_timeout(200)
        if page.inner_text("#f-rank-goal") == "연금이 100% 충당" and page.inner_text("#f-rank-goal-asset").strip() == "목표 0원":
            ok("목표 0원 → 목표 배지 = '연금이 100% 충당' (상위 % 계산 깨지지 않음)")
        else:
            fail("목표 0원 랭킹 배지 이상: %s / %s" % (page.inner_text("#f-rank-goal"), page.inner_text("#f-rank-goal-asset")))
        now_lbl = page.inner_text("#f-rank-now")
        if now_lbl == rank_label(50000000)[0]:
            ok("목표 0원이어도 지금 자산 순위는 유지 = " + now_lbl)
        else:
            fail("목표 0원 지금 순위 이상: " + now_lbl)
        if "지금 자산 순위만 표시" in page.inner_text("#f-rank .rk-note"):
            ok("목표 0원 안내 문구 표시")
        else:
            fail("목표 0원 안내 문구 누락")
        overflow(page, "탭1 연금 충족 랭킹")
        set_money(page, "pension", 150)
        page.wait_for_timeout(150)

        note("\n=== 6. 탭1 · 차트 (성장선 · 목표 점선 · 교차점) ===")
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
        yrs = m0 / 12
        horizon = min(50, max(5, int(math.ceil((yrs + 3) / 5.0)) * 5))
        if ch["span"] == "0 ~ %d년" % horizon:
            ok("차트 축 = 0 ~ %d년 (달성 %.1f년 + 3년 여유, 5년 단위)" % (horizon, yrs))
        else:
            fail("차트 축 이상: %s (기대 0 ~ %d년)" % (ch["span"], horizon))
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

        note("\n=== 7. 탭1 · 연금·주택연금 반영 ===")
        set_money(page, "pension", 300)
        page.wait_for_timeout(150)
        p3 = fparams(4000000, pension=3000000, housing_on=False)
        expect(page, "#f-target", wonk(p3["target"]), "연금 300만 → 목표")
        if p3["target"] == 300000000:
            ok("연금 300만 → 투자 충분액 100만 → 목표 3억원")
        set_money(page, "pension", 0)
        page.wait_for_timeout(150)
        expect(page, "#f-target", wonk(1200000000), "연금 0 → 목표 12억원")
        if "연금을 넣으면 목표가 줄어요" in page.inner_text("#f-pension-badge"):
            ok("연금 0 배지 = '연금을 넣으면 목표가 줄어요'")
        else:
            fail("연금 0 배지 이상: " + page.inner_text("#f-pension-badge"))
        set_money(page, "pension", 150)
        page.wait_for_timeout(150)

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
        shot(page, "04b-free-whatif-housing-card.png", el=".whatif")

        page.locator(".whatif-card").nth(3).click()
        page.wait_for_timeout(300)
        if housing_on(page) and page.inner_text("#f-housing-state") == "켜짐":
            ok("4번째 카드 클릭 → 주택연금 토글 ON")
        else:
            fail("주택연금 What-If 클릭 후 토글 ON 실패")
        if page.evaluate("document.querySelector('#f-housing-body').hidden") is False:
            ok("주택연금 ON → 수령액 입력 펼쳐짐")
        else:
            fail("주택연금 ON 인데 수령액 입력이 접혀 있음")
        expect(page, "#f-target", wonk(pH["target"]), "주택연금 ON → 목표")
        if pH["target"] == 450000000:
            ok("주택연금 100만 ON → 월 150만 → 목표 4억 5,000만원")
        badgeH = page.inner_text("#f-pension-badge").replace("\n", " / ")
        if "7억 5,000만원 줄었어요" in badgeH and "62.5% 충당" in badgeH:
            ok("배지 = 목표 7억 5,000만원 감소 · 연금 62.5% 충당")
        else:
            fail("주택연금 ON 배지 이상: " + badgeH)
        if len(texts(page)) != 3:
            fail("주택연금 ON 이면 What-If 3종이어야 하는데 %d" % len(texts(page)))
        else:
            ok("주택연금 ON → What-If 3종")
        overflow(page, "탭1 주택연금 ON")
        blur(page)
        shot(page, "04c-free-housing-on.png")
        shot(page, "04e-free-housing-card.png", el="#f-pension-card")

        note("\n=== 8. 탭1 · 엣지: 연금만으로 생활비 충족 ===")
        set_money(page, "housing", 250)
        page.wait_for_timeout(200)
        pC = fparams(4000000, pension=1500000, housing=2500000, housing_on=True)
        if pC["need"] != 0:
            fail("테스트 세팅 오류: need=%s" % pC["need"])
        expect(page, "#f-target", "0원", "연금 >= 생활비 → 목표")
        expect(page, "#f-progress-lbl", "연금으로 충족", "진행 라벨")
        expect(page, "#f-period", "연금만으로 충족 🎉", "달성 기간 대신 충족 문구")
        expect(page, "#f-remain-lbl", "연금으로 전액 충당", "남은 금액")
        pw = page.evaluate("parseFloat(document.querySelector('#f-progress').style.width)")
        if abs(pw - 100) < 0.01:
            ok("목표 0원 → 프로그레스 100% (깨지지 않음)")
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
        if cv["paths"] >= 2 and not cv["nan"] and any("연금으로 충족" in t for t in cv["texts"]) and cv["span"] == "0 ~ 10년":
            ok("충족 상태 차트 안전 (목표 0원 라벨, NaN 없음, 축 10년 확보)")
        else:
            fail("충족 상태 차트 이상: " + json.dumps(cv, ensure_ascii=False))
        cw = texts(page)
        note("  What-If: " + str(cw))
        if len(cw) == 1 and "목표 생활비를 월 50만원 올리면" in cw[0]:
            ok("충족 상태 What-If = '생활비 +50만 올려도 되나' 카드 1종")
        else:
            fail("충족 상태 What-If 이상: " + str(cw))
        overflow(page, "탭1 연금만으로 충족")
        blur(page)
        shot(page, "04g-free-covered.png")

        note("\n=== 9. 탭1 · 경계값 ===")
        set_money(page, "housing", 50)
        set_money(page, "pension", 400)
        page.wait_for_timeout(200)
        expect(page, "#f-target", "0원", "연금 400만(주택 50만) → 목표")
        if "연금 월 450만원 ≥ 생활비 400만원" in page.inner_text("#f-pension-badge"):
            ok("연금 > 생활비 배지 = '연금만으로 생활비 충족! 🎉'")
        else:
            fail("연금 > 생활비 배지 이상: " + page.inner_text("#f-pension-badge"))
        set_housing(page, False)
        page.wait_for_timeout(180)
        expect(page, "#f-target", "0원", "주택연금 OFF · 연금 400만 == 생활비 → 목표")
        set_money(page, "living", 800)
        page.wait_for_timeout(150)
        pBig2 = fparams(8000000, pension=4000000)
        mBig2 = months_for(pBig2, 50000000, 1000000)
        expect(page, "#f-target", wonk(pBig2["target"]), "생활비 800만 · 연금 400만 → 목표")
        expect(page, "#f-period", "약 %s 후" % span(mBig2), "생활비 800만 → 기간")
        set_money(page, "living", 200)
        set_money(page, "pension", 200)
        expect(page, "#f-target", "0원", "생활비 200만 == 연금 200만 → 목표")
        set_money(page, "pension", 190)
        pTiny = fparams(2000000, pension=1900000)
        expect(page, "#f-target", wonk(pTiny["target"]), "연금 190만 → 목표 (10만 차이)")
        if pTiny["target"] == 30000000:
            ok("생활비 200만 − 연금 190만 = 10만 → 목표 3,000만원")
        overflow(page, "탭1 경계값")
        blur(page)

        note("\n=== 10. 탭1 · 기본값 복귀 + What-If 4종 계산·적용 ===")
        set_money(page, "living", 400)
        set_money(page, "pension", 150)
        set_money(page, "monthly", 100)
        set_money(page, "asset", 5000)
        set_housing(page, True)
        set_money(page, "housing", 100)
        set_housing(page, False)
        page.click('#f-presets .preset[data-rate="7"]')
        page.wait_for_timeout(280)
        expect(page, "#f-target", wonk(p0["target"]), "복귀 후 목표")
        expect(page, "#f-period", "약 %s 후" % span(m0), "복귀 후 기간")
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
            good = title in got and span(m0 - mm) + " 단축" in got and "약 " + span(mm) + " 후" in got
            if extra:
                good = good and ("목표 -" + extra) in got
            if good:
                ok("%s → %s 단축 · 약 %s 후%s" % (title, span(m0 - mm), span(mm), (" · 목표 -" + extra) if extra else ""))
            else:
                fail("What-If 계산 불일치: %r (기대 %s / %s 단축 / 약 %s 후)" % (got, title, span(m0 - mm), span(mm)))
        shot(page, "05-free-whatif.png", el=".whatif")

        note("\n--- What-If 적용 ---")
        page.locator(".whatif-card").nth(0).click()
        page.wait_for_timeout(260)
        if page.input_value("#f-monthly") == "130":
            ok("① 적용 → 매달 투자금 130만원")
        else:
            fail("① 적용 후 투자금 이상: %r" % page.input_value("#f-monthly"))
        expect(page, "#f-period", "약 %s 후" % span(m_add), "① 적용 후 기간")
        page.locator(".whatif-card").nth(2).click()
        page.wait_for_timeout(260)
        if page.input_value("#f-living") == "350" and page.inner_text("#f-target") == wonk(p_live["target"]):
            ok("③ 적용 → 생활비 350만원 · 목표 %s" % wonk(p_live["target"]))
        else:
            fail("③ 적용 후 값 이상: %r / %s" % (page.input_value("#f-living"), page.inner_text("#f-target")))
        if p_live["target"] == 600000000:
            ok("생활비 350만 − 연금 150만 = 200만 → 목표 6억원")
        page.locator(".whatif-card").nth(3).click()
        page.wait_for_timeout(320)
        if housing_on(page):
            ok("④ 주택연금 카드 적용 → 토글 ON (생활비 350만 기준)")
        else:
            fail("④ 주택연금 카드 적용 실패")
        expect(page, "#f-target", wonk(fparams(3500000, pension=1500000, housing=1000000, housing_on=True)["target"]),
               "생활비 350만 + 주택연금 ON → 목표")
        blur(page)
        shot(page, "05b-free-whatif-applied.png", full=True)
        set_housing(page, False)
        set_money(page, "living", 400)
        page.wait_for_timeout(150)

        note("\n=== 11. 탭1 · 수익률 프리셋 / 물가 토글 ===")
        page.click('#f-presets .preset[data-rate="4"]')
        page.wait_for_timeout(200)
        m4 = months_for(fparams(4000000, pension=1500000, rate=4), 50000000, 1300000)
        expect(page, "#f-period", "약 %s 후" % span(m4), "보수적 4%")
        page.click('#f-presets .preset[data-rate="10"]')
        page.wait_for_timeout(200)
        m10 = months_for(fparams(4000000, pension=1500000, rate=10), 50000000, 1300000)
        expect(page, "#f-period", "약 %s 후" % span(m10), "적극 10%")
        if page.evaluate("document.querySelector('#f-presets .preset.is-active').dataset.rate") == "10":
            ok("프리셋 활성 표시 = 적극")
        else:
            fail("프리셋 활성 표시가 적극이 아님")
        before = page.inner_text("#f-period")
        page.click("#f-infl")
        page.wait_for_timeout(220)
        mOff = months_for(fparams(4000000, pension=1500000, rate=10, infl=False), 50000000, 1300000)
        off = page.inner_text("#f-period")
        if off == "약 %s 후" % span(mOff) and off != before:
            ok("물가 무시 토글 → %s (명목 계산, 기간 짧아짐)" % off)
        else:
            fail("물가 토글 결과 이상: %s (기대 약 %s 후)" % (off, span(mOff)))
        if page.inner_text("#f-infl") == "물가 무시" and "명목" in page.inner_text("#f-rate-note"):
            ok("토글 라벨·설명이 물가 무시 상태로 바뀜")
        else:
            fail("토글 상태 표기 이상: %s / %s" % (page.inner_text("#f-infl"), page.inner_text("#f-rate-note")))
        if page.inner_text("#f-target") == wonk(fparams(4000000, pension=1500000)["target"]):
            ok("물가 토글은 목표 금액(오늘 가치)을 바꾸지 않음")
        overflow(page, "탭1 물가 토글 off")
        blur(page)
        shot(page, "07-free-inflation-off.png", el=".rate-card")
        page.click("#f-infl")
        page.wait_for_timeout(220)
        if "물가 2.5% 반영" in page.inner_text("#f-infl") and page.inner_text("#f-period") == before:
            ok("물가 토글 복귀 → " + page.inner_text("#f-period"))
        else:
            fail("물가 토글 복귀 실패")

        note("\n=== 12. 탭1 → 탭2 연동 (이 월 투자금으로 과거 10년) ===")
        page.click("#f-goto-dca")
        page.wait_for_timeout(380)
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

        note("\n=== 13. 탭2 · 월급 적립식 (3금액 × 3기간) ===")
        has_text(page, "탭2", ["그때부터 모았다면", "예적금", "S&P 500", "나스닥 100", "삼성전자"])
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

        note("\n--- 탭2 타임머신 배너 (기간·금액 연동) ---")
        SPX = {2016: 2238.83, 2021: 4769.83, 2023: 4769.83, 2026: 7222.54}
        page.click('#m3-amount button[data-amount="500000"]')
        page.click('#m3-years button[data-years="10"]')
        page.wait_for_timeout(320)

        def tm2():
            return page.evaluate("""() => ({
                span: document.querySelector('#m3-span').textContent,
                head: document.querySelector('#m3-head').textContent,
                start: document.querySelector('#m3-start-lbl').textContent,
                end: document.querySelector('#m3-end-lbl').textContent,
                count: document.querySelector('#m3-count').textContent,
                eyebrow: document.querySelector('#m3-result .result-eyebrow').textContent,
                hero: document.querySelector('#m3-result .result-hero').textContent,
                spark: {paths: document.querySelectorAll('#m3-spark path').length,
                        circle: document.querySelectorAll('#m3-spark circle').length,
                        move: document.querySelector('#m3-spark-move').textContent}
            })""")

        t10 = tm2()
        note("  " + json.dumps(t10, ensure_ascii=False))
        if t10["span"] == "2016.12 → 2026.12" and t10["start"] == "2016.12" and "2026.12.08" in t10["end"]:
            ok("10년 배너 = 2016.12 → 2026.12 · 종료 %s" % t10["end"])
        else:
            fail("10년 배너 기간 이상: %s" % json.dumps(t10, ensure_ascii=False))
        if t10["head"] == "10년 전으로 돌아가 매달 50만원씩 모았다면?":
            ok("10년 배너 카피 = " + t10["head"])
        else:
            fail("10년 배너 카피 이상: " + t10["head"])
        if t10["count"] == "120회 납입" and "2016.12 → 2026.12 · 120회 납입" in t10["eyebrow"]:
            ok("배너·결과 카드 납입 횟수 일치 = 120회")
        else:
            fail("납입 횟수 표기 이상: %r / %r" % (t10["count"], t10["eyebrow"]))
        if "지금 내 손에" in t10["hero"]:
            ok("결과 카드 히어로 = " + t10["hero"])
        else:
            fail("결과 카드 히어로 이상: " + t10["hero"])
        exp_move = (SPX[2026] / SPX[2016] - 1) * 100
        exp_txt = ("+" if exp_move > 0 else "") + "%.1f%%" % exp_move
        if t10["spark"]["paths"] == 2 and t10["spark"]["circle"] == 1 and t10["spark"]["move"] == exp_txt:
            ok("10년 미니 차트 = 영역+라인+끝점 · S&P 변화 %s (독립 계산 일치)" % exp_txt)
        else:
            fail("10년 미니 차트 이상: %s (기대 %s)" % (json.dumps(t10["spark"], ensure_ascii=False), exp_txt))

        page.click('#m3-years button[data-years="3"]')
        page.wait_for_timeout(300)
        t3 = tm2()
        note("  " + json.dumps(t3, ensure_ascii=False))
        if t3["span"] == "2023.12 → 2026.12" and t3["head"].startswith("3년 전으로 돌아가") \
                and t3["count"] == "36회 납입" and "2023.12 → 2026.12 · 36회 납입" in t3["eyebrow"]:
            ok("3년 선택 → 배너·결과 카드가 2023.12 기준으로 동시 갱신 (36회)")
        else:
            fail("3년 배너 연동 이상: %s" % json.dumps(t3, ensure_ascii=False))
        page.click('#m3-amount button[data-amount="1000000"]')
        page.wait_for_timeout(280)
        tAmt = tm2()
        if "매달 100만원씩 모았다면?" in tAmt["head"]:
            ok("금액 변경 → 배너 카피도 함께 갱신 = " + tAmt["head"])
        else:
            fail("금액 연동 카피 이상: " + tAmt["head"])
        if "매달 100만원씩 모아 지금 내 손에" in tAmt["hero"]:
            ok("결과 카드 히어로 금액도 갱신 = " + tAmt["hero"])
        else:
            fail("결과 카드 금액 불일치: " + tAmt["hero"])
        overflow(page, "탭2 타임머신 배너")
        page.click('#m3-amount button[data-amount="500000"]')
        page.click('#m3-years button[data-years="10"]')
        page.wait_for_timeout(320)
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

        note("\n=== 14. 탭3 · 소비 vs 주식 (4항목 × 4기간) ===")
        page.click('.seg-item[data-tab="spend"]')
        page.wait_for_timeout(250)
        has_text(page, "탭3", ["그 소비, 주식이었다면", "재미용 시뮬레이션이며 투자 권유가 아닙니다", "2026.12.08 현재가", "Google Finance"])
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

        note("\n--- 탭3 타임머신 배너 (항목·기간 연동) ---")

        def tm2spend():
            return page.evaluate("""() => ({
                span: document.querySelector('#m2-span').textContent,
                head: document.querySelector('#m2-head').textContent,
                sub: document.querySelector('#m2-banner .tm-sub').textContent,
                count: document.querySelector('#m2-count').textContent,
                eyebrow: document.querySelector('#m2-result .result-eyebrow').textContent,
                hero: document.querySelector('#m2-result .result-hero').textContent
            })""")

        page.click('[data-item="coffee"]')
        page.click('#m2-years button[data-years="3"]')
        page.wait_for_timeout(320)
        s3 = tm2spend()
        note("  " + json.dumps(s3, ensure_ascii=False))
        if s3["span"] == "2023.12 → 2026.12" and s3["head"] == "3년 전부터 커피값 대신 스타벅스 주식을 샀다면":
            ok("소비주식 배너 = 2023.12 → 2026.12 · " + s3["head"])
        else:
            fail("소비주식 배너 이상: %s" % json.dumps(s3, ensure_ascii=False))
        if s3["sub"] == "지금 내 손엔 얼마?" and s3["count"] == "36회 납입":
            ok("타임슬립 문장 + 36회 납입 표기")
        else:
            fail("타임슬립 문장/납입 표기 이상: %r / %r" % (s3["sub"], s3["count"]))
        if "2023.12 → 2026.12 · 36회 납입" in s3["eyebrow"] and "지금 내 손에" in s3["hero"]:
            ok("결과 카드 = " + s3["eyebrow"] + " / " + s3["hero"])
        else:
            fail("결과 카드 기간/히어로 이상: %r / %r" % (s3["eyebrow"], s3["hero"]))
        page.click('#m2-years button[data-years="10"]')
        page.wait_for_timeout(300)
        s10 = tm2spend()
        if s10["span"] == "2016.12 → 2026.12" and s10["head"].startswith("10년 전부터") and "120회 납입" in s10["eyebrow"]:
            ok("10년 선택 → 배너·결과 카드 2016.12 기준으로 동시 갱신")
        else:
            fail("10년 배너 연동 이상: %s" % json.dumps(s10, ensure_ascii=False))
        page.click('[data-item="iphone"]')
        page.wait_for_timeout(280)
        sIp = tm2spend()
        if "아이폰값 대신 애플 주식을 샀다면" in sIp["head"]:
            ok("항목 변경 → 배너 카피 갱신 = " + sIp["head"])
        else:
            fail("항목 연동 카피 이상: " + sIp["head"])
        overflow(page, "탭3 타임머신 배너")
        page.click('[data-item="coffee"]')
        page.click('#m2-years button[data-years="3"]')
        page.wait_for_timeout(300)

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

        note("\n=== 15. 탭4 · 폭락장 생존 ===")
        page.click('.seg-item[data-tab="crash"]')
        page.wait_for_timeout(250)
        has_text(page, "탭4", ["만약 그때 그 폭락장", "1,000만원", "2020 코로나 쇼크", "2022 금리 인상기", "2024 8월 블랙먼데이"])
        n_sc = page.locator("[data-scenario]").count()
        if n_sc == 3:
            ok("시나리오 카드 3개")
        else:
            fail("시나리오 카드 3개여야 하는데 %d" % n_sc)
        gos = page.locator(".scenario-go").all_inner_texts()
        note("  떠나기 버튼: " + str(gos))
        if gos == ["2020.02로 떠나기 →", "2021.11로 떠나기 →", "2024.07로 떠나기 →"]:
            ok("시나리오 버튼이 떠나는 시점을 명시 = " + gos[0])
        else:
            fail("시나리오 버튼 문구 이상: " + str(gos))
        overflow(page, "탭4 시나리오 목록")
        shot(page, "12-crash-scenarios.png")

        page.click('[data-scenario="covid"]')
        page.wait_for_timeout(300)
        has_text(page, "탭4 턴1", ["2020.02.24", "주말 사이 확진자가", "버티기", "물타기", "전량 손절", "멘탈 게이지"])
        tm1 = page.evaluate("""() => ({
            start: document.querySelector('#m1-tm-start').textContent,
            now: document.querySelector('#m1-tm-now').textContent,
            fill: document.querySelector('#m1-tm-fill').style.width
        })""")
        note("  타임머신 미니바: " + json.dumps(tm1, ensure_ascii=False))
        if tm1["start"] == "2020.02.19" and tm1["now"] == "2020.02.24" and tm1["fill"] == "16.7%":
            ok("플레이 화면 타임머신 바 = 2020.02.19 → 2020.02.24 (1/6)")
        else:
            fail("타임머신 미니바 이상: " + json.dumps(tm1, ensure_ascii=False))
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
        when = page.inner_text(".grade-when")
        if when == "2020.02.19 → 2020.03.23 · 6개 뉴스":
            ok("결과 카드에 시대 표기 = " + when)
        else:
            fail("결과 카드 시대 표기 이상: " + when)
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

        note("\n=== 16. 탭 왕복 상태 유지 (입력값·주택연금 포함) ===")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(250)
        if page.input_value("#f-living") == "400" and page.input_value("#f-pension") == "150":
            ok("탭1로 돌아와도 입력값 유지 (생활비 400 · 연금 150 · 주택연금 OFF)")
        else:
            fail("탭 왕복 후 탭1 상태 소실: %r / %r" % (page.input_value("#f-living"), page.input_value("#f-pension")))
        page.click("#f-housing")
        page.wait_for_timeout(250)
        if housing_on(page) and page.inner_text("#f-housing-state") == "켜짐":
            ok("주택연금 토글 ON 동작 (월 100만 반영)")
        else:
            fail("주택연금 토글 ON 실패")
        expect(page, "#f-target", wonk(fparams(4000000, pension=1500000, housing=1000000, housing_on=True)["target"]),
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

        note("\n=== 17. 터치 타깃 · 폰트 위계 · 여백 점검 ===")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(260)
        audit = page.evaluate("""() => {
            const skip = el => el.classList.contains('help') || el.classList.contains('toggle');
            const bad = [];
            document.querySelectorAll('button, [role=\"switch\"]').forEach(el => {
                const r = el.getBoundingClientRect();
                if (!r.width || !r.height) return;
                if (skip(el)) return;
                if (r.height < 40 || r.width < 40) bad.push((el.className || el.tagName) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
            });
            const helpEl = document.querySelector('.help');
            const toggleEl = document.querySelector('#f-housing');
            const numEl = document.querySelector('#f-living');
            const body = getComputedStyle(document.body);
            const title = getComputedStyle(document.querySelector('#tab-free .section-title'));
            const hero = getComputedStyle(document.querySelector('.fh-target'));
            return {
                bad: bad,
                helpHit: getComputedStyle(helpEl, '::after').inset,
                toggleHit: getComputedStyle(toggleEl, '::before').inset,
                bodyFont: body.fontSize,
                bodyLine: body.lineHeight,
                titleFont: title.fontSize,
                heroFont: hero.fontSize,
                numFont: getComputedStyle(numEl).fontSize,
                cardPad: getComputedStyle(document.querySelector('#tab-free .card')).padding
            };
        }""")
        note("  " + json.dumps(audit, ensure_ascii=False))
        if audit["bad"]:
            fail("40px 미만 터치 타깃: " + str(audit["bad"][:8]))
        else:
            ok("보이는 버튼 전부 40×40px 이상 (SNS 시 20px `?`는 ::after로 44px, 토글은 ::before로 확장)")
        if audit["helpHit"] not in ("", "auto", "0px") and audit["toggleHit"] not in ("", "auto", "0px"):
            ok("작은 `?`·토글은 히트 영역만 확장 (help %s / toggle %s)" % (audit["helpHit"], audit["toggleHit"]))
        else:
            fail("`?`·토글 히트 영역 확장 없음: %r / %r" % (audit["helpHit"], audit["toggleHit"]))
        if audit["bodyFont"] == "17px" and audit["titleFont"] == "21px" and audit["heroFont"] == "36px" and audit["numFont"] == "23px":
            ok("활자 위계 = 본문 17 / 탭 제목 21 / 히어로 36 / 금액 입력 23px")
        else:
            fail("활자 위계 이상: " + json.dumps(audit, ensure_ascii=False))
        overflow(page, "터치 타깃 점검 후 탭1")
        shot(page, "29-free-profile-top.png")

        note("\n=== 18. 콘솔/페이지 에러 ===")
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
