#!/usr/bin/env python3
"""은퇴할께요 ETF 기준 데이터 최신화 — data/etf.json 생성 (API 키 없이 동작)

무엇을 하나요
  · app.js 카탈로그 20종의 최신 기준가·분배율(최근 12개월)·장기 가격 상승률을
    Yahoo Finance 공개 chart 엔드포인트에서 가져옵니다. (키·로그인 불필요)
  · 계산한 값을 data/etf.json 에 씁니다. 앱은 이 파일을 GitHub Pages에서 받아
    내장 기본값 위에 덮어쓰고, 실패하면 내장 기본값으로 동작합니다.

계산 방식 (앱의 '연 배당 / 연 성장' 입력값과 같은 뜻)
  · distYieldPct = 최근 12개월 분배금 합계 ÷ 현재가 × 100
  · priceCagrPct = 월봉 종가 기준 연평균 가격 상승률 (배당 제외, 최대 10년·최소 3년)
  · yieldPct  = distYieldPct 를 소수 1자리로 반올림하고 0~15%로 제한
  · growthPct = priceCagrPct 를 소수 1자리로 반올림하고 -5~18%로 제한
    (제한값은 시뮬레이션이 비현실적으로 튀지 않게 두는 안전 범위입니다)

실행
  python3 tools/update_etf_data.py              # data/etf.json 갱신 (값이 같으면 그대로 둠)
  python3 tools/update_etf_data.py --dry-run    # 파일을 쓰지 않고 결과만 확인
  python3 tools/update_etf_data.py --strict     # 20종 중 하나라도 실패하면 exit 1

실패 처리
  · 종목 하나가 실패하면 이전 data/etf.json 값(없으면 앱 내장 기본값)을 그대로 두고
    stale 목록에 남깁니다. 절반 이상 실패하면 새 파일을 쓰지 않고 exit 1.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "data" / "etf.json"
SCHEMA = "retire-fit.etf/1"
UA = "Mozilla/5.0 (compatible; retire-fit-data/1.0; +https://freewill93.github.io/invest-timemachine/)"

YIELD_MIN, YIELD_MAX = 0.0, 15.0
GROWTH_MIN, GROWTH_MAX = -5.0, 18.0
MIN_YEARS = 3.0

# 앱 카탈로그와 같은 순서 — (id, 티커, 종목명, 시장, Yahoo 심볼, 기본 배당률, 기본 성장률)
CATALOG = [
    ("schd", "SCHD", "미국 배당주 대표", "US", "SCHD", 3.1, 8.5),
    ("tdj", "TIGER 미국배당다우존스", "한국판 SCHD", "KR", "458730.KS", 2.9, 8.5),
    ("jepi", "JEPI", "S&P500 월배당 커버드콜", "US", "JEPI", 7.8, 1.8),
    ("jepq", "JEPQ", "나스닥100 월배당 커버드콜", "US", "JEPQ", 12.5, 2.5),
    ("kcc", "KODEX 미국배당커버드콜액티브", "한국판 DIVO", "KR", "441640.KS", 10.2, 3.0),
    ("tcbc", "TIGER 미국배당다우존스타겟커버드콜2호", "배당주+옵션 월배당", "KR", "458760.KS", 10.3, 2.5),
    ("vym", "VYM", "미국 고배당 대형주", "US", "VYM", 2.3, 8.0),
    ("vig", "VIG", "미국 배당성장주", "US", "VIG", 1.5, 9.5),
    ("o", "O", "리얼티인컴 (부동산)", "US", "O", 5.5, 2.0),
    ("plusdiv", "PLUS 고배당주", "국내 대표 고배당", "KR", "161510.KS", 5.2, 4.0),
    ("voo", "VOO", "미국 S&P500 대표", "US", "VOO", 1.1, 11.0),
    ("tspx", "TIGER 미국S&P500", "국내 상장 S&P500", "KR", "360750.KS", 1.1, 11.0),
    ("qqqm", "QQQM", "나스닥100 저보수", "US", "QQQM", 0.5, 14.0),
    ("tndx", "TIGER 미국나스닥100", "국내 상장 나스닥100", "KR", "133690.KS", 0.5, 14.0),
    ("vt", "VT", "전 세계 주식", "US", "VT", 1.8, 7.5),
    ("schg", "SCHG", "미국 대형 성장주", "US", "SCHG", 0.4, 13.5),
    ("smh", "SMH", "글로벌 반도체", "US", "SMH", 0.5, 16.0),
    ("ttech", "TIGER 미국테크TOP10 INDXX", "미국 빅테크 10", "KR", "381170.KS", 0.3, 15.0),
    ("k200", "KODEX 200", "한국 코스피200", "KR", "069500.KS", 1.9, 5.0),
    ("tlt", "TLT", "미국 장기 국채", "US", "TLT", 4.3, 1.0),
]

SOURCE = {
    "name": "Yahoo Finance",
    "url": "https://finance.yahoo.com/",
    "endpoint": "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=10y&interval=1mo&events=div",
    "note": "공개 시세·분배금 데이터(API 키 불필요). 국내 상장 ETF는 야후의 .KS 심볼을 씁니다.",
}
MODEL = {
    "basisDate": "가격 기준일 — 조회된 종목 중 가장 최근 거래일",
    "yieldPct": "최근 12개월 분배금 합계 ÷ 현재가 × 100 (소수 1자리, %s~%s%% 제한)" % (YIELD_MIN, YIELD_MAX),
    "growthPct": "월봉 종가 연평균 가격 상승률, 배당 제외 (최대 10년·최소 3년, 소수 1자리, %s~%s%% 제한)"
    % (GROWTH_MIN, GROWTH_MAX),
    "note": "세금·수수료를 빼지 않은 세전 값입니다. 미래 수익을 보장하지 않습니다.",
}


def log(msg: str) -> None:
    print(msg, flush=True)


def http_json(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        body = res.read()
    return json.loads(body.decode("utf-8"))


def fetch_chart(symbol: str, timeout: float, attempts: int = 3) -> dict:
    url = SOURCE["endpoint"].format(symbol=symbol)
    last = None
    for i in range(attempts):
        try:
            return http_json(url, timeout)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as err:
            last = err
            if i + 1 < attempts:
                time.sleep(1.5 * (i + 1))
    raise RuntimeError("%s 조회 실패: %s" % (symbol, last))


def read_chart(payload: dict) -> dict:
    """chart 응답 → 현재가·기준일·최근 12개월 분배금·장기 가격 CAGR"""
    result = (payload.get("chart") or {}).get("result")
    if not result:
        raise RuntimeError("chart 결과 없음: %s" % (payload.get("chart") or {}).get("error"))
    res = result[0]
    meta = res.get("meta") or {}
    price = meta.get("regularMarketPrice")
    stamp = meta.get("regularMarketTime")
    if not isinstance(price, (int, float)) or not math.isfinite(price) or price <= 0:
        raise RuntimeError("현재가 없음")
    if not stamp:
        raise RuntimeError("기준 시각 없음")
    as_of = dt.datetime.fromtimestamp(int(stamp), dt.timezone.utc).date()

    divs = ((res.get("events") or {}).get("dividends") or {})
    cutoff = int(stamp) - 365 * 86400
    ttm = 0.0
    for row in divs.values():
        amount = row.get("amount")
        at = row.get("date")
        if isinstance(amount, (int, float)) and isinstance(at, (int, float)) and at > cutoff:
            ttm += float(amount)

    stamps = res.get("timestamp") or []
    closes = ((res.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    pairs = [(stamps[i], closes[i]) for i in range(min(len(stamps), len(closes)))
             if isinstance(closes[i], (int, float)) and math.isfinite(closes[i]) and closes[i] > 0]
    cagr = None
    years = None
    if len(pairs) >= 2:
        years = (pairs[-1][0] - pairs[0][0]) / (365.25 * 86400)
        if years >= MIN_YEARS:
            ratio = pairs[-1][1] / pairs[0][1]
            if ratio > 0:
                cagr = (ratio ** (1.0 / years) - 1.0) * 100.0

    currency = meta.get("currency") or ("KRW" if meta.get("symbol", "").endswith(".KS") else "USD")
    return {
        "price": round(float(price), 4),
        "priceAsOf": as_of.isoformat(),
        "currency": currency,
        "distTtm": round(ttm, 4),
        "distYieldPct": round(ttm / float(price) * 100.0, 2),
        "cagrYears": round(years, 1) if years is not None else None,
        "priceCagrPct": round(cagr, 2) if cagr is not None else None,
    }


def clamp_round(value, lo, hi):
    return round(max(lo, min(hi, float(value))), 1)


def load_previous(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("etfs"), list):
            return {row.get("id"): row for row in data["etfs"] if isinstance(row, dict)}
    except (OSError, ValueError):
        pass
    return {}


def build(previous: dict, timeout: float, strict: bool) -> tuple[dict, int]:
    rows, stale, failed = [], [], []
    for id_, ticker, name, market, symbol, def_y, def_g in CATALOG:
        prev = previous.get(id_) or {}
        base = {
            "id": id_,
            "ticker": ticker,
            "name": name,
            "market": market,
            "symbol": symbol,
            "sourceUrl": "https://finance.yahoo.com/quote/%s" % symbol,
        }
        try:
            quote = read_chart(fetch_chart(symbol, timeout))
        except Exception as err:  # noqa: BLE001 — 종목 실패는 다음 종목으로 넘어간다
            failed.append("%s(%s): %s" % (id_, symbol, err))
            stale.append(id_)
            rows.append({
                **base,
                "currency": prev.get("currency") or ("KRW" if market == "KR" else "USD"),
                "price": prev.get("price"),
                "priceAsOf": prev.get("priceAsOf"),
                "distTtm": prev.get("distTtm"),
                "distYieldPct": prev.get("distYieldPct"),
                "cagrYears": prev.get("cagrYears"),
                "priceCagrPct": prev.get("priceCagrPct"),
                "yieldPct": float(prev.get("yieldPct", def_y)),
                "growthPct": float(prev.get("growthPct", def_g)),
                "stale": True,
            })
            continue

        growth_raw = quote["priceCagrPct"]
        yield_raw = quote["distYieldPct"]
        growth = clamp_round(growth_raw, GROWTH_MIN, GROWTH_MAX) if growth_raw is not None else def_g
        yield_ = clamp_round(yield_raw, YIELD_MIN, YIELD_MAX)
        rows.append({
            **base,
            "currency": quote["currency"],
            "price": quote["price"],
            "priceAsOf": quote["priceAsOf"],
            "distTtm": quote["distTtm"],
            "distYieldPct": yield_raw,
            "cagrYears": quote["cagrYears"],
            "priceCagrPct": growth_raw,
            "yieldPct": yield_,
            "growthPct": growth,
            "stale": False,
        })

    dates = sorted(r["priceAsOf"] for r in rows if r.get("priceAsOf"))
    basis = dates[-1] if dates else dt.date.today().isoformat()
    payload = {
        "schema": SCHEMA,
        "basisDate": basis,
        "generatedAt": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "source": SOURCE,
        "model": MODEL,
        "count": len(rows),
        "stale": stale,
        "etfs": rows,
    }
    return payload, len(failed)


def same_values(old: dict, new: dict) -> bool:
    """generatedAt 만 다른지 비교 — 같으면 파일을 건드리지 않는다(불필요한 커밋 방지)"""
    a = {k: v for k, v in old.items() if k != "generatedAt"}
    b = {k: v for k, v in new.items() if k != "generatedAt"}
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def main() -> int:
    ap = argparse.ArgumentParser(description="은퇴할께요 ETF 기준 데이터 최신화")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="출력 파일 (기본 data/etf.json)")
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 출력")
    ap.add_argument("--strict", action="store_true", help="한 종목이라도 실패하면 exit 1")
    ap.add_argument("--timeout", type=float, default=20.0, help="요청 타임아웃(초)")
    ap.add_argument("--quiet", action="store_true", help="요약 표를 출력하지 않음")
    args = ap.parse_args()

    out = Path(args.out)
    previous = load_previous(out)
    log("ETF 기준 데이터 조회 시작 — %d종 (source: Yahoo Finance)" % len(CATALOG))
    payload, failed = build(previous, args.timeout, args.strict)

    if not args.quiet:
        log("")
        log("  %-8s %-34s %10s %8s %8s %6s" % ("id", "종목", "기준가", "분배율", "성장률", "기준일"))
        for r in payload["etfs"]:
            price = "-" if r.get("price") is None else ("{:,}".format(round(r["price"])))
            log("  %-8s %-34s %10s %7.1f%% %7.1f%% %6s%s" % (
                r["id"], r["ticker"][:32], price, r["yieldPct"], r["growthPct"], r["priceAsOf"] or "-",
                "  ← 이전 값 유지" if r.get("stale") else ""))
        log("")

    if failed > len(CATALOG) / 2:
        log("실패 %d종 / %d종 — 절반 이상 실패해 파일을 쓰지 않습니다." % (failed, len(CATALOG)))
        for line in payload["stale"]:
            log("  stale: " + str(line))
        return 1
    if args.strict and failed:
        log("--strict: %d종 실패" % failed)
        return 1

    log("기준일 %s · 최신 %d종 / 이전 값 유지 %d종" % (
        payload["basisDate"], len(CATALOG) - failed, failed))

    if args.dry_run:
        log("--dry-run: 파일을 쓰지 않았습니다 (%s)" % out)
        return 0

    if out.exists():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
            if isinstance(old, dict) and same_values(old, payload):
                log("변경 없음 — %s 그대로 둡니다." % out)
                return 0
        except (OSError, ValueError):
            pass

    out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    out.write_text(text, encoding="utf-8")
    log("저장 완료: %s (%d bytes)" % (out, len(text.encode("utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
