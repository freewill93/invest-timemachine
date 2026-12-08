#!/usr/bin/env python3
"""투자 타임머신 · GOOGLEFINANCE 구글 시트 생성 스크립트

사용: python3 tools/make_sheet.py <spreadsheetId>
- '요약' 탭: 종목별 2016~2025 연말 종가 + 2026-12-08 현재가 (GOOGLEFINANCE 수식)
- '원자료' 탭: 연도별 12월 마지막 거래주 종가 원본 테이블 (검증용)
시트는 비어 있는 상태를 가정하고 A1부터 덮어쓴다.
"""
import json
import subprocess
import sys

SS = sys.argv[1]
WORKSHEET = "요약"
COLS = 16

YEAR_END_US = ["2016-12-30", "2017-12-29", "2018-12-31", "2019-12-31", "2020-12-31",
               "2021-12-31", "2022-12-30", "2023-12-29", "2024-12-31", "2025-12-31"]
YEAR_END_KR = ["2016-12-29", "2017-12-28", "2018-12-28", "2019-12-30", "2020-12-30",
               "2021-12-30", "2022-12-29", "2023-12-28", "2024-12-30", "2025-12-30"]
SPX_DATES = list(YEAR_END_US)
SPX_DATES[3] = "2019-12-30"   # GOOGLEFINANCE에 2019-12-31 S&P 500 종가 행이 없음

INST = [
    ("NASDAQ:SBUX", "스타벅스", "NASDAQ:SBUX", "USD", YEAR_END_US),
    ("NASDAQ:AAPL", "애플", "NASDAQ:AAPL", "USD", YEAR_END_US),
    ("NASDAQ:NFLX", "넷플릭스", "NASDAQ:NFLX", "USD", YEAR_END_US),
    ("NYSE:KO", "코카콜라", "NYSE:KO", "USD", YEAR_END_US),
    ("NYSEARCA:SPY", "S&P 500 (SPY ETF)", "NYSEARCA:SPY", "USD", YEAR_END_US),
    ("NASDAQ:QQQ", "나스닥 100 (QQQ ETF)", "NASDAQ:QQQ", "USD", YEAR_END_US),
    ("KRX:005930", "삼성전자", "KRX:005930", "KRW", YEAR_END_KR),
    ("INDEXSP:.INX", "S&P 500 지수", "INDEXSP:.INX", "지수(pt)", SPX_DATES),
    ("INDEXNASDAQ:NDX", "나스닥 100 지수", "INDEXNASDAQ:NDX", "지수(pt)", YEAR_END_US),
]


def close_f(tk, d):
    y, m, dd = [int(x) for x in d.split("-")]
    return ('=INDEX(GOOGLEFINANCE("%s","close",DATE(%d,%d,%d),DATE(%d,%d,%d)),2,2)'
            % (tk, y, m, dd, y, m, dd))


def pad(row):
    return row + [""] * (COLS - len(row))


rows = []


def add(row):
    rows.append(pad(row))


add(["⏳ 투자 타임머신 · GOOGLEFINANCE 주가 데이터"])
add(['="기준일 " & TEXT(TODAY(),"yyyy-mm-dd") & " (Asia/Seoul) · 출처: Google Finance (GOOGLEFINANCE 함수, 20분 지연)"'])
add(["D~M열 = 연도별 마지막 거래일 종가(close) · N열 = 2026-12-08 현재가(price) · "
     "P열 = 2016년말 → 현재 배수 · 삼성전자는 액면분할(2018, 50:1) 조정 기준"])
add([])
add(["종목", "티커", "통화", "2016", "2017", "2018", "2019", "2020", "2021", "2022",
     "2023", "2024", "2025", "2026 현재가", "현재가 시각", "2016→현재"])

first_data_row = len(rows) + 1
for tk, name, label, cur, dates in INST:
    row = [name, label, cur] + [close_f(tk, d) for d in dates]
    row += ['=GOOGLEFINANCE("%s","price")' % tk,
            '=TEXT(GOOGLEFINANCE("%s","tradetime"),"yyyy-mm-dd hh:mm")' % tk]
    r = len(rows) + 1
    row.append('=ROUND(N%d/D%d,3)' % (r, r))
    add(row)
last_data_row = len(rows)

add([])
add(["기간 수익률 (연말 종가 → 2026-12-08 현재가, %)"])
add(["종목", "1년 (2025.12 →)", "3년 (2023.12 →)", "5년 (2021.12 →)", "10년 (2016.12 →)"])
for r in range(first_data_row, last_data_row + 1):
    add(['=A%d' % r,
         '=ROUND((N%d/M%d-1)*100,1)' % (r, r),
         '=ROUND((N%d/K%d-1)*100,1)' % (r, r),
         '=ROUND((N%d/I%d-1)*100,1)' % (r, r),
         '=ROUND((N%d/D%d-1)*100,1)' % (r, r)])

add([])
add(["최근 확인 (2026-11-27 종가 → 현재가, 시세 이상 여부 점검)"])
add(["종목", "2026-11-27 종가", "현재가", "2주 변화(%)"])
for k, (tk, name, label, cur, dates) in enumerate(INST[:7]):
    r = len(rows) + 1
    add([name, close_f(tk, "2026-11-27"), "=N%d" % (first_data_row + k),
         '=ROUND((C%d/B%d-1)*100,1)' % (r, r)])

add([])
add(["모드 2 · 소비 vs 주식 매핑 (같은 금액을 매월 매수했을 때는 앱에서 계산)"])
add(["소비 항목", "월 환산", "종목", "티커", "10년 주가 변화(%)"])
for nm, amt, sn, tk, idx in [("☕ 스타벅스 매일 1잔", 120000, "스타벅스", "NASDAQ:SBUX", 0),
                             ("📱 아이폰 신형 구매", 65000, "애플", "NASDAQ:AAPL", 1),
                             ("🍿 OTT 구독", 17000, "넷플릭스", "NASDAQ:NFLX", 2),
                             ("🍗 치킨·배달", 100000, "코카콜라", "NYSE:KO", 3)]:
    r = first_data_row + idx
    add([nm, amt, sn, tk, '=ROUND((N%d/D%d-1)*100,1)' % (r, r)])

add([])
add(["모드 3 · 월급 적립식 4개 자산"])
add(["자산", "티커", "배당 재투자 가정(연)", "10년 주가 변화(%)", "비고"])
add(["예적금", "-", "3.0%", "-", "연 3.0% 월 복리"])
for nm, tk, dv, idx, note in [("S&P 500", "INDEXSP:.INX", "1.5%", 7, "지수 기준"),
                              ("나스닥 100", "INDEXNASDAQ:NDX", "0.5%", 8, "지수 기준"),
                              ("삼성전자", "KRX:005930", "2.0%", 6, "분할 조정")]:
    r = first_data_row + idx
    add([nm, tk, dv, '=ROUND((N%d/D%d-1)*100,1)' % (r, r), note])

rng = "%s!A1:P%d" % (WORKSHEET, len(rows))
p = subprocess.run(["gog", "sheets", "update", SS, rng,
                    "--values-json", json.dumps(rows, ensure_ascii=False)],
                   capture_output=True, text=True)
print(p.stdout.strip()[:400])
print("wrote rows:", len(rows))
