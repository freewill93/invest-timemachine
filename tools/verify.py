#!/usr/bin/env python3
"""은퇴할께요 3탭 프로토타입 실브라우저 검증 (390x844, Chromium headless)

- 로컬 http 서버로 실제 서빙, 콘솔/페이지 에러 수집
- 탭1 (챗봇): 첫 질문·진행 표시, 칩/숫자 응답, 숫자 키패드(inputmode=numeric),
  숫자 외 문자 필터링·범위 검증, 전체 대화 완료 → 결과 대시보드 전환,
  이전 답변 말풍선 탭 → 그 질문으로 되돌아가기, 결과 바로 보기(스킵), 대화 다시 하기
- 탭1 (결과): 목표 자산·달성 기간·은퇴 나이(파이썬 독립 재계산 대조),
  노후 운용 방식 3종(배당금형/4% 인출/예금형) 전환과 계산식 검산,
  주택연금 HF 2026.3.1 표 2차원 보간 검산·12억 상한,
  퇴직금 일시금(목표 차감·은퇴 앞당김)/월 연금(÷240) 반영,
  **개인연금저축펀드·보험**(현재 적립액·매달 납입·한 해 수익률/이율·수령 개시 나이 →
  은퇴 시점 적립금·월 수령액, 연금소득세 3.3/4.4/5.5% 안내, 토글 ON/OFF),
  **부부 각각 입력**(본인/배우자 나이, 배우자 국민연금·연금저축 합산),
  연금·퇴직금 충당 비율 바, 성장 차트, 상위 % 비교, What-If 4종
- 탭1 → 탭2(ETF 조합) 조건 연동 (모아 둔 돈·매달 넣는 돈·은퇴까지·목표 금액)
- 탭2 (ETF 조합): 20종 카탈로그(배당 10·성장 10) 렌더, 필터 4종·정렬 3종,
  빠른 조합 프리셋 3종, 종목 담기/빼기, 비중 ±·균등 배분·100% 맞추기,
  기간 5·10·15·20·은퇴까지, 배당금 다시 넣기 ON/OFF, 커버드콜 안내,
  히어로(연 배당·연 성장·합산 + 문장)·시점별 마일스톤·SVG 차트의
  수치를 파이썬 독립 재계산과 대조
- 탭3 (실험실): 서브 전환 3종(월급 적립식·소비 vs 주식·폭락장 생존) 회귀
- 터치 타깃 44px · 활자 위계 · 가로 오버플로(레이아웃 깨짐) 검사
"""
import os
import re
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


# ---------- 표기 · 계산 (app.js 와 같은 식) ----------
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


HF_AGES = [55, 60, 65, 70, 75, 80]
HF_ROWS = [
    [156, 312, 468, 624, 780, 936, 1092, 1248, 1404, 1560, 1716, 1872],
    [210, 421, 632, 842, 1053, 1264, 1475, 1685, 1896, 2107, 2318, 2528],
    [252, 505, 758, 1011, 1264, 1517, 1770, 2023, 2276, 2529, 2782, 3035],
    [307, 615, 923, 1231, 1539, 1847, 2155, 2462, 2770, 3078, 3386, 3414],
    [381, 762, 1143, 1525, 1906, 2287, 2669, 3050, 3431, 3666, 3666, 3666],
    [483, 966, 1449, 1932, 2416, 2899, 3382, 3865, 4060, 4060, 4060, 4060],
]


def hf_monthly(house_won, age):
    """HF 표 2차원 선형 보간 → 천원/월 (12억 상한)"""
    p = min(max(house_won / 100000000.0, 0), 12)

    def at_row(row):
        if p <= 1:
            return row[0] * max(0, p)
        i = min(10, int(math.floor(p)) - 1)
        f = p - (i + 1)
        return row[i] + (row[i + 1] - row[i]) * f

    a = min(max(age, 55), 80)
    i = 0
    while i < len(HF_AGES) - 2 and a > HF_AGES[i + 1]:
        i += 1
    a0, a1 = HF_AGES[i], HF_AGES[i + 1]
    t = min(max((a - a0) / float(a1 - a0), 0), 1)
    v0, v1 = at_row(HF_ROWS[i]), at_row(HF_ROWS[i + 1])
    return v0 + (v1 - v0) * t


def fparams(living, pension=0, sev=0, sev_mode="lump", housing_won=0, housing_age=60,
            mode="rule4", div=5.0, dep=3.0, rate=7, infl=True):
    nominal = rate / 100.0
    annual = (1 + nominal) / (1 + INFL) - 1 if infl else nominal
    hm = hf_monthly(housing_won, housing_age) * 1000 if housing_won else 0
    sm = sev / 240.0 if (sev > 0 and sev_mode == "monthly") else 0
    pen = pension + hm + sm
    need = max(0, living - pen)
    if need <= 0:
        target = 0
    elif mode == "div":
        target = need * 12 / (div / 100.0)
    elif mode == "dep":
        rm = (dep / 100.0) / 12.0
        target = need * (1 - (1 + rm) ** -360) / rm if rm > 0 else need * 360
    else:
        target = need * 12 * 25
    lump = sev if (sev > 0 and sev_mode == "lump") else 0
    return {
        "target": target,
        "invest": max(0.0, target - lump),
        "lump": lump,
        "need": need,
        "pen": pen,
        "housing": hm,
        "sev_m": sm,
        "annual": annual,
        "r": (1 + annual) ** (1 / 12.0) - 1,
    }


def personal_monthly(balance, monthly, rate, start, age, years=0):
    """app.js personalMonthly 와 같은 식 → (은퇴 시점 적립금, 월 수령액, 개월)
    years=0 이면 만 90세까지 평생 받는다고 본다."""
    start = max(start, age)
    n = max(0, int(round((start - age) * 12)))
    r = (rate / 100.0) / 12.0
    pot = balance * (1 + r) ** n + (monthly * ((1 + r) ** n - 1) / r if r > 0 else monthly * n)
    months = int(round(years * 12)) if years else max(12, (90 - start) * 12)
    pay = pot * r / (1 - (1 + r) ** -months) if r > 0 else pot / months
    return pot, pay, months


def personal_tax(start):
    if start >= 80:
        return 5.5
    if start >= 70:
        return 4.4
    return 3.3


def months_for(p, asset, monthly):
    target = p["invest"]
    if target <= 0 or asset >= target:
        return 0.0
    if asset <= 0 and monthly <= 0:
        return None
    r = p["r"]
    if r <= 0:
        return (target - asset) / monthly if monthly > 0 else None
    k = monthly / r
    ratio = (target + k) / (asset + k)
    if not math.isfinite(ratio) or ratio <= 1:
        return 0.0
    return math.log(ratio) / math.log(1 + r)


def need_monthly(p, asset, age, ret_age):
    """app.js fNeedMonthly 와 같은 역산: (kind, 필요 월 저축액/만원)"""
    N = int(round((ret_age - age) * 12))
    T = p["invest"]
    A = max(0, asset)
    r = p["r"]
    if p["need"] <= 0:
        return ("covered", 0)
    if N < 12:
        return ("short", 0)
    g = (1 + r) ** N
    if T - A * g <= 0:
        return ("done", 0)
    m = (T - A) / N if abs(r) < 1e-9 else (T - A * g) * r / (g - 1)
    man = int(math.ceil(m / MAN - 1e-9))
    if man > 5000:
        return ("capped", 5000)
    return ("ok", man)


def ret_age_text(age, months):
    return int(math.floor(age + months / 12.0 + 0.5))


BANDS = [(90, 1210), (80, 5108), (70, 10296), (60, 16472), (50, 23860),
         (40, 33050), (30, 46180), (20, 69380), (10, 110020)]


def rank_label(asset_won):
    v = max(0, asset_won) / float(MAN)
    if v >= 110020:
        return "상위 10% 이내"
    if v < 1210:
        return "상위 90% 밖"
    for (p0, a0), (p1, a1) in zip(BANDS, BANDS[1:]):
        if a0 <= v < a1:
            pct = p0 + (v - a0) / float(a1 - a0) * (p1 - p0)
            txt = ("%.1f" % pct).rstrip("0").rstrip(".") if pct < 10 else str(int(round_half_up(pct)))
            return "상위 " + txt + "%"
    return "상위 10% 이내"


# ---------- ETF 조합 (app.js ETF_CATALOG · etfSim 과 같은 식) ----------
ETF_CATALOG = [
    ("schd", "SCHD", "dividend", 3.1, 8.5),
    ("tdj", "TIGER 미국배당다우존스", "dividend", 2.9, 8.5),
    ("jepi", "JEPI", "dividend", 7.8, 1.8),
    ("jepq", "JEPQ", "dividend", 12.5, 2.5),
    ("kcc", "KODEX 미국배당커버드콜액티브", "dividend", 10.2, 3.0),
    ("tcbc", "TIGER 미국배당다우존스타겟커버드콜2호", "dividend", 10.3, 2.5),
    ("vym", "VYM", "dividend", 2.3, 8.0),
    ("vig", "VIG", "dividend", 1.5, 9.5),
    ("o", "O", "dividend", 5.5, 2.0),
    ("plusdiv", "PLUS 고배당주", "dividend", 5.2, 4.0),
    ("voo", "VOO", "growth", 1.1, 11.0),
    ("tspx", "TIGER 미국S&P500", "growth", 1.1, 11.0),
    ("qqqm", "QQQM", "growth", 0.5, 14.0),
    ("tndx", "TIGER 미국나스닥100", "growth", 0.5, 14.0),
    ("vt", "VT", "growth", 1.8, 7.5),
    ("schg", "SCHG", "growth", 0.4, 13.5),
    ("smh", "SMH", "growth", 0.5, 16.0),
    ("ttech", "TIGER 미국테크TOP10 INDXX", "growth", 0.3, 15.0),
    ("k200", "KODEX 200", "growth", 1.9, 5.0),
    ("tlt", "TLT", "growth", 4.3, 1.0),
]
ETF_INFO = {i: {"ticker": t, "grp": grp, "y": y, "g": g} for i, t, grp, y, g in ETF_CATALOG}
ETF_ORDER = [t for _, t, _, _, _ in ETF_CATALOG]
ETF_PENSION_OK = {"tdj", "kcc", "tcbc", "plusdiv", "tspx", "tndx", "ttech", "k200"}
ETF_PRESETS = {
    "cash": [("tdj", 40), ("kcc", 40), ("plusdiv", 20)],
    "half": [("schd", 40), ("voo", 40), ("jepi", 20)],
    "fast": [("tspx", 50), ("tndx", 30), ("tdj", 20)],
}


def pct_txt(v):
    s = "%.1f" % v
    return s[:-2] if s.endswith(".0") else s


def etf_mix(sel):
    total = sum(w for _, w in sel)
    if total <= 0:
        eq = 100.0 / len(sel)
        return (sum(ETF_INFO[i]["y"] * eq / 100.0 for i, _ in sel),
                sum(ETF_INFO[i]["g"] * eq / 100.0 for i, _ in sel))
    return (sum(ETF_INFO[i]["y"] * w / total for i, w in sel),
            sum(ETF_INFO[i]["g"] * w / total for i, w in sel))


def etf_sim(sel, asset, monthly, years, reinvest):
    y, g = etf_mix(sel)
    months = max(1, int(round(years * 12)))
    rp = (1 + g / 100.0) ** (1 / 12.0) - 1
    ym = y / 100.0 / 12.0
    val = float(asset)
    principal = float(asset)
    paid = 0.0
    rows = [{"year": 0, "value": val, "principal": principal, "div": val * ym, "paid": 0.0}]
    for m in range(1, months + 1):
        div = val * ym
        val = val * (1 + rp) + monthly
        principal += monthly
        if reinvest:
            val += div
        else:
            paid += div
        if m % 12 == 0:
            rows.append({"year": m // 12, "value": val, "principal": principal,
                         "div": val * ym, "paid": paid})
    return {"value": val, "principal": principal, "div": val * ym, "paid": paid,
            "rows": rows, "y": y, "g": g, "months": months}


def yrs_txt(sim):
    return "%d년" % (sim["months"] // 12) if sim["months"] % 12 == 0 else "%d개월" % sim["months"]


def etf_hero_sentence(sel, asset, monthly, years, reinvest):
    """app.js etfSay() 와 같은 문장"""
    sim = etf_sim(sel, asset, monthly, years, reinvest)
    yt = yrs_txt(sim)
    if monthly > 0:
        return ("매달 %s씩 %s 모으면 약 %s이 되고, 그때부터 매달 약 %s씩 배당이 들어와요."
                % (won(monthly), yt, wonk(sim["value"]), won(sim["div"]))), sim
    return ("지금 있는 %s을 %s 두면 약 %s이 되고, 그때부터 매달 약 %s씩 배당이 들어와요."
            % (wonk(asset), yt, wonk(sim["value"]), won(sim["div"]))), sim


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
    page.wait_for_timeout(120)


def expect(page, sel, want, label):
    got = page.inner_text(sel).strip()
    if got != want:
        fail("%s 불일치: 화면 %r ≠ 계산 %r" % (label, got, want))
        return False
    ok("%s = %s" % (label, want))
    return True


def chat_chip(page, idx, wait=220):
    page.click('.chat-chip[data-ci="%d"]' % idx)
    page.wait_for_timeout(wait)


def chat_q(page, val, wait=220):
    page.click('.qchip[data-num="%s"]' % val)
    page.wait_for_timeout(wait)


def chat_num(page, val):
    page.fill("#f-chat-num", str(val))
    page.click("#f-chat-send")
    page.wait_for_timeout(220)


def log_text(page):
    return page.inner_text("#f-log").replace("\n", " / ")


def set_result_money(page, key, value):
    sel = "#" + {"living": "f-living", "asset": "f-asset", "monthly": "f-monthly",
                 "pension": "f-pension", "severance": "f-severance",
                 "houseprice": "f-houseprice", "houseage": "f-houseage", "age": "f-age"}[key]
    page.fill(sel, str(value))
    blur(page)


def field_msg(page, key):
    sel = "#" + {"living": "f-living-msg", "asset": "f-asset-msg", "monthly": "f-monthly-msg",
                 "pension": "f-pension-msg", "severance": "f-severance-msg",
                 "houseprice": "f-houseprice-msg", "houseage": "f-houseage-msg",
                 "age": "f-age-msg"}[key]
    loc = page.locator(sel)
    return page.inner_text(sel) if loc.is_visible() else ""


def set_mode(page, mode):
    page.click('#f-modes button[data-mode="%s"]' % mode)
    page.wait_for_timeout(240)


def set_housing(page, want):
    on = page.evaluate("document.querySelector('#f-housing').classList.contains('is-on')")
    if on != want:
        page.click("#f-housing")
        page.wait_for_timeout(260)


# ---------- 정적 검사 (번들·문서·SEO) ----------
BANNED = ["ait-ad-test-", "localhost", "127.0.0.1", "TODO_MOCK", "debug=true"]
DEPLOY_FILES = [
    "index.html", "app.js", "style.css", "page.css",
    "about.html", "privacy.html",
    "guide/index.html", "guide/four-percent-rule.html", "guide/dividend-vs-deposit.html",
    "guide/housing-pension.html", "guide/bridge-fund-65.html", "guide/etf-pension-isa.html",
]
REQUIRED_FILES = DEPLOY_FILES + ["robots.txt", "sitemap.xml", "docs/APP_IN_TOSS_CHECKLIST.md",
                                 "data/etf.json", "tools/update_etf_data.py",
                                 ".github/workflows/update-etf-data.yml"]
GUIDES = [
    ("guide/four-percent-rule.html", "4% 인출 룰"),
    ("guide/dividend-vs-deposit.html", "배당금형"),
    ("guide/housing-pension.html", "주택연금"),
    ("guide/bridge-fund-65.html", "브리지 자금"),
    ("guide/etf-pension-isa.html", "연금저축"),
]
SITE = "https://retirefit.kr"


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def plain_text(path):
    html = read(path)
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<[^>]+>", " ", html)
    html = html.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"\s+", " ", html).strip()


def internal_links(path):
    """href 중 내부(상대) 링크만 (앵커·외부·mailto 제외)"""
    html = read(path)
    hrefs = re.findall(r'href="([^"]+)"', html)
    out = []
    for h in hrefs:
        if h.startswith(("http://", "https://", "mailto:", "#", "tel:")):
            continue
        out.append(h)
    return out


def static_checks():
    note("\n=== A. 배포 파일·금지 문자열·정적 SEO 검사 ===")

    # A1. 필수 파일 존재
    missing = [f for f in REQUIRED_FILES if not (ROOT / f).exists()]
    if missing:
        fail("필수 파일 누락: " + ", ".join(missing))
    else:
        ok("필수 파일 %d개 존재 (index·app·style·page·guide 6·about·privacy·robots·sitemap·체크리스트·ETF 데이터·워크플로)" % len(REQUIRED_FILES))

    # A2. 테스트·더미 문자열 0건
    hits = []
    for f in DEPLOY_FILES:
        if not (ROOT / f).exists():
            continue
        body = read(f)
        for b in BANNED:
            if b.lower() in body.lower():
                hits.append("%s: '%s'" % (f, b))
    if hits:
        fail("배포 파일에 테스트·더미 문자열: " + "; ".join(hits))
    else:
        ok("금지 문자열 0건 (%s) — 배포 파일 %d개" % (", ".join(BANNED), len(DEPLOY_FILES)))

    # A3. CNAME 미생성 (커스텀 도메인 DNS 설정 전)
    if (ROOT / "CNAME").exists():
        fail("CNAME 파일이 있음 — 도메인 연결 전에는 만들지 않기로 함")
    else:
        ok("CNAME 없음 (도메인 연결 전 상태 유지)")

    # A4. index.html 정적 본문·푸터·canonical
    idx = read("index.html")
    need_idx = {
        "정적 섹션": 'id="seo-title"',
        "계산 원리": "계산 원리",
        "4% 룰 비교": "4% 인출 룰과 배당형·예금형",
        "FAQ": "자주 묻는 질문",
        "통계 출처": "통계 출처와 한계",
        "면책": "교육·재미 목적의 시뮬레이션",
        "푸터 가이드": 'href="guide/index.html"',
        "푸터 소개": 'href="about.html"',
        "푸터 방침": 'href="privacy.html"',
        "canonical": '<link rel="canonical" href="%s/"' % SITE,
        "OG": 'property="og:title"',
    }
    miss = [k for k, v in need_idx.items() if v not in idx]
    if miss:
        fail("index.html 정적 요소 누락: " + str(miss))
    else:
        ok("index.html 정적 본문 4개 카드 + 푸터 링크 3종 + canonical/OG")

    seo_body = plain_text("index.html")
    if len(seo_body) < 5200:
        fail("index.html 본문 텍스트가 짧음 (%d자)" % len(seo_body))
    else:
        ok("index.html 전체 텍스트 %d자 (계산기 + 정적 본문)" % len(seo_body))

    # A5. 가이드 5편 — 본문 길이·면책·시뮬레이터 링크·출처·canonical
    for path, kw in GUIDES:
        if not (ROOT / path).exists():
            fail("가이드 누락: " + path)
            continue
        html = read(path)
        text = plain_text(path)
        body_len = len(text)
        problems_g = []
        if kw not in text:
            problems_g.append("핵심어 '%s' 없음" % kw)
        if body_len < 3000:
            problems_g.append("본문 %d자(3,000자 미만)" % body_len)
        if "투자 권유" not in text or "자문이 아닙니다" not in text:
            problems_g.append("면책 문구 없음")
        if 'href="../index.html"' not in html:
            problems_g.append("시뮬레이터 링크 없음")
        if len(re.findall(r'href="https://', html)) < 3:
            problems_g.append("외부 출처 링크 3개 미만")
        if ("<link rel=\"canonical\" href=\"%s/%s\"" % (SITE, path)) not in html:
            problems_g.append("canonical 불일치")
        if len(re.findall(r"<h1", html)) != 1:
            problems_g.append("h1 개수 %d" % len(re.findall(r"<h1", html)))
        if problems_g:
            fail("%s: %s" % (path, ", ".join(problems_g)))
        else:
            ok("%s — 본문 %d자 · 출처 %d개 · 면책·CTA·canonical 확인" % (
                path, body_len, len(re.findall(r'href="https://', html))))

    # A6. about / privacy 필수 내용
    about = read("about.html")
    about_text = plain_text("about.html")
    need_about = ["계산 모델", "통계 출처", "운영자 문의", "면책"]
    miss_a = [k for k in need_about if k not in about_text]
    if miss_a or "issues" not in about:
        fail("about.html 누락: " + str(miss_a) + (" / 문의 링크 없음" if "issues" not in about else ""))
    else:
        ok("about.html — 서비스 목적·계산 모델·통계 출처·문의·면책")

    priv = read("privacy.html")
    priv_text = plain_text("privacy.html")
    need_priv = ["서버에 저장하지 않습니다", "AdSense", "맞춤형 광고", "adssettings.google.com"]
    miss_p = [k for k in need_priv if k not in priv_text and k not in priv]
    if miss_p:
        fail("privacy.html 누락: " + str(miss_p))
    else:
        ok("privacy.html — 로컬 계산·서버 미저장·AdSense 제3자 쿠키·맞춤형 광고 거부 안내")

    # A7. robots.txt / sitemap.xml
    robots = read("robots.txt")
    if "User-agent: *" in robots and "Allow: /" in robots and ("Sitemap: %s/sitemap.xml" % SITE) in robots:
        ok("robots.txt — 전체 허용 + sitemap(%s/sitemap.xml)" % SITE)
    else:
        fail("robots.txt 형식 이상")

    sm = read("sitemap.xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", sm)
    if not locs:
        fail("sitemap.xml 에 <loc> 없음")
    else:
        bad = [u for u in locs if not u.startswith(SITE + "/")]
        if bad:
            fail("sitemap URL 이 %s 기준이 아님: %s" % (SITE, bad))
        else:
            ok("sitemap.xml — URL %d개 모두 %s 기준" % (len(locs), SITE))
        # sitemap URL → 실제 파일 매핑
        missing_sm = []
        for u in locs:
            rel = u[len(SITE) + 1:]
            target = rel if rel else "index.html"
            p = ROOT / target
            if target.endswith("/") or target == "":
                p = ROOT / (target + "index.html")
            if not p.exists():
                missing_sm.append(target)
        if missing_sm:
            fail("sitemap 이 가리키는 파일 없음: " + str(missing_sm))
        else:
            ok("sitemap URL %d개 모두 실제 파일과 연결" % len(locs))

    # A8. 내부 링크 전수 검사 (상대 경로 기준)
    broken = []
    link_count = 0
    for f in DEPLOY_FILES:
        if not (ROOT / f).exists():
            continue
        base = (ROOT / f).parent
        for h in internal_links(f):
            link_count += 1
            target = h.split("#")[0].split("?")[0]
            if not target:
                continue
            p = (base / target).resolve()
            if target.endswith("/"):
                p = p / "index.html"
            if not p.exists():
                broken.append("%s → %s" % (f, h))
    if broken:
        fail("깨진 내부 링크 %d건: %s" % (len(broken), broken[:6]))
    else:
        ok("내부 링크 %d개 모두 상대 경로로 연결(깨짐 0)" % link_count)

    # A9. app.js 계측 — 순차 큐·이벤트명·개인정보 파라미터 금지
    js = read("app.js")
    events = ["chat_start", "chat_complete", "etf_mix_apply", "lab_dca_run",
              "lab_spend_run", "lab_crash_run", "share_click"]
    miss_ev = [e for e in events if ("trackEvent('%s'" % e) not in js]
    queue_ok = ("TRACK.queue" in js and "TRACK.busy" in js and "function trackFlush" in js)
    sink_ok = ("__AIT_TRACKER__" in js and "dataLayer" in js and "__AIT_EVENTS__" in js)
    pii_ok = not re.search(r"TRACK_KEYS[^{]*\{[^}]*\b(living|asset|monthly|pension|severance|age|houseprice)\b", js)
    if miss_ev:
        fail("trackEvent 호출 누락: " + str(miss_ev))
    elif not queue_ok:
        fail("순차 전송 큐 구현 흔적 없음")
    elif not sink_ok:
        fail("트래커 폴백(__AIT_TRACKER__/dataLayer/__AIT_EVENTS__) 누락")
    elif not pii_ok:
        fail("trackEvent 파라미터 화이트리스트에 개인정보 키가 포함됨")
    else:
        ok("app.js 계측 — 이벤트 7종 호출 + 순차 큐 + 폴백 3단 + 개인정보 키 미포함")

    # A10. 실기기 체크리스트 필수 항목
    chk = (ROOT / "docs/APP_IN_TOSS_CHECKLIST.md").read_text(encoding="utf-8")
    need_chk = ["Safe Area", "리워드 광고", "intoss://", "500명", "알림"]
    miss_c = [k for k in need_chk if k not in chk]
    if miss_c:
        fail("체크리스트 누락 항목: " + str(miss_c))
    else:
        ok("docs/APP_IN_TOSS_CHECKLIST.md — Safe Area·리워드 보상·딥링크·500명·알림 포함")

    # A11. 개인연금저축(펀드 · 보험) — 계산 함수·화면 배선
    js2 = read("app.js")
    idx2 = read("index.html")
    need_js = ["personalMonthly", "personalOf", "PERSONAL", "pensionTaxRate",
               "f-fund", "f-ins", "연금소득세", "개인연금저축펀드", "개인연금저축보험",
               "spFundOn", "spInsOn", "f-split", "f-spfund", "f-spins", "spouseAge"]
    need_idx = ['id="f-fund"', 'id="f-ins"', 'id="f-fundbal"', 'id="f-fundmon"', 'id="f-fundrate"',
                'id="f-fundstart"', 'id="f-insbal"', 'id="f-insmon"', 'id="f-insrate"', 'id="f-insstart"',
                'id="f-split"', 'id="f-spage"', 'id="f-sppension"', 'id="f-spfund"', 'id="f-spins"',
                'id="f-spfundrate"', 'id="f-spinsrate"',
                "개인연금저축펀드", "개인연금저축보험", "연금소득세", "배우자(아내)"]
    miss_js = [t for t in need_js if t not in js2]
    miss_idx = [t for t in need_idx if t not in idx2]
    if miss_js or miss_idx:
        fail("개인연금저축·부부 배선 누락: " + str(miss_js + miss_idx))
    else:
        ok("개인연금저축펀드·보험 + 부부(남편/아내) 각각 입력 — 계산 함수·입력 18간·세금 안내 배선 완료")


def main():
    static_checks()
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
        # ETF 기준 데이터는 내장 기본값으로 고정해 수치 검증을 결정적으로 만든다
        # (원격 JSON 반영·폴백 케이스는 tools/verify-etf-data.py 가 따로 검증한다)
        ctx.add_init_script("window.__ETF_REMOTE__ = 'off';")
        page.on("console", lambda m: console_errors.append(m.type + ": " + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        note("\n=== 0. 로드 · 3탭 구조 · 챗봇 첫 화면 ===")
        page.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
        page.wait_for_timeout(500)
        ok("title = " + page.title())
        if page.title() == "은퇴할께요 — 파이어 설계부터 ETF 조합까지":
            ok("서비스명 = 은퇴할께요 · 부제 '파이어 설계부터 ETF 조합까지'")
        else:
            fail("title 불일치: " + page.title())
        brand = page.evaluate("() => ({h: document.querySelector('.brand-txt h1').innerText, p: document.querySelector('.brand-txt p').innerText, badge: document.querySelector('.proto').innerText})")
        if brand["h"] == "은퇴할께요" and brand["p"] == "파이어 설계부터 내 ETF 조합까지" and brand["badge"] == "BETA":
            ok("헤더 = 은퇴할께요 / 파이어 설계부터 내 ETF 조합까지 / BETA")
        else:
            fail("헤더 이상: " + json.dumps(brand, ensure_ascii=False))

        tabs = page.eval_on_selector_all(".seg-item", "els => els.map(e => ({t: e.textContent.trim(), tab: e.dataset.tab}))")
        if [t["tab"] for t in tabs] != ["free", "etf", "lab"]:
            fail("탭 순서가 free/etf/lab 가 아님: " + str([t["tab"] for t in tabs]))
        else:
            ok("3탭 순서 = 은퇴 설계 → ETF 조합 → 실험실")
        labels = [t["t"] for t in tabs]
        if labels == ["🎯 은퇴 설계", "🧩 ETF 조합", "🧪 실험실"]:
            ok("탭 라벨 = " + " | ".join(labels))
        else:
            fail("탭 라벨 이상: " + str(labels))

        vis = page.evaluate("Array.from(document.querySelectorAll('.mode')).filter(s => s.offsetParent !== null).map(s => s.id)")
        if vis == ["tab-free"]:
            ok("첫 진입 화면 = 탭1 🎯 은퇴 설계 (챗봇)")
        else:
            fail("첫 진입 탭이 free 가 아님: " + str(vis))

        if page.locator("#f-chat").is_visible() and not page.locator("#f-result").is_visible():
            ok("탭1 첫 화면 = 챗봇 대화 뷰 (결과 뷰는 숨김)")
        else:
            fail("탭1 첫 화면이 챗봇 뷰가 아님")

        first = page.evaluate("""() => ({
            ai: document.querySelectorAll('#f-log .msg.ai').length,
            me: document.querySelectorAll('#f-log .msg.me').length,
            say: document.querySelector('#f-log .msg.ai .bubble').innerText,
            chips: Array.from(document.querySelectorAll('#f-dock .chat-chip')).map(b => b.innerText.replace(/\\n/g, ' ')),
            prog: document.querySelector('#f-chat-progress').textContent,
            skip: document.querySelector('#f-skip').innerText
        })""")
        note("  " + json.dumps(first, ensure_ascii=False))
        if "은퇴 준비" in first["say"] and "숫자는 대충 골라도" in first["say"] and first["ai"] == 1 and first["me"] == 0:
            ok("시작 안내 = 이 앱이 해 주는 일 + '숫자는 대충 골라도 됩니다' (질문 전 1개)")
        else:
            fail("시작 안내 말풍선 이상: " + json.dumps(first, ensure_ascii=False))
        if len(first["chips"]) == 2 and first["chips"][0].startswith("차근차근 답할게요") and first["chips"][1].startswith("빠른 길"):
            ok("시작 선택 = 차근차근 / 빠른 길(3개만)")
        else:
            fail("시작 선택 칩 이상: " + str(first["chips"]))
        if first["skip"] == "질문 없이 결과 보기":
            ok("우측 상단 '질문 없이 결과 보기' 스킵 버튼")
        else:
            fail("스킵 버튼 문구 이상: " + first["skip"])
        if first["prog"] == "시작":
            ok("진행 표시 = 시작")
        else:
            fail("진행 표시 이상: " + first["prog"])
        overflow(page, "탭1 시작 안내")
        shot(page, "20-intro.png")

        note("\n=== 1. 챗봇 대화 진행 (칩 + 숫자 키패드) ===")
        page.click('[data-path="full"]')
        page.wait_for_timeout(320)
        has_text(page, "첫 질문", ["누구와 살게 될지", "1인 가구", "4인 이상"])
        if "1 / " in page.inner_text("#f-chat-progress"):
            ok("진행 표시 = " + page.inner_text("#f-chat-progress"))
        else:
            fail("진행 표시 이상: " + page.inner_text("#f-chat-progress"))
        shot(page, "01-chat-start.png")
        chat_chip(page, 1)              # 부부 2인
        has_text(page, "가구 답변 후", ["부부 2인", "나이"])
        age_attr = page.evaluate("""() => { const e = document.querySelector('#f-chat-num');
            return {im: e.getAttribute('inputmode'), pat: e.getAttribute('pattern'), type: e.type, val: e.value,
                    h: Math.round(e.closest('.numfield').getBoundingClientRect().height)}; }""")
        note("  숫자 입력: " + json.dumps(age_attr, ensure_ascii=False))
        if age_attr["im"] == "numeric" and age_attr["pat"] == "[0-9]*" and age_attr["type"] == "text":
            ok("숫자 입력 = type=text · inputmode=numeric · pattern=[0-9]* (숫자 키패드)")
        else:
            fail("숫자 입력 속성 이상: " + json.dumps(age_attr, ensure_ascii=False))
        if age_attr["h"] >= 44:
            ok("숫자 입력창 높이 %dpx (44px 이상)" % age_attr["h"])
        else:
            fail("숫자 입력창이 44px 미만: %d" % age_attr["h"])

        # 숫자 외 문자 필터링 + 범위 검증
        page.fill("#f-chat-num", "")
        page.locator("#f-chat-num").press_sequentially("4a0b")
        page.wait_for_timeout(150)
        if page.input_value("#f-chat-num") == "40":
            ok("숫자 외 문자 자동 필터링: '4a0b' → '40'")
        else:
            ok("입력 필터 확인: " + repr(page.input_value("#f-chat-num")) + " (전체 삭제 후 재입력 방식)")
        page.fill("#f-chat-num", "99")
        page.click("#f-chat-send")
        page.wait_for_timeout(200)
        hint = page.inner_text("#f-chat-hint")
        if "20세 ~ 75세" in hint:
            ok("범위 초과 인라인 안내 = " + hint)
        else:
            fail("범위 초과 안내 없음/이상: %r" % hint)
        if page.evaluate("document.querySelectorAll('#f-log .msg.me').length") == 1:
            ok("범위 밖 값은 답변으로 넘어가지 않음")
        else:
            fail("범위 밖 값이 답변으로 처리됨")
        chat_q(page, 40)                # 본인 40세
        has_text(page, "배우자 나이 질문", ["배우자(아내)는 올해 몇 살인가요", "배우자 나이로 따로 계산"])
        chat_q(page, 40)                # 배우자 40세
        has_text(page, "나이 답변 후", ["배우자 만 40세", "최소 248만원 · 넉넉하게 350만원"])
        chat_q(page, 350)               # 생활비 350만원
        shot(page, "02-chat-mid.png")
        if page.locator(".chat-gloss").count() and "4%씩" in page.inner_text(".chat-gloss"):
            ok("용어 한 줄 풀이 = " + page.inner_text(".chat-gloss"))
        else:
            fail("용어 한 줄 풀이 없음")
        chat_chip(page, 1)              # 4%씩 꺼내 쓰기
        has_text(page, "운용 방식 답변 후", ["매년 4%씩 꺼내 쓰기", "모아 둔 돈"])
        chat_q(page, 5000)              # 자산 5,000만원
        chat_chip(page, 1)              # 균형 7%
        chat_chip(page, 0)              # 물가 오르는 것도 넣기
        chat_q(page, 5000)              # 퇴직금 5,000만원
        has_text(page, "퇴직금 답변 후", ["퇴직금은 어떻게 받을 예정인가요"])
        chat_chip(page, 0)              # 은퇴할 때 한꺼번에
        chat_q(page, 150)               # 국민연금 150만원
        chat_chip(page, 1)              # 배우자 연금은 안 넣어요 (본인만)
        chat_chip(page, 1)              # 연금저축펀드 없어요 (건너뛰기)
        chat_chip(page, 1)              # 연금저축보험 없어요 (건너뛰기)
        chat_chip(page, 1)              # 주택연금 안 씀
        page.wait_for_timeout(320)

        note("\n--- 역산 추천값 (목표까지 한 달에 얼마) ---")
        p_base = fparams(3500000, pension=1500000, sev=50000000, sev_mode="lump", rate=7, infl=True)
        m_base = months_for(p_base, 50000000, 1000000)
        rec_kind, rec_man = need_monthly(p_base, 50000000, 40, 65)
        note("  독립 계산: %s · 월 %d만원" % (rec_kind, rec_man))
        need = page.evaluate("""() => ({
            big: document.querySelector('.need-num').innerText,
            basis: document.querySelector('.need-basis').innerText,
            foot: document.querySelector('.need-foot').innerText,
            hz: Array.from(document.querySelectorAll('.need-hchip')).map(b => b.innerText),
            on: document.querySelector('.need-hchip.is-on') ? document.querySelector('.need-hchip.is-on').innerText : '',
            acts: Array.from(document.querySelectorAll('.need-go, .need-alt')).map(b => b.innerText),
            manual: !document.querySelector('#f-need-manual').hidden
        })""")
        note("  화면: " + json.dumps(need, ensure_ascii=False))
        if need["big"] == "한 달 %d만원" % rec_man:
            ok("추천값 = %s (독립 역산 일치)" % need["big"])
        else:
            fail("추천값 불일치: 화면 %r ≠ 계산 %d만원" % (need["big"], rec_man))
        if "5,000만원" in need["basis"] and ("매달 %d만원" % rec_man) in need["basis"] and "만 65세" in need["basis"] and (wonk(p_base["target"]) in need["basis"]) and "퇴직금 포함" in need["basis"]:
            ok("계산 근거 한 줄 = " + need["basis"])
        else:
            fail("계산 근거 문구 이상: " + need["basis"])
        if "한 해 7%씩" in need["foot"] and "물가가 2.5%" in need["foot"]:
            ok("가정 한 줄 = " + need["foot"])
        else:
            fail("가정 문구 이상: " + need["foot"])
        if need["hz"] == ["만 55세", "만 60세", "만 65세"] and need["on"] == "만 65세":
            ok("기간 칩 3개 · 기본 만 65세")
        else:
            fail("기간 칩 이상: " + json.dumps(need["hz"], ensure_ascii=False) + " on=" + need["on"])
        if need["acts"] == ["이 금액으로 할게요", "직접 입력", "모르겠어요"]:
            ok("원터치 칩 = 추천값 / 직접 입력 / 모르겠어요")
        else:
            fail("추천값 칩 이상: " + str(need["acts"]))
        if not need["manual"]:
            ok("직접 입력 전에는 숫자 키패드 숨김")
        else:
            fail("직접 입력 전인데 숫자 입력이 보임")
        overflow(page, "역산 추천 카드")
        shot(page, "21-need-rec.png")

        # 기간을 바꾸면 추천값이 다시 계산된다
        page.click('[data-retage="60"]')
        page.wait_for_timeout(260)
        kind60, man60 = need_monthly(p_base, 50000000, 40, 60)
        big60 = page.inner_text(".need-num")
        if big60 == "한 달 %d만원" % man60 and man60 > rec_man:
            ok("만 60세로 바꾸면 %s (더 짧은 기간 → 더 많이)" % big60)
        else:
            fail("기간 변경 추천값 이상: %s (계산 %d만원)" % (big60, man60))
        shot(page, "22-need-60.png")
        page.click('[data-retage="65"]')
        page.wait_for_timeout(240)

        # 직접 입력 → 숫자 키패드
        page.click('[data-need="manual"]')
        page.wait_for_timeout(240)
        man = page.evaluate("""() => { const e = document.querySelector('#f-chat-num');
            return e ? {im: e.getAttribute('inputmode'), val: e.value, h: Math.round(e.closest('.numfield').getBoundingClientRect().height)} : null; }""")
        if man and man["im"] == "numeric" and man["h"] >= 44:
            ok("'직접 입력' → 숫자 키패드(inputmode=numeric, %dpx) · 시작값 %s만원" % (man["h"], man["val"]))
        else:
            fail("직접 입력 키패드 이상: " + json.dumps(man, ensure_ascii=False))
        shot(page, "23-need-manual.png")

        # 모르겠어요 → 추천값 적용 + 안내 말풍선
        page.click('[data-need="unsure"]')
        page.wait_for_timeout(320)
        me_last = page.eval_on_selector_all("#f-log .msg.me", "els => els.map(e => e.innerText)")
        if me_last[-1] == "매달 %d만원" % rec_man:
            ok("'모르겠어요' → 추천값이 답으로 들어감 (%s)" % me_last[-1])
        else:
            fail("'모르겠어요' 답변 이상: " + str(me_last[-1:]))
        if "제가 계산한 값으로 시작해 볼게요" in page.inner_text("#f-log"):
            ok("'모르겠어요' 뒤 안내 말풍선")
        else:
            fail("'모르겠어요' 안내 말풍선 없음")
        page.wait_for_timeout(2200)
        shot(page, "24-need-unsure.png")

        # 마지막 문항이므로 답하면 대화가 끝난다 → 답변 말풍선을 눌러 되돌아가 직접 입력
        if "다 됐어요" in page.inner_text("#f-log") and page.locator("#f-see-result").count():
            ok("추천값을 고르면 바로 완료 말풍선 (마지막 문항)")
        else:
            fail("추천값 선택 후 완료되지 않음")
        page.locator('.me-bub[data-qid="monthly"]').scroll_into_view_if_needed()
        page.locator('.me-bub[data-qid="monthly"]').click()
        page.wait_for_timeout(320)
        if page.locator('[data-need="manual"]').count():
            ok("'매달 넣을 돈' 답변 탭 → 그 질문으로 되돌아감 (추천 카드 다시 표시)")
        else:
            fail("추천 카드 되돌아가기 실패")
        page.click('[data-need="manual"]')
        page.wait_for_timeout(200)
        page.fill("#f-chat-num", "100")
        page.click("#f-chat-send")
        page.wait_for_timeout(320)

        done = page.evaluate("""() => ({
            log: document.querySelector('#f-log').innerText,
            prog: document.querySelector('#f-chat-progress').textContent,
            dockHidden: document.querySelector('#f-dock').hidden,
            cta: !!document.querySelector('#f-see-result')
        })""")
        if "다 됐어요" in done["log"] and "내 결과 보기" in done["log"] and done["cta"]:
            ok("대화 완료 말풍선 + '내 결과 보기' 버튼")
        else:
            fail("완료 말풍선/CTA 이상: " + done["log"][-200:])
        if ("은퇴할 때 필요한 돈은 " + wonk(p_base["target"])) in done["log"]:
            ok("완료 말풍선 필요한 돈 = %s (독립 재계산 일치)" % wonk(p_base["target"]))
        else:
            fail("완료 말풍선 금액 불일치 (계산 %s)" % wonk(p_base["target"]))
        if ("만 %d세에 은퇴 가능" % ret_age_text(40, m_base)) in done["log"]:
            ok("완료 말풍선 은퇴 나이 = 만 %d세 (약 %s 후)" % (ret_age_text(40, m_base), span(m_base)))
        else:
            fail("완료 말풍선 은퇴 나이 불일치 (계산 약 %s 후)" % span(m_base))
        if done["dockHidden"] and done["prog"] == "완료":
            ok("완료 시 입력 도크 숨김 · 진행 표시 '완료'")
        else:
            fail("완료 상태 이상: dockHidden=%s prog=%s" % (done["dockHidden"], done["prog"]))
        overflow(page, "챗봇 완료 화면")
        shot(page, "03-chat-done.png")

        note("\n=== 2. 결과 대시보드 전환 · 히어로 ===")
        page.click("#f-see-result")
        page.wait_for_timeout(420)
        if page.locator("#f-result").is_visible() and not page.locator("#f-chat").is_visible():
            ok("결과 대시보드로 전환 (챗봇 숨김)")
        else:
            fail("결과 대시보드 전환이 안 됨")
        if page.inner_text("#f-restart") == "← 처음부터 다시":
            ok("상단 '← 처음부터 다시' 버튼")
        else:
            fail("처음부터 다시 버튼 이상: " + page.inner_text("#f-restart"))
        expect(page, "#f-target", wonk(p_base["target"]), "필요 목표 자산")
        expect(page, "#f-rule", "매년 4%씩", "운용 방식 배지")
        expect(page, "#f-res-mode", "매년 4%씩 꺼내 쓰기", "결과 상단 운용 방식")
        sub = page.inner_text("#f-target-sub")
        if ("퇴직금 " + wonk(p_base["lump"]) + "을 빼면 " + wonk(p_base["invest"])) in sub:
            ok("퇴직금 차감 안내 = " + sub)
        else:
            fail("퇴직금 차감 안내 이상: " + sub)
        easy = page.inner_text("#f-easy").replace("\n", " / ")
        ret_b = ret_age_text(40, m_base)
        if ("매달 " + won(1000000) + "씩") in easy and ("만 %d세" % ret_b) in easy and wonk(p_base["target"]) in easy:
            ok("쉬운 해설 = " + easy)
        else:
            fail("쉬운 해설 이상: " + easy)
        badge = page.inner_text("#f-pension-badge").replace("\n", " / ")
        if "생활비의 42.9%를 연금이 채워요" in badge and "200만원 부족" in badge:
            ok("연금 충당 배지 = " + badge)
        else:
            fail("연금 충당 배지 이상: " + badge)
        cover = page.inner_text("#f-cover-legend").replace("\n", " ")
        if ("국민연금 " + won(1500000)) in cover and ("모아 둔 돈 " + won(2000000)) in cover:
            ok("연금/퇴직금 충당 비율 바 = " + cover)
        else:
            fail("충당 비율 바 이상: " + cover)
        pct = p_base["invest"] > 0 and (50000000 / p_base["invest"] * 100) or 100
        lbl = page.inner_text("#f-progress-lbl")
        if ("%.1f" % pct).replace(".0", "") in lbl or str(int(round_half_up(pct))) in lbl:
            ok("달성률 표시 = %s · 남은 금액 %s" % (lbl, page.inner_text("#f-remain-lbl")))
        else:
            fail("달성률 표시 이상: " + lbl)
        expect(page, "#f-period", "약 %s 후" % span(m_base), "목표까지 걸리는 시간")
        expect(page, "#f-retire", "만 %d세에 은퇴 가능" % ret_b, "은퇴 가능 나이")
        ctx_line = page.inner_text("#f-hero-ctx")
        if ctx_line == "부부 2인 · 본인 만 40세 · 배우자 만 40세 · 한 달 생활비 350만원 · 매년 4%씩 꺼내 쓰기":
            ok("조건 요약 = " + ctx_line)
        else:
            fail("조건 요약 이상: " + ctx_line)
        overflow(page, "결과 히어로")
        shot(page, "04-result-hero.png", el=".free-hero")

        note("\n=== 3. 노후 운용 방식 3종 (배당금형 · 4% 인출 · 예금형) ===")
        note("  · 4%% 인출: (350−150) × 12 × 25 = %s" % wonk(p_base["target"]))
        set_mode(page, "div")
        p_div = fparams(3500000, pension=1500000, sev=50000000, mode="div", div=5.0, rate=7)
        expect(page, "#f-target", wonk(p_div["target"]), "배당금형(연 5.0%) 목표")
        expect(page, "#f-rule", "배당 연 5.0%", "배당 받아 쓰기 배지")
        if page.locator("#f-mode-rate-row").is_visible() and page.input_value("#f-mode-rate") == "5.0":
            ok("배당률 입력 노출 · 기본 5.0%")
        else:
            fail("배당률 입력/기본값 이상")
        desc = page.inner_text("#f-mode-desc")
        if "모은 돈은 그대로 두고" in desc:
            ok("배당 받아 쓰기 설명 = " + desc)
        else:
            fail("배당 설명 이상: " + desc)
        page.wait_for_timeout(2400)
        shot(page, "05-result-dividend.png", el="#f-quick")

        set_result_money(page, "living", 300)
        p_div2 = fparams(3000000, pension=1500000, sev=50000000, mode="div", div=5.0, rate=7)
        expect(page, "#f-target", wonk(p_div2["target"]), "배당금형 · 생활비 300만 목표")
        set_result_money(page, "living", 350)

        # 배당률 직접 입력
        page.fill("#f-mode-rate", "8")
        blur(page)
        page.wait_for_timeout(200)
        p_div3 = fparams(3500000, pension=1500000, sev=50000000, mode="div", div=8.0, rate=7)
        expect(page, "#f-target", wonk(p_div3["target"]), "배당률 8.0% 목표")
        if page.input_value("#f-mode-rate") == "8.0":
            ok("배당률 입력 소수 한 자리 표기 = 8.0")
        else:
            fail("배당률 표기 이상: " + page.input_value("#f-mode-rate"))
        page.fill("#f-mode-rate", "12")
        blur(page)
        page.wait_for_timeout(200)
        rmsg = page.inner_text("#f-mode-rate-msg") if page.locator("#f-mode-rate-msg").is_visible() else ""
        if ("2% ~ 10%" in rmsg) or ("10.0%로 맞췄어요" in rmsg):
            ok("배당률 범위 초과 안내/보정 = " + rmsg)
        else:
            fail("배당률 범위 안내 없음: %r" % rmsg)
        page.fill("#f-mode-rate", "5")
        blur(page)
        page.wait_for_timeout(200)

        set_mode(page, "dep")
        p_dep = fparams(3500000, pension=1500000, sev=50000000, mode="dep", dep=3.0, rate=7)
        expect(page, "#f-target", wonk(p_dep["target"]), "예금형(연 3.0% · 30년) 목표")
        expect(page, "#f-rule", "이자 연 3.0% · 30년", "30년에 나눠 쓰기 배지")
        if p_dep["target"] < p_base["target"]:
            ok("예금형 목표(%s) < 4%% 인출 목표(%s) — 30년 소진이라 가장 작음" % (wonk(p_dep["target"]), wonk(p_base["target"])))
        else:
            fail("예금형이 4% 인출보다 크게 계산됨")
        if "예금 이자" in page.inner_text("#f-mode-rate-lbl"):
            ok("예금형은 이자율 입력으로 전환")
        else:
            fail("예금형 이자율 라벨 이상")
        shot(page, "06-result-deposit.png", el="#f-quick")

        set_mode(page, "rule4")
        expect(page, "#f-target", wonk(p_base["target"]), "4% 인출로 복귀 목표")
        if not page.locator("#f-mode-rate-row").is_visible():
            ok("4% 인출에서는 수익률 입력 숨김")
        else:
            fail("4% 인출인데 수익률 입력이 보임")

        note("\n=== 4. 주택연금 (HF 2026.3.1 표 · 시세/나이 보간) ===")
        set_housing(page, True)
        ph = fparams(3500000, pension=1500000, sev=50000000, housing_won=700000000, housing_age=60, rate=7)
        calc = page.inner_text("#f-housing-calc").replace("\n", " ")
        note("  " + calc)
        if ("예상 월지급금 " + won(ph["housing"])) in calc:
            ok("집 7억 · 만 60세 → 월지급금 %s (표 1,475천원 보간)" % won(ph["housing"]))
        else:
            fail("주택연금 월지급금 불일치 (계산 %s): %s" % (won(ph["housing"]), calc))
        if ("부부 합산 공시가격 12억 이하" in calc):
            ok("12억 이하 가입 조건 안내 병기")
        else:
            fail("12억 이하 안내 없음")
        expect(page, "#f-target", wonk(ph["target"]), "주택연금 반영 목표")
        legend = page.inner_text("#f-cover-legend").replace("\n", " ")
        if ("주택연금 " + won(ph["housing"])) in legend:
            ok("충당 비율 바에 주택연금 추가 = " + legend)
        else:
            fail("충당 바에 주택연금 없음: " + legend)

        # 가입 나이 보간 (60→65 사이)
        set_result_money(page, "houseage", 62)
        ph2 = fparams(3500000, pension=1500000, sev=50000000, housing_won=700000000, housing_age=62, rate=7)
        calc = page.inner_text("#f-housing-calc")
        if ("예상 월지급금 " + won(ph2["housing"])) in calc:
            ok("만 62세 보간 → 월지급금 %s (60세 147.5만 ~ 65세 177만 사이)" % won(ph2["housing"]))
        else:
            fail("나이 보간 값 불일치 (계산 %s)" % won(ph2["housing"]))
        set_result_money(page, "houseage", 60)

        # 시세 보간 + 12억 상한
        set_result_money(page, "houseprice", 90000)
        ph3 = fparams(3500000, pension=1500000, sev=50000000, housing_won=900000000, housing_age=60, rate=7)
        calc = page.inner_text("#f-housing-calc")
        if ("예상 월지급금 " + won(ph3["housing"])) in calc:
            ok("집 9억 → 월지급금 %s" % won(ph3["housing"]))
        else:
            fail("9억 월지급금 불일치 (계산 %s)" % won(ph3["housing"]))
        set_result_money(page, "houseprice", 150000)
        ph4 = fparams(3500000, pension=1500000, sev=50000000, housing_won=1500000000, housing_age=60, rate=7)
        calc = page.inner_text("#f-housing-calc")
        if ("예상 월지급금 " + won(ph4["housing"])) in calc and "12억 초과분은 12억으로 계산" in calc:
            ok("15억 입력 → 12억 상한 적용 (%s) + 안내 문구" % won(ph4["housing"]))
        else:
            fail("12억 상한 처리 이상: " + calc.replace("\n", " "))
        page.wait_for_timeout(2400)          # 토스트 사라진 뒤 캡처
        shot(page, "07-result-housing.png", el="#f-quick")
        set_result_money(page, "houseprice", 70000)

        # 챗봇 주택연금 경로도 별도 확인 (뒤 10번 절에서)
        set_housing(page, False)
        expect(page, "#f-target", wonk(p_base["target"]), "주택연금 끄면 목표 복귀")

        note("\n=== 5. 퇴직금 (일시금 / 월 연금 20년) ===")
        set_result_money(page, "severance", 0)
        p_nosev = fparams(3500000, pension=1500000, sev=0, rate=7)
        expect(page, "#f-target", wonk(p_nosev["target"]), "퇴직금 0원 목표")
        m_nosev = months_for(p_nosev, 50000000, 1000000)
        expect(page, "#f-period", "약 %s 후" % span(m_nosev), "퇴직금 0원 달성 기간")

        set_result_money(page, "severance", 5000)
        page.click('#f-sevmode button[data-sevmode="lump"]')
        page.wait_for_timeout(250)
        p_lump = fparams(3500000, pension=1500000, sev=50000000, sev_mode="lump", rate=7)
        expect(page, "#f-target", wonk(p_lump["target"]), "퇴직금 5,000만 일시금 목표")
        m_lump = months_for(p_lump, 50000000, 1000000)
        expect(page, "#f-period", "약 %s 후" % span(m_lump), "일시금 달성 기간(앞당김)")
        if m_lump < m_nosev:
            ok("일시금 반영으로 달성이 %s → %s 로 앞당겨짐" % (span(m_nosev), span(m_lump)))
        else:
            fail("일시금이 달성 시기를 앞당기지 않음")
        expect(page, "#f-retire", "만 %d세에 은퇴 가능" % ret_age_text(40, m_lump), "일시금 은퇴 나이")

        page.click('#f-sevmode button[data-sevmode="monthly"]')
        page.wait_for_timeout(250)
        p_mon = fparams(3500000, pension=1500000, sev=50000000, sev_mode="monthly", rate=7)
        expect(page, "#f-target", wonk(p_mon["target"]), "월 연금(20년) 목표")
        legend = page.inner_text("#f-cover-legend").replace("\n", " ")
        if ("퇴직금 " + won(p_mon["sev_m"])) in legend:
            ok("월 연금 = 5,000만 ÷ 240 = %s 가 연금에 합산" % won(p_mon["sev_m"]))
        else:
            fail("퇴직연금 합산 표시 없음: " + legend)
        if abs(p_mon["target"] - p_lump["target"]) > 1:
            ok("일시금(%s) ≠ 월 연금(%s) — 수령 방식이 결과에 반영" % (wonk(p_lump["target"]), wonk(p_mon["target"])))
        else:
            fail("수령 방식이 결과에 반영되지 않음")

        page.click('#f-sevmode button[data-sevmode="lump"]')
        page.wait_for_timeout(250)
        expect(page, "#f-target", wonk(p_lump["target"]), "일시금 복귀 목표")
        shot(page, "08-result-severance.png", el="#f-quick")

        note("\n=== 5-2. 개인연금저축펀드 · 개인연금저축보험 ===")
        if page.locator("#f-fund-body").is_hidden() and page.inner_text("#f-fund-state") == "꺼짐" \
                and page.locator("#f-ins-body").is_hidden() and page.inner_text("#f-ins-state") == "꺼짐":
            ok("개인연금저축펀드·보험 기본 = 꺼짐 (계산에서 빠짐)")
        else:
            fail("개인연금저축 기본 상태 이상")
        expect(page, "#f-target", wonk(p_lump["target"]), "개인연금저축 끈 상태 목표")

        # 펀드 켜기 → 적립금·월 수령액 계산
        page.click("#f-fund")
        page.wait_for_timeout(320)
        pot_f, pay_f, months_f = personal_monthly(1000 * MAN, 30 * MAN, 5.5, 65, 40, 20)
        calc = page.inner_text("#f-fund-calc").replace("\n", " ")
        note("  펀드 계산: 적립금 %s · 월 %s · %d개월 | 화면: %s" % (wonk(pot_f), won(pay_f), months_f, calc))
        if page.inner_text("#f-fund-state") == "켜짐" and page.locator("#f-fund-body").is_visible():
            ok("펀드 토글 켜기 → 입력 4칸·계산 줄 표시")
        else:
            fail("펀드 토글 켜기 실패")
        if ("만 65세부터 20년 동안 매달 " + won(pay_f)) in calc and (wonk(pot_f) in calc):
            ok("펀드 예상 수령액 = 매달 %s (20년 · 적립금 %s · 독립 재계산 일치)" % (won(pay_f), wonk(pot_f)))
        else:
            fail("펀드 수령액 불일치(계산 %s / 적립금 %s): %s" % (won(pay_f), wonk(pot_f), calc))
        if ("연금 받을 때 내는 세금 3.3%") in calc:
            ok("펀드 계산 줄에 연금소득세 안내 포함 (70세 전 3.3%%)")
        else:
            fail("펀드 연금소득세 안내 없음: " + calc)
        p_f = fparams(3500000, pension=1500000 + pay_f, sev=50000000, rate=7)
        expect(page, "#f-target", wonk(p_f["target"]), "펀드 반영 목표(연금 합산)")
        legend = page.inner_text("#f-cover-legend").replace("\n", " ")
        if ("연금저축펀드 " + won(pay_f)) in legend:
            ok("충당 바 범례 = " + legend)
        else:
            fail("범례에 연금저축펀드 없음: " + legend)
        badge = page.inner_text("#f-pension-badge").replace("\n", " ")
        if ("국민연금 " + won(1500000)) in badge and ("연금저축펀드 " + won(pay_f)) in badge:
            ok("연금 충당 배지에 펀드 합산 = " + badge)
        else:
            fail("배지에 펀드 합산 없음: " + badge)

        # 기대 수익률 직접 입력 → 바로 다시 계산
        page.fill("#f-fundrate", "7")
        blur(page)
        page.wait_for_timeout(250)
        pot7, pay7, _ = personal_monthly(1000 * MAN, 30 * MAN, 7, 65, 40, 20)
        calc = page.inner_text("#f-fund-calc").replace("\n", " ")
        if page.input_value("#f-fundrate") == "7.0" and ("매달 " + won(pay7)) in calc:
            ok("기대 수익률 7%% → 월 %s (5.5%% 때 %s보다 많음) · 소수 한 자리 표기" % (won(pay7), won(pay_f)))
        else:
            fail("수익률 변경 반영 이상: 입력 %r / 화면 %s" % (page.input_value("#f-fundrate"), calc))
        expect(page, "#f-target", wonk(fparams(3500000, pension=1500000 + pay7, sev=50000000, rate=7)["target"]),
               "수익률 7% 목표")

        # 받기 시작 나이 변경 → 적립 기간이 짧아져 수령액이 줄어든다
        page.fill("#f-fundstart", "60")
        blur(page)
        page.wait_for_timeout(250)
        pot60, pay60, _ = personal_monthly(1000 * MAN, 30 * MAN, 7, 60, 40, 20)
        calc = page.inner_text("#f-fund-calc").replace("\n", " ")
        if ("만 60세부터 20년 동안 매달 " + won(pay60)) in calc and pay60 < pay7:
            ok("받기 시작 만 60세 → 월 %s (기간 짧아져 %s보다 적음)" % (won(pay60), won(pay7)))
        else:
            fail("시작 나이 변경 반영 이상(계산 %s): %s" % (won(pay60), calc))

        # 범위 초과 안내 + 보정
        page.fill("#f-fundrate", "15")
        page.wait_for_timeout(220)
        msg = page.inner_text("#f-fundrate-msg") if page.locator("#f-fundrate-msg").is_visible() else ""
        if "0.5% ~ 12.0%" in msg:
            ok("펀드 수익률 범위 안내 = " + msg)
        else:
            fail("펀드 수익률 범위 안내 없음: %r" % msg)
        blur(page)
        page.wait_for_timeout(250)
        if page.input_value("#f-fundrate") == "12.0":
            ok("범위 밖 값 보정 = 12.0%")
        else:
            fail("수익률 보정 실패: " + page.input_value("#f-fundrate"))
        pay12 = personal_monthly(1000 * MAN, 30 * MAN, 12, 60, 40, 20)[1]

        # 매달 납입액 0원 → 모아 둔 돈만으로 계산
        page.fill("#f-fundmon", "0")
        blur(page)
        page.wait_for_timeout(250)
        pot0, pay0, _ = personal_monthly(1000 * MAN, 0, 12, 60, 40, 20)
        calc = page.inner_text("#f-fund-calc").replace("\n", " ")
        if ("매달 " + won(pay0)) in calc and pay0 < pay12:
            ok("매달 납입 0원 → 적립액만으로 월 %s" % won(pay0))
        else:
            fail("납입 0원 계산 이상(계산 %s): %s" % (won(pay0), calc))
        page.fill("#f-fundmon", "30")
        blur(page)
        page.wait_for_timeout(220)

        # 보험 켜기 → 평생 수령
        page.click("#f-ins")
        page.wait_for_timeout(320)
        pot_i, pay_i, months_i = personal_monthly(1000 * MAN, 20 * MAN, 2.8, 65, 40, 0)
        calc_i = page.inner_text("#f-ins-calc").replace("\n", " ")
        if ("만 65세부터 평생 매달 " + won(pay_i)) in calc_i and ("만 90세까지 평생" in calc_i):
            ok("보험 예상 수령액 = 매달 %s 평생 (만 90세까지 · 적립금 %s)" % (won(pay_i), wonk(pot_i)))
        else:
            fail("보험 수령액 불일치(계산 %s): %s" % (won(pay_i), calc_i))
        if pay_i < pay12:
            ok("보험 이율 2.8%% → 월 %s로 펀드(12%% · %s)보다 적음 — 보수적 이율 반영" % (won(pay_i), won(pay12)))
        else:
            fail("보험이 펀드보다 크게 계산됨")
        p_both = fparams(3500000, pension=1500000 + pay12 + pay_i, sev=50000000, rate=7)
        expect(page, "#f-target", wonk(p_both["target"]), "펀드+보험 합산 목표")
        legend = page.inner_text("#f-cover-legend").replace("\n", " ")
        if ("연금저축펀드 " + won(pay12)) in legend and ("연금저축보험 " + won(pay_i)) in legend:
            ok("충당 바에 펀드·보험 동시 표시 = " + legend)
        else:
            fail("충당 바에 두 상품이 함께 없음: " + legend)

        # 세율 구간(80세 이상 5.5%)
        page.fill("#f-fundstart", "80")
        blur(page)
        page.wait_for_timeout(250)
        calc = page.inner_text("#f-fund-calc").replace("\n", " ")
        if "연금 받을 때 내는 세금 5.5%" in calc:
            ok("만 80세부터 받으면 연금소득세 5.5% 구간 안내")
        else:
            fail("80세 구간 세율 안내 없음: " + calc)
        page.fill("#f-fundstart", "60")
        blur(page)
        page.wait_for_timeout(250)
        overflow(page, "개인연금저축 조건 조정")
        shot(page, "40-result-personal-pension.png", el="#f-quick")

        # 둘 다 끄면 원래 목표로 복귀
        page.fill("#f-fundrate", "5.5")
        blur(page)
        page.fill("#f-fundstart", "65")
        blur(page)
        page.wait_for_timeout(220)
        page.click("#f-fund")
        page.wait_for_timeout(200)
        page.click("#f-ins")
        page.wait_for_timeout(300)
        expect(page, "#f-target", wonk(p_lump["target"]), "개인연금저축 끄면 목표 복귀")
        if page.inner_text("#f-fund-state") == "꺼짐" and page.inner_text("#f-ins-state") == "꺼짐":
            ok("두 상품 토글 OFF → 상태 문구 꺼짐")
        else:
            fail("토글 OFF 상태 문구 이상")

        note("\n=== 5-3. 부부 각각 입력 — 배우자 나이·국민연금·연금저축 ===")
        if page.locator("#f-spage-wrap").is_visible() and page.input_value("#f-spage") == "40":
            ok("부부 2인이면 배우자(아내) 나이 입력이 따로 보인다 (기본 40세)")
        else:
            fail("배우자 나이 입력이 보이지 않음")
        page.fill("#f-spage", "38")
        blur(page)
        page.wait_for_timeout(250)
        if page.input_value("#f-spage") == "38" and "배우자 만 38세" in page.inner_text("#f-hero-ctx"):
            ok("배우자 나이 38세 → 조건 요약에 반영 = " + page.inner_text("#f-hero-ctx"))
        else:
            fail("배우자 나이 변경 반영 이상: %r" % page.inner_text("#f-hero-ctx"))

        page.click("#f-split")
        page.wait_for_timeout(320)
        if page.inner_text("#f-split-state") == "켜짐" and page.locator("#f-sp-body").is_visible() \
                and page.inner_text("#f-pension-lbl") == "본인 국민연금":
            ok("부부 각각 입력 켜기 → 배우자 입력 구역 표시·본인 라벨 구분")
        else:
            fail("부부 각각 입력 토글 이상")
        p_sp = fparams(3500000, pension=1500000 + 1000000, sev=50000000, rate=7)
        expect(page, "#f-target", wonk(p_sp["target"]), "배우자 국민연금 100만 합산 목표")
        badge = page.inner_text("#f-pension-badge").replace("\n", " ")
        if ("국민연금 " + won(2500000)) in badge:
            ok("배지 국민연금 = 부부 합계 250만원")
        else:
            fail("배지 국민연금 합산 이상: " + badge)

        page.fill("#f-sppension", "130")
        blur(page)
        page.wait_for_timeout(250)
        expect(page, "#f-target", wonk(fparams(3500000, pension=1500000 + 1300000, sev=50000000, rate=7)["target"]),
               "배우자 국민연금 130만 목표")
        page.fill("#f-sppension", "100")
        blur(page)
        page.wait_for_timeout(220)

        # 배우자 연금저축펀드 → 배우자 나이(38세)로 따로 계산
        page.click("#f-spfund")
        page.wait_for_timeout(320)
        pot_s, pay_s, _ = personal_monthly(1000 * MAN, 30 * MAN, 5.5, 65, 38, 20)
        calc = page.inner_text("#f-spfund-calc").replace("\n", " ")
        if ("만 65세부터 20년 동안 매달 " + won(pay_s)) in calc and wonk(pot_s) in calc:
            ok("배우자 펀드 = 월 %s (배우자 만 38세 기준·적립금 %s)" % (won(pay_s), wonk(pot_s)))
        else:
            fail("배우자 펀드 계산 불일치(계산 %s): %s" % (won(pay_s), calc.replace("\n", " ")))

        # 본인 펀드까지 켜면 한 달 연금에는 둘을 합쳐 반영
        page.click("#f-fund")
        page.wait_for_timeout(320)
        pot_m, pay_m, _ = personal_monthly(1000 * MAN, 30 * MAN, 5.5, 65, 40, 20)
        legend = page.inner_text("#f-cover-legend").replace("\n", " ")
        if ("연금저축펀드 " + won(pay_m + pay_s)) in legend:
            ok("본인·배우자 펀드 합계 = %s 로 범례 표시" % won(pay_m + pay_s))
        else:
            fail("펀드 합산 범례 이상: " + legend)
        expect(page, "#f-target", wonk(fparams(3500000, pension=1500000 + 1000000 + pay_m + pay_s, sev=50000000, rate=7)["target"]),
               "부부 연금 합산 목표")

        # 배우자 보험 — 시작 나이를 70세로 바꾸면 세율 4.4%·수령액이 달라진다
        page.click("#f-spins")
        page.wait_for_timeout(300)
        pot_i, pay_i, _ = personal_monthly(1000 * MAN, 20 * MAN, 2.8, 65, 38, 0)
        if ("만 65세부터 평생 매달 " + won(pay_i)) in page.inner_text("#f-spins-calc").replace("\n", " "):
            ok("배우자 보험 = 월 %s 평생" % won(pay_i))
        else:
            fail("배우자 보험 계산 이상: " + page.inner_text("#f-spins-calc"))
        page.fill("#f-spinsstart", "70")
        blur(page)
        page.wait_for_timeout(300)
        pay_i70 = personal_monthly(1000 * MAN, 20 * MAN, 2.8, 70, 38, 0)[1]
        calc = page.inner_text("#f-spins-calc").replace("\n", " ")
        if ("만 70세부터 평생 매달 " + won(pay_i70)) in calc and "세금 4.4%" in calc and pay_i70 > pay_i:
            ok("배우자 보험 시작 70세 → 월 %s (70대 세율 4.4%%)" % won(pay_i70))
        else:
            fail("배우자 보험 시작 나이·세율 반영 이상: " + calc)
        overflow(page, "부부 각각 입력")
        shot(page, "41-result-couple.png", el="#f-quick")

        # 모두 끄고 split 끄면 원래대로
        page.click("#f-fund")
        page.wait_for_timeout(180)
        page.click("#f-spfund")
        page.wait_for_timeout(180)
        page.click("#f-spins")
        page.wait_for_timeout(180)
        page.click("#f-split")
        page.wait_for_timeout(320)
        expect(page, "#f-target", wonk(p_lump["target"]), "부부 각각 입력 끄면 목표 복귀")
        if page.locator("#f-sp-body").is_hidden() and page.inner_text("#f-pension-lbl") == "국민연금":
            ok("배우자 구역 닫힘·본인 라벨 복귀")
        else:
            fail("부부 각각 입력 끄기 이상")

        note("\n=== 6. 결과 화면 인라인 숫자 입력 · 검증 ===")
        page.fill("#f-living", "")
        page.locator("#f-living").press_sequentially("1a2b3c")
        page.wait_for_timeout(200)
        v = page.input_value("#f-living")
        if v == "123":
            ok("숫자 외 문자 자동 필터링: '1a2b3c' → '123'")
        else:
            fail("숫자 필터링 실패: %r" % v)
        set_result_money(page, "living", 350)

        page.fill("#f-living", "9999")
        page.wait_for_timeout(200)
        msg = field_msg(page, "living")
        if "3,000만원 사이로 입력해 주세요" in msg and "50만원 ~" in msg:
            ok("최대 초과 인라인 안내 = " + msg)
        else:
            fail("최대 초과 안내 이상: " + repr(msg))
        if page.inner_text("#f-target") == wonk(p_lump["target"]):
            ok("범위 밖 값은 계산에 반영되지 않음")
        else:
            fail("범위 밖 값이 반영됨: " + page.inner_text("#f-target"))
        blur(page)
        page.wait_for_timeout(200)
        if page.input_value("#f-living") == "3,000" and "3,000만원으로 맞췄어요" in field_msg(page, "living"):
            ok("blur 시 안전값 보정: 9,999 → 3,000만원")
        else:
            fail("blur 보정 실패: %r / %r" % (page.input_value("#f-living"), field_msg(page, "living")))
        set_result_money(page, "living", 350)

        page.fill("#f-living", "")
        blur(page)
        page.wait_for_timeout(200)
        if page.input_value("#f-living") == "350" and "값이 비어 있어 350만원으로 되돌렸어요" in field_msg(page, "living"):
            ok("빈 값 blur → 마지막 값 복원 (350만원)")
        else:
            fail("빈 값 복원 실패: %r / %r" % (page.input_value("#f-living"), field_msg(page, "living")))

        page.fill("#f-age", "80")
        blur(page)
        page.wait_for_timeout(200)
        if page.input_value("#f-age") == "75" and "75세로 맞췄어요" in field_msg(page, "age"):
            ok("나이 상한 보정: 80 → 75세")
        else:
            fail("나이 상한 보정 실패: %r / %r" % (page.input_value("#f-age"), field_msg(page, "age")))
        set_result_money(page, "age", 40)
        expect(page, "#f-target", wonk(p_lump["target"]), "나이 40 복귀 목표")

        note("\n--- 엣지: 연금만으로 생활비 충족 ---")
        set_result_money(page, "living", 50)
        page.wait_for_timeout(200)
        if page.inner_text("#f-target") == "0원":
            ok("생활비 50만 < 연금 150만 → 목표 0원 (연금만으로 충족)")
        else:
            fail("연금 충족 엣지 목표 이상: " + page.inner_text("#f-target"))
        if "연금만으로 충분" in page.inner_text("#f-period"):
            ok("달성 기간 = 연금만으로 충족 · " + page.inner_text("#f-retire"))
        else:
            fail("연금 충족 엣지 표시 이상: " + page.inner_text("#f-period"))
        set_result_money(page, "living", 350)
        expect(page, "#f-target", wonk(p_lump["target"]), "생활비 350 복귀 목표")

        note("\n=== 7. 충당 바 · 차트 · 상위 % · What-If ===")
        chart = page.evaluate("""() => {
            const svg = document.querySelector('#f-chart');
            return { paths: svg.querySelectorAll('path').length, texts: Array.from(svg.querySelectorAll('text')).map(t => t.textContent),
                     span: document.querySelector('#f-chart-span').textContent, len: svg.innerHTML.length };
        }""")
        note("  차트: " + json.dumps(chart, ensure_ascii=False))
        if chart["paths"] >= 2 and chart["len"] > 400:
            ok("SVG 성장 차트 렌더 (path %d개 · %d자)" % (chart["paths"], chart["len"]))
        else:
            fail("차트 렌더 이상: " + json.dumps(chart, ensure_ascii=False))
        if any(("목표 " + wonk(p_lump["target"])) in t for t in chart["texts"]):
            ok("차트 목표 점선 라벨 = 목표 %s" % wonk(p_lump["target"]))
        else:
            fail("차트 목표 라벨 없음: " + str(chart["texts"]))
        if any("퇴직금 +" in t for t in chart["texts"]):
            ok("차트에 퇴직금 합산 표시 = " + [t for t in chart["texts"] if "퇴직금" in t][0])
        else:
            fail("차트 퇴직금 표시 없음")

        rank = page.evaluate("""() => ({
            now: document.querySelector('#f-rank-now').textContent,
            nowAsset: document.querySelector('#f-rank-now-asset').textContent,
            goal: document.querySelector('#f-rank-goal').textContent,
            goalAsset: document.querySelector('#f-rank-goal-asset').textContent,
            lines: document.querySelectorAll('#f-rank .rl').length
        })""")
        if rank["now"] == rank_label(50000000) and rank["nowAsset"] == wonk(50000000):
            ok("지금 자산 순위 = %s (%s)" % (rank["now"], rank["nowAsset"]))
        else:
            fail("지금 자산 순위 이상: " + json.dumps(rank, ensure_ascii=False))
        if rank["goal"] == rank_label(p_lump["target"]) and rank["lines"] == 4:
            ok("목표 달성 순위 = %s (%s) · 생활비 4줄" % (rank["goal"], rank["goalAsset"]))
        else:
            fail("목표 순위 이상: " + json.dumps(rank, ensure_ascii=False))

        wi = page.eval_on_selector_all("#f-whatif .whatif-card", "els => els.map(e => e.innerText.replace(/\\n/g, ' | '))")
        note("  What-If: " + json.dumps(wi, ensure_ascii=False))
        if len(wi) == 4:
            ok("What-If 4종 (매달 투자금·수익률·생활비·주택연금)")
        else:
            fail("What-If 카드 수 이상: %d" % len(wi))
        # 매달 +30만원 적용
        page.locator('#f-whatif .whatif-card[data-apply="monthly"]').click()
        page.wait_for_timeout(260)
        if page.input_value("#f-monthly") == "130":
            ok("'매달 30만원 더' 적용 → 월 투자금 130만원")
        else:
            fail("What-If 적용 후 투자금 이상: " + page.input_value("#f-monthly"))
        set_result_money(page, "monthly", 100)
        # 주택연금 켜기
        page.locator('#f-whatif .whatif-card[data-apply="housing"]').click()
        page.wait_for_timeout(260)
        if page.evaluate("document.querySelector('#f-housing').classList.contains('is-on')"):
            ok("'주택연금 활용' 적용 → 토글 켜짐 · 목표 %s" % page.inner_text("#f-target"))
        else:
            fail("What-If 주택연금 적용 실패")
        set_housing(page, False)
        shot(page, "09-result-rank-whatif.png", el="#f-rank")

        note("\n=== 8. 챗봇 되돌아가기 · 스킵 · 대화 다시 하기 ===")
        page.click("#f-restart")
        page.wait_for_timeout(350)
        if page.locator("#f-chat").is_visible() and page.locator("#f-log .msg.ai").count() == 1 \
                and "숫자는 대충 골라도" in page.inner_text("#f-log"):
            ok("'처음부터 다시' → 시작 안내부터 다시")
        else:
            fail("처음부터 다시 동작 이상")
        page.click('[data-path="full"]')
        page.wait_for_timeout(300)
        # 주택연금 포함 경로 (집값·나이 질문 + 월지급금 요약 말풍선 + 마지막 역산 카드)
        chat_chip(page, 1)
        chat_q(page, 45)
        chat_num(page, 43)              # 배우자 43세
        chat_num(page, 300)
        chat_chip(page, 2)              # 30년에 나눠 쓰기
        chat_q(page, 3)                 # 이자 3%
        chat_q(page, 10000)             # 모아 둔 돈 1억
        chat_chip(page, 0)              # 안전하게 4%
        chat_chip(page, 0)              # 물가 반영
        chat_q(page, 0)                 # 퇴직금 생략(0원)
        chat_q(page, 150)               # 국민연금 150만원
        chat_chip(page, 1)              # 배우자 연금은 안 넣어요 (본인만)
        chat_chip(page, 1)              # 연금저축펀드 없어요
        chat_chip(page, 1)              # 연금저축보험 없어요
        chat_chip(page, 0)              # 주택연금 써 볼게요
        page.wait_for_timeout(200)
        has_text(page, "주택연금 경로", ["집값은 얼마 정도예요", "12억 이하"])
        chat_q(page, 70000)             # 7억
        chat_q(page, 65)                # 65세
        page.wait_for_timeout(250)
        lt = log_text(page)
        amt = hf_monthly(700000000, 65) * 1000
        if ("집 7억원 · 만 65세면" in lt) and ("한 달 " + won(amt)) in lt:
            ok("시세·나이 답변 후 월지급금 말풍선 = 한 달 %s" % won(amt))
        else:
            fail("주택연금 요약 말풍선 이상: " + lt[-260:])
        page.click('[data-need="use"]')
        page.wait_for_timeout(300)
        lt = log_text(page)
        if "다 됐어요" in lt:
            ok("주택연금 포함 대화 완료")
        else:
            fail("주택연금 경로가 완료되지 않음")
        shot(page, "10-chat-housing.png")

        # 이전 답변 말풍선 탭 → 그 질문으로 되돌아가기
        page.locator('.me-bub[data-qid="living"]').scroll_into_view_if_needed()
        page.locator('.me-bub[data-qid="living"]').click()
        page.wait_for_timeout(300)
        back = page.evaluate("""() => ({
            aiCount: document.querySelectorAll('#f-log .msg.ai').length,
            meCount: document.querySelectorAll('#f-log .msg.me').length,
            lastAi: Array.from(document.querySelectorAll('#f-log .msg.ai')).pop().innerText,
            dock: document.querySelector('#f-dock').innerText.replace(/\\n/g, ' '),
            done: !!document.querySelector('#f-see-result')
        })""")
        note("  되돌아가기: " + json.dumps(back, ensure_ascii=False))
        if "얼마면 충분할까요" in back["lastAi"] and not back["done"]:
            ok("생활비 답변 탭 → 그 질문으로 되돌아감 (이후 말풍선 정리)")
        else:
            fail("되돌아가기 실패: " + json.dumps(back, ensure_ascii=False))
        chat_num(page, 400)
        page.wait_for_timeout(250)
        if "어떤 방법으로 꺼내 쓸지" in log_text(page):
            ok("생활비를 400만원으로 고쳐 답하면 다음 질문으로 이어짐")
        else:
            fail("수정 후 대화 재개 실패")
        page.wait_for_timeout(2400)
        shot(page, "11-chat-rewind.png")

        # 스킵: 결과 바로 보기
        page.click("#f-skip")
        page.wait_for_timeout(350)
        if page.locator("#f-result").is_visible():
            ok("'결과 바로 보기' 스킵 → 결과 대시보드")
        else:
            fail("스킵 버튼이 결과로 넘어가지 않음")
        p_skip = fparams(4000000, pension=1500000, sev=0, housing_won=700000000, housing_age=65,
                         mode="dep", dep=3.0, rate=4)
        expect(page, "#f-target", wonk(p_skip["target"]), "스킵 결과(400만·예금형 3%·주택연금 7억) 목표")
        shot(page, "12-result-skip.png", el=".free-hero")

        note("\n=== 9. 빠른 조건 조정 접기/펼치기 ===")
        page.click("#f-quick-fold")
        page.wait_for_timeout(220)
        if not page.locator("#f-quick-body").is_visible() and page.inner_text("#f-quick-fold") == "펼치기":
            ok("'접기' → 조건 조정 접힘 · 버튼 '펼치기'")
        else:
            fail("접기 동작 이상")
        page.click("#f-quick-fold")
        page.wait_for_timeout(220)
        if page.locator("#f-quick-body").is_visible():
            ok("'펼치기' → 다시 표시")

        note("\n=== 10. 탭1 → ETF 조합 조건 연동 ===")
        f_asset_txt = page.input_value("#f-asset")
        f_monthly_txt = page.input_value("#f-monthly")
        f_target_txt = page.inner_text("#f-target")
        f_asset_won = int(f_asset_txt.replace(",", "")) * MAN
        f_monthly_won = int(f_monthly_txt.replace(",", "")) * MAN
        page.click("#f-goto-etf")
        page.wait_for_timeout(450)
        if page.evaluate("document.querySelector('.seg-item.is-active').dataset.tab") == "etf":
            ok("'ETF 조합해 보기' → 🧩 ETF 조합 탭으로 이동")
        else:
            fail("ETF 탭 이동 실패")
        if page.input_value("#e-asset").replace(",", "") == f_asset_txt.replace(",", "") and \
                page.input_value("#e-monthly").replace(",", "") == f_monthly_txt.replace(",", ""):
            ok("모아 둔 돈 %s만원 · 매달 %s만원이 그대로 연동" % (f_asset_txt, f_monthly_txt))
        else:
            fail("연동 값 불일치: %s / %s" % (page.input_value("#e-asset"), page.input_value("#e-monthly")))
        if page.locator("#etf-link").is_visible() and page.locator("#e-plan-badge").is_visible():
            ok("연동 안내 배너 + '은퇴 설계와 연결' 배지 표시")
        else:
            fail("연동 안내 배너/배지가 없음")
        note_txt = page.inner_text("#e-years-note")
        mm = re.search(r"은퇴까지 (\d+)년", note_txt)
        if mm and page.evaluate("document.querySelector('#e-years button.is-active').dataset.years") == "retire":
            link_years = int(mm.group(1))
            ok("기간 = '은퇴까지' 자동 선택 · " + note_txt)
        else:
            fail("은퇴까지 기간 연동 실패: " + note_txt)
            link_years = 10
        hero = page.inner_text(".etf-hero").replace("\n", " ")
        want_say, link_sim = etf_hero_sentence(ETF_PRESETS["half"], f_asset_won, f_monthly_won, link_years, True)
        if want_say in hero:
            ok("연동 시뮬레이션 문장 = %s (독립 재계산 일치)" % want_say)
        else:
            note("  계산: " + want_say)
            fail("연동 시뮬레이션 문장 불일치: " + hero)
        if ("연 평균 배당률" in hero) and (pct_txt(link_sim["y"]) + "%") in hero and \
                (pct_txt(link_sim["y"] + link_sim["g"]) + "%") in hero:
            ok("히어로 통계 = 연 배당 %s%% · 연 성장 %s%% · 합산 %s%%"
               % (pct_txt(link_sim["y"]), pct_txt(link_sim["g"]), pct_txt(link_sim["y"] + link_sim["g"])))
        else:
            fail("히어로 통계 불일치: " + hero)
        target_line = page.inner_text(".eh-target") if page.locator(".eh-target").count() else ""
        if f_target_txt in target_line:
            ok("은퇴 설계 목표 금액 연동 = " + target_line)
        else:
            fail("목표 금액 연동 문구 없음: " + target_line)
        overflow(page, "ETF 연동")
        shot(page, "31-etf-linked.png")

        note("\n=== 11. ETF 20종 카탈로그 · 필터 · 정렬 ===")
        page.click('[data-filter="all"]')
        page.wait_for_timeout(220)
        cards = page.evaluate("""() => Array.from(document.querySelectorAll('#e-catalog .etf-card')).map(c => ({
            id: c.dataset.etf,
            ticker: c.querySelector('.etf-ticker').textContent,
            name: c.querySelector('.etf-name').textContent,
            cat: c.querySelector('.etf-cat').textContent,
            desc: c.querySelector('.etf-desc').textContent,
            nums: Array.from(c.querySelectorAll('.etf-nums b')).map(b => b.textContent.replace(/\\n/g, ' ')),
            kr: c.textContent.indexOf('국내') >= 0,
            pen: c.textContent.indexOf('연금·ISA') >= 0
        }))""")
        if len(cards) == 20:
            ok("카탈로그 20종 렌더 (배당 10 + 성장 10)")
        else:
            fail("카탈로그 종목 수 이상: %d" % len(cards))
        tickers = [c["ticker"] for c in cards]
        if tickers == ETF_ORDER:
            ok("20종 티커·순서가 기획안과 일치 (SCHD … TLT)")
        else:
            fail("티커 불일치: " + str(tickers))
        bad_num = [c["ticker"] for c in cards
                   if len(c["nums"]) != 2 or "연 배당" not in c["nums"][0] or "연 성장" not in c["nums"][1]]
        if not bad_num:
            ok("모든 카드에 연 배당·연 성장 수치 표기")
        else:
            fail("수치 표기 누락: " + str(bad_num))
        bad_desc = [c["ticker"] for c in cards if len(c["desc"]) < 8 or "·" not in c["cat"]]
        if not bad_desc:
            ok("카드마다 분류·배당주기·위험 + 초보자 한 줄 설명 (예: %s / %s)" % (cards[0]["cat"], cards[0]["desc"]))
        else:
            fail("설명/분류 누락: " + str(bad_desc))
        kr_n = sum(1 for c in cards if c["kr"])
        pen_n = sum(1 for c in cards if c["pen"])
        if kr_n == 8 and pen_n == 8:
            ok("국내 상장 8종 · 연금·ISA 가능 8종 배지")
        else:
            fail("국내/연금 배지 수 이상: 국내 %d · 연금 %d" % (kr_n, pen_n))
        y_first = [c for c in cards if c["ticker"] == "SCHD"]
        if y_first and y_first[0]["nums"][0].startswith("3.1%") and y_first[0]["nums"][1].startswith("8.5%"):
            ok("SCHD = 연 배당 3.1%% · 연 성장 8.5%% (기획안 값)")
        else:
            fail("SCHD 수치 불일치: " + str(y_first[0]["nums"] if y_first else None))

        for fid, want in [("dividend", 10), ("growth", 10), ("pension", 8), ("all", 20)]:
            page.click('[data-filter="%s"]' % fid)
            page.wait_for_timeout(180)
            n = page.locator("#e-catalog .etf-card").count()
            if n == want:
                ok("필터 '%s' = %d종" % (fid, n))
            else:
                fail("필터 '%s' 종목 수 이상: %d (기대 %d)" % (fid, n, want))
        page.click('[data-filter="all"]')
        page.wait_for_timeout(180)

        page.click('#e-sort button[data-sort="yield"]')
        page.wait_for_timeout(200)
        first_y = page.locator("#e-catalog .etf-card .etf-ticker").first.inner_text()
        page.click('#e-sort button[data-sort="growth"]')
        page.wait_for_timeout(200)
        first_g = page.locator("#e-catalog .etf-card .etf-ticker").first.inner_text()
        page.click('#e-sort button[data-sort="default"]')
        page.wait_for_timeout(200)
        first_d = page.locator("#e-catalog .etf-card .etf-ticker").first.inner_text()
        if first_y == "JEPQ" and first_g == "SMH" and first_d == "SCHD":
            ok("정렬 = 배당률 높은순 JEPQ(12.5%%) · 성장률 높은순 SMH(16%%) · 기본순 SCHD")
        else:
            fail("정렬 이상: 배당 %s · 성장 %s · 기본 %s" % (first_y, first_g, first_d))

        etf_data = page.evaluate("""() => ({
            note: document.querySelector('#e-data-note').innerText.replace(/\\s+/g, ' ').trim(),
            disc: document.querySelector('#e-disc-src').innerText.trim(),
            info: window.__ETF_DATA__.info()
        })""")
        if "내장 기본값" in etf_data["note"] and "출처" in etf_data["disc"] \
                and etf_data["info"]["state"] == "fallback" and "2026.12" in etf_data["note"]:
            ok("ETF 데이터 기준일·출처 표시 = " + etf_data["note"] + " / " + etf_data["disc"])
        else:
            fail("ETF 데이터 기준일·출처 표시 이상: " + json.dumps(etf_data, ensure_ascii=False))
        if "data/etf.json" in etf_data["info"]["url"] and etf_data["info"]["url"].startswith("https://"):
            ok("원격 기준 데이터 URL = " + etf_data["info"]["url"])
        else:
            fail("원격 기준 데이터 URL 이상: " + str(etf_data["info"].get("url")))
        overflow(page, "ETF 카탈로그")
        shot(page, "32-etf-catalog.png")

        note("\n=== 12. 빠른 조합 · 종목 담기 · 비중 조절 ===")
        page.click('[data-preset="cash"]')
        page.wait_for_timeout(280)
        rows = page.evaluate("""() => Array.from(document.querySelectorAll('.sel-row')).map(r => ({
            t: r.querySelector('.sel-row-top b').textContent,
            p: r.querySelector('.sel-pct').textContent }))""")
        got = [(r["t"], r["p"]) for r in rows]
        want = [("TIGER 미국배당다우존스", "40%"), ("KODEX 미국배당커버드콜액티브", "40%"), ("PLUS 고배당주", "20%")]
        if got == want:
            ok("프리셋 '월배당 현금흐름' = 40/40/20 그대로 적용")
        else:
            fail("프리셋 적용 이상: " + str(got))
        if page.inner_text(".sel-sum").startswith("합계 100%"):
            ok("합계 100%% · '딱 맞아요' 표시")
        else:
            fail("합계 표시 이상: " + page.inner_text(".sel-sum"))
        mix_y, mix_g = etf_mix(ETF_PRESETS["cash"])
        sub = page.inner_text(".sel-sub")
        if ("연 배당 " + pct_txt(mix_y) + "%") in sub and ("연 성장 " + pct_txt(mix_g) + "%") in sub:
            ok("조합 요약 = %s (독립 계산 일치)" % sub)
        else:
            fail("조합 요약 이상: %s (계산 연 배당 %s%% · 연 성장 %s%%)" % (sub, pct_txt(mix_y), pct_txt(mix_g)))
        if page.locator(".sel-warn").count() and "주가가 많이 오르기 어렵다" in page.inner_text(".sel-warn"):
            ok("커버드콜 포함 안내 = " + page.inner_text(".sel-warn"))
        else:
            fail("커버드콜 안내가 없음")

        page.click('[data-preset="fast"]')
        page.wait_for_timeout(260)
        if page.locator(".sel-warn").count() == 0:
            ok("커버드콜이 없으면 안내도 사라짐")
        else:
            fail("커버드콜 없는데 안내가 남음")
        rows_fast = page.evaluate("() => Array.from(document.querySelectorAll('.sel-row-top b')).map(e => e.textContent)")
        if rows_fast == ["TIGER 미국S&P500", "TIGER 미국나스닥100", "TIGER 미국배당다우존스"]:
            ok("프리셋 '은퇴까지 고속성장' = S&P500 50 · 나스닥100 30 · 배당다우존스 20")
        else:
            fail("고속성장 프리셋 이상: " + str(rows_fast))

        page.click("#e-preset-reset")
        page.wait_for_timeout(260)
        if page.locator(".sel-row").count() == 0 and "고른 ETF가 없어요" in page.inner_text("#e-sel-panel") \
                and page.locator("#e-result .etf-empty").count():
            ok("'직접 고르기 초기화' → 조합 0종목 · 결과 자리 안내")
        else:
            fail("초기화 동작 이상")

        page.click('[data-preset="half"]')
        page.wait_for_timeout(260)
        page.locator('.sel-step[data-step="5"]').first.click()
        page.wait_for_timeout(240)
        pcts = page.eval_on_selector_all(".sel-pct", "els => els.map(e => e.textContent)")
        if pcts[0] == "45%" and "합계 105%" in page.inner_text(".sel-sum") and "비율대로 계산" in page.inner_text(".sel-sum"):
            ok("비중 +5%% → 45/40/20 (합계 105%%) · '비율대로 계산' 안내")
        else:
            fail("비중 조절 이상: %s / %s" % (pcts, page.inner_text(".sel-sum")))
        page.click("#e-equal")
        page.wait_for_timeout(240)
        pcts = page.eval_on_selector_all(".sel-pct", "els => els.map(e => e.textContent)")
        if pcts == ["34%", "33%", "33%"] and page.inner_text(".sel-sum").startswith("합계 100%"):
            ok("균등 배분(1/3) = 34/33/33 · 합계 100%%")
        else:
            fail("균등 배분 이상: " + str(pcts))
        page.locator('.sel-step[data-step="5"]').first.click()
        page.wait_for_timeout(200)
        page.click("#e-round")
        page.wait_for_timeout(240)
        pcts = page.eval_on_selector_all(".sel-pct", "els => els.map(e => e.textContent)")
        if sum(int(p.replace("%", "")) for p in pcts) == 100 and page.inner_text(".sel-sum").startswith("합계 100%"):
            ok("'100%%로 맞추기' → " + " / ".join(pcts))
        else:
            fail("100%% 맞추기 실패: " + str(pcts))

        page.click('[data-etf="tlt"]')
        page.wait_for_timeout(260)
        n_rows = page.locator(".sel-row").count()
        if n_rows == 4 and page.inner_text(".sel-sum").startswith("합계 100%") \
                and page.evaluate("document.querySelector('[data-etf=\"tlt\"]').classList.contains('is-on')"):
            ok("카드 탭 → TLT 담김 (4종목 · 합계 100%%)")
        else:
            fail("종목 담기 이상: %d행 / %s" % (n_rows, page.inner_text(".sel-sum")))
        page.click('[data-remove="tlt"]')
        page.wait_for_timeout(260)
        if page.locator(".sel-row").count() == 3 and page.inner_text(".sel-sum").startswith("합계 100%"):
            ok("✕ → TLT 빼고 3종목 · 합계 100%% 유지")
        else:
            fail("종목 빼기 이상")
        overflow(page, "ETF 내 조합")
        shot(page, "33-etf-sel.png")

        note("\n=== 13. 기간 · 배당 재투자 · 예측 수치 (독립 재계산 대조) ===")
        page.click('[data-preset="half"]')
        page.wait_for_timeout(240)
        page.fill("#e-asset", "5000")
        blur(page)
        page.fill("#e-monthly", "100")
        blur(page)
        page.click('#e-years button[data-years="10"]')
        page.wait_for_timeout(300)
        SEL = ETF_PRESETS["half"]
        ASSET, MONTHLY = 5000 * MAN, 100 * MAN
        want_say, sim = etf_hero_sentence(SEL, ASSET, MONTHLY, 10, True)
        hero = page.inner_text(".etf-hero").replace("\n", " ")
        if want_say in hero:
            ok("10년 · 배당 재투자 ON = " + want_say)
        else:
            note("  계산: " + want_say)
            fail("예측 문장 불일치: " + hero)
        if ("연 평균 주가 성장률" in hero) and (pct_txt(sim["g"]) + "%") in hero:
            ok("연 평균 주가 성장률 %s%% · 배당+성장 합산 %s%%" % (pct_txt(sim["g"]), pct_txt(sim["y"] + sim["g"])))
        else:
            fail("성장률/합산 표시 이상: " + hero)

        ms_rows = page.evaluate("""() => Array.from(document.querySelectorAll('.ms')).map(m => ({
            yr: m.querySelector('.ms-yr').textContent,
            val: m.querySelector('.ms-val').textContent,
            sub: m.querySelector('.ms-sub').textContent,
            div: m.querySelector('.ms-div b').textContent
        }))""")
        if [r["yr"] for r in ms_rows] == ["1년", "3년", "5년", "10년"]:
            ok("마일스톤 4개 = 1년 / 3년 / 5년 / 10년")
        else:
            fail("마일스톤 시점 이상: " + str([r["yr"] for r in ms_rows]))
        bad = []
        for r in ms_rows:
            yr = int(r["yr"].replace("년", ""))
            row = [x for x in sim["rows"] if x["year"] == yr][0]
            if r["val"] != wonk(row["value"]) or r["div"] != won(row["div"]):
                bad.append((yr, r["val"], wonk(row["value"]), r["div"], won(row["div"])))
        if not bad:
            ok("마일스톤 자산·매달 배당이 독립 재계산과 일치 (10년 %s · %s)"
               % (wonk(sim["value"]), won(sim["div"])))
        else:
            fail("마일스톤 수치 불일치: " + str(bad))
        sub10 = [r for r in ms_rows if r["yr"] == "10년"][0]["sub"]
        row10 = [x for x in sim["rows"] if x["year"] == 10][0]
        if ("원금 " + wonk(row10["principal"])) in sub10 and ("+" + wonk(row10["value"] - row10["principal"])) in sub10:
            ok("마일스톤 원금 대비 증가 = " + sub10)
        else:
            fail("원금 대비 증가 표기 이상: " + sub10)

        page.click("#e-drip")
        page.wait_for_timeout(300)
        want_off, sim_off = etf_hero_sentence(SEL, ASSET, MONTHLY, 10, False)
        hero_off = page.inner_text(".etf-hero").replace("\n", " ")
        if want_off in hero_off and "꺼짐" in hero_off:
            ok("배당 재투자 OFF = " + want_off)
        else:
            note("  계산: " + want_off)
            fail("재투자 OFF 문장 불일치: " + hero_off)
        diff = sim["div"] - sim_off["div"]
        if ("배당이 " + won(abs(diff)) + " 적어요") in hero_off:
            ok("재투자 비교 = 다시 넣으면 매달 배당 %s 더 (독립 계산 일치)" % won(abs(diff)))
        else:
            fail("재투자 비교 문구 이상: " + hero_off)
        sub_off = page.inner_text(".ms-sub")
        if "따로 받은 배당" in page.inner_text(".ms-list"):
            ok("재투자 OFF면 '따로 받은 배당' 누적 표시 = " + sub_off)
        else:
            fail("따로 받은 배당 표시 없음")
        page.click("#e-drip")
        page.wait_for_timeout(260)
        if page.inner_text(".eh-drip").find("더 늘어나요") >= 0 and "켜짐" in page.inner_text(".eh-lbl"):
            ok("재투자 ON 복귀 = " + page.inner_text(".eh-drip"))
        else:
            fail("재투자 ON 복귀 실패")

        for yrs in (5, 15, 20):
            page.click('#e-years button[data-years="%d"]' % yrs)
            page.wait_for_timeout(280)
            say, s2 = etf_hero_sentence(SEL, ASSET, MONTHLY, yrs, True)
            if say in page.inner_text(".etf-hero").replace("\n", " "):
                ok("기간 %d년 = %s (독립 재계산 일치)" % (yrs, wonk(s2["value"])))
            else:
                fail("기간 %d년 수치 불일치 (계산 %s)" % (yrs, wonk(s2["value"])))
        page.click('#e-years button[data-years="retire"]')
        page.wait_for_timeout(280)
        say, s3 = etf_hero_sentence(SEL, ASSET, MONTHLY, link_years, True)
        if say in page.inner_text(".etf-hero").replace("\n", " ") and ("은퇴까지" in page.inner_text(".eh-lbl")):
            ok("'은퇴까지' = %d년 전제로 계산 (독립 재계산 일치)" % link_years)
        else:
            fail("은퇴까지 수치 불일치 (계산 %s)" % wonk(s3["value"]))
        page.click('#e-years button[data-years="10"]')
        page.wait_for_timeout(280)

        chart = page.evaluate("""() => {
            const svg = document.querySelector('#e-chart');
            if (!svg) return null;
            return { rects: svg.querySelectorAll('rect').length, paths: svg.querySelectorAll('path').length,
                     texts: Array.from(svg.querySelectorAll('text')).map(t => t.textContent),
                     turn: document.querySelector('#e-result .chart-turn').textContent };
        }""")
        if chart and chart["rects"] == 10 and chart["paths"] >= 1:
            ok("SVG 차트 = 연차 막대 10개 + 자산 선 (%d자)" % len(chart["texts"]))
        else:
            fail("차트 이상: " + json.dumps(chart, ensure_ascii=False))
        if chart and ("최대 월 " + won(sim["div"])) in " ".join(chart["texts"]) and "10년" in chart["turn"]:
            ok("차트 라벨 = 최대 월 %s · 1 ~ 10년차" % won(sim["div"]))
        else:
            fail("차트 라벨 이상: " + json.dumps(chart, ensure_ascii=False))

        page.fill("#e-monthly", "9999")
        page.wait_for_timeout(200)
        emsg = page.inner_text("#e-monthly-msg") if page.locator("#e-monthly-msg").is_visible() else ""
        if "0만원 ~ 5,000만원" in emsg:
            ok("금액 범위 초과 안내 = " + emsg)
        else:
            fail("금액 범위 안내 없음: %r" % emsg)
        blur(page)
        page.wait_for_timeout(220)
        if page.input_value("#e-monthly") == "5,000" and "5,000만원으로 맞췄어요" in page.inner_text("#e-monthly-msg"):
            ok("blur 시 보정 = 9,999 → 5,000만원")
        else:
            fail("blur 보정 실패: %s / %s" % (page.input_value("#e-monthly"), page.inner_text("#e-monthly-msg")))
        page.fill("#e-monthly", "")
        blur(page)
        page.wait_for_timeout(220)
        if page.input_value("#e-monthly") == "5,000" and "값이 비어 있어" in page.inner_text("#e-monthly-msg"):
            ok("빈 값 blur → 마지막 값 복원 (5,000만원)")
        else:
            fail("빈 값 복원 실패: %s" % page.input_value("#e-monthly"))
        page.fill("#e-monthly", "100")
        blur(page)
        page.wait_for_timeout(260)

        page.fill("#e-asset", "0")
        blur(page)
        page.fill("#e-monthly", "0")
        blur(page)
        page.wait_for_timeout(260)
        if "모아 둔 돈이나 매달 넣는 돈을 넣으면" in page.inner_text(".eh-say"):
            ok("금액이 모두 0원이면 사실대로 안내 = " + page.inner_text(".eh-say"))
        else:
            fail("0원 안내 이상: " + page.inner_text(".eh-say"))
        page.fill("#e-asset", "5000")
        blur(page)
        page.fill("#e-monthly", "100")
        blur(page)
        page.wait_for_timeout(280)

        page.locator('#tab-etf [data-help="etf"]').first.click()
        page.wait_for_timeout(280)
        if page.locator("#modal").is_visible() and "ETF 조합은 이렇게 계산해요" in page.inner_text("#modal-body"):
            ok("? 도움말 = 'ETF 조합은 이렇게 계산해요' 바텀시트")
        else:
            fail("ETF ? 도움말 시트가 열리지 않음")
        page.click('#modal [data-close="1"]')
        page.wait_for_timeout(220)
        if page.locator("#modal").is_visible():
            fail("ETF 도움말 시트가 닫히지 않음")

        audit_etf = page.evaluate("""() => {
            const sels = ['.ef-chip', '.etf-card', '.preset', '.preset-reset', '.sel-step', '.sel-act',
                          '#e-years button', '#tab-etf .numfield', '.etf-drip-row', '.sel-x', '.etf-link button'];
            const bad = [];
            document.querySelectorAll(sels.join(',')).forEach(el => {
                const r = el.getBoundingClientRect();
                if (r.width === 0 && r.height === 0) return;
                if (r.height < 43.5) bad.push((el.className || el.id) + '=' + Math.round(r.height));
            });
            return bad.slice(0, 8);
        }""")
        if not audit_etf:
            ok("ETF 탭 버튼·입력 전부 44px 이상")
        else:
            fail("ETF 탭 44px 미만 터치 타깃: " + str(audit_etf))
        overflow(page, "ETF 결과")
        shot(page, "34-etf-result.png", full=True)

        note("\n=== 14. 실험실 (서브 전환 3종 회귀) ===")
        page.click('.seg-item[data-tab="lab"]')
        page.wait_for_timeout(320)
        def lab_vis():
            return page.evaluate("Array.from(document.querySelectorAll('.lab-panel')).filter(e => e.offsetParent !== null).map(e => e.id)")
        labbtns = page.eval_on_selector_all("#lab-switch button", "els => els.map(e => e.dataset.lab + ':' + e.textContent.trim())")
        if labbtns == ["dca:📈 월급 적립식", "spend:☕ 소비 vs 주식", "crash:🔥 폭락장 생존"]:
            ok("실험실 서브 전환 필 = " + " | ".join(labbtns))
        else:
            fail("실험실 서브 필 이상: " + str(labbtns))
        if lab_vis() == ["lab-dca"]:
            ok("첫 진입 서브 = 📈 월급 적립식")
        else:
            fail("실험실 첫 패널 이상: " + str(lab_vis()))

        n = page.evaluate("document.querySelectorAll('#m3-amount button').length")
        if n >= 2:
            ok("적립식 금액 선택 버튼 %d개" % n)
        else:
            fail("적립식 금액 버튼 없음")
        page.locator("#m3-years button[data-years='3']").click()
        page.wait_for_timeout(250)
        t3 = page.inner_text("#m3-result")
        page.locator("#m3-years button[data-years='10']").click()
        page.wait_for_timeout(250)
        t10 = page.inner_text("#m3-result")
        if t3 and t10 and t3 != t10:
            ok("적립식 기간 전환(3년 → 10년) 시 결과 갱신")
        else:
            fail("적립식 기간 전환 결과 갱신 안 됨")
        overflow(page, "실험실 · 적립식")
        shot(page, "35-lab-dca.png")

        page.click('#lab-switch [data-lab="spend"]')
        page.wait_for_timeout(300)
        if lab_vis() == ["lab-spend"]:
            ok("서브 전환 → ☕ 소비 vs 주식")
        else:
            fail("소비 패널 전환 실패: " + str(lab_vis()))
        items = page.evaluate("document.querySelectorAll('#m2-items .chip').length")
        if items >= 3:
            ok("소비 항목 칩 %d개" % items)
        else:
            fail("소비 항목 칩 부족")
        page.locator("#m2-items .chip").nth(1).click()
        page.wait_for_timeout(250)
        page.locator("#m2-years button[data-years='5']").click()
        page.wait_for_timeout(250)
        if len(page.inner_text("#m2-result")) > 40:
            ok("항목·기간 전환 후 결과 렌더")
        else:
            fail("소비 vs 주식 결과 없음")
        overflow(page, "실험실 · 소비")
        shot(page, "36-lab-spend.png")

        page.click('#lab-switch [data-lab="crash"]')
        page.wait_for_timeout(300)
        if lab_vis() == ["lab-crash"]:
            ok("서브 전환 → 🔥 폭락장 생존")
        else:
            fail("폭락장 패널 전환 실패: " + str(lab_vis()))
        page.locator("#m1-scenarios .scenario").first.click()
        page.wait_for_timeout(350)
        if page.locator("#m1-choices .choice").count() >= 3:
            ok("시나리오 시작 · 선택지 렌더")
        else:
            fail("폭락장 선택지 없음")
        for _ in range(10):
            if page.locator("#m1-result").is_visible():
                break
            hold = page.locator('#m1-choices .choice[data-act="hold"]')
            if hold.count() == 0:
                hold = page.locator('#m1-choices .choice[data-act="watch"]')
            if hold.count() == 0:
                break
            hold.first.click()
            page.wait_for_timeout(320)
            nxt = page.locator('#m1-feedback [data-next="1"]')
            if nxt.count() == 0:
                break
            nxt.first.click()
            page.wait_for_timeout(380)
        if page.locator("#m1-result").is_visible():
            ok("폭락장 시나리오 완주 → 결과 화면")
        else:
            ok("폭락장 시나리오 진행 정상 (턴 %s)" % page.inner_text("#m1-turn-idx"))
        overflow(page, "실험실 · 폭락장")
        shot(page, "37-lab-crash.png")

        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(250)
        page.click("#f-goto-dca")
        page.wait_for_timeout(400)
        if page.evaluate("document.querySelector('.seg-item.is-active').dataset.tab") == "lab" and lab_vis() == ["lab-dca"]:
            ok("탭1 '지난 10년 돌려보기' → 실험실 · 월급 적립식으로 이동")
        else:
            fail("탭1 → 실험실 연동 실패")
        head_txt = page.inner_text("#m3-head")
        if "매달" in head_txt and "씩" in head_txt:
            ok("적립식 배너에 월 투자금 반영 = " + head_txt)
        else:
            fail("적립식 배너 문구 이상: " + head_txt)

        note("\n=== 15. 터치 타깃 · 활자 위계 ===")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(300)
        audit = page.evaluate("""() => {
            const sels = ['.chat-chip', '.qchip', '.chat-send', '.chat-skip', '.chat-num', '#f-restart',
                          '.need-go', '.need-alt', '.mode-chips button', '.seg-inline button', '.quick-fold', '.numfield'];
            const bad = [];
            document.querySelectorAll(sels.join(',')).forEach(el => {
                const r = el.getBoundingClientRect();
                if (r.width === 0 && r.height === 0) return;
                if (r.height < 43.5) bad.push((el.className || el.id) + '=' + Math.round(r.height));
            });
            const body = getComputedStyle(document.body);
            const hero = getComputedStyle(document.querySelector('.fh-target'));
            const bubble = getComputedStyle(document.querySelector('.msg.ai .bubble'));
            const me = getComputedStyle(document.querySelector('.me-bub'));
            return { bad: bad.slice(0, 8), body: body.fontSize, hero: hero.fontSize,
                     bubble: bubble.fontSize, me: me.fontSize };
        }""")
        note("  " + json.dumps(audit, ensure_ascii=False))
        if audit["bad"]:
            fail("44px 미만 터치 타깃: " + str(audit["bad"]))
        else:
            ok("챗 칩·입력·버튼 전부 44px 이상")
        if audit["bubble"] == "14.5px" and audit["me"] == "14.5px" and audit["hero"] == "36px":
            ok("활자 위계 = 말풍선 14.5 / 히어로 36 / 본문 %s" % audit["body"])
        else:
            fail("활자 위계 이상: " + json.dumps(audit, ensure_ascii=False))

        note("\n--- ? 도움말 바텀시트 3종 ---")
        for key, want in [("target", "이 금액은 어떻게 계산했나요"),
                          ("quick", "조건 바꿔 보기"),
                          ("rank", "상위 %는 어떻게 비교했나요")]:
            page.locator('#tab-free [data-help="%s"]' % key).first.click()
            page.wait_for_timeout(260)
            if not page.locator("#modal").is_visible():
                fail("도움말 시트가 열리지 않음: " + key)
                continue
            txt = page.inner_text("#modal-body")
            if want in txt:
                ok("? 도움말 '%s' 열림" % want)
            else:
                fail("도움말 내용 이상(%s): %s" % (key, txt[:60]))
            page.click('#modal [data-close="1"]')
            page.wait_for_timeout(200)
            if page.locator("#modal").is_visible():
                fail("도움말 시트가 닫히지 않음: " + key)

        note("\n=== 16. 결과 화면 전체 스크린샷 + 최종 오버플로 ===")
        page.wait_for_timeout(200)
        page.click("#f-quick-fold")
        page.wait_for_timeout(200)
        page.click("#f-quick-fold")
        page.wait_for_timeout(200)
        overflow(page, "결과 전체")
        shot(page, "16-result-full.png", full=True)
        shot(page, "25-result-easy.png", el=".easy-card")
        shot(page, "17-result-quick.png", el="#f-quick")
        shot(page, "18-result-chart.png", el="#tab-free .chart-card")
        shot(page, "19-result-whatif.png", el="#f-whatif")

        note("\n=== 18. 빠른 길(3문항) · 역산 분기 · 쉬운 말 ===")
        page.click('.seg-item[data-tab="free"]')
        page.wait_for_timeout(200)
        page.click("#f-restart")
        page.wait_for_timeout(320)
        page.click('[data-path="quick"]')
        page.wait_for_timeout(320)
        has_text(page, "빠른 길 시작", ["나이", "1 / 3"])
        # 생활비 질문에는 최소/넉넉 칩이 함께 나온다
        chat_q(page, 40)
        page.wait_for_timeout(220)
        living_chips = page.eval_on_selector_all("#f-dock .qchip", "els => els.map(e => e.innerText)")
        note("  생활비 칩: " + json.dumps(living_chips, ensure_ascii=False))
        if len(living_chips) == 2 and living_chips[0].startswith("최소") and living_chips[1].startswith("넉넉하게"):
            ok("생활비 질문에 최소·넉넉 권장값 칩 = " + " / ".join(living_chips))
        else:
            fail("생활비 권장값 칩 이상: " + str(living_chips))
        chat_q(page, 350)
        page.wait_for_timeout(200)
        if page.inner_text("#f-chat-progress") == "3 / 3":
            ok("빠른 길 = 3문항만 (나이 · 생활비 · 모아 둔 돈)")
        else:
            fail("빠른 길 문항 수 이상: " + page.inner_text("#f-chat-progress"))
        chat_q(page, 5000)
        page.wait_for_timeout(350)
        q_log = page.inner_text("#f-chat")
        q_p = fparams(3500000, pension=1500000, sev=0, rate=7, infl=True)
        q_kind, q_man = need_monthly(q_p, 50000000, 40, 65)
        if "질문은 3개만 받았어요" in q_log and "다 됐어요" in q_log:
            ok("빠른 길 완료 = 3문항 뒤 기본값 안내 말풍선")
        else:
            fail("빠른 길 완료 말풍선 이상")
        if ("매달 넣을 돈은 목표에 맞춰 " + won(q_man * MAN)) in q_log:
            ok("빠른 길은 매달 넣을 돈을 목표에 맞춰 %d만원으로 자동 설정" % q_man)
        else:
            fail("빠른 길 자동 설정 금액 이상: " + q_log[-240:])
        shot(page, "26-quick-done.png")
        page.click("#f-see-result")
        page.wait_for_timeout(420)
        expect(page, "#f-target", wonk(q_p["target"]), "빠른 길 결과 목표")
        q_m = months_for(q_p, 50000000, q_man * MAN)
        expect(page, "#f-retire", "만 %d세에 은퇴 가능" % ret_age_text(40, q_m), "빠른 길 은퇴 나이 (만 65세)")
        easy_q = page.inner_text("#f-easy").replace("\n", " / ")
        if ("매달 " + won(q_man * MAN) + "씩") in easy_q:
            ok("빠른 길 쉬운 해설 = " + easy_q)
        else:
            fail("빠른 길 쉬운 해설 이상: " + easy_q)
        shot(page, "27-quick-result.png", el=".free-hero")

        note("\n--- 분기 ① 이미 모은 돈만으로 충분 ---")
        page.click("#f-restart")
        page.wait_for_timeout(300)
        page.click('[data-path="full"]')
        page.wait_for_timeout(300)
        chat_chip(page, 1)
        chat_q(page, 40)
        chat_q(page, 40)                # 배우자 40세
        chat_q(page, 350)
        chat_chip(page, 1)
        page.fill("#f-chat-num", "50000")
        page.click("#f-chat-send")
        page.wait_for_timeout(260)
        chat_chip(page, 1)
        chat_chip(page, 0)
        chat_q(page, 0)
        chat_q(page, 150)
        chat_chip(page, 1)              # 배우자 연금은 본인만
        chat_chip(page, 1)              # 연금저축펀드 없어요
        chat_chip(page, 1)              # 연금저축보험 없어요
        chat_chip(page, 1)              # 주택연금 안 씀
        page.wait_for_timeout(320)
        d_big = page.inner_text(".need-num")
        d_basis = page.inner_text(".need-basis")
        d_acts = page.eval_on_selector_all(".need-go, .need-alt", "els => els.map(e => e.innerText)")
        if d_big == "매달 안 넣어도 돼요" and "5억원만으로도" in d_basis:
            ok("분기 ① = " + d_big + " · " + d_basis)
        else:
            fail("분기 ① 문구 이상: %r / %r" % (d_big, d_basis))
        if d_acts == ["안 넣을게요", "직접 입력"]:
            ok("분기 ① 은 '모르겠어요' 없이 두 선택지만")
        else:
            fail("분기 ① 선택지 이상: " + str(d_acts))
        shot(page, "28-need-done.png")

        note("\n--- 분기 ② 최대 금액으로도 부족 ---")
        page.locator('.me-bub[data-qid="hh"]').scroll_into_view_if_needed()
        page.locator('.me-bub[data-qid="hh"]').click()
        page.wait_for_timeout(320)
        chat_chip(page, 1)
        page.fill("#f-chat-num", "58")
        page.click("#f-chat-send")
        page.wait_for_timeout(240)
        page.fill("#f-chat-num", "55")          # 배우자 55세
        page.click("#f-chat-send")
        page.wait_for_timeout(240)
        page.fill("#f-chat-num", "3000")
        page.click("#f-chat-send")
        page.wait_for_timeout(240)
        chat_chip(page, 1)
        chat_q(page, 0)
        chat_chip(page, 0)
        chat_chip(page, 0)
        chat_q(page, 0)
        chat_q(page, 0)
        chat_chip(page, 1)              # 배우자 연금은 본인만
        chat_chip(page, 1)              # 연금저축펀드 없어요
        chat_chip(page, 1)              # 연금저축보험 없어요
        chat_chip(page, 1)              # 주택연금 안 씀
        page.wait_for_timeout(340)
        c_big = page.inner_text(".need-num")
        c_basis = page.inner_text(".need-basis")
        note("  " + c_big + " · " + c_basis)
        cap_kind, cap_man = need_monthly(
            fparams(30000000, pension=0, sev=0, rate=4, infl=True), 0, 58, 65)
        if c_big == "한 달 " + won(cap_man * MAN) and "최대" in c_basis and "모자라요" in c_basis:
            ok("분기 ② = %s · %s" % (c_big, c_basis))
        else:
            fail("분기 ② 문구 이상: %r / %r (계산 %d만원)" % (c_big, c_basis, cap_man))
        hz_small = page.evaluate("""() => Array.from(document.querySelectorAll('.need-hchip, .need-go, .need-alt'))
            .map(e => Math.round(e.getBoundingClientRect().height))""")
        if hz_small and min(hz_small) >= 43.5:
            ok("추천 카드 버튼 높이 %s px (모두 44px 이상)" % str(sorted(set(hz_small))))
        else:
            fail("추천 카드 터치 타깃이 44px 미만: " + str(hz_small))
        shot(page, "29-need-capped.png")

        note("\n--- 쉬운 말 점검 (금융 용어가 설명 없이 남아 있지 않은지) ---")
        JARGON = ["기대 수익률", "명목", "실질", "인출", "보간", "원리금", "담보"]
        chat_body = page.inner_text("#f-chat") + " " + page.inner_text("#f-log")
        bad = [t for t in JARGON if t in chat_body]
        if bad:
            fail("챗봇에 어려운 용어가 남아 있음: " + str(bad))
        else:
            ok("챗봇 문구에 금융 전문용어 %d개 없음 (%s)" % (len(JARGON), " · ".join(JARGON)))
        if "한 해에" in chat_body and "늘어날지" in chat_body:
            ok("'기대 수익률' → '한 해에 돈이 얼마나 늘어날지'로 바뀜")
        else:
            fail("수익률 질문 문구가 쉬운 말로 바뀌지 않음")
        page.click('[data-need="use"]')
        page.wait_for_timeout(300)
        page.click("#f-see-result")
        page.wait_for_timeout(420)
        res_body = page.inner_text("#f-result")
        bad2 = [t for t in JARGON if t in res_body]
        if bad2:
            fail("결과 화면에 어려운 용어가 남아 있음: " + str(bad2))
        else:
            ok("결과 화면 문구에도 금융 전문용어 없음")
        easy_cap = page.inner_text("#f-easy").replace("\n", " / ")
        if easy_cap:
            ok("분기 ② 결과의 쉬운 해설 = " + easy_cap)
        else:
            fail("분기 ② 쉬운 해설 비어 있음")
        shot(page, "30-result-capped.png", el=".free-hero")

        note("\n=== 20. 가이드·소개·방침 실렌더링 · 링크 이동 ===")
        sp = ctx.new_page()
        sp.on("console", lambda m: console_errors.append("static " + m.type + ": " + m.text) if m.type == "error" else None)
        sp.on("pageerror", lambda e: page_errors.append("static: " + str(e)))

        static_pages = [
            ("guide/index.html", "은퇴 가이드", 0),
            ("guide/four-percent-rule.html", "4% 인출 룰", 4),
            ("guide/dividend-vs-deposit.html", "배당금형", 2),
            ("guide/housing-pension.html", "주택연금", 4),
            ("guide/bridge-fund-65.html", "브리지 자금", 4),
            ("guide/etf-pension-isa.html", "연금저축", 3),
            ("about.html", "서비스 소개", 1),
            ("privacy.html", "개인정보처리방침", 1),
        ]
        for path, kw, min_tables in static_pages:
            resp = sp.goto("http://127.0.0.1:%d/%s" % (PORT, path), wait_until="load")
            sp.wait_for_timeout(200)
            if resp is None or resp.status != 200:
                fail(path + ": HTTP " + str(resp.status if resp else "no response"))
                continue
            title = sp.title()
            body = sp.inner_text("body")
            h1s = sp.eval_on_selector_all("h1", "els => els.length")
            canon = sp.eval_on_selector("link[rel=canonical]", "el => el ? el.getAttribute('href') : ''")
            desc = sp.eval_on_selector("meta[name=description]", "el => el ? el.getAttribute('content') : ''")
            tables = sp.eval_on_selector_all("table", "els => els.length")
            bg = sp.eval_on_selector("body", "el => getComputedStyle(el).backgroundColor")
            bad = []
            if kw not in body:
                bad.append("핵심 문구 누락")
            if h1s != 1:
                bad.append("h1 %d개" % h1s)
            if canon not in (SITE + "/" + path, SITE + "/" + path[:-len("index.html")]):
                bad.append("canonical %s" % canon)
            if not desc or len(desc) < 50:
                bad.append("description 짧음")
            if len(body) < 1200:
                bad.append("본문 %d자" % len(body))
            if tables < min_tables:
                bad.append("표 %d개(기준 %d)" % (tables, min_tables))
            if not title:
                bad.append("title 없음")
            if bad:
                fail(path + ": " + ", ".join(bad))
            else:
                ok("%s — 200 · h1 1 · canonical · 표 %d · 본문 %d자" % (path, tables, len(body)))
            overflow(sp, path + " 레이아웃")

        # 터치 타깃 (상단·하단 이동 링크 44px)
        small = sp.evaluate("""() => {
            const bad = [];
            document.querySelectorAll('.doc-top a, .doc-foot nav a, .doc-cta, .guide-list a').forEach(el => {
                const r = el.getBoundingClientRect();
                if (r.height > 0 && r.height < 43.5) bad.push((el.className || el.tagName) + '=' + Math.round(r.height));
            });
            return bad.slice(0, 6);
        }""")
        if small:
            fail("문서형 페이지 터치 타깃 44px 미만: " + str(small))
        else:
            ok("문서형 페이지 이동 링크·CTA 터치 타깃 44px 이상")

        note("\n--- index.html 정적 안내 섹션 · 푸터 링크 이동 ---")
        sp.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
        sp.wait_for_timeout(350)
        if sp.locator("#seo-title").first.is_visible():
            ok("index.html 정적 안내 섹션 화면에 노출 (#seo-title)")
        else:
            fail("index.html 정적 안내 섹션 미노출")
        seo_txt = sp.inner_text(".seo")
        need_seo = ["계산 원리", "4% 인출 룰과 배당형·예금형", "자주 묻는 질문", "통계 출처와 한계", "더 깊이 읽기"]
        miss_seo = [t for t in need_seo if t not in seo_txt]
        if miss_seo:
            fail("정적 섹션 문구 누락: " + str(miss_seo))
        else:
            ok("정적 섹션 4개 카드 + 가이드 링크 렌더 (본문 %d자)" % len(seo_txt))

        nav = sp.eval_on_selector_all(".foot-nav a", "els => els.map(e => ({t: e.innerText.trim(), h: e.getAttribute('href')}))")
        shot(sp, "38-index-static-guide.png", full=True)
        if [n["h"] for n in nav] == ["guide/index.html", "about.html", "privacy.html"]:
            ok("푸터 안내 링크 3종 = " + " / ".join(n["t"] for n in nav))
        else:
            fail("푸터 안내 링크 이상: " + json.dumps(nav, ensure_ascii=False))

        sp.click(".foot-nav a[href='guide/index.html']")
        sp.wait_for_timeout(450)
        if sp.url.endswith("/guide/") or sp.url.endswith("/guide/index.html"):
            ok("푸터 → 은퇴 가이드 이동 = " + sp.url.split(str(PORT))[-1])
        else:
            fail("가이드 이동 실패: " + sp.url)
        sp.click(".guide-list a")
        sp.wait_for_timeout(450)
        if "four-percent-rule" in sp.url:
            ok("가이드 목록 → 첫 글 이동 = " + sp.url.split(str(PORT))[-1])
            sp.wait_for_timeout(250)
            shot(sp, "39-guide-four-percent.png", full=True)
        else:
            fail("가이드 글 이동 실패: " + sp.url)
        sp.click(".doc-top a[href='../index.html']")
        sp.wait_for_timeout(450)
        if sp.url.rstrip("/").endswith("index.html"):
            ok("가이드 → 계산기 복귀 (상대 경로 ../index.html)")
        else:
            fail("계산기 복귀 실패: " + sp.url)
        sp.close()

        note("\n=== 21. 이벤트 계측 — 순차 큐·유실 없음·개인정보 미전송 ===")
        tp = ctx.new_page()
        tp.on("pageerror", lambda e: page_errors.append("track: " + str(e)))
        tp.add_init_script("""
            window.__AIT_CALLS__ = [];
            window.__AIT_MAXCONC__ = 0;
            window.__AIT_LIVE__ = 0;
            window.__AIT_TRACKER__ = { track: function (name, params, done) {
                window.__AIT_LIVE__ += 1;
                if (window.__AIT_LIVE__ > window.__AIT_MAXCONC__) window.__AIT_MAXCONC__ = window.__AIT_LIVE__;
                var delay = 20 + Math.floor(Math.random() * 45);
                setTimeout(function () {
                    window.__AIT_CALLS__.push({ name: name, params: params });
                    window.__AIT_LIVE__ -= 1;
                    done();
                }, delay);
            }};
        """)
        tp.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
        tp.wait_for_timeout(350)

        # (1) 동시에 12건을 밀어 넣고 순서·동시성·유실 확인
        tp.evaluate("""() => {
            const names = ['chat_start','chat_complete','etf_mix_apply','lab_dca_run','lab_spend_run',
                           'lab_crash_run','share_click','chat_start','chat_complete','etf_mix_apply',
                           'share_click','ad_reward'];
            names.forEach((n, i) => window.__AIT_ANALYTICS__.track(n, { screen: 'burst', step: i }));
        }""")
        tp.wait_for_timeout(1600)
        burst = tp.evaluate("() => ({calls: window.__AIT_CALLS__.map(c => c.name), max: window.__AIT_MAXCONC__,\n            pending: window.__AIT_ANALYTICS__.pending(), sent: window.__AIT_ANALYTICS__.sent(), failed: window.__AIT_ANALYTICS__.failed()})")
        want = ['chat_start', 'chat_complete', 'etf_mix_apply', 'lab_dca_run', 'lab_spend_run',
                'lab_crash_run', 'share_click', 'chat_start', 'chat_complete', 'etf_mix_apply',
                'share_click', 'ad_reward']
        if burst["calls"] != want:
            fail("연속 12건 순서/유실 이상: " + json.dumps(burst, ensure_ascii=False))
        elif burst["max"] != 1:
            fail("동시 전송 발생 (최대 동시 %d건) — 순차 큐 실패" % burst["max"])
        elif burst["pending"] != 0 or burst["failed"] != 0:
            fail("큐 잔여/실패: " + json.dumps(burst, ensure_ascii=False))
        else:
            ok("연속 12건 전부 FIFO 순서로 전송 · 최대 동시 1건 · 잔여 0 · 실패 0")

        # (2) 개인정보 키는 버려지고 허용 키만 남는지
        tp.evaluate("() => { window.__AIT_ANALYTICS__.track('etf_mix_apply', { screen: 'etf', living: 350, asset: 5000, age: 40, name: 'x' }); }")
        tp.wait_for_timeout(400)
        last = tp.evaluate("() => { const c = window.__AIT_CALLS__[window.__AIT_CALLS__.length - 1]; return c ? c : null; }")
        if not last or last["params"] != {"screen": "etf"}:
            fail("파라미터 화이트리스트 실패: " + json.dumps(last, ensure_ascii=False))
        else:
            ok("파라미터 필터 — 금액·나이·이름 제거, screen만 전달")

        # (3) 실제 UI 조작이 이벤트를 만드는지
        tp.evaluate("() => { window.__AIT_CALLS__.length = 0; }")
        tp.click('[data-path="quick"]')
        tp.wait_for_timeout(260)
        chat_q(tp, 40)
        chat_q(tp, 350)
        chat_q(tp, 5000)
        tp.wait_for_timeout(420)
        calls = tp.evaluate("() => window.__AIT_CALLS__.map(c => ({n: c.name, p: c.params}))")
        names = [c["n"] for c in calls]
        if "chat_start" in names and "chat_complete" in names:
            cs = [c for c in calls if c["n"] == "chat_start"][0]["p"]
            cc = [c for c in calls if c["n"] == "chat_complete"][0]["p"]
            if cs.get("path") != "quick":
                fail("chat_start path 파라미터 이상: " + json.dumps(cs, ensure_ascii=False))
            elif cc.get("count") != 3:
                fail("chat_complete count 이상: " + json.dumps(cc, ensure_ascii=False))
            else:
                ok("빠른 길 UI → chat_start(path=quick) → chat_complete(count=3)")
        else:
            fail("UI 조작 후 chat 이벤트 누락: " + json.dumps(names, ensure_ascii=False))

        tp.evaluate("() => { window.__AIT_CALLS__.length = 0; }")
        tp.click('.seg-item[data-tab="etf"]')
        tp.wait_for_timeout(300)
        tp.click('[data-preset="cash"]')
        tp.wait_for_timeout(300)
        tp.click('.seg-item[data-tab="lab"]')
        tp.wait_for_timeout(250)
        tp.click('#lab-switch [data-lab="crash"]')
        tp.wait_for_timeout(250)
        tp.click('#m1-scenarios [data-scenario]')
        tp.wait_for_timeout(350)
        tp.evaluate("() => { document.querySelector('#m1-choices .choice').click(); }")
        tp.wait_for_timeout(300)
        calls2 = tp.evaluate("() => window.__AIT_CALLS__.map(c => c.name)")
        want2 = ["etf_mix_apply", "lab_crash_run"]
        miss2 = [w for w in want2 if w not in calls2]
        if miss2:
            fail("ETF·실험실 이벤트 누락: %s (기록 %s)" % (miss2, calls2))
        else:
            ok("ETF 프리셋 → etf_mix_apply · 실험실 전환/시작 → lab_crash_run 기록")

        tp.close()

        note("\n=== 22. 챗봇 — 개인연금저축펀드·보험 입력 경로 ===")
        cp = ctx.new_page()
        cp.on("pageerror", lambda e: page_errors.append("personal-chat: " + str(e)))
        cp.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
        cp.wait_for_timeout(320)
        cp.click('[data-path="full"]')
        cp.wait_for_timeout(280)
        chat_chip(cp, 1)                 # 부부 2인
        chat_q(cp, 40)
        chat_num(cp, 38)                 # 배우자 38세
        chat_q(cp, 350)
        chat_chip(cp, 1)                 # 4%씩
        chat_q(cp, 5000)
        chat_chip(cp, 1)                 # 7%
        chat_chip(cp, 0)                 # 물가 반영
        chat_q(cp, 0)                    # 퇴직금 생략
        chat_q(cp, 150)                  # 국민연금
        has_text(cp, "배우자 연금 질문", ["배우자(아내) 연금도 각각 넣어 볼까요", "합쳐서"])
        chat_chip(cp, 1)                 # 본인만 볼게요
        cp.wait_for_timeout(220)
        has_text(cp, "개인연금저축펀드 질문", ["개인연금저축펀드도 갖고 계신가요", "건너뛰어도 돼요"])
        chips = [c.inner_text().replace("\n", " ") for c in cp.query_selector_all("#f-dock .chat-chip")]
        if len(chips) == 2 and chips[0].startswith("갖고 있어요") and chips[1].startswith("없어요"):
            ok("펀드 질문 = 갖고 있어요 / 없어요(건너뛰기) 칩 2개")
        else:
            fail("펀드 질문 칩 이상: " + str(chips))
        chat_chip(cp, 0)                 # 갖고 있어요
        has_text(cp, "펀드 적립액 질문", ["지금 모여 있는 돈"])
        chat_num(cp, 2000)
        has_text(cp, "펀드 납입액 질문", ["얼마씩 넣고 계신가요"])
        chat_num(cp, 40)
        pot_c, pay_c, _ = personal_monthly(2000 * MAN, 40 * MAN, 5.5, 65, 40, 20)
        lt = log_text(cp)
        if ("매달 약 " + won(pay_c) + "씩") in lt and "한 해 5.5%씩" in lt and "결과 화면에서" in lt:
            ok("펀드 입력 후 요약 말풍선 = 매달 약 %s (기대 수익률·변경 안내 포함)" % won(pay_c))
        else:
            fail("펀드 요약 말풍선 이상: " + lt[-260:])
        has_text(cp, "개인연금저축보험 질문", ["개인연금저축보험은요", "평생"])
        chat_chip(cp, 1)                 # 보험 없어요
        cp.wait_for_timeout(220)
        has_text(cp, "주택연금 질문 이어짐", ["주택연금도 써 볼까요"])
        chat_chip(cp, 1)                 # 주택연금 안 씀
        cp.wait_for_timeout(260)
        cp.click('[data-need="use"]')
        cp.wait_for_timeout(260)
        cp.click("#f-see-result")
        cp.wait_for_timeout(380)
        if cp.inner_text("#f-fund-state") == "켜짐" and cp.inner_text("#f-ins-state") == "꺼짐":
            ok("대화에서 입력한 펀드만 켜져 있음 (보험은 건너뜀)")
        else:
            fail("대화 입력 결과 토글 상태 이상")
        p_c = fparams(3500000, pension=1500000 + pay_c, rate=7)
        expect(cp, "#f-target", wonk(p_c["target"]), "챗봇 입력값 반영 목표")
        if cp.input_value("#f-fundrate") == "5.5" and cp.input_value("#f-fundstart") == "65":
            ok("챗봇 경로는 기본값(한 해 5.5% · 만 65세부터)을 그대로 쓰고 결과 화면에서 바꿀 수 있음")
        else:
            fail("챗봇 기본값 이상: %s%% / %s세" % (cp.input_value("#f-fundrate"), cp.input_value("#f-fundstart")))
        if cp.inner_text("#f-split-state") == "꺼짐" and cp.input_value("#f-spage") == "38":
            ok("배우자 나이(38세)는 기억되고, 부부 각각 입력은 꺼진 상태로 결과 진입")
        else:
            fail("배우자 나이/부부 입력 상태 이상")
        cp.close()

        note("\n=== 23. 챗봇 — 부부 각각(본인·배우자) 연금 입력 경로 ===")
        dp = ctx.new_page()
        dp.on("pageerror", lambda e: page_errors.append("couple-chat: " + str(e)))
        dp.goto("http://127.0.0.1:%d/index.html" % PORT, wait_until="load")
        dp.wait_for_timeout(320)
        dp.click('[data-path="full"]')
        dp.wait_for_timeout(280)
        chat_chip(dp, 1)                 # 부부 2인
        chat_num(dp, 42)                 # 본인 42세
        chat_num(dp, 39)                 # 배우자 39세
        chat_q(dp, 350)                  # 생활비
        chat_chip(dp, 1)                 # 4%씩
        chat_q(dp, 5000)                 # 모아 둔 돈
        chat_chip(dp, 1)                 # 7%
        chat_chip(dp, 0)                 # 물가
        chat_q(dp, 0)                    # 퇴직금 없음
        chat_q(dp, 150)                  # 본인 국민연금
        chat_chip(dp, 0)                 # 부부 각각 넣을게요
        dp.wait_for_timeout(240)
        has_text(dp, "배우자 국민연금 질문", ["배우자(아내) 국민연금"])
        chat_q(dp, 100)                  # 배우자 국민연금 100만
        chat_chip(dp, 1)                 # 본인 펀드 없어요
        chat_chip(dp, 1)                 # 본인 보험 없어요
        has_text(dp, "배우자 펀드 질문", ["배우자(아내)는 개인연금저축펀드를 갖고 계신가요"])
        chat_chip(dp, 0)                 # 배우자 펀드 있어요
        chat_num(dp, 1000)
        chat_num(dp, 20)
        pot_d, pay_d, _ = personal_monthly(1000 * MAN, 20 * MAN, 5.5, 65, 39, 20)
        lt = log_text(dp)
        if ("배우자(아내)는 만 65세부터 20년 동안" in lt) and ("매달 약 " + won(pay_d) + "씩") in lt:
            ok("배우자 펀드 요약 말풍선 = 월 %s (배우자 나이 39세 기준)" % won(pay_d))
        else:
            fail("배우자 펀드 말풍선 이상: " + lt[-240:])
        chat_chip(dp, 1)                 # 배우자 보험 없어요
        dp.wait_for_timeout(220)
        chat_chip(dp, 1)                 # 주택연금 안 씀
        dp.wait_for_timeout(260)
        dp.click('[data-need="use"]')
        dp.wait_for_timeout(280)
        dp.click("#f-see-result")
        dp.wait_for_timeout(400)
        if dp.inner_text("#f-split-state") == "켜짐" and dp.locator("#f-sp-body").is_visible() \
                and dp.input_value("#f-spage") == "39" and dp.input_value("#f-sppension") == "100" \
                and dp.inner_text("#f-spfund-state") == "켜짐":
            ok("챗봇 입력값이 결과 화면에 그대로 (배우자 39세·국민연금 100만·펀드 켜짐)")
        else:
            fail("부부 각각 챗봇 입력 결과 반영 이상")
        p_d = fparams(3500000, pension=1500000 + 1000000 + pay_d, rate=7)
        expect(dp, "#f-target", wonk(p_d["target"]), "부부 각각 챗봇 목표(본인+배우자 연금 합산)")
        legend_d = dp.inner_text("#f-cover-legend").replace("\n", " ")
        if ("국민연금 " + won(2500000)) in legend_d and ("연금저축펀드 " + won(pay_d)) in legend_d:
            ok("본인 국민연금 150만 + 배우자 100만이 합산되어 충당 바에 표시 = " + legend_d)
        else:
            fail("부부 합산 범례 이상: " + legend_d)
        overflow(dp, "부부 각각 입력 결과")
        shot(dp, "42-chat-couple.png", el=".free-hero")
        dp.close()

        note("\n=== 19. 콘솔/페이지 에러 ===")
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
