/* =========================================================
   🌴 은퇴할께요 · 3탭 프로토타입 (빌드 없는 순수 JS)
   1) 🎯 은퇴 설계   2) 🧩 ETF 조합   3) 🧪 실험실(적립식·소비·폭락장)
   모든 수치는 가정과 과거 데이터를 단순화한 재미용 시뮬레이션입니다.
   ========================================================= */
(function () {
  'use strict';

  /* ---------------- 유틸 ---------------- */
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };
  var clamp = function (v, lo, hi) { return Math.max(lo, Math.min(hi, v)); };

  function num(n) { return Math.round(n).toLocaleString('ko-KR'); }

  function won(n) {
    var v = Math.round(n);
    var abs = Math.abs(v);
    if (abs >= 100000000) {
      return (v / 100000000).toFixed(2).replace(/\.?0+$/, '') + '억원';
    }
    if (abs >= 10000) {
      return Math.round(v / 10000).toLocaleString('ko-KR') + '만원';
    }
    return num(v) + '원';
  }

  function signed(v, digits) {
    var d = digits === undefined ? 1 : digits;
    return (v > 0 ? '+' : '') + v.toFixed(d);
  }

  function toast(msg) {
    var t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(function () { t.classList.remove('show'); }, 2300);
  }

  function openModal(html, opts) {
    var box = $('#modal');
    box.classList.toggle('is-sheet', !!(opts && opts.sheet));
    $('#modal-body').innerHTML = html;
    box.hidden = false;
  }
  function closeModal() {
    var box = $('#modal');
    box.hidden = true;
    box.classList.remove('is-sheet');
  }

  /* ---------------- 이벤트 계측 (앱인토스 퍼널) ----------------
     앱인토스 콘솔은 "이벤트명" 단위로만 집계하고 파라미터 값별 분해를 지원하지 않는다.
     그래서 중요한 퍼널 단계는 이름을 하나씩 나눠 보낸다.
       chat_start · chat_complete · chat_skip · etf_mix_apply
       lab_dca_run · lab_spend_run · lab_crash_run · share_click · ad_reward

     · SDK 미연동 상태에서도 안전하게 동작한다.
         1) window.__AIT_TRACKER__.track(name, params, done)  ← 콘솔 SDK 규격
         2) window.dataLayer.push({event: name, ...})         ← GTM 방식
         3) window.__AIT_EVENTS__ 버퍼                          ← 미연동/QA용
     · 동시에 여러 이벤트가 들어와도 유실되지 않도록 **한 건씩 순차 전송**한다.
       (앞 건이 끝나야 다음 건을 꺼낸다. 응답이 없으면 800ms 뒤 다음으로 넘어간다.)
     · 파라미터는 원시값만, 화이트리스트 키만 보낸다. 금액·나이·이름 같은 개인정보는 보내지 않는다.
     ========================================================= */
  var TRACK = { queue: [], busy: false, sent: 0, failed: 0, timeout: 800, cap: 200 };
  var TRACK_KEYS = {
    path: 1, screen: 1, preset: 1, kind: 1, count: 1, years: 1,
    mode: 1, action: 1, step: 1, result: 1, tab: 1
  };

  /* 이벤트를 실제로 넘겨줄 곳을 고른다 (매 전송 시점에 다시 본다) */
  function trackSink() {
    var t = window.__AIT_TRACKER__;
    if (t && typeof t.track === 'function') {
      return function (name, params, done) {
        var ret = t.track(name, params, done);
        if (ret && typeof ret.then === 'function') ret.then(function () { done(); }, function () { done(false); });
      };
    }
    if (Object.prototype.toString.call(window.dataLayer) === '[object Array]') {
      return function (name, params, done) {
        var row = { event: name };
        for (var k in params) { if (params.hasOwnProperty(k)) row[k] = params[k]; }
        window.dataLayer.push(row);
        done();
      };
    }
    return function (name, params, done) {
      if (Object.prototype.toString.call(window.__AIT_EVENTS__) !== '[object Array]') {
        window.__AIT_EVENTS__ = [];
      }
      var buf = window.__AIT_EVENTS__;
      var row = { event: name, params: params, at: new Date().toISOString() };
      buf.push(row);
      if (buf.length > TRACK.cap) buf.splice(0, buf.length - TRACK.cap);
      if (window.__AIT_DEBUG__ && window.console) console.log('[track]', name, params);
      done();
    };
  }

  function trackEvent(name, params) {
    if (!name || typeof name !== 'string') return;
    var clean = {};
    if (params) {
      for (var k in params) {
        if (!params.hasOwnProperty(k) || !TRACK_KEYS[k]) continue;
        var v = params[k];
        if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') clean[k] = v;
      }
    }
    TRACK.queue.push({ name: name, params: clean, done_: false, timer: 0 });
    trackFlush();
  }

  function trackFlush() {
    if (TRACK.busy || !TRACK.queue.length) return;
    var job = TRACK.queue[0];
    TRACK.busy = true;
    var finish = function (okFlag) {
      if (job.done_) return;
      job.done_ = true;
      clearTimeout(job.timer);
      TRACK.queue.shift();
      if (okFlag === false) TRACK.failed++; else TRACK.sent++;
      TRACK.busy = false;
      /* 다음 건은 다음 tick에 — 앞 건이 끝난 뒤에만 나간다 */
      if (TRACK.queue.length) setTimeout(trackFlush, 0);
    };
    job.timer = setTimeout(function () { finish(false); }, TRACK.timeout);
    try {
      trackSink()(job.name, job.params, finish);
    } catch (err) {
      finish(false);
    }
  }

  /* QA/디버그 훅 — 콘솔에서 대기·전송 건수를 확인할 수 있다 */
  window.__AIT_ANALYTICS__ = {
    track: trackEvent,
    pending: function () { return TRACK.queue.length; },
    sent: function () { return TRACK.sent; },
    failed: function () { return TRACK.failed; }
  };

  $('#modal').addEventListener('click', function (e) {
    if (e.target.closest('[data-close]')) closeModal();
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !$('#modal').hidden) closeModal();
  });

  /* ---------------- 탭 이동 ---------------- */
  var TABS = ['free', 'etf', 'lab'];
  var LABS = ['dca', 'spend', 'crash'];
  function setTab(t) {
    if (TABS.indexOf(t) < 0) t = 'free';
    $$('.seg-item').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.tab === t);
    });
    $$('.mode').forEach(function (s) {
      s.classList.toggle('is-active', s.id === 'tab-' + t);
    });
    window.scrollTo({ top: 0, behavior: 'auto' });
  }
  var LAB = 'dca';
  function setLab(name) {
    if (LABS.indexOf(name) < 0) name = 'dca';
    LAB = name;
    $$('#lab-switch button').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.lab === name);
    });
    $$('.lab-panel').forEach(function (p) {
      p.classList.toggle('is-active', p.id === 'lab-' + name);
    });
  }
  $('#segment').addEventListener('click', function (e) {
    var b = e.target.closest('.seg-item');
    if (b) setTab(b.dataset.tab);
  });
  $('#lab-switch').addEventListener('click', function (e) {
    var b = e.target.closest('[data-lab]');
    if (!b) return;
    setLab(b.dataset.lab);
    var ev = { dca: 'lab_dca_run', spend: 'lab_spend_run', crash: 'lab_crash_run' }[b.dataset.lab];
    if (ev) trackEvent(ev, { screen: b.dataset.lab });
    window.scrollTo({ top: 0, behavior: 'auto' });
  });

  /* =========================================================
     탭 1 · 경제적 자유 설계 (시작 안내 → 챗봇 대화 → 결과 대시보드)
     - 시작 안내: 이 앱이 해 주는 일 + "숫자는 대충 골라도 됩니다"
                  + 차근차근(전체) / 빠른 길(나이·생활비·모아 둔 돈 3문항)
     - 챗봇: 한 번에 하나씩 묻고, 답하면 말풍선이 쌓인다.
             이전 답변 말풍선을 누르면 그 질문으로 되돌아가 고칠 수 있다.
     - 필요한 돈: 생활비를 꺼내 쓰는 방법 3종
         · 배당 받아 쓰기  = (월 부족분 × 12) / 배당률
         · 매년 4%씩 꺼내 쓰기 = 월 부족분 × 12 × 25
         · 30년에 나눠 쓰기 = 30년(360개월) 원리금 소진 현재가치
     - 마지막 문항은 "목표까지 한 달에 얼마면 될까" 역산 추천값 카드
         M = (T − A(1+r)^N) · r / ((1+r)^N − 1)   ← fNeedMonthly()
     - 연금 = 국민연금 + 개인연금저축(펀드·보험) + 주택연금(HF 2026.3.1 표 2차원 보간) + 퇴직금(÷240)
        · 개인연금저축펀드 = 지금 적립액·매달 납입액을 기대 수익률로 굴려 20년 나눠 받기
        · 개인연금저축보험 = 같은 방식으로 굴리되 보수적 이율로 만 90세까지 평생 받기
     - 퇴직금 일시금 = 은퇴 시점 가용 자산에 합산 (= 투자로 채울 금액에서 차감)
     - 결과 화면: 필요한 돈 · 은퇴 나이 · 모자란 생활비 · 쉬운 해설 · 차트 · 순위
     ========================================================= */
  var INFL = 0.025;
  var MAX_MONTHS = 60 * 12;
  var MAN = 10000;                       /* 입력 단위 = 만원 */
  var PENSION_AGE = 65;                  /* 국민연금 개시 만 65세 */
  var BASE_YEAR = 2026;

  /* ---------------- 개인연금저축 — 펀드 · 보험 ----------------
     이름은 비슷하지만 굴리는 방식이 달라서 따로 계산한다.
       · 개인연금저축펀드 : 내가 고른 펀드·ETF로 굴린다. 기대 수익률이 높은 대신
                            원금이 줄 수 있어서, 모은 돈을 20년에 나눠 받는 것으로 본다.
       · 개인연금저축보험 : 보험사가 공시이율로 굴린다. 수익률은 낮지만(연 2~3%대)
                            원금 손실이 거의 없고 평생 받는 구조라 만 90세까지 받는 것으로 본다.
     둘 다 지금 나이부터 받기 시작 나이까지 매달 같은 금액을 넣는다고 가정하고,
     받는 동안에도 같은 이율로 굴러간다고 보고 매달 같은 금액을 나눠 받는 식으로 계산한다.
       적립금 = B(1+r)^n + M((1+r)^n − 1)/r        (r = 월 이율, n = 납입 개월)
       월 수령액 = 적립금 × r / (1 − (1+r)^−n)      (받는 기간 n개월) */
  var PERSONAL = {
    fund: {
      id: 'fund', name: '개인연금저축펀드', short: '연금저축펀드', emoji: '📈',
      rateDef: 5.5, rateMin: 0.5, rateMax: 12,
      balDef: 1000 * MAN, monthlyDef: 30 * MAN,
      payoutYears: 20,
      tag: '투자형 · 수익률 높고 원금이 줄 수 있어요',
      note: '모은 돈을 20년 동안 나눠 받는 것으로 계산'
    },
    ins: {
      id: 'ins', name: '개인연금저축보험', short: '연금저축보험', emoji: '🛡️',
      rateDef: 2.8, rateMin: 1, rateMax: 6,
      balDef: 1000 * MAN, monthlyDef: 20 * MAN,
      payoutYears: 0,                 /* 0 = 평생(만 90세까지) */
      tag: '보장형 · 이율은 낮지만 평생 받아요',
      note: '만 90세까지 평생 받는 것으로 계산'
    }
  };
  var PERSONAL_END_AGE = 90;

  /* 연금소득세(지방소득세 포함) — 받기 시작하는 나이에 따라 세율이 다르다 */
  function pensionTaxRate(startAge) {
    if (startAge >= 80) return 5.5;
    if (startAge >= 70) return 4.4;
    return 3.3;
  }

  /* 개인연금저축 한 상품의 예상 월 수령액(세전)
     cfg = { balance(원), monthly(원), rate(%), start(세), age(세), years(0=평생) } */
  function personalMonthly(cfg) {
    var start = Math.max(cfg.start, cfg.age);        /* 이미 지났으면 지금부터 받는 것으로 */
    var n = Math.max(0, Math.round((start - cfg.age) * 12));
    var r = (cfg.rate / 100) / 12;
    var bal = Math.max(0, cfg.balance);
    var mon = Math.max(0, cfg.monthly);
    var pot;
    if (n <= 0) pot = bal;
    else if (r > 0) pot = bal * Math.pow(1 + r, n) + mon * (Math.pow(1 + r, n) - 1) / r;
    else pot = bal + mon * n;
    var months = cfg.years > 0 ? Math.round(cfg.years * 12)
      : Math.max(12, (PERSONAL_END_AGE - start) * 12);
    var pay = pot <= 0 ? 0 : (r > 0 ? pot * r / (1 - Math.pow(1 + r, -months)) : pot / months);
    var tax = pensionTaxRate(start);
    return {
      start: start, months: months, years: months / 12, pot: pot,
      monthly: pay, tax: tax, net: pay * (1 - tax / 100)
    };
  }

  /* 부부 각각 입력할 때 누구의 값인지 — who: 'me'(본인·남편) / 'sp'(배우자·아내) */
  function whoOf(who) { return who === 'sp' ? 'sp' : 'me'; }

  /* 상품 설정 + 지금 입력값 → personalMonthly 결과 (본인·배우자 각각) */
  function personalOf(prod, c, who) {
    var w = whoOf(who);
    var isFund = prod.id === 'fund';
    var on = w === 'sp'
      ? (isFund ? c.spFundOn : c.spInsOn)
      : (isFund ? c.fundOn : c.insOn);
    if (!on) return null;
    return personalMonthly({
      balance: w === 'sp' ? (isFund ? c.spFundBal : c.spInsBal) : (isFund ? c.fundBal : c.insBal),
      monthly: w === 'sp' ? (isFund ? c.spFundMonthly : c.spInsMonthly) : (isFund ? c.fundMonthly : c.insMonthly),
      rate: w === 'sp' ? (isFund ? c.spFundRate : c.spInsRate) : (isFund ? c.fundRate : c.insRate),
      start: w === 'sp' ? (isFund ? c.spFundStart : c.spInsStart) : (isFund ? c.fundStart : c.insStart),
      age: w === 'sp' ? c.spouseAge : c.age,
      years: prod.payoutYears
    });
  }

  /* ---------------- 가구 구성 · 나이 → 권장 노후 생활비 ----------------
     2025 KB골든라이프 보고서(부부 최소 248·적정 350만원)
     국민연금연구원 국민노후보장패널 제10차(2023) 개인 최소 136.1·적정 192.1만원
     3·4인은 부부 기준에 자녀 1~2인 추가 지출을 더한 추정값. 단위: 만원/월(2025년 물가) */
  var HOUSEHOLDS = [
    { id: 'single', name: '1인 가구', min: 136, proper: 192, src: '국민연금연구원 제10차(2023) 개인 기준' },
    { id: 'couple', name: '부부 2인', min: 248, proper: 350, src: '2025 KB골든라이프 보고서' },
    { id: 'three', name: '3인 가족', min: 310, proper: 420, src: '부부 기준 + 자녀 1인 추정' },
    { id: 'four', name: '4인 이상', min: 360, proper: 480, src: '부부 기준 + 자녀 2인 추정' }
  ];
  var AGE_RANGE = { min: 20, max: 75, def: 40 };

  function hhOf(id) {
    return HOUSEHOLDS.filter(function (h) { return h.id === id; })[0] || HOUSEHOLDS[1];
  }

  /* 만 75세를 넘으면 여가·교통비가 줄고 의료비가 늘어 활동기의 약 85%로 본다(가정) */
  function ageBand(age) {
    return age >= 75
      ? { id: 'late', label: '만 75세 이상', factor: 0.85, note: '후기 — 여가·교통비는 줄고 의료비는 늘어 약 85%' }
      : { id: 'active', label: '활동기', factor: 1, note: '은퇴 직후 활동기 기준' };
  }

  function recFor(hhId, age) {
    var hh = hhOf(hhId);
    var band = ageBand(age);
    return {
      hh: hh, band: band,
      min: Math.round(hh.min * band.factor),
      proper: Math.round(hh.proper * band.factor)
    };
  }
  var REC = recFor('couple', AGE_RANGE.def);

  /* ---------------- 노후 자산 운용 방식 3종 ---------------- */
  var MODES = {
    div: {
      id: 'div', name: '배당금으로 생활하기',
      desc: '모은 돈은 그대로 두고, 해마다 나오는 배당금만 받아서 생활비로 써요.',
      rateLbl: '배당률', rateDef: 5.0, rateMin: 2.0, rateMax: 10.0
    },
    rule4: {
      id: 'rule4', name: '매년 4%씩 꺼내 쓰기',
      desc: '모은 돈에서 해마다 4%씩만 꺼내 써요. 30년 가까이 쓸 수 있다고 보는 가장 흔한 계산이에요.'
    },
    dep: {
      id: 'dep', name: '30년에 나눠 쓰기',
      desc: '예금 이자와 원금을 30년 동안 조금씩 나눠 쓰는 방식이라, 필요한 돈이 가장 적어요.',
      rateLbl: '예금 이자', rateDef: 3.0, rateMin: 0.5, rateMax: 7.0
    }
  };
  function modeOf(id) { return MODES[id] || MODES.rule4; }

  /* ---------------- 주택연금 월지급금 표 (HF 2026.3.1 적용) ----------------
     일반주택 · 종신지급방식 · 정액형 · 부부 중 연소자 기준, 단위 천원/월
     행 = 가입 나이(55~80세), 열 = 집값 1억~12억 */
  var HF = {
    asOf: '2026.3.1',
    capEok: 12,
    ages: [55, 60, 65, 70, 75, 80],
    rows: [
      [156, 312, 468, 624, 780, 936, 1092, 1248, 1404, 1560, 1716, 1872],
      [210, 421, 632, 842, 1053, 1264, 1475, 1685, 1896, 2107, 2318, 2528],
      [252, 505, 758, 1011, 1264, 1517, 1770, 2023, 2276, 2529, 2782, 3035],
      [307, 615, 923, 1231, 1539, 1847, 2155, 2462, 2770, 3078, 3386, 3414],
      [381, 762, 1143, 1525, 1906, 2287, 2669, 3050, 3431, 3666, 3666, 3666],
      [483, 966, 1449, 1932, 2416, 2899, 3382, 3865, 4060, 4060, 4060, 4060]
    ],
    /* priceWon: 원 단위 집 시세, age: 가입 시작 나이(만) → 천원/월 */
    monthly: function (priceWon, age) {
      var p = clamp(priceWon / 100000000, 0, this.capEok);   /* 억 단위 */
      var a = clamp(age, this.ages[0], this.ages[this.ages.length - 1]);
      function atRow(row) {
        if (p <= 1) return row[0] * Math.max(0, p);          /* 1억 미만은 0~1억 비례 */
        var i = Math.min(10, Math.floor(p) - 1);
        var f = p - (i + 1);
        return row[i] + (row[i + 1] - row[i]) * f;
      }
      var i = 0;
      while (i < this.ages.length - 2 && a > this.ages[i + 1]) i++;
      var a0 = this.ages[i], a1 = this.ages[i + 1];
      var t = (a - a0) / (a1 - a0);
      return atRow(this.rows[i]) + (atRow(this.rows[i + 1]) - atRow(this.rows[i])) * clamp(t, 0, 1);
    }
  };

  /* ---------------- 입력 필드 (단위: 만원 / 나이는 세) ---------------- */
  var LEVER = {
    living: { min: 50, max: 3000, step: 50 },
    asset: { min: 0, max: 1000000, step: 500 },
    monthly: { min: 0, max: 5000, step: 10 },
    pension: { min: 0, max: 1500, step: 10 },
    severance: { min: 0, max: 100000, step: 500 },
    houseprice: { min: 0, max: 200000, step: 5000 },
    houseage: { min: 55, max: 80, step: 1 },
    age: { min: 20, max: 75, step: 1 },
    fundbal: { min: 0, max: 100000, step: 100 },
    fundmon: { min: 0, max: 500, step: 5 },
    fundrate: { min: 0.5, max: 12, step: 0.1, dec: true },
    fundstart: { min: 55, max: 80, step: 1 },
    insbal: { min: 0, max: 100000, step: 100 },
    insmon: { min: 0, max: 500, step: 5 },
    insrate: { min: 1, max: 6, step: 0.1, dec: true },
    insstart: { min: 55, max: 80, step: 1 },
    spage: { min: 20, max: 85, step: 1 },
    sppension: { min: 0, max: 1500, step: 10 },
    spfundbal: { min: 0, max: 100000, step: 100 },
    spfundmon: { min: 0, max: 500, step: 5 },
    spfundrate: { min: 0.5, max: 12, step: 0.1, dec: true },
    spfundstart: { min: 55, max: 80, step: 1 },
    spinsbal: { min: 0, max: 100000, step: 100 },
    spinsmon: { min: 0, max: 500, step: 5 },
    spinsrate: { min: 1, max: 6, step: 0.1, dec: true },
    spinsstart: { min: 55, max: 80, step: 1 }
  };
  var FIELD_IDS = {
    living: 'f-living', asset: 'f-asset', monthly: 'f-monthly',
    pension: 'f-pension', severance: 'f-severance',
    houseprice: 'f-houseprice', houseage: 'f-houseage', age: 'f-age',
    fundbal: 'f-fundbal', fundmon: 'f-fundmon', fundrate: 'f-fundrate', fundstart: 'f-fundstart',
    insbal: 'f-insbal', insmon: 'f-insmon', insrate: 'f-insrate', insstart: 'f-insstart',
    spage: 'f-spage', sppension: 'f-sppension',
    spfundbal: 'f-spfundbal', spfundmon: 'f-spfundmon', spfundrate: 'f-spfundrate', spfundstart: 'f-spfundstart',
    spinsbal: 'f-spinsbal', spinsmon: 'f-spinsmon', spinsrate: 'f-spinsrate', spinsstart: 'f-spinsstart'
  };
  var MSG_IDS = {
    living: 'f-living-msg', asset: 'f-asset-msg', monthly: 'f-monthly-msg',
    pension: 'f-pension-msg', severance: 'f-severance-msg',
    houseprice: 'f-houseprice-msg', houseage: 'f-houseage-msg', age: 'f-age-msg',
    fundbal: 'f-fundbal-msg', fundmon: 'f-fundmon-msg', fundrate: 'f-fundrate-msg', fundstart: 'f-fundstart-msg',
    insbal: 'f-insbal-msg', insmon: 'f-insmon-msg', insrate: 'f-insrate-msg', insstart: 'f-insstart-msg',
    spage: 'f-spage-msg', sppension: 'f-sppension-msg',
    spfundbal: 'f-spfundbal-msg', spfundmon: 'f-spfundmon-msg', spfundrate: 'f-spfundrate-msg', spfundstart: 'f-spfundstart-msg',
    spinsbal: 'f-spinsbal-msg', spinsmon: 'f-spinsmon-msg', spinsrate: 'f-spinsrate-msg', spinsstart: 'f-spinsstart-msg'
  };
  /* 입력 키 → F 안의 값 이름 (금액은 원 단위로 저장, 이율·나이는 숫자 그대로) */
  var MODEL_OF = {
    living: 'living', asset: 'asset', monthly: 'monthly', pension: 'pension', severance: 'severance',
    houseprice: 'housePrice', houseage: 'houseAge', age: 'age',
    fundbal: 'fundBal', fundmon: 'fundMonthly', fundrate: 'fundRate', fundstart: 'fundStart',
    insbal: 'insBal', insmon: 'insMonthly', insrate: 'insRate', insstart: 'insStart',
    spage: 'spouseAge', sppension: 'spPension',
    spfundbal: 'spFundBal', spfundmon: 'spFundMonthly', spfundrate: 'spFundRate', spfundstart: 'spFundStart',
    spinsbal: 'spInsBal', spinsmon: 'spInsMonthly', spinsrate: 'spInsRate', spinsstart: 'spInsStart'
  };
  var PLAIN_KEYS = { age: 1, houseage: 1, fundstart: 1, insstart: 1, fundrate: 1, insrate: 1,
    spage: 1, spfundstart: 1, spinsstart: 1, spfundrate: 1, spinsrate: 1 };
  var FIELD_OF = {};
  Object.keys(FIELD_IDS).forEach(function (k) { FIELD_OF[FIELD_IDS[k]] = k; });
  var FIELD_ORDER = ['living', 'asset', 'monthly', 'pension', 'severance', 'houseprice', 'houseage', 'age',
    'fundbal', 'fundmon', 'fundrate', 'fundstart', 'insbal', 'insmon', 'insrate', 'insstart',
    'spage', 'sppension', 'spfundbal', 'spfundmon', 'spfundrate', 'spfundstart',
    'spinsbal', 'spinsmon', 'spinsrate', 'spinsstart'];

  var F = {
    hh: 'couple', age: 40,
    living: 400 * MAN, mode: 'rule4', divRate: 5.0, depRate: 3.0,
    asset: 5000 * MAN, monthly: 100 * MAN, rate: 7, infl: true,
    severance: 0, sevMode: 'lump', pension: 150 * MAN,
    housingOn: false, housePrice: 70000 * MAN, houseAge: 60,
    fundOn: false, fundBal: PERSONAL.fund.balDef, fundMonthly: PERSONAL.fund.monthlyDef,
    fundRate: PERSONAL.fund.rateDef, fundStart: 65,
    insOn: false, insBal: PERSONAL.ins.balDef, insMonthly: PERSONAL.ins.monthlyDef,
    insRate: PERSONAL.ins.rateDef, insStart: 65,
    spouseAge: 40, split: false, spPension: 100 * MAN,
    spFundOn: false, spFundBal: PERSONAL.fund.balDef, spFundMonthly: PERSONAL.fund.monthlyDef,
    spFundRate: PERSONAL.fund.rateDef, spFundStart: 65,
    spInsOn: false, spInsBal: PERSONAL.ins.balDef, spInsMonthly: PERSONAL.ins.monthlyDef,
    spInsRate: PERSONAL.ins.rateDef, spInsStart: 65,
    retAge: 65                                  /* 역산 추천값 기준 나이 */
  };

  /* ---------------- ? 도움말 ---------------- */
  var HELP = {
    target: {
      title: '이 금액은 어떻게 계산했나요',
      body: '은퇴 후 한 달 생활비에서 연금이 채워 주는 몫(국민·개인연금 + 주택연금 + 퇴직금)을 먼저 빼고, 남은 금액을 꺼내 쓰는 방법으로 나눠서 필요한 돈을 계산해요.\n\n· 배당 받아 쓰기 = 한 달 부족분 × 12 ÷ 배당률 (원금은 그대로)\n· 매년 4%씩 꺼내 쓰기 = 한 달 부족분 × 12 × 25 (해마다 4%씩 꺼내 씀)\n· 30년에 나눠 쓰기 = 30년 동안 매달 같은 금액을 꺼내서 원금과 이자를 다 쓰는 계산 (필요한 돈이 가장 적어요)\n\n예: 한 달 250만원이 부족하면, 4%씩 꺼내 쓰는 방식으로는 연 3,000만원 × 25 = 7억 5,000만원이 필요해요.'
    },
    quick: {
      title: '조건 바꿔 보기',
      body: '대화에서 넣은 조건을 결과 화면에서 바로 바꿔 볼 수 있어요. 꺼내 쓰는 방법을 바꾸면 필요한 돈이 바로 다시 계산되고, 생활비·매달 넣는 돈·연금·퇴직금·주택연금도 바로 반영돼요.\n\n퇴직금을 ‘은퇴할 때 한꺼번에’로 고르면 은퇴하는 순간 돈이 더해져서 은퇴 시기가 앞당겨져요. ‘매달 나눠서(20년)’로 고르면 퇴직금 ÷ 240개월이 매달 연금처럼 더해져요.'
    },
    split: {
      title: '부부 각각 넣으면 뭐가 달라지나요',
      body: '켜면 <b>본인(남편)</b>과 <b>배우자(아내)</b>의 국민연금·연금저축펀드·연금저축보험을 따로 넣고, 한 달 연금을 <b>둘을 합쳐서</b> 계산해요. 은퇴 후 생활비는 두 사람이 함께 쓰는 돈이니까 합계로 보는 게 맞아요.\n\n배우자 연금은 배우자 나이와 배우자가 받기 시작하는 나이로 따로 계산해요. 그래서 남편과 아내의 받기 시작 시점이 달라도 각자 맞게 계산돼요.\n\n1인 가구로 고르면 이 설정은 저절로 사라져요. 부부라도 아내 연금을 모르거나 넣기 번거로우면 <b>본인만</b>으로 두고 나중에 켜면 돼요.'
    },
    personal: {
      title: '연금저축펀드와 연금저축보험, 뭐가 다른가요',
      body: '· 개인연금저축펀드 — 내가 고른 펀드·ETF로 굴려요. 기대 수익률이 높은 대신 원금이 줄 수 있어요. 여기서는 모은 돈을 20년 동안 나눠 받는다고 보고 계산해요.\n\n· 개인연금저축보험 — 보험사가 공시이율로 굴려요. 수익률은 낮지만(연 2~3%대) 원금 손실이 거의 없고 평생 받는 구조라, 만 90세까지 받는다고 보고 계산해요.\n\n둘 다 만 55세부터 받을 수 있고, 받을 때는 연금소득세가 붙어요 — 70세 전 3.3%, 70대 4.4%, 80세 이상 5.5%(지방소득세 포함). 위 숫자는 세금을 빼기 전 금액이고, 세후 금액도 함께 보여 드려요.\n\n현재 적립액과 매달 넣는 돈, 기대 수익률, 받기 시작 나이를 바꾸면 바로 다시 계산돼요.'
    },
    rank: {
      title: '상위 %는 어떻게 비교했나요',
      body: '2025 국가데이터처 가계금융복지조사(가구 순자산 10분위)와 2025 KB골든라이프 보고서를 기준으로 비교한 값이에요. 나중에는 실제 사용자들의 설정값으로 실시간 순위를 낼 예정이에요.\n\n생활비는 가구·나이의 권장 금액과 나란히 보여 주고, 재산 순위는 집까지 포함한 전체 재산 기준이라 투자한 돈만 넣으면 실제보다 낮게 나와요.'
    },
    etf: {
      title: 'ETF 조합은 이렇게 계산해요',
      body: '고른 ETF의 배당률과 주가 성장률을 비중대로 섞어서, 매달 넣는 돈이 몇 년 뒤 얼마가 되는지 계산해요.\n\n· 연 평균 배당률 = 고른 ETF 배당률의 비중 평균\n· 연 평균 주가 성장률 = 고른 ETF 성장률의 비중 평균 (배당은 빼고)\n· 배당+성장 합산 = 배당률 + 주가 성장률 (총수익률)\n· 배당금 다시 넣기를 켜면 받은 배당으로 ETF를 더 사서 다음 배당이 늘어나요\n\n배당률·성장률은 2026년 12월 기준 최근 분배율과 과거 평균을 단순화한 가정값이고, 세금·수수료를 빼지 않은 세전 숫자예요.'
    }
  };

  /* 추후 실제 유저 랭킹 API로 교체할 자리 — lookup() 하나만 갈아 끼우면 된다 */
  var RANK_BENCHMARK = {
    asOf: '2025.3월 말',
    source: '2025 가계금융복지조사(가구 순자산 10분위) · 2025 KB골든라이프 보고서',
    bands: [
      { topPct: 90, asset: 1210 },
      { topPct: 80, asset: 5108 },
      { topPct: 70, asset: 10296 },
      { topPct: 60, asset: 16472 },
      { topPct: 50, asset: 23860 },
      { topPct: 40, asset: 33050 },
      { topPct: 30, asset: 46180 },
      { topPct: 20, asset: 69380 },
      { topPct: 10, asset: 110020 }
    ],
    topNote: '금융자산 10억원 이상 가구는 약 1% 수준(KB 부자보고서 참고)',
    lookup: function (assetWon) {
      var v = Math.max(0, assetWon) / MAN;
      var b = this.bands;
      var last = b[b.length - 1];
      if (v >= last.asset) return { topPct: 10, capped: true, label: '상위 10% 이내' };
      if (v < b[0].asset) return { topPct: 100, capped: false, label: '상위 90% 밖' };
      for (var i = 0; i < b.length - 1; i++) {
        var lo = b[i], hi = b[i + 1];
        if (v >= lo.asset && v < hi.asset) {
          var pct = lo.topPct + (v - lo.asset) / (hi.asset - lo.asset) * (hi.topPct - lo.topPct);
          return { topPct: pct, capped: false, label: '상위 ' + rankText(pct) + '%' };
        }
      }
      return { topPct: 10, capped: true, label: '상위 10% 이내' };
    }
  };

  /* 37.5 → '37.5', 18.2 → '18', 9.24 → '9.2' */
  function rankText(pct) {
    if (pct < 10) return pct.toFixed(1).replace(/\.0$/, '');
    return String(Math.round(pct));
  }

  /* ---------------- 표기 유틸 ---------------- */
  function fSpan(months) {
    var m = Math.max(0, Math.round(months));
    var y = Math.floor(m / 12);
    var mo = m % 12;
    if (y <= 0) return mo + '개월';
    return y + '년' + (mo > 0 ? ' ' + mo + '개월' : '');
  }
  function wonK(n) {
    var v = Math.round(n);
    if (v < 10000) return num(v) + '원';
    var eok = Math.floor(v / 100000000);
    var man = Math.round((v % 100000000) / 10000);
    if (eok > 0) return eok + '억' + (man > 0 ? ' ' + man.toLocaleString('ko-KR') + '만원' : '원');
    return man.toLocaleString('ko-KR') + '만원';
  }
  function pctText(v) { return v.toFixed(1).replace(/\.0$/, ''); }
  function fMan(v) { return Math.round(v).toLocaleString('ko-KR'); }

  /* ---------------- 계산 ---------------- */
  function fCfg(o) {
    var c = {
      hh: F.hh, age: F.age, living: F.living, mode: F.mode,
      divRate: F.divRate, depRate: F.depRate,
      asset: F.asset, monthly: F.monthly, rate: F.rate, infl: F.infl,
      severance: F.severance, sevMode: F.sevMode, pension: F.pension,
      housingOn: F.housingOn, housePrice: F.housePrice, houseAge: F.houseAge,
      fundOn: F.fundOn, fundBal: F.fundBal, fundMonthly: F.fundMonthly,
      fundRate: F.fundRate, fundStart: F.fundStart,
      insOn: F.insOn, insBal: F.insBal, insMonthly: F.insMonthly,
      insRate: F.insRate, insStart: F.insStart,
      spouseAge: F.spouseAge, split: F.split, spPension: F.spPension,
      spFundOn: F.spFundOn, spFundBal: F.spFundBal, spFundMonthly: F.spFundMonthly,
      spFundRate: F.spFundRate, spFundStart: F.spFundStart,
      spInsOn: F.spInsOn, spInsBal: F.spInsBal, spInsMonthly: F.spInsMonthly,
      spInsRate: F.spInsRate, spInsStart: F.spInsStart
    };
    if (o) { for (var k in o) { if (o.hasOwnProperty(k)) c[k] = o[k]; } }
    return c;
  }

  function fParams(c) {
    var nominal = c.rate / 100;
    var annual = c.infl ? (1 + nominal) / (1 + INFL) - 1 : nominal;
    var housingMonthly = c.housingOn ? HF.monthly(c.housePrice, c.houseAge) * 1000 : 0;
    var sevMonthly = (c.severance > 0 && c.sevMode === 'monthly') ? c.severance / 240 : 0;
    var fundM = personalOf(PERSONAL.fund, c);
    var insM = personalOf(PERSONAL.ins, c);
    var split = !!(c.split && c.hh !== 'single');
    var spFund = split ? personalOf(PERSONAL.fund, c, 'sp') : null;
    var spIns = split ? personalOf(PERSONAL.ins, c, 'sp') : null;
    var baseSp = split ? Math.max(0, c.spPension) : 0;
    var fund = (fundM || spFund) ? {
      monthly: (fundM ? fundM.monthly : 0) + (spFund ? spFund.monthly : 0),
      pot: (fundM ? fundM.pot : 0) + (spFund ? spFund.pot : 0)
    } : null;
    var ins = (insM || spIns) ? {
      monthly: (insM ? insM.monthly : 0) + (spIns ? spIns.monthly : 0),
      pot: (insM ? insM.pot : 0) + (spIns ? spIns.pot : 0)
    } : null;
    var personal = (fund ? fund.monthly : 0) + (ins ? ins.monthly : 0);
    var pensionBase = c.pension + baseSp;
    var pension = pensionBase + personal + housingMonthly + sevMonthly;
    var need = Math.max(0, c.living - pension);
    var rule = c.mode;
    var rate = rule === 'div' ? c.divRate : (rule === 'dep' ? c.depRate : 4);
    var target;
    if (need <= 0) {
      target = 0;
    } else if (rule === 'div') {
      target = (need * 12) / (rate / 100);
    } else if (rule === 'dep') {
      var rm = (rate / 100) / 12;
      target = rm > 0 ? need * (1 - Math.pow(1 + rm, -360)) / rm : need * 360;
    } else {
      target = need * 12 * 25;
    }
    var lump = (c.severance > 0 && c.sevMode === 'lump') ? c.severance : 0;
    return {
      target: target,
      investTarget: Math.max(0, target - lump),
      lump: lump,
      need: need,
      pension: pension,
      pensionBase: pensionBase,
      personal: personal,
      fund: fund,
      ins: ins,
      split: split,
      me: { base: c.pension, fund: fundM, ins: insM },
      sp: split ? { base: baseSp, fund: spFund, ins: spIns, fundOn: !!c.spFundOn, insOn: !!c.spInsOn } : null,
      housingMonthly: housingMonthly,
      sevMonthly: sevMonthly,
      annual: annual,
      nominal: nominal,
      rate: rate,
      rule: rule,
      monthly: Math.pow(1 + annual, 1 / 12) - 1
    };
  }

  /* n개월 뒤 투자 자산 */
  function fFuture(n, c, p) {
    var r = p.monthly;
    if (Math.abs(r) < 1e-9) return c.asset + c.monthly * n;
    var g = Math.pow(1 + r, n);
    return c.asset * g + c.monthly * (g - 1) / r;
  }

  /* 은퇴 시점 가용 자산 = 투자 자산 + (은퇴하면 들어오는) 퇴직금 */
  function fAvail(n, c, p, months) {
    var v = fFuture(n, c, p);
    if (p.lump > 0 && (months <= 0 || n >= months)) v += p.lump;
    return v;
  }

  /* 목표(투자로 채울 금액) 도달 개월 수 — 도달 불가면 Infinity */
  function fMonths(c, p) {
    var target = p.investTarget;
    if (target <= 0) return 0;
    if (c.asset >= target) return 0;
    if (c.asset <= 0 && c.monthly <= 0) return Infinity;
    var r = p.monthly;
    if (r <= 0) return c.monthly > 0 ? (target - c.asset) / c.monthly : Infinity;
    var k = c.monthly / r;
    var ratio = (target + k) / (c.asset + k);
    if (!isFinite(ratio)) return Infinity;
    if (ratio <= 1) return 0;
    return Math.log(ratio) / Math.log(1 + r);
  }

  function retireLine(c, p, months) {
    var covered = p.need <= 0;
    if (covered) return '연금만으로 한 달 생활비가 다 채워져요';
    if (c.asset >= p.investTarget) return '지금 가진 돈으로 이미 충분해요';
    if (!isFinite(months) || months > MAX_MONTHS) return '지금 속도로는 60년이 걸려요';
    var age = Math.round(c.age + months / 12);
    return '만 ' + age + '세에 은퇴 가능 (약 ' + fSpan(months) + ' 후)';
  }

  function modeBadge(c) {
    if (c.mode === 'div') return '배당 연 ' + c.divRate.toFixed(1) + '%';
    if (c.mode === 'dep') return '이자 연 ' + c.depRate.toFixed(1) + '% · 30년';
    return '매년 4%씩';
  }

  /* =========================================================
     챗봇 대화
     ========================================================= */
  /* =========================================================
     역산 추천값 — "목표까지 한 달에 얼마면 될까"
     앞에서 이미 받은 값(나이·모아 둔 돈·필요한 돈·수익률·물가·퇴직금)만 쓴다.
     기존 성장식(fFuture)을 그대로 뒤집어 풀기 때문에, 추천값을 넣으면
     결과 화면에서 같은 나이에 목표에 닿는다.
        A(1+r)^N + M·((1+r)^N − 1)/r = T
        → M = (T − A(1+r)^N) · r / ((1+r)^N − 1)
     ========================================================= */
  function recHorizons(age) {
    var out = [55, 60, 65, 70, 75].filter(function (a) { return a >= age + 3; });
    if (!out.length) out = [Math.min(85, age + 3)];
    return out.slice(0, 3);
  }
  function defaultRetAge(age) {
    var hs = recHorizons(age);
    return hs.indexOf(65) >= 0 ? 65 : hs[0];
  }

  /* c: fCfg(), p: fParams(c), retAge: 몇 살까지 모을지 → { kind, monthly(원), man(만원), ... } */
  function fNeedMonthly(c, p, retAge) {
    var N = Math.round((retAge - c.age) * 12);
    var T = p.investTarget;
    var A = Math.max(0, c.asset);
    var r = p.monthly;
    var rec = { retAge: retAge, N: N, target: T, total: p.target, asset: A, kind: 'ok', monthly: 0, man: 0, reachAge: null };
    if (p.need <= 0) { rec.kind = 'covered'; return rec; }
    if (N < 12) { rec.kind = 'short'; return rec; }
    var g = Math.pow(1 + r, N);
    if (T - A * g <= 0) { rec.kind = 'done'; return rec; }
    var m = Math.abs(r) < 1e-9 ? (T - A) / N : (T - A * g) * r / (g - 1);
    if (!isFinite(m) || m <= 0) { rec.kind = 'done'; return rec; }
    var man = Math.ceil(m / MAN);                   /* 1만원 단위 올림 */
    if (man > LEVER.monthly.max) {
      rec.kind = 'capped';
      man = LEVER.monthly.max;
      var mm = fMonths(fCfg({ monthly: man * MAN }), p);
      rec.reachAge = isFinite(mm) ? Math.round(c.age + mm / 12) : null;
    }
    rec.man = man;
    rec.monthly = man * MAN;
    return rec;
  }

  function needLabel(rec) {
    return rec.kind === 'capped' ? '한 달에 넣을 수 있는 최대 금액' : '목표까지 필요한 한 달 저축액';
  }
  function needBig(rec) {
    if (rec.kind === 'covered' || rec.kind === 'done') return '매달 안 넣어도 돼요';
    if (rec.kind === 'short') return '기간이 너무 짧아요';
    return '한 달 ' + won(rec.monthly);
  }
  function needBasis(c, rec) {
    if (rec.kind === 'covered') return '연금이 한 달 생활비를 다 채워 줘서, 더 모을 필요가 없어요.';
    if (rec.kind === 'done') {
      return c.asset > 0
        ? '지금 있는 ' + won(c.asset) + '만으로도 만 ' + rec.retAge + '세엔 필요한 돈을 넘어요.'
        : '모아 둔 돈과 연금으로 이미 충분해요.';
    }
    if (rec.kind === 'short') return '만 ' + rec.retAge + '세까지 1년도 남지 않았어요. 다른 나이로 골라 주세요.';
    if (rec.kind === 'capped') {
      return '매달 ' + won(rec.monthly) + '(최대)을 넣어도 만 ' + rec.retAge + '세엔 모자라요' +
        (rec.reachAge ? ' · 만 ' + rec.reachAge + '세쯤에 닿아요' : '') + '.';
    }
    var head = c.asset > 0 ? '지금 있는 ' + won(c.asset) + '에 ' : '';
    var lump = (c.severance > 0 && c.sevMode === 'lump') ? ' (퇴직금 포함)' : '';
    return head + '매달 ' + won(rec.monthly) + '씩 보태면 만 ' + rec.retAge + '세에 ' + wonK(rec.total) + '이 돼요.' + lump;
  }
  function needNote(c) {
    return '한 해 ' + pctText(c.rate) + '%씩 늘어나고' +
      (c.infl ? ' 물가가 2.5%씩 오르는 것까지 넣어' : '') + ' 계산했어요.';
  }
  function needStart(rec) {
    if (rec.kind === 'ok' || rec.kind === 'capped') return rec.man;
    return Math.max(0, Math.round((F.monthly || 0) / MAN));
  }

  function renderNeedDock(q) {
    var dock = $('#f-dock');
    if (!dock) return;
    var lg = $('#f-log');
    if (lg) lg.classList.add('is-short');
    var c = fCfg();
    var p = fParams(c);
    var hs = recHorizons(c.age);
    if (hs.indexOf(F.retAge) < 0) F.retAge = defaultRetAge(c.age);
    var rec = fNeedMonthly(c, p, F.retAge);
    var zero = rec.kind === 'covered' || rec.kind === 'done';
    dock.hidden = false;
    dock.innerHTML =
      '<div class="need-horiz" role="group" aria-label="모으는 기간">' +
        '<span class="need-horiz-lbl">언제까지</span>' +
        hs.map(function (a) {
          return '<button class="need-hchip' + (a === F.retAge ? ' is-on' : '') + '" type="button" data-retage="' + a + '">만 ' + a + '세</button>';
        }).join('') +
      '</div>' +
      '<div class="need-card' + (zero ? ' is-done' : '') + '">' +
        '<span class="need-lbl">' + needLabel(rec) + '</span>' +
        '<b class="need-num">' + needBig(rec) + '</b>' +
        '<span class="need-basis">' + needBasis(c, rec) + '</span>' +
        '<span class="need-foot">' + needNote(c) + '</span>' +
      '</div>' +
      '<div class="need-acts">' +
        '<button class="need-go" type="button" data-need="use">' +
          (zero ? '안 넣을게요' : '이 금액으로 할게요') +
        '</button>' +
        '<button class="need-alt" type="button" data-need="manual">직접 입력</button>' +
        (zero || rec.kind === 'short' ? '' : '<button class="need-alt" type="button" data-need="unsure">모르겠어요</button>') +
      '</div>' +
      '<div class="need-manual" id="f-need-manual"' + (NEED.manual ? '' : ' hidden') + '>' +
        '<div class="chat-form-row">' +
          '<div class="numfield chat-num">' +
            '<input class="num" id="f-chat-num" type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off" enterkeyhint="done" value="' + fMan(needStart(rec)) + '" aria-label="매달 넣을 돈, 만원 단위" />' +
            '<span class="num-unit">만원</span>' +
          '</div>' +
          '<button class="chat-send" id="f-chat-send" type="button">확인</button>' +
        '</div>' +
        '<p class="chat-hint" id="f-chat-hint" hidden></p>' +
      '</div>' +
      (q.gloss ? '<p class="chat-gloss">' + q.gloss + '</p>' : '');
    chatProgress();
  }

  var CONV = [];
  var CUR = null;
  var PATH = 'full';                        /* 'full' 전체 질문 · 'quick' 3개만 */
  var NEED = { manual: false };

  /* 채팅 말풍선 — 개인연금저축 한 상품의 예상 수령액 요약 (본인·배우자 공통) */
  function personalSay(prod, res, who, rate) {
    var whoTxt = who === 'sp' ? '배우자(아내)' : '본인';
    if (!res || res.monthly <= 0) {
      return whoTxt + '는 아직 넣은 돈이 없어서 <b>0원</b>으로 볼게요.<br><i>결과 화면에서 언제든 채울 수 있어요.</i>';
    }
    var period = protYears(prod);
    return whoTxt + '는 만 ' + res.start + '세부터 ' + period + ' <b>매달 약 ' + won(res.monthly) + '씩</b> 받을 수 있겠어요 (세전).' +
      '<br><i>한 해 ' + rate.toFixed(1) + '%씩 늘어난다고 보고 계산 · 연금 받을 때 내는 세금 ' + res.tax +
      '%를 빼면 약 ' + won(res.net) + ' · 결과 화면에서 수익률과 받기 시작 나이를 바꿀 수 있어요.</i>';
  }
  function protYears(prod) { return prod.payoutYears > 0 ? prod.payoutYears + '년 동안' : '평생'; }

  var QS = [
    {
      id: 'hh', kind: 'chips',
      say: function () {
        return '먼저 <b>누구와 살게 될지</b> 알려 주세요.<br>혼자인지 둘인지에 따라 한 달 생활비가 달라져요.';
      },
      chips: [
        { v: 'single', l: '1인 가구' },
        { v: 'couple', l: '부부 2인' },
        { v: 'three', l: '3인 가족' },
        { v: 'four', l: '4인 이상' }
      ],
      apply: function (v) { F.hh = v; },
      echo: function (v) { return hhOf(v).name; },
      val: function () { return F.hh; }
    },
    {
      id: 'age', kind: 'num', unit: '세', min: 20, max: 75, core: true,
      say: function () { return '지금 <b>나이</b>를 알려 주세요.<br>은퇴까지 얼마나 남았는지 계산할게요.'; },
      quick: [{ l: '35세', v: 35 }, { l: '40세', v: 40 }, { l: '45세', v: 45 }, { l: '50세', v: 50 }],
      apply: function (v) { F.age = v; },
      echo: function (v) { return '만 ' + v + '세'; },
      val: function () { return F.age; }
    },
    {
      id: 'spouseAge', kind: 'num', unit: '세', min: 20, max: 85,
      when: function () { return F.hh !== 'single'; },
      say: function () {
        return '배우자(아내)는 올해 몇 살인가요?<br>배우자 연금은 배우자 나이로 따로 계산해서 합칠게요.';
      },
      quick: [{ l: '35세', v: 35 }, { l: '40세', v: 40 }, { l: '45세', v: 45 }, { l: '50세', v: 50 }],
      apply: function (v) { F.spouseAge = v; },
      echo: function (v) { return '배우자 만 ' + v + '세'; },
      val: function () { return F.spouseAge; }
    },
    {
      id: 'living', kind: 'num', unit: '만원', min: 50, max: 3000, core: true,
      say: function () {
        var r = recFor(F.hh, F.age);
        return hhOf(F.hh).name + ' 기준으로 한 달 <b>최소 ' + won(r.min * MAN) + ' · 넉넉하게 ' + won(r.proper * MAN) + '</b>이면 된다고 조사됐어요.<br>은퇴하면 한 달에 얼마면 충분할까요? <i>지금 물가 기준</i>';
      },
      quick: function () {
        var r = recFor(F.hh, F.age);
        return [{ l: '최소 ' + won(r.min * MAN), v: r.min }, { l: '넉넉하게 ' + won(r.proper * MAN), v: r.proper }];
      },
      apply: function (v) { F.living = v * MAN; },
      echo: function (v) { return '한 달 ' + won(v * MAN); },
      val: function () { return F.living / MAN; }
    },
    {
      id: 'mode', kind: 'chips',
      say: function () {
        return '그 생활비를 <b>어떤 방법으로 꺼내 쓸지</b> 골라 주세요.<br>방법에 따라 필요한 돈이 크게 달라져요.';
      },
      chips: [
        { v: 'div', l: '배당 받아 쓰기', s: '원금은 그대로' },
        { v: 'rule4', l: '4%씩 꺼내 쓰기', s: '가장 흔해요' },
        { v: 'dep', l: '30년에 나눠 쓰기', s: '필요한 돈 최소' }
      ],
      gloss: '4%씩 꺼내 쓰기 = 모은 돈의 4%씩, 1년에 한 번 꺼내 쓰는 방식이에요',
      apply: function (v) { F.mode = v; },
      echo: function (v) { return MODES[v].name; },
      val: function () { return F.mode; }
    },
    {
      id: 'divRate', kind: 'num', unit: '%', dec: true, min: 2, max: 10,
      when: function () { return F.mode === 'div'; },
      say: function () { return '<b>배당</b>은 한 해에 몇 % 받을 수 있을까요?<br>배당을 주는 주식이나 ETF는 보통 3~5%를 줘요.'; },
      quick: [{ l: '3%', v: 3 }, { l: '4%', v: 4 }, { l: '5%', v: 5 }, { l: '6%', v: 6 }],
      apply: function (v) { F.divRate = v; },
      echo: function (v) { return '한 해 ' + v + '%'; },
      val: function () { return F.divRate; }
    },
    {
      id: 'depRate', kind: 'num', unit: '%', dec: true, min: 0.5, max: 7,
      when: function () { return F.mode === 'dep'; },
      say: function () { return '<b>예금 이자</b>는 한 해 몇 %로 볼까요?<br>요즘 예금은 3% 안팎이에요.'; },
      quick: [{ l: '2%', v: 2 }, { l: '3%', v: 3 }, { l: '4%', v: 4 }, { l: '5%', v: 5 }],
      apply: function (v) { F.depRate = v; },
      echo: function (v) { return '한 해 ' + v + '%'; },
      val: function () { return F.depRate; }
    },
    {
      id: 'asset', kind: 'num', unit: '만원', min: 0, max: 1000000, core: true,
      say: function () { return '지금 <b>모아 둔 돈</b>은 얼마인가요?<br>예적금·주식·ETF를 다 합쳐서요.'; },
      quick: [{ l: '아직 없어요', v: 0 }, { l: '1,000만', v: 1000 }, { l: '5,000만', v: 5000 }, { l: '1억', v: 10000 }],
      apply: function (v) { F.asset = v * MAN; },
      echo: function (v) { return v > 0 ? won(v * MAN) : '아직 없어요'; },
      val: function () { return F.asset / MAN; }
    },
    {
      id: 'rate', kind: 'chips',
      say: function () { return '한 해에 <b>돈이 얼마나 늘어날지</b> 정해 볼까요?<br>예적금만 하면 3% 안팎, 주식을 섞으면 7% 안팎을 기대해요.'; },
      chips: [
        { v: 4, l: '안전하게', s: '연 4% · 예적금 위주' },
        { v: 7, l: '균형', s: '연 7% · 주식 섞음' },
        { v: 10, l: '적극', s: '연 10% · 주식 위주' }
      ],
      gloss: '많이 오를수록 좋지만, 그만큼 오르내림도 커져요',
      apply: function (v) { F.rate = v; },
      echo: function (v) { return '한 해 ' + v + '%'; },
      val: function () { return F.rate; }
    },
    {
      id: 'infl', kind: 'chips',
      say: function () { return '물가가 오르는 것도 <b>생각할까요?</b><br>해마다 물가가 2.5% 오르면, 은퇴할 때 같은 생활비에 돈이 더 들어요.'; },
      chips: [
        { v: true, l: '물가 오르는 것도 넣기', s: '오늘 돈 가치로 보여줘요' },
        { v: false, l: '물가 빼고 보기', s: '숫자 그대로 볼게요' }
      ],
      apply: function (v) { F.infl = v; },
      echo: function (v) { return v ? '물가 오르는 것도 넣을게요' : '물가는 빼고 볼게요'; },
      val: function () { return F.infl; }
    },
    {
      id: 'severance', kind: 'num', unit: '만원', min: 0, max: 100000,
      when: function () { return true; },
      say: function () { return '<b>퇴직금</b>은 대략 얼마나 될까요?<br>모르면 <b>생략</b>하고 넘어가도 돼요.'; },
      quick: [{ l: '생략(0원)', v: 0 }, { l: '3,000만', v: 3000 }, { l: '5,000만', v: 5000 }, { l: '1억', v: 10000 }],
      apply: function (v) { F.severance = v * MAN; },
      echo: function (v) { return v > 0 ? won(v * MAN) : '생략할게요'; },
      val: function () { return F.severance / MAN; }
    },
    {
      id: 'sevMode', kind: 'chips',
      when: function () { return F.severance > 0; },
      say: function () { return '퇴직금은 <b>어떻게 받을</b> 예정인가요?<br>한꺼번에 받으면 은퇴할 때 돈이 확 늘어나요.'; },
      chips: [
        { v: 'lump', l: '은퇴할 때 한꺼번에', s: '그때 돈에 더해져요' },
        { v: 'monthly', l: '매달 나눠서 (20년)', s: '연금처럼 받아요' }
      ],
      apply: function (v) { F.sevMode = v; },
      echo: function (v) { return v === 'lump' ? '은퇴할 때 한꺼번에' : '매달 나눠서 (20년)'; },
      val: function () { return F.sevMode; }
    },
    {
      id: 'pension', kind: 'num', unit: '만원', min: 0, max: 1500,
      say: function () {
        var who = F.hh !== 'single' ? '본인(남편) ' : '';
        return '<b>' + who + '국민연금</b>은 한 달에 얼마 나올까요?<br>모르면 150만원으로 시작해 보세요.<br><i>개인연금저축(펀드·보험)은 다음에 따로 여쭐게요.</i>';
      },
      quick: [{ l: '0원', v: 0 }, { l: '100만', v: 100 }, { l: '150만', v: 150 }, { l: '200만', v: 200 }],
      apply: function (v) { F.pension = v * MAN; },
      echo: function (v) { return v > 0 ? '한 달 ' + won(v * MAN) : '아직 없어요'; },
      val: function () { return F.pension / MAN; }
    },
    {
      id: 'splitOn', kind: 'chips',
      when: function () { return F.hh !== 'single'; },
      say: function () {
        return '배우자(아내) 연금도 <b>각각</b> 넣어 볼까요?<br>국민연금·연금저축을 배우자 것으로 따로 넣고 <b>둘을 합쳐서</b> 생활비를 채울 수 있는지 볼게요.';
      },
      chips: [
        { v: true, l: '부부 각각 넣을게요', s: '남편·아내 따로' },
        { v: false, l: '본인만 볼게요', s: '빠르게' }
      ],
      gloss: '아내 연금이 따로 있으면 합쳐서 계산하는 게 더 정확해요',
      apply: function (v) { F.split = v; },
      echo: function (v) { return v ? '배우자 연금도 각각 넣을게요' : '본인 연금만 볼게요'; },
      val: function () { return F.split; }
    },
    {
      id: 'spPension', kind: 'num', unit: '만원', min: 0, max: 1500,
      when: function () { return F.split && F.hh !== 'single'; },
      say: function () { return '배우자(아내) <b>국민연금</b>은 한 달에 얼마 나올까요?<br><i>모르면 100만원으로 시작해 보세요.</i>'; },
      quick: [{ l: '0원', v: 0 }, { l: '50만', v: 50 }, { l: '100만', v: 100 }, { l: '150만', v: 150 }],
      apply: function (v) { F.spPension = v * MAN; },
      echo: function (v) { return v > 0 ? '배우자 한 달 ' + won(v * MAN) : '배우자는 아직 없어요'; },
      val: function () { return F.spPension / MAN; }
    },
    {
      id: 'fundOn', kind: 'chips',
      say: function () {
        return '📈 <b>개인연금저축펀드</b>도 갖고 계신가요?<br>연금저축펀드는 내가 고른 펀드·ETF로 굴리는 연금이에요. <b>없으면 건너뛰어도 돼요.</b>';
      },
      chips: [
        { v: true, l: '갖고 있어요', s: '적립액·납입액 입력' },
        { v: false, l: '없어요 (건너뛰기)', s: '안 물어볼게요' }
      ],
      gloss: '펀드는 수익률이 높은 대신 원금이 줄 수 있어요',
      apply: function (v) { F.fundOn = v; },
      echo: function (v) { return v ? '연금저축펀드도 있어요' : '연금저축펀드는 없어요'; },
      val: function () { return F.fundOn; }
    },
    {
      id: 'fundBal', kind: 'num', unit: '만원', min: 0, max: 100000,
      when: function () { return F.fundOn; },
      say: function () { return '연금저축펀드에 <b>지금 모여 있는 돈</b>은 얼마인가요?<br><i>모르면 1,000만원으로 시작해 보세요.</i>'; },
      quick: [{ l: '아직 없어요', v: 0 }, { l: '500만', v: 500 }, { l: '1,000만', v: 1000 }, { l: '3,000만', v: 3000 }],
      apply: function (v) { F.fundBal = v * MAN; },
      echo: function (v) { return v > 0 ? won(v * MAN) : '아직 없어요'; },
      val: function () { return F.fundBal / MAN; }
    },
    {
      id: 'fundMonthly', kind: 'num', unit: '만원', min: 0, max: 500,
      when: function () { return F.fundOn; },
      say: function () { return '매달 <b>얼마씩</b> 넣고 계신가요?<br><i>지금은 안 넣는다면 0원을 골라 주세요.</i>'; },
      quick: [{ l: '0원', v: 0 }, { l: '20만', v: 20 }, { l: '30만', v: 30 }, { l: '50만', v: 50 }],
      apply: function (v) { F.fundMonthly = v * MAN; },
      after: function () { return personalSay(PERSONAL.fund, personalOf(PERSONAL.fund, fCfg()), 'me', F.fundRate); },
      echo: function (v) { return v > 0 ? '매달 ' + won(v * MAN) : '매달 안 넣어요'; },
      val: function () { return F.fundMonthly / MAN; }
    },
    {
      id: 'insOn', kind: 'chips',
      say: function () {
        return '🛡️ 그럼 <b>개인연금저축보험</b>은요?<br>보험사가 굴려 주는 연금이라 이율은 낮지만 <b>평생</b> 받아요. <i>없으면 건너뛰어도 돼요.</i>';
      },
      chips: [
        { v: true, l: '갖고 있어요', s: '적립액·보험료 입력' },
        { v: false, l: '없어요 (건너뛰기)', s: '안 물어볼게요' }
      ],
      apply: function (v) { F.insOn = v; },
      echo: function (v) { return v ? '연금저축보험도 있어요' : '연금저축보험은 없어요'; },
      val: function () { return F.insOn; }
    },
    {
      id: 'insBal', kind: 'num', unit: '만원', min: 0, max: 100000,
      when: function () { return F.insOn; },
      say: function () { return '연금저축보험에 <b>지금 쌓인 돈</b>은 얼마인가요?<br><i>해지환급금 기준으로 보면 돼요. 모르면 1,000만원으로 시작해 보세요.</i>'; },
      quick: [{ l: '아직 없어요', v: 0 }, { l: '500만', v: 500 }, { l: '1,000만', v: 1000 }, { l: '3,000만', v: 3000 }],
      apply: function (v) { F.insBal = v * MAN; },
      echo: function (v) { return v > 0 ? won(v * MAN) : '아직 없어요'; },
      val: function () { return F.insBal / MAN; }
    },
    {
      id: 'insMonthly', kind: 'num', unit: '만원', min: 0, max: 500,
      when: function () { return F.insOn; },
      say: function () { return '보험료는 <b>매달 얼마</b> 내고 계신가요?<br><i>안 내고 있다면 0원을 골라 주세요.</i>'; },
      quick: [{ l: '0원', v: 0 }, { l: '10만', v: 10 }, { l: '20만', v: 20 }, { l: '30만', v: 30 }],
      apply: function (v) { F.insMonthly = v * MAN; },
      after: function () { return personalSay(PERSONAL.ins, personalOf(PERSONAL.ins, fCfg()), 'me', F.insRate); },
      echo: function (v) { return v > 0 ? '매달 ' + won(v * MAN) : '매달 안 내요'; },
      val: function () { return F.insMonthly / MAN; }
    },
    {
      id: 'spFundOn', kind: 'chips',
      when: function () { return F.split && F.hh !== 'single'; },
      say: function () {
        return '배우자(아내)는 <b>개인연금저축펀드</b>를 갖고 계신가요?<br><i>없으면 건너뛰어도 돼요.</i>';
      },
      chips: [
        { v: true, l: '갖고 계셔요', s: '적립액·납입액 입력' },
        { v: false, l: '없어요 (건너뛰기)', s: '안 물어볼게요' }
      ],
      apply: function (v) { F.spFundOn = v; },
      echo: function (v) { return v ? '배우자 연금저축펀드도 있어요' : '배우자 연금저축펀드는 없어요'; },
      val: function () { return F.spFundOn; }
    },
    {
      id: 'spFundBal', kind: 'num', unit: '만원', min: 0, max: 100000,
      when: function () { return F.split && F.hh !== 'single' && F.spFundOn; },
      say: function () { return '배우자 연금저축펀드에 <b>지금 모여 있는 돈</b>은 얼마인가요?<br><i>모르면 1,000만원으로 시작해 보세요.</i>'; },
      quick: [{ l: '아직 없어요', v: 0 }, { l: '500만', v: 500 }, { l: '1,000만', v: 1000 }, { l: '3,000만', v: 3000 }],
      apply: function (v) { F.spFundBal = v * MAN; },
      echo: function (v) { return v > 0 ? won(v * MAN) : '아직 없어요'; },
      val: function () { return F.spFundBal / MAN; }
    },
    {
      id: 'spFundMonthly', kind: 'num', unit: '만원', min: 0, max: 500,
      when: function () { return F.split && F.hh !== 'single' && F.spFundOn; },
      say: function () { return '배우자는 연금저축펀드에 <b>매달 얼마씩</b> 넣고 계신가요?<br><i>안 넣는다면 0원을 골라 주세요.</i>'; },
      quick: [{ l: '0원', v: 0 }, { l: '20만', v: 20 }, { l: '30만', v: 30 }, { l: '50만', v: 50 }],
      apply: function (v) { F.spFundMonthly = v * MAN; },
      after: function () { return personalSay(PERSONAL.fund, personalOf(PERSONAL.fund, fCfg(), 'sp'), 'sp', F.spFundRate); },
      echo: function (v) { return v > 0 ? '매달 ' + won(v * MAN) : '매달 안 넣어요'; },
      val: function () { return F.spFundMonthly / MAN; }
    },
    {
      id: 'spInsOn', kind: 'chips',
      when: function () { return F.split && F.hh !== 'single'; },
      say: function () {
        return '배우자(아내)는 <b>개인연금저축보험</b>은요?<br><i>없으면 건너뛰어도 돼요.</i>';
      },
      chips: [
        { v: true, l: '갖고 계셔요', s: '적립액·보험료 입력' },
        { v: false, l: '없어요 (건너뛰기)', s: '안 물어볼게요' }
      ],
      apply: function (v) { F.spInsOn = v; },
      echo: function (v) { return v ? '배우자 연금저축보험도 있어요' : '배우자 연금저축보험은 없어요'; },
      val: function () { return F.spInsOn; }
    },
    {
      id: 'spInsBal', kind: 'num', unit: '만원', min: 0, max: 100000,
      when: function () { return F.split && F.hh !== 'single' && F.spInsOn; },
      say: function () { return '배우자 연금저축보험에 <b>지금 쌓인 돈</b>은 얼마인가요?<br><i>모르면 1,000만원으로 시작해 보세요.</i>'; },
      quick: [{ l: '아직 없어요', v: 0 }, { l: '500만', v: 500 }, { l: '1,000만', v: 1000 }, { l: '3,000만', v: 3000 }],
      apply: function (v) { F.spInsBal = v * MAN; },
      echo: function (v) { return v > 0 ? won(v * MAN) : '아직 없어요'; },
      val: function () { return F.spInsBal / MAN; }
    },
    {
      id: 'spInsMonthly', kind: 'num', unit: '만원', min: 0, max: 500,
      when: function () { return F.split && F.hh !== 'single' && F.spInsOn; },
      say: function () { return '배우자 보험료는 <b>매달 얼마</b>인가요?<br><i>안 내고 있다면 0원을 골라 주세요.</i>'; },
      quick: [{ l: '0원', v: 0 }, { l: '10만', v: 10 }, { l: '20만', v: 20 }, { l: '30만', v: 30 }],
      apply: function (v) { F.spInsMonthly = v * MAN; },
      after: function () { return personalSay(PERSONAL.ins, personalOf(PERSONAL.ins, fCfg(), 'sp'), 'sp', F.spInsRate); },
      echo: function (v) { return v > 0 ? '매달 ' + won(v * MAN) : '매달 안 내요'; },
      val: function () { return F.spInsMonthly / MAN; }
    },
    {
      id: 'housingOn', kind: 'chips',
      say: function () { return '🏠 마지막이에요. <b>주택연금</b>도 써 볼까요?<br>집을 맡기고 평생 매달 연금을 받는 제도예요.'; },
      chips: [
        { v: true, l: '써 볼게요', s: '집값으로 계산' },
        { v: false, l: '안 쓸게요', s: '지금은 건너뛰기' }
      ],
      apply: function (v) { F.housingOn = v; },
      echo: function (v) { return v ? '주택연금도 쓸게요' : '주택연금은 안 쓸게요'; },
      val: function () { return F.housingOn; }
    },
    {
      id: 'housePrice', kind: 'num', unit: '만원', min: 0, max: 200000,
      when: function () { return F.housingOn; },
      say: function () { return '집값은 얼마 정도예요?<br><i>공시가격(정부가 매긴 집값) 12억 이하면 가입할 수 있어요.</i>'; },
      quick: [{ l: '3억', v: 30000 }, { l: '5억', v: 50000 }, { l: '7억', v: 70000 }, { l: '9억', v: 90000 }, { l: '12억', v: 120000 }],
      apply: function (v) { F.housePrice = v * MAN; },
      echo: function (v) { return won(v * MAN) + (v === 0 ? ' (없어요)' : ''); },
      val: function () { return F.housePrice / MAN; }
    },
    {
      id: 'houseAge', kind: 'num', unit: '세', min: 55, max: 80,
      when: function () { return F.housingOn; },
      say: function () { return '주택연금은 <b>만 55세부터</b> 받을 수 있어요.<br>몇 살부터 받을까요?'; },
      quick: [{ l: '55세', v: 55 }, { l: '60세', v: 60 }, { l: '65세', v: 65 }, { l: '70세', v: 70 }],
      apply: function (v) { F.houseAge = v; },
      after: function (v) {
        var amt = HF.monthly(F.housePrice, v) * 1000;
        return '집 ' + won(F.housePrice) + ' · 만 ' + v + '세면 <b>한 달 ' + won(amt) + '</b> 정도 받을 수 있어요.' +
          '<br><i>HF ' + HF.asOf + ' 공식 예시표 · 종신지급·정액형 · 부부 중 연소자 기준</i>';
      },
      echo: function (v) { return '만 ' + v + '세부터'; },
      val: function () { return F.houseAge; }
    },
    {
      id: 'monthly', kind: 'need', unit: '만원', min: 0, max: 5000,
      say: function () {
        return '여기서 제일 많이 막히는 부분이에요 😅<br>목표까지 <b>한 달에 얼마면 되는지</b> 제가 먼저 계산해 봤어요.';
      },
      apply: function (v) { F.monthly = v * MAN; },
      echo: function (v) { return v > 0 ? '매달 ' + won(v * MAN) : '매달 안 넣을게요'; },
      val: function () { return F.monthly / MAN; }
    }
  ];

  function flow() {
    return QS.filter(function (q) {
      if (q.when && !q.when()) return false;
      if (PATH === 'quick' && !q.core) return false;
      return true;
    });
  }
  function qById(id) {
    return QS.filter(function (q) { return q.id === id; })[0];
  }
  function nextQ(id) {
    var fl = flow();
    for (var i = 0; i < fl.length; i++) {
      if (fl[i].id === id) return fl[i + 1] || null;
    }
    return null;
  }

  function chatProgress() {
    var el = $('#f-chat-progress');
    if (!el) return;
    if (!CUR) {
      el.textContent = CONV.some(function (m) { return m.who === 'me'; }) ? '완료' : '시작';
      return;
    }
    var fl = flow();
    var pos = 0;
    for (var i = 0; i < fl.length; i++) { if (fl[i].id === CUR.id) pos = i; }
    el.textContent = (pos + 1) + ' / ' + fl.length;
  }

  function renderLog() {
    var log = $('#f-log');
    if (!log) return;
    log.innerHTML = CONV.map(function (m) {
      if (m.who === 'ai') {
        return '<div class="msg ai"><span class="msg-ava" aria-hidden="true">🧙</span>' +
          '<div class="bubble">' + m.html + '</div></div>';
      }
      return '<div class="msg me"><button class="bubble me-bub" type="button" data-qid="' + m.qid + '" aria-label="이 답변 고치기">' +
        m.text + '</button></div>';
    }).join('');
    log.scrollTop = log.scrollHeight;
  }

  function chatHint(text) {
    var el = $('#f-chat-hint');
    if (!el) return;
    el.textContent = text || '';
    el.hidden = !text;
  }

  function renderDock(q) {
    var dock = $('#f-dock');
    if (!dock) return;
    var lg0 = $('#f-log');
    if (lg0) lg0.classList.remove('is-short');
    if (!q) {
      dock.innerHTML = '';
      dock.hidden = true;
      chatProgress();
      return;
    }
    dock.hidden = false;
    if (q.kind === 'need') { renderNeedDock(q); return; }
    if (q.kind === 'chips') {
      var cur = q.val ? q.val() : null;
      dock.innerHTML = '<div class="chat-chips">' + q.chips.map(function (c, i) {
        var on = cur !== null && String(cur) === String(c.v);
        return '<button class="chat-chip' + (on ? ' is-on' : '') + '" type="button" data-ci="' + i + '">' +
          '<b>' + c.l + '</b>' + (c.s ? '<em>' + c.s + '</em>' : '') + '</button>';
      }).join('') + '</div>' + (q.gloss ? '<p class="chat-gloss">' + q.gloss + '</p>' : '');
    } else {
      var def = q.val ? q.val() : q.def;
      var quick = typeof q.quick === 'function' ? q.quick() : (q.quick || []);
      dock.innerHTML =
        '<div class="chat-form">' +
          '<div class="chat-form-row">' +
            '<div class="numfield chat-num">' +
              '<input class="num" id="f-chat-num" type="text" inputmode="' + (q.dec ? 'decimal' : 'numeric') + '" pattern="' + (q.dec ? '[0-9.]*' : '[0-9]*') + '" autocomplete="off" enterkeyhint="done" value="' + fMan(def) + '" aria-label="' + q.unit + ' 단위 숫자 입력" />' +
              '<span class="num-unit">' + q.unit + '</span>' +
            '</div>' +
            '<button class="chat-send" id="f-chat-send" type="button">확인</button>' +
          '</div>' +
          '<p class="chat-hint" id="f-chat-hint" hidden></p>' +
          (quick.length ? '<div class="chat-quick">' + quick.map(function (k) {
            return '<button class="qchip" type="button" data-num="' + k.v + '">' + k.l + '</button>';
          }).join('') + '</div>' : '') +
        '</div>' +
        (q.gloss ? '<p class="chat-gloss">' + q.gloss + '</p>' : '');
    }
    chatProgress();
  }

  function chatAsk(q) {
    CUR = q;
    CONV.push({ who: 'ai', html: typeof q.say === 'function' ? q.say() : q.say });
    renderLog();
    renderDock(q);
  }

  function applyQuickDefaults() {
    F.mode = 'rule4';
    F.rate = 7;
    F.infl = true;
    F.pension = 150 * MAN;
    F.severance = 0;
    F.sevMode = 'lump';
    F.housingOn = false;
    F.fundOn = false;
    F.insOn = false;
    F.split = false;
    F.spFundOn = false;
    F.spInsOn = false;
    F.retAge = defaultRetAge(F.age);
    var rec = fNeedMonthly(fCfg(), fParams(fCfg()), F.retAge);
    F.monthly = (rec.kind === 'ok' || rec.kind === 'capped') ? rec.monthly : 0;
    return rec;
  }

  function chatDone() {
    if (PATH === 'quick') applyQuickDefaults();
    var c = fCfg();
    var p = fParams(c);
    var months = fMonths(c, p);
    var quickNote = PATH === 'quick'
      ? '<span class="bub-row"><i>질문은 3개만 받았어요. 나머지는 기본값(매년 4%씩 꺼내 쓰기 · 한 해 7% · 물가 반영 · 연금 150만원)으로 채우고, 매달 넣을 돈은 목표에 맞춰 ' +
        (F.monthly > 0 ? won(F.monthly) : '0원') + '으로 잡았어요.<br>결과 화면 ‘조건 바꿔 보기’에서 다 바꿀 수 있어요.</i></span>'
      : '';
    CONV.push({
      who: 'ai',
      html: '<b>다 됐어요! 🎉</b><br>은퇴할 때 필요한 돈은 <b>' + wonK(p.target) + '</b>이에요.' +
        '<span class="bub-row">' + retireLine(c, p, months) + '</span>' + quickNote +
        '<button class="bubble-cta" id="f-see-result" type="button">내 결과 보기 →</button>'
    });
    CUR = null;
    renderLog();
    renderDock(null);
    trackEvent('chat_complete', {
      path: PATH,
      count: CONV.filter(function (m) { return m.who === 'me'; }).length
    });
  }

  function answerQ(q, val) {
    if (!q) return;
    var unsure = !!q._unsure;
    q._unsure = false;
    q.apply(val);
    CONV.push({ who: 'me', qid: q.id, text: q.echo ? q.echo(val) : String(val) });
    renderLog();
    if (q.after) {
      var extra = q.after(val);
      if (extra) {
        CONV.push({ who: 'ai', html: extra });
        renderLog();
      }
    }
    if (unsure) {
      CONV.push({
        who: 'ai',
        html: '제가 계산한 값으로 시작해 볼게요.<br><i>결과 화면 ‘조건 바꿔 보기’에서 언제든 바꿀 수 있어요.</i>'
      });
      renderLog();
    }
    var nq = nextQ(q.id);
    if (nq) chatAsk(nq);
    else chatDone();
  }

  function rewindTo(qid) {
    var idx = -1;
    for (var i = CONV.length - 1; i >= 0; i--) {
      if (CONV[i].who === 'me' && CONV[i].qid === qid) { idx = i; break; }
    }
    if (idx < 0) return;
    CONV = CONV.slice(0, idx);
    var q = qById(qid);
    CUR = q;
    renderLog();
    renderDock(q);
    toast('예전 답변을 고칠 수 있어요');
  }

  function chatCommit() {
    var q = CUR;
    if (!q || (q.kind !== 'num' && q.kind !== 'need')) return;
    var el = $('#f-chat-num');
    if (!el) return;
    var raw = el.value.replace(/,/g, '');
    raw = q.dec ? raw.replace(/[^0-9.]/g, '') : raw.replace(/[^0-9]/g, '');
    if (raw !== el.value) el.value = raw;
    var v = Number(raw);
    if (raw === '' || !isFinite(v)) { chatHint('값을 입력해 주세요'); return; }
    if (v < q.min || v > q.max) {
      chatHint(fMan(q.min) + q.unit + ' ~ ' + fMan(q.max) + q.unit + ' 사이로 입력해 주세요');
      return;
    }
    chatHint('');
    answerQ(q, v);
  }

  var INTRO_HTML =
    '안녕하세요! 은퇴 준비, 어디서부터 해야 할지 막막하셨죠? 😊<br>' +
    '여기서는 <b>은퇴하면 한 달에 얼마가 필요한지</b>, 그리고 <b>그 돈을 언제까지 어떻게 모으면 되는지</b>를 같이 계산해요.<br>' +
    '<i>숫자는 대충 골라도 됩니다. 나중에 얼마든지 바꿀 수 있어요.</i>';

  function renderIntroDock() {
    var dock = $('#f-dock');
    if (!dock) return;
    var lg1 = $('#f-log');
    if (lg1) lg1.classList.remove('is-short');
    dock.hidden = false;
    dock.innerHTML =
      '<div class="intro-acts">' +
        '<button class="chat-chip intro-chip" type="button" data-path="full"><b>차근차근 답할게요</b><em>1분이면 끝나요</em></button>' +
        '<button class="chat-chip intro-chip" type="button" data-path="quick"><b>빠른 길</b><em>3개만 물어봐요</em></button>' +
      '</div>';
    chatProgress();
  }

  function chatStart() {
    CONV = [];
    CUR = null;
    PATH = 'full';
    NEED.manual = false;
    CONV.push({ who: 'ai', html: INTRO_HTML });
    renderLog();
    renderIntroDock();
  }

  /* =========================================================
     결과 대시보드
     ========================================================= */
  function fMsgAt(msgId, fieldId, text, cls) {
    var el = document.getElementById(msgId);
    var input = document.getElementById(fieldId);
    var box = input ? input.closest('.numfield') : null;
    if (box) box.classList.toggle('is-error', !!cls && cls === 'is-error');
    if (!el) return;
    if (!text) {
      el.hidden = true;
      el.textContent = '';
      el.className = 'lever-msg';
      return;
    }
    el.hidden = false;
    el.textContent = text;
    el.className = 'lever-msg ' + (cls || '');
  }
  function fMsg(key, text, cls) { fMsgAt(MSG_IDS[key], FIELD_IDS[key], text, cls); }

  function fieldVal(key) {
    var v = F[MODEL_OF[key]];
    return PLAIN_KEYS[key] ? v : v / MAN;
  }
  function setField(key, v) {
    F[MODEL_OF[key]] = PLAIN_KEYS[key] ? v : v * MAN;
  }
  function unitOf(key) {
    if (key === 'age' || key === 'houseage' || key === 'fundstart' || key === 'insstart') return '세';
    if (key === 'fundrate' || key === 'insrate') return '%';
    return '만원';
  }
  function withRo(key, text) { return text + (unitOf(key) === '만원' ? '으로' : '로'); }
  function rangeText(key) {
    var cfg = LEVER[key];
    var unit = unitOf(key);
    var fmt = function (v) { return cfg.dec ? v.toFixed(1) : fMan(v); };
    return fmt(cfg.min) + unit + ' ~ ' + fmt(cfg.max) + unit + ' 사이로 입력해 주세요';
  }

  function fFieldInput(el, key) {
    var cfg = LEVER[key];
    var raw = cfg.dec ? el.value.replace(/[^0-9.]/g, '') : el.value.replace(/[^0-9]/g, '');
    if (raw !== el.value) el.value = raw;
    if (raw === '') { fMsg(key, ''); return; }
    var v = Number(raw);
    if (!isFinite(v)) return;
    if (v > cfg.max) { fMsg(key, rangeText(key), 'is-error'); return; }
    if (v < cfg.min) return;
    fMsg(key, '');
    setField(key, v);
    fRender();
  }

  function fFieldCommit(el, key) {
    var cfg = LEVER[key];
    var raw = cfg.dec ? el.value.replace(/[^0-9.]/g, '') : el.value.replace(/[^0-9]/g, '');
    var show = function (v) { return cfg.dec ? v.toFixed(1) : fMan(v); };
    if (raw === '') {
      var back = fieldVal(key);
      el.value = show(back);
      fMsg(key, '값이 비어 있어 ' + withRo(key, show(back) + unitOf(key)) + ' 되돌렸어요', 'is-warn');
      fRender();
      return;
    }
    var v = Number(raw);
    if (!isFinite(v) || v < cfg.min || v > cfg.max) {
      var fix = clamp(isFinite(v) ? v : cfg.min, cfg.min, cfg.max);
      el.value = show(fix);
      setField(key, fix);
      fMsg(key, '범위를 벗어나 ' + withRo(key, show(fix) + unitOf(key)) + ' 맞췄어요', 'is-warn');
      fRender();
      return;
    }
    el.value = show(v);
    setField(key, v);
    fMsg(key, '');
    fRender();
  }

  function fSyncQuick(c, p) {
    var couple = c.hh !== 'single';
    FIELD_ORDER.forEach(function (key) {
      var el = document.getElementById(FIELD_IDS[key]);
      if (el && document.activeElement !== el) {
        var fv = fieldVal(key);
        el.value = LEVER[key].dec ? fv.toFixed(1) : fMan(fv);
      }
    });

    $$('#f-modes button').forEach(function (b) {
      var on = b.dataset.mode === c.mode;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-checked', on ? 'true' : 'false');
    });

    var hasRate = c.mode === 'div' || c.mode === 'dep';
    $('#f-mode-rate-row').hidden = !hasRate;
    if (hasRate) {
      $('#f-mode-rate-lbl').textContent = MODES[c.mode].rateLbl;
      var rEl = $('#f-mode-rate');
      var rv = c.mode === 'div' ? c.divRate : c.depRate;
      if (rEl && document.activeElement !== rEl) rEl.value = rv.toFixed(1);
    }
    $('#f-mode-desc').textContent = MODES[c.mode].desc;

    $$('#f-sevmode button').forEach(function (b) {
      var on = b.dataset.sevmode === c.sevMode;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });

    var hb = $('#f-housing');
    hb.classList.toggle('is-on', c.housingOn);
    hb.setAttribute('aria-checked', c.housingOn ? 'true' : 'false');
    $('#f-housing-state').textContent = c.housingOn ? '켜짐' : '꺼짐';
    $('#f-housing-body').hidden = !c.housingOn;

    var calc = $('#f-housing-calc');
    if (c.housingOn) {
      var amt = p.housingMonthly;
      var capped = c.housePrice > HF.capEok * 100000000;
      calc.innerHTML = '예상 월지급금 <b>' + won(amt) + '</b> · 부부 중 연소자 기준' +
        (capped ? ' · <b>12억 초과분은 12억으로 계산</b>' : '') +
        '<br>부부 합산 공시가격 12억 이하만 가입할 수 있어요 (HF ' + HF.asOf + ')';
    }

    /* 부부 — 배우자 나이·나이 입력 구역·각각 입력 토글 */
    var couple = c.hh !== 'single';
    var spageWrap = $('#f-spage-wrap');
    if (spageWrap) spageWrap.hidden = !couple;
    var splitSec = $('#f-split-sec');
    if (splitSec) splitSec.hidden = !couple;
    var penLbl = $('#f-pension-lbl');
    if (penLbl) penLbl.textContent = (couple && c.split) ? '본인 국민연금' : '국민연금';
    var spToggle = $('#f-split');
    if (spToggle) {
      spToggle.classList.toggle('is-on', !!c.split);
      spToggle.setAttribute('aria-checked', c.split ? 'true' : 'false');
      $('#f-split-state').textContent = c.split ? '켜짐' : '꺼짐';
      $('#f-sp-body').hidden = !(c.split && couple);
    }

    /* 개인연금저축 — 본인·배우자 펀드/보험 토글 + 예상 월 수령액 */
    [['fund', c.fundOn, p.me.fund], ['ins', c.insOn, p.me.ins],
      ['spfund', c.spFundOn, p.sp ? p.sp.fund : null], ['spins', c.spInsOn, p.sp ? p.sp.ins : null]
    ].forEach(function (row) {
      var prod = PERSONAL[{ fund: 'fund', ins: 'ins', spfund: 'fund', spins: 'ins' }[row[0]]];
      var on = row[1];
      var res = row[2];
      var tg = $('#f-' + row[0]);
      if (!tg) return;
      tg.classList.toggle('is-on', on);
      tg.setAttribute('aria-checked', on ? 'true' : 'false');
      $('#f-' + row[0] + '-state').textContent = on ? '켜짐' : '꺼짐';
      $('#f-' + row[0] + '-body').hidden = !on;
      if (!on || !res) return;
      var period = prod.payoutYears > 0 ? prod.payoutYears + '년 동안' : '평생';
      var box = $('#f-' + row[0] + '-calc');
      box.innerHTML =
        '만 ' + res.start + '세부터 ' + period + ' <b>매달 ' + won(res.monthly) + '</b> 받아요 (세전)' +
        '<span class="pcalc-sub">연금 받을 때 내는 세금 ' + res.tax + '%를 빼면 약 ' + won(res.net) + ' · ' +
        '은퇴할 때 적립금 약 ' + wonK(res.pot) + '<br>' + prod.note + ' · ' + prod.tag + '</span>';
    });
  }

  function fCover(c, p) {
    var total = Math.max(c.living, 1);
    var segs = [
      { label: '국민연금', v: p.pensionBase, color: '#3182F6' },
      { label: '연금저축펀드', v: p.fund ? p.fund.monthly : 0, color: '#12B886' },
      { label: '연금저축보험', v: p.ins ? p.ins.monthly : 0, color: '#845EF7' },
      { label: '주택연금', v: p.housingMonthly, color: '#00C2A8' },
      { label: '퇴직금', v: p.sevMonthly, color: '#F06595' },
      { label: '모아 둔 돈', v: p.need, color: '#FFB020' }
    ].filter(function (s) { return s.v > 0; });
    if (!segs.length) segs = [{ label: '생활비', v: total, color: '#E5E8EB' }];
    $('#f-cover-bar').innerHTML = segs.map(function (s) {
      return '<i style="width:' + clamp(s.v / total * 100, 0, 100).toFixed(2) + '%;background:' + s.color + '"></i>';
    }).join('');
    $('#f-cover-legend').innerHTML = segs.map(function (s) {
      return '<span class="cov"><i style="background:' + s.color + '"></i>' + s.label +
        ' <b>' + won(s.v) + '</b></span>';
    }).join('');
  }

  function fRender() {
    var c = fCfg();
    var p = fParams(c);
    var months = fMonths(c, p);
    var covered = p.need <= 0;
    var done = c.asset >= p.investTarget;
    var reach = isFinite(months) && months <= MAX_MONTHS;
    var coverPct = c.living > 0 ? Math.min(100, (p.pension / c.living) * 100) : 100;

    fSyncQuick(c, p);

    $('#f-rule').textContent = modeBadge(c);
    $('#f-res-mode').textContent = modeOf(c.mode).name;

    /* 목표 자산 + 달성률 */
    $('#f-target').textContent = wonK(p.target);
    var pct = p.investTarget > 0 ? (c.asset / p.investTarget) * 100 : 100;
    $('#f-progress').style.width = clamp(pct, 0, 100).toFixed(2) + '%';
    $('#f-progress-lbl').innerHTML = covered
      ? '<b>연금으로 충분</b>'
      : pct >= 100
        ? '<b>필요한 돈을 다 모았어요</b>'
        : '지금 <b>' + (pct >= 10 || pct === 0 ? Math.round(pct) : pct.toFixed(1)) + '%</b> 모았어요';
    $('#f-remain-lbl').textContent = covered
      ? '더 모을 필요 없어요'
      : done ? '이미 다 모았어요' : wonK(p.investTarget - c.asset) + ' 남았어요';

    /* 연금·퇴직금 반영 배지 */
    var badge = $('#f-pension-badge');
    badge.className = 'fh-badge' + (covered ? ' is-covered' : '');
    if (covered) {
      badge.innerHTML = '<b>연금만으로 생활비가 충분해요! 🎉</b>' +
        '<span>한 달 연금 ' + won(p.pension) + ' ≥ 생활비 ' + won(c.living) + ' · 모아 둔 돈은 여유분이에요</span>';
    } else if (p.pension > 0) {
      var parts = [];
      if (p.pensionBase > 0) parts.push('국민연금 ' + won(p.pensionBase));
      if (p.fund && p.fund.monthly > 0) parts.push('연금저축펀드 ' + won(p.fund.monthly));
      if (p.ins && p.ins.monthly > 0) parts.push('연금저축보험 ' + won(p.ins.monthly));
      if (p.housingMonthly > 0) parts.push('주택연금 ' + won(p.housingMonthly));
      if (p.sevMonthly > 0) parts.push('퇴직금 ' + won(p.sevMonthly));
      badge.innerHTML = '<b>생활비의 ' + pctText(coverPct) + '%를 연금이 채워요</b>' +
        '<span>한 달 생활비 ' + won(c.living) + ' − (' + parts.join(' + ') + ') = ' + won(p.need) + ' 부족</span>';
    } else {
      badge.innerHTML = '<b>연금을 넣으면 필요한 돈이 줄어요</b>' +
        '<span>국민연금·연금저축(펀드·보험)·퇴직금·주택연금을 넣어 보세요</span>';
    }

    fCover(c, p);

    /* 목표 금액이 어떤 조건에서 나온 숫자인지 */
    $('#f-hero-ctx').textContent = hhOf(c.hh).name + ' · ' +
      (c.hh !== 'single' ? ('본인 만 ' + c.age + '세 · 배우자 만 ' + c.spouseAge + '세') : ('만 ' + c.age + '세')) +
      ' · 한 달 생활비 ' + won(c.living) + ' · ' + modeOf(c.mode).name;

    var nominalNote = (c.infl && reach && months > 0)
      ? ' · 은퇴할 때 실제 금액 ' + wonK(p.target * Math.pow(1 + INFL, months / 12))
      : '';
    var tsub = $('#f-target-sub');
    if (covered) {
      tsub.textContent = '연금이 생활비를 다 채워 줘서 필요한 돈이 0원이에요';
    } else if (p.lump > 0) {
      tsub.textContent = '퇴직금 ' + wonK(p.lump) + '을 빼면 ' + wonK(p.investTarget) + '을 모으면 돼요' + nominalNote;
    } else if (c.infl && reach && months > 0) {
      tsub.textContent = '은퇴할 때 실제 금액은 약 ' + wonK(p.target * Math.pow(1 + INFL, months / 12)) + ' (물가 반영 전) · 오늘 돈 기준';
    } else if (c.infl) {
      tsub.textContent = '물가가 오르는 것을 빼고, 오늘 돈 가치로 계산했어요';
    } else {
      tsub.textContent = '물가를 빼지 않은 숫자 그대로예요';
    }

    /* 예상 달성 기간 */
    var per = $('#f-period');
    var perSub = $('#f-period-sub');
    per.className = 'fh-period';
    if (covered) {
      per.classList.add('is-done');
      per.textContent = '연금만으로 충분 🎉';
      perSub.textContent = '은퇴 후 생활비를 연금이 다 채워요 · 이미 준비됐어요';
    } else if (done) {
      per.classList.add('is-done');
      per.textContent = '이미 다 모았어요';
      perSub.textContent = '지금 가진 돈과 퇴직금으로 필요한 ' + wonK(p.target) + '을 넘었어요';
    } else if (!reach) {
      per.classList.add('is-warn');
      per.textContent = months === Infinity ? '지금 속도로는 닿지 않아요' : '60년이 걸려요';
      perSub.textContent = '매달 넣는 돈을 늘리거나, 필요한 돈을 낮춰 보세요';
    } else {
      per.textContent = '약 ' + fSpan(months) + ' 후';
      perSub.textContent = (BASE_YEAR + Math.round(months / 12)) + '년경 · 한 해 ' +
        (p.annual * 100).toFixed(1) + '%씩 늘어난다고 보고 계산';
    }

    /* 은퇴 나이 */
    var ret = $('#f-retire');
    var bridge = $('#f-bridge');
    ret.className = 'fh-retire';
    bridge.hidden = true;
    if (covered) {
      ret.classList.add('is-done');
      ret.textContent = '연금이 생활비를 다 채워 줘요';
    } else if (done) {
      ret.classList.add('is-done');
      ret.textContent = '지금 당장 은퇴해도 돼요';
    } else if (!reach) {
      ret.classList.add('is-warn');
      ret.textContent = '60년 안에 은퇴는 어려워요';
    } else {
      var retAge = Math.round(c.age + months / 12);
      if (retAge > 85) {
        ret.classList.add('is-warn');
        ret.textContent = '만 ' + retAge + '세에야 은퇴 — 너무 늦어요';
      } else {
        ret.textContent = '만 ' + retAge + '세에 은퇴 가능';
        if (retAge < PENSION_AGE) {
          bridge.hidden = false;
          bridge.textContent = '⏳ 국민연금은 만 ' + PENSION_AGE + '세부터 — 그 전 ' +
            (PENSION_AGE - retAge) + '년은 연금 없이 버텨야 해요';
        }
      }
    }

    fEasy(c, p, months, reach, done, covered);
    fChart(c, p, months, reach && !done);
    fRank(c, p);
    fWhatIf(c, p, months, reach && !done);
  }

  /* ---------------- 쉬운 해설 ---------------- */
  function fEasy(c, p, months, reach, done, covered) {
    var el = $('#f-easy');
    if (!el) return;
    var retAge = Math.round(c.age + months / 12);
    var one, two = '';
    if (covered) {
      one = '연금으로 매달 ' + won(p.pension) + '이 나오니, 은퇴 후 생활비는 걱정하지 않아도 돼요.';
      two = '모아 둔 돈은 비상금처럼 남겨 두면 돼요.';
    } else if (done) {
      one = '지금 있는 ' + won(c.asset) + '만으로 이미 필요한 ' + wonK(p.target) + '을 넘었어요.';
      two = '매달 더 넣지 않아도 되고, 은퇴 시기를 앞당겨 볼 수 있어요.';
    } else if (reach) {
      if (c.monthly > 0) {
        one = '지금부터 매달 ' + won(c.monthly) + '씩 ' + fSpan(months) + ' 넣으면, 만 ' + retAge + '세에 ' + wonK(p.target) + '이 돼요.';
      } else {
        one = '지금 있는 ' + won(c.asset) + '을 그대로 두면 ' + fSpan(months) + ' 뒤(만 ' + retAge + '세)에 ' + wonK(p.target) + '이 돼요.';
      }
      if (p.pension > 0) {
        two = '그때부터는 연금 ' + won(p.pension) + '에 모아 둔 돈을 조금씩 보태서 생활하면 돼요.';
      }
    } else {
      one = '지금 속도로는 ' + fSpan(MAX_MONTHS) + '이 걸려서 그 안에 목표에 닿기 어려워요.';
      two = '매달 넣는 돈을 늘리거나, 필요한 돈을 낮춰 보세요.';
    }
    el.innerHTML = '<b>' + one + '</b>' + (two ? '<span>' + two + '</span>' : '');
  }

  /* ---------------- 한국인 노후 비교 ---------------- */
  function fLivingVerdict(living, kb, hhName) {
    var who = hhName ? hhName + ' ' : '';
    var dProper = living - kb.proper;
    if (dProper > 0) return who + '권장 금액(한 달 ' + won(kb.proper * MAN) + ')보다 <b>' + won(dProper * MAN) + '</b> 넉넉하게 잡았어요';
    if (dProper < 0) {
      var dMin = living - kb.min;
      if (dMin > 0) return '권장 금액보다 <b>' + won(-dProper * MAN) + '</b> 적고, 최소 금액보다 <b>' + won(dMin * MAN) + '</b> 많아요';
      if (dMin === 0) return '최소 금액과 <b>같아요</b>';
      return who + '최소 금액(한 달 ' + won(kb.min * MAN) + ')보다 <b>' + won(-dMin * MAN) + '</b> 적게 잡았어요';
    }
    return who + '권장 금액과 <b>같아요</b>';
  }

  function fRank(c, p) {
    var box = $('#f-rank');
    if (!box) return;
    var rec = REC;
    var living = c.living / MAN;
    var pen = p.pension / MAN;
    var rows = [
      { name: '내 연금', v: pen, kind: 'pen' },
      { name: '최소 생활비', v: rec.min },
      { name: '넉넉한 생활비', v: rec.proper },
      { name: '내가 잡은 생활비', v: living, mine: true }
    ];
    var scale = Math.max(living, rec.proper, rec.min, pen, 1) * 1.08;
    var bars = rows.map(function (r) {
      var w = clamp((r.v / scale) * 100, 0, 100);
      if (r.v > 0) w = Math.max(w, 2);
      return '<div class="rl' + (r.mine ? ' is-mine' : '') + (r.kind ? ' is-pen' : '') + '">' +
        '<div class="rl-top"><span>' + r.name + '</span><b>월 ' + won(r.v * MAN) + '</b></div>' +
        '<div class="rl-track"><i style="width:' + w.toFixed(1) + '%"></i></div>' +
        '</div>';
    }).join('');

    var covered = p.need <= 0;
    var now = RANK_BENCHMARK.lookup(c.asset);
    var goalAsset = covered ? c.asset : Math.max(p.target, c.asset);
    var goal = RANK_BENCHMARK.lookup(goalAsset);
    var goalCell = covered
      ? '<b id="f-rank-goal">연금이 100% 충당</b><em id="f-rank-goal-asset">목표 0원</em>'
      : '<b id="f-rank-goal">' + goal.label + '</b><em id="f-rank-goal-asset">' + wonK(goalAsset) + '</em>';

    var note;
    if (covered) {
      note = '연금이 생활비를 다 채워 줘서 필요한 돈이 0원이에요 · 지금 가진 돈 순위만 보여 드려요';
    } else if (now.capped || goal.capped) {
      note = '11억 20만원 이상은 <b>상위 10% 이내</b> · ' + RANK_BENCHMARK.topNote;
    } else {
      note = '집까지 포함한 전체 재산 기준이라, 투자한 돈만 넣으면 순위가 낮게 나와요';
    }
    if (!covered && rec.hh.id === 'single') {
      note += ' · 1인 가구끼리 비교하면 순위가 더 높아져요';
    }

    $('#f-rank-ctx').textContent = rec.hh.name + ' · 만 ' + c.age + '세 · ' + rec.band.label + ' 기준';
    box.innerHTML =
      '<div class="rk-sec">' +
      '<div class="rk-h">한 달 생활비 비교 · ' + rec.hh.name + ' 기준</div>' +
      bars +
      '<p class="rk-verdict">' + fLivingVerdict(living, rec, rec.hh.name) + '</p>' +
      '</div>' +
      '<div class="rk-sec">' +
      '<div class="rk-h">가진 돈 순위</div>' +
      '<div class="rk-pair">' +
      '<div class="rk-chip"><span>지금</span><b id="f-rank-now">' + now.label + '</b><em id="f-rank-now-asset">' + wonK(c.asset) + '</em></div>' +
      '<span class="rk-arrow" aria-hidden="true">→</span>' +
      '<div class="rk-chip is-goal"><span>' + (covered ? '연금 포함' : '목표 달성') + '</span>' + goalCell + '</div>' +
      '</div>' +
      '<p class="rk-note">' + note + '</p>' +
      '</div>';
    $('#f-rank-src').textContent = RANK_BENCHMARK.source;
  }

  /* 연도별 성장 라인 + 목표 점선 + 교차점 (퇴직금 일시금은 교차점에서 계단으로 더해진다) */
  function fChart(c, p, months, showCross) {
    var svg = $('#f-chart');
    var W = 320, H = 158, L = 7, R = 9, TOP = 26, BOT = 122;
    var target = p.target;
    var yrs = isFinite(months) ? months / 12 : MAX_MONTHS / 12;
    var horizon = clamp(Math.ceil((yrs + 3) / 5) * 5, 5, 50);
    if (target <= 0) horizon = Math.max(horizon, 10);
    var endVal = fAvail(horizon * 12, c, p, months);
    var farTarget = target > endVal * 1.3;
    var hi = farTarget ? endVal * 1.18 : Math.max(target, endVal) * 1.08;
    if (hi <= 0) hi = 1;
    var lo = 0;

    function X(y) { return L + (W - L - R) * (y / horizon); }
    function Y(v) { return BOT - (BOT - TOP) * ((v - lo) / (hi - lo)); }

    var times = [];
    var steps = Math.min(60, horizon);
    var stepY = horizon / steps;
    for (var i = 0; i <= steps; i++) times.push(+(i * stepY).toFixed(4));
    if (p.lump > 0 && months > 0 && months / 12 < horizon) {
      var cm = +(months / 12).toFixed(4);
      if (times.indexOf(cm) < 0) { times.push(cm - 0.0001); times.push(cm); }
      times.sort(function (a, b) { return a - b; });
    }

    var d = '';
    times.forEach(function (yy, i) {
      var v = fAvail(yy * 12, c, p, months);
      d += (i === 0 ? 'M' : 'L') + X(yy).toFixed(1) + ',' + Y(v).toFixed(1) + ' ';
    });
    var area = d + 'L' + X(horizon).toFixed(1) + ',' + BOT + ' L' + X(0).toFixed(1) + ',' + BOT + ' Z';

    var ty = farTarget ? TOP : Y(target);
    var targetLbl = target > 0
      ? '목표 ' + wonK(target) + (farTarget ? ' ↑' : '')
      : '목표 0원 · 연금으로 충분';
    var out =
      '<defs><linearGradient id="fg" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="#3182F6" stop-opacity="0.20"/>' +
      '<stop offset="100%" stop-color="#3182F6" stop-opacity="0.02"/>' +
      '</linearGradient></defs>' +
      '<path d="' + area + '" fill="url(#fg)"/>' +
      '<path d="' + d + '" fill="none" stroke="#3182F6" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>' +
      '<line x1="' + L + '" y1="' + ty.toFixed(1) + '" x2="' + (W - R) + '" y2="' + ty.toFixed(1) + '" stroke="#F04452" stroke-width="1.6" stroke-dasharray="5 4" opacity="0.75"/>' +
      '<text x="' + (L + 1) + '" y="' + (ty - 5).toFixed(1) + '" font-size="9.5" font-weight="800" fill="#E0505E">' + targetLbl + '</text>';

    if (showCross) {
      var cx = X(months / 12);
      var cy = Number(ty);
      var badge = fSpan(months);
      var bw = Math.max(46, badge.length * 8.4 + 12);
      var bx = clamp(cx - bw + 2, L, W - R - bw);
      var by = cy - 26;
      if (by < 2) by = cy + 8;
      out +=
        '<line x1="' + cx.toFixed(1) + '" y1="' + cy.toFixed(1) + '" x2="' + cx.toFixed(1) + '" y2="' + BOT + '" stroke="#3182F6" stroke-width="1" stroke-dasharray="3 3" opacity="0.45"/>' +
        '<rect x="' + bx.toFixed(1) + '" y="' + by.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="18" rx="9" fill="#1B64DA"/>' +
        '<text x="' + (bx + bw / 2).toFixed(1) + '" y="' + (by + 12.6).toFixed(1) + '" font-size="10" font-weight="800" fill="#fff" text-anchor="middle">' + badge + '</text>' +
        '<circle cx="' + cx.toFixed(1) + '" cy="' + cy.toFixed(1) + '" r="5" fill="#fff" stroke="#1B64DA" stroke-width="2.6"/>';
    }
    if (p.lump > 0 && months > 0) {
      var lx = X(Math.min(months / 12 + 0.4, horizon));
      out += '<text x="' + lx.toFixed(1) + '" y="' + (BOT - 4).toFixed(1) + '" font-size="8.5" font-weight="800" fill="#7C5CFF">퇴직금 +' + wonK(p.lump) + '</text>';
    }
    svg.innerHTML = out;

    $('#f-chart-span').textContent = '0 ~ ' + horizon + '년';
    $('#f-axis-a').textContent = '지금';
    $('#f-axis-b').textContent = Math.round(horizon / 2) + '년';
    $('#f-axis-c').textContent = horizon + '년';
  }

  /* What-If 레버 */
  function fWhatIf(c, p, months, baseOk) {
    var items = [];
    var covered = p.need <= 0;
    var LIV_MAX = LEVER.living.max * MAN;
    var LIV_MIN = LEVER.living.min * MAN;
    var MON_MAX = LEVER.monthly.max * MAN;

    if (c.asset >= p.investTarget) {
      var lUp = Math.min(LIV_MAX, c.living + 500000);
      var dUp = lUp - c.living;
      var cUp = fCfg({ living: lUp });
      var pUp = fParams(cUp);
      var mUp = fMonths(cUp, pUp);
      var upEffect;
      if (pUp.need <= 0) upEffect = '<b>연금만으로 여전히 충족</b>';
      else if (mUp <= 0) upEffect = '<b>여전히 이미 달성</b>';
      else if (mUp <= MAX_MONTHS) upEffect = '<b>약 ' + fSpan(mUp) + ' 후</b>';
      else upEffect = '<b class="flat">60년 넘게 걸려요</b>';
      $('#f-whatif').innerHTML =
        '<div class="wi-note">' + (covered
          ? '연금만으로 생활비가 다 채워져요. 생활비를 더 넉넉하게 잡아도 되는지 확인해 보세요.'
          : '이미 필요한 돈을 다 모았어요. 생활비를 더 넉넉하게 잡아도 되는지 확인해 보세요.') + '</div>' +
        '<button class="whatif-card" type="button" data-apply="living" data-value="' + lUp + '"' +
        (dUp <= 0 ? ' disabled' : '') + '>' +
        '<span class="wi-ico">🧾</span>' +
        '<span class="wi-txt"><span class="wi-title">' +
        (dUp > 0 ? '한 달 생활비를 ' + won(dUp) + ' 올리면' : '생활비가 이미 최대예요') +
        '</span><span class="wi-effect">' + upEffect + '</span></span>' +
        '<span class="wi-apply">' + (dUp <= 0 ? '최대' : '적용') + '</span>' +
        '</button>';
      return;
    }

    /* ① 매달 투자금 +30만원 */
    var mAdd = Math.min(MON_MAX, c.monthly + 300000);
    var dAdd = mAdd - c.monthly;
    items.push({
      key: 'monthly', ico: '💰', value: mAdd,
      title: dAdd > 0 ? '매달 ' + won(dAdd) + ' 더 넣으면' : '매달 넣는 돈이 이미 최대예요',
      months: fMonths(fCfg({ monthly: mAdd }), p),
      zero: p.need <= 0,
      disabled: dAdd <= 0
    });

    /* ② 기대 수익률 +2%p */
    var rAdd = Math.min(10, c.rate + 2);
    var p2 = fParams(fCfg({ rate: rAdd }));
    items.push({
      key: 'rate', ico: '📈', value: rAdd,
      title: rAdd > c.rate ? '한 해 ' + rAdd + '%씩 늘어난다면' : '더 올려 잡을 수 없어요',
      months: fMonths(c, p2),
      zero: p.need <= 0,
      disabled: rAdd <= c.rate
    });

    /* ③ 목표 생활비 -50만원 */
    var lNew = Math.max(LIV_MIN, c.living - 500000);
    var dLive = c.living - lNew;
    var c3 = fCfg({ living: lNew });
    var p3 = fParams(c3);
    items.push({
      key: 'living', ico: '🧾', value: lNew,
      title: dLive > 0 ? '한 달 생활비를 ' + won(dLive) + ' 낮추면' : '생활비가 이미 가장 낮아요',
      months: fMonths(c3, p3),
      zero: p3.need <= 0,
      extra: dLive > 0 ? '필요한 돈 -' + wonK(p.target - p3.target) : '',
      disabled: dLive <= 0
    });

    /* ④ 주택연금 OFF일 때만: 켜면 어떤지 미리 보여주고 누르면 바로 켜기 */
    if (!c.housingOn) {
      var cH = fCfg({ housingOn: true });
      var pH = fParams(cH);
      var mH = fMonths(cH, pH);
      items.push({
        key: 'housing', ico: '🏠', value: 1,
        title: '주택연금(한 달 ' + won(pH.housingMonthly) + ')도 쓰면',
        months: mH,
        zero: pH.need <= 0,
        extra: pH.target < p.target ? '필요한 돈 -' + wonK(p.target - pH.target) : '',
        disabled: false
      });
    }

    $('#f-whatif').innerHTML = items.map(function (it) {
      var effect;
      if (!isFinite(it.months)) {
        effect = '<b class="flat">이대로는 닿지 않아요</b>';
      } else if (it.months <= 0) {
        effect = it.zero ? '<b>연금만으로 충분</b>' : '<b>이미 다 모았어요</b>';
      } else if (baseOk) {
        var cut = months - it.months;
        effect = cut > 0
          ? '<b>' + fSpan(cut) + ' 단축</b> · 약 ' + fSpan(it.months) + ' 후'
          : '<b class="flat">단축 없음</b> · 약 ' + fSpan(it.months) + ' 후';
      } else {
        effect = it.months <= MAX_MONTHS
          ? '<b>약 ' + fSpan(it.months) + ' 후 달성</b>'
          : '<b class="flat">60년 넘게 걸려요</b>';
      }
      if (it.extra) effect += ' · ' + it.extra;
      return '<button class="whatif-card" type="button" data-apply="' + it.key + '" data-value="' + it.value + '"' +
        (it.disabled ? ' disabled' : '') + '>' +
        '<span class="wi-ico">' + it.ico + '</span>' +
        '<span class="wi-txt"><span class="wi-title">' + it.title + '</span>' +
        '<span class="wi-effect">' + effect + '</span></span>' +
        '<span class="wi-apply">' + (it.disabled ? '최대' : '적용') + '</span>' +
        '</button>';
    }).join('');
  }

  function fApply(key, value) {
    var v = Number(value);
    if (!isFinite(v)) return;
    FIELD_ORDER.forEach(function (k) { fMsg(k, ''); });
    if (key === 'living') F.living = clamp(v, LEVER.living.min * MAN, LEVER.living.max * MAN);
    else if (key === 'asset') F.asset = clamp(v, LEVER.asset.min * MAN, LEVER.asset.max * MAN);
    else if (key === 'monthly') F.monthly = clamp(v, LEVER.monthly.min * MAN, LEVER.monthly.max * MAN);
    else if (key === 'rate') F.rate = clamp(v, 1, 10);
    else if (key === 'pension') F.pension = clamp(v, LEVER.pension.min * MAN, LEVER.pension.max * MAN);
    else if (key === 'severance') F.severance = clamp(v, LEVER.severance.min * MAN, LEVER.severance.max * MAN);
    else if (key === 'housing') F.housingOn = true;
    else return;
    fRender();
  }

  /* ? 도움말 바텀시트 */
  function openHelp(key) {
    var h = HELP[key];
    if (!h) return;
    var body = h.body;
    /* ETF 도움말의 기준 문구는 지금 화면에 반영된 데이터 기준일을 따른다 */
    if (key === 'etf' && ETF_DATA.state === 'remote') {
      body = body.replace('2026년 12월 기준 최근 분배율과 과거 평균을 단순화한 가정값',
        etfKoDate(ETF_DATA.basisDate) + ' 기준 최근 12개월 분배율과 장기 가격 흐름을 반영한 값');
    }
    openModal(
      '<div class="sheet-grab" aria-hidden="true"></div>' +
      '<h3>' + h.title + '</h3>' +
      body.split('\n\n').map(function (t) { return '<p>' + t + '</p>'; }).join('') +
      '<button class="btn btn-ghost" data-close="1" type="button">닫기</button>',
      { sheet: true }
    );
  }

  /* ---------------- 화면 전환 ---------------- */
  function showResult() {
    $('#f-chat').hidden = true;
    $('#f-result').hidden = false;
    fRender();
    window.scrollTo({ top: 0, behavior: 'auto' });
  }
  function showChat(restart) {
    $('#f-result').hidden = true;
    $('#f-chat').hidden = false;
    if (restart) chatStart();
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  var FREE = $('#tab-free');

  FREE.addEventListener('input', function (e) {
    var el = e.target;
    if (!el.classList) return;
    if (el.id === 'f-mode-rate') { modeRateInput(el); return; }
    if (el.id === 'f-chat-num') {
      var q0 = CUR;
      var raw0 = el.value.replace(/,/g, '');
      var keep = q0 && q0.dec ? raw0.replace(/[^0-9.]/g, '') : raw0.replace(/[^0-9]/g, '');
      if (keep !== el.value) el.value = keep;
      return;
    }
    if (!el.classList.contains('num')) return;
    var key = FIELD_OF[el.id];
    if (key) fFieldInput(el, key);
  });

  FREE.addEventListener('focusout', function (e) {
    var el = e.target;
    if (!el.classList || !el.classList.contains('num')) return;
    if (el.id === 'f-chat-num' || el.id === 'f-mode-rate') return;
    var key = FIELD_OF[el.id];
    if (key) fFieldCommit(el, key);
  });

  FREE.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter') return;
    var el = e.target;
    if (el.id === 'f-chat-num') { e.preventDefault(); chatCommit(); return; }
    if (el.id === 'f-mode-rate') { e.preventDefault(); el.blur(); return; }
    if (!el.classList || !el.classList.contains('num')) return;
    e.preventDefault();
    el.blur();
  });

  /* 운용 방식 수익률 입력 (배당률·예금 이자율) */
  function modeRateInput(el) {
    var raw = el.value.replace(/[^0-9.]/g, '');
    if (raw !== el.value) el.value = raw;
    var m = modeOf(F.mode);
    if (raw === '') return;
    var v = Number(raw);
    var msg = $('#f-mode-rate-msg');
    if (!isFinite(v)) return;
    if (v < m.rateMin || v > m.rateMax) {
      msg.hidden = false;
      msg.className = 'lever-msg is-error';
      msg.textContent = m.rateMin + '% ~ ' + m.rateMax + '% 사이로 입력해 주세요';
      return;
    }
    msg.hidden = true;
    msg.textContent = '';
    if (F.mode === 'div') F.divRate = v; else F.depRate = v;
    fRender();
  }

  FREE.addEventListener('focusout', function (e) {
    var el = e.target;
    if (!el.classList || el.id !== 'f-mode-rate') return;
    var m = modeOf(F.mode);
    var v = Number(el.value.replace(/[^0-9.]/g, ''));
    var msg = $('#f-mode-rate-msg');
    if (!isFinite(v) || el.value === '') {
      var back = F.mode === 'div' ? F.divRate : F.depRate;
      el.value = back.toFixed(1);
      msg.hidden = false;
      msg.className = 'lever-msg is-warn';
      msg.textContent = '값이 비어 있어 연 ' + back.toFixed(1) + '%로 되돌렸어요';
      return;
    }
    if (v < m.rateMin || v > m.rateMax) {
      var fix0 = clamp(v, m.rateMin, m.rateMax);
      el.value = fix0.toFixed(1);
      if (F.mode === 'div') F.divRate = fix0; else F.depRate = fix0;
      msg.hidden = false;
      msg.className = 'lever-msg is-warn';
      msg.textContent = '범위를 벗어나 연 ' + fix0.toFixed(1) + '%로 맞췄어요';
      fRender();
      return;
    }
    var fix = clamp(v, m.rateMin, m.rateMax);
    el.value = fix.toFixed(1);
    if (F.mode === 'div') F.divRate = fix; else F.depRate = fix;
    msg.hidden = true;
    fRender();
  }, true);

  FREE.addEventListener('click', function (e) {
    var help = e.target.closest('[data-help]');
    if (help) { openHelp(help.dataset.help); return; }

    var pth = e.target.closest('[data-path]');
    if (pth) {
      PATH = pth.dataset.path === 'quick' ? 'quick' : 'full';
      NEED.manual = false;
      trackEvent('chat_start', { path: PATH });
      chatAsk(flow()[0]);
      return;
    }
    var rta = e.target.closest('[data-retage]');
    if (rta) {
      F.retAge = Number(rta.dataset.retage);
      NEED.manual = false;
      if (CUR) renderDock(CUR);
      return;
    }
    var nd = e.target.closest('[data-need]');
    if (nd && CUR && CUR.kind === 'need') {
      var how = nd.dataset.need;
      if (how === 'manual') {
        NEED.manual = true;
        renderDock(CUR);
        var mi = $('#f-chat-num');
        if (mi) { mi.focus(); mi.setSelectionRange(mi.value.length, mi.value.length); }
        return;
      }
      var c0 = fCfg();
      var r0 = fNeedMonthly(c0, fParams(c0), F.retAge);
      CUR._unsure = how === 'unsure';
      answerQ(CUR, (r0.kind === 'ok' || r0.kind === 'capped') ? r0.man : 0);
      return;
    }
    var chip = e.target.closest('.chat-chip');
    if (chip) {
      var q = CUR;
      if (q && q.kind === 'chips') {
        var c = q.chips[Number(chip.dataset.ci)];
        if (c) answerQ(q, c.v);
      }
      return;
    }
    var qc = e.target.closest('.qchip');
    if (qc) {
      var qn = CUR;
      if (qn && qn.kind === 'num') answerQ(qn, Number(qc.dataset.num));
      return;
    }
    if (e.target.closest('#f-chat-send')) { chatCommit(); return; }

    var me = e.target.closest('.me-bub');
    if (me) { rewindTo(me.dataset.qid); return; }

    if (e.target.closest('#f-see-result')) { showResult(); return; }
    if (e.target.closest('#f-skip')) { trackEvent('chat_skip', { path: 'skip' }); showResult(); return; }
    if (e.target.closest('#f-restart')) { showChat(true); return; }

    var mb = e.target.closest('#f-modes button');
    if (mb) {
      F.mode = mb.dataset.mode;
      fMsg('living', '');
      fRender();
      toast(modeOf(F.mode).name + ' 기준으로 다시 계산했어요');
      return;
    }
    var sm = e.target.closest('#f-sevmode button');
    if (sm) {
      F.sevMode = sm.dataset.sevmode;
      fRender();
      toast(F.sevMode === 'lump' ? '퇴직금을 은퇴 시점 일시금으로 반영했어요' : '퇴직금을 월 연금(20년)으로 나눠 반영했어요');
      return;
    }
    if (e.target.closest('#f-housing')) {
      F.housingOn = !F.housingOn;
      fRender();
      toast(F.housingOn
        ? '주택연금 월 ' + won(fParams(fCfg()).housingMonthly) + '을 반영했어요'
        : '주택연금을 계산에서 뺐어요');
      return;
    }
    var pt = e.target.closest('#f-fund, #f-ins, #f-spfund, #f-spins, #f-split');
    if (pt) {
      var PKEY = { 'f-fund': 'fundOn', 'f-ins': 'insOn', 'f-spfund': 'spFundOn', 'f-spins': 'spInsOn', 'f-split': 'split' };
      var PNAME = { 'f-fund': '연금저축펀드', 'f-ins': '연금저축보험', 'f-spfund': '배우자 연금저축펀드', 'f-spins': '배우자 연금저축보험', 'f-split': '부부 각각 입력' };
      var onKey = PKEY[pt.id];
      F[onKey] = !F[onKey];
      fRender();
      var pp = fParams(fCfg());
      var pres = null;
      if (pt.id === 'f-fund') pres = pp.me.fund;
      else if (pt.id === 'f-ins') pres = pp.me.ins;
      else if (pt.id === 'f-spfund') pres = pp.sp ? pp.sp.fund : null;
      else if (pt.id === 'f-spins') pres = pp.sp ? pp.sp.ins : null;
      toast(F[onKey]
        ? (pres ? PNAME[pt.id] + ' 월 ' + won(pres.monthly) + '을 반영했어요' : PNAME[pt.id] + '을 켰어요')
        : PNAME[pt.id] + '을 계산에서 뺐어요');
      return;
    }
    if (e.target.closest('#f-quick-fold')) {
      var body = $('#f-quick-body');
      var btn = $('#f-quick-fold');
      var open = body.hidden;
      body.hidden = !open;
      btn.textContent = open ? '접기' : '펼치기';
      btn.setAttribute('aria-expanded', open ? 'true' : 'false');
      return;
    }
    var ap = e.target.closest('[data-apply]');
    if (ap && !ap.disabled) {
      fApply(ap.dataset.apply, ap.dataset.value);
      toast(ap.dataset.apply === 'housing' ? '주택연금을 켰어요' : '레버를 적용했어요');
      return;
    }
  });

  $('#f-goto-dca').addEventListener('click', function () {
    M3.options = M3.baseOptions.slice();
    if (M3.options.indexOf(F.monthly) < 0) {
      M3.options.push(F.monthly);
      M3.options.sort(function (a, b) { return a - b; });
    }
    M3.amount = F.monthly;
    M3.years = 10;
    m3RenderAmounts();
    m3RenderYears();
    m3Render();
    setLab('dca');
    setTab('lab');
    toast('월 ' + won(F.monthly) + '으로 10년 적립을 비교해요');
  });

  /* 탭1 결과 → ETF 조합으로 조건 연동 */
  $('#f-goto-etf').addEventListener('click', function () {
    var c = fCfg();
    var p = fParams(c);
    var months = fMonths(c, p);
    var years = (isFinite(months) && months >= 12) ? Math.round(months / 12) : Math.max(1, PENSION_AGE - c.age);
    ETF.asset = Math.max(0, c.asset);
    ETF.monthly = Math.max(0, c.monthly);
    ETF.target = Math.max(0, p.target);
    ETF.retireYears = clamp(years, 1, 60);
    ETF.yearsMode = 'retire';
    ETF.fromFree = true;
    etfRefresh();
    setTab('etf');
    var parts = [];
    if (ETF.asset > 0) parts.push('모아 둔 ' + wonK(ETF.asset));
    if (ETF.monthly > 0) parts.push('매달 ' + won(ETF.monthly));
    toast('은퇴 설계의 ' + (parts.length ? parts.join(' · ') + '을 ' : '조건을 ') + '그대로 가져왔어요');
  });

  chatStart();

  /* =========================================================
     데이터 기준 (탭 2·3 공통)
     - 시세: Google Finance(GOOGLEFINANCE) · 2026-12-08 현재가
     - 연도별 종가: 각 연도 마지막 거래일 종가
     - 원본 시트: 투자 타임머신 - GOOGLEFINANCE 주가 데이터
     ========================================================= */
  var DATA = {
    baseYear: 2026,
    asOf: '2026.12.08',
    source: 'Google Finance',
    sheet: 'https://docs.google.com/spreadsheets/d/1XFza8gBYAmBq0nLPB-E3yZ5qFGzekKs7r8WPjxLnVnY/edit'
  };

  function periodLabel(years) {
    return (DATA.baseYear - years) + '.12 ~ ' + DATA.baseYear + '.12';
  }

  function basisLine(years) {
    return periodLabel(years) + ' 기준 · ' + DATA.source + ' (' + DATA.asOf + ' 현재가)';
  }

  /* =========================================================
     데이터 · 시나리오
     ========================================================= */
  var SCENARIOS = [
    {
      id: 'covid',
      emoji: '🦠',
      name: '2020 코로나 쇼크',
      index: 'S&P 500',
      dropLabel: '-34%',
      desc: '사상 최고치에서 시작해 33일 만에 -34%. 전 세계가 동시에 멈춘 달.',
      meta: ['2020.02 ~ 03', '6개 뉴스', '33일'],
      startLabel: '2020.02.19 · 사상 최고치',
      startValue: 3386,
      turns: [
        { date: '2020.02.24', title: '주말 사이 확진자가 7배로', value: 3226,
          body: '이탈리아 확진자가 200명을 넘었습니다. 밀라노 증시가 5% 넘게 빠졌고, 뉴욕 개장 전 선물이 이미 빨간불이에요.' },
        { date: '2020.02.27', title: 'WHO, 전 세계 확산 경고', value: 2954,
          body: '미국 첫 지역감염 사례까지 확인됐습니다. 4일 만에 시장이 8% 넘게 빠졌어요. 뉴스는 하루 종일 코로나입니다.' },
        { date: '2020.03.09', title: '유가 -25%, 서킷브레이커 발동', value: 2746,
          body: '사우디가 원유를 폭탄 세일하기 시작했습니다. 유가가 하루에 25% 폭락하고, 미국 증시는 15분간 거래가 멈췄어요.' },
        { date: '2020.03.12', title: 'WHO, 팬데믹 선언', value: 2480,
          body: '유럽 입국 금지 발표까지 겹쳤습니다. 다우지수는 하루에 10% 가까이 빠지며 역대 최악의 하루를 기록했어요.' },
        { date: '2020.03.16', title: '블랙 먼데이, 3번째 서킷브레이커', value: 2386,
          body: '개장과 동시에 또 멈췄습니다. 3주 만에 시장의 3분의 1이 사라졌어요. "현금이 답"이라는 말이 돌기 시작합니다.' },
        { date: '2020.03.23', title: '연준 무제한 양적완화 직전', value: 2237,
          body: '다우는 장중 18,000선이 깨졌습니다. 바닥인지 아무도 모릅니다. 지금이 마지막 기회일까요, 시작일까요?' }
      ],
      epilogue: {
        title: '반년 만에 사상 최고치',
        text: 'S&P 500은 2020년 8월 18일, 저점 대비 +51% 오르며 사상 최고치를 다시 썼습니다. 3월에 전량 매도한 사람은 그 상승을 모두 놓쳤죠.'
      }
    },
    {
      id: 'rate2022',
      emoji: '📉',
      name: '2022 금리 인상기 나스닥',
      index: '나스닥 종합',
      dropLabel: '-36%',
      desc: '1월에 물타기한 사람의 손실이 두 배가 된 해. 중간에 +16% 반등이 온다.',
      meta: ['2021.11 ~ 2022.12', '5개 뉴스', '1년'],
      startLabel: '2021.11.19 · 사상 최고치',
      startValue: 16057,
      turns: [
        { date: '2022.01.21', title: '연준, "매달 자산 매각" 신호', value: 13768,
          body: '금리를 한 번에 0.5%p 올릴 수 있다는 발언이 나왔습니다. 금리에 민감한 기술주부터 무너졌어요. 나스닥은 3주 만에 14% 빠졌습니다.' },
        { date: '2022.03.14', title: '전쟁과 인플레이션 8%', value: 12581,
          body: '러시아의 침공 이후 원자재가 폭등했고, 미국 물가상승률이 40년 만에 8%를 찍었습니다.' },
        { date: '2022.05.24', title: '빅테크 실적 쇼크, 누적 -30%', value: 11264,
          body: '스냅이 하루에 43% 폭락했고 "성장주 시대는 끝났다"는 말이 돕니다. 1월에 물타기한 사람은 손실이 두 배가 됐어요.' },
        { date: '2022.08.16', title: '반등, "인플레 정점" 기대', value: 13102,
          body: '물가가 꺾였다는 지표 하나에 시장이 16% 넘게 튀었습니다. 커뮤니티에는 "여기가 바닥"이라는 글이 올라옵니다.' },
        { date: '2022.12.28', title: '연준 7회 연속 금리 인상', value: 10213,
          body: '"더 오래, 더 높게" 발언에 반등분을 모두 반납하고 연중 최저치로 마감했습니다. 연간 -33%.' }
      ],
      epilogue: {
        title: '2년 뒤, 사상 최고치 경신',
        text: '나스닥은 2024년 12월 21,012로 2022년 저점 대비 +106% 올랐습니다. 다만 그 사이 두 번의 -20% 조정이 있었습니다.'
      }
    },
    {
      id: 'black2024',
      emoji: '⚡',
      name: '2024 8월 블랙먼데이',
      index: '코스피',
      dropLabel: '-15%',
      desc: '사흘 만에 -15%. 하루 만에 +3% 반등이 와서, 손절한 사람이 가장 억울했던 주간.',
      meta: ['2024.07 ~ 08', '5개 뉴스', '8일'],
      startLabel: '2024.07.11 · 연고점',
      startValue: 2891,
      turns: [
        { date: '2024.07.25', title: '미국 빅테크 실적 실망', value: 2710,
          body: '테슬라·알파벳 실적이 기대에 못 미쳤습니다. 외국인이 삼성전자·SK하이닉스를 1조원 넘게 팔았어요.' },
        { date: '2024.08.01', title: '반등, "AI 사이클은 계속된다"', value: 2777,
          body: '엔비디아가 다시 올랐고, 증권가는 "조정은 끝났다"고 말합니다. 다시 들어갈까요?' },
        { date: '2024.08.02', title: '미국 고용 쇼크', value: 2676,
          body: '실업률이 4.3%로 뛰었습니다. "경기 침체"라는 단어가 다시 등장했어요.' },
        { date: '2024.08.05', title: '역대급 폭락, 사이드카·서킷브레이커', value: 2441,
          body: '하루에 8.8% 빠지며 역대 최악의 하루를 기록했습니다. 30분 만에 시장이 멈췄어요.' },
        { date: '2024.08.06', title: '다음 날, +3.3% 반등', value: 2522,
          body: '저가 매수세가 몰리며 바로 반등했습니다. 전날 손절한 사람들이 가장 억울한 하루였죠.' }
      ],
      epilogue: {
        title: '1년 뒤, 4,000선 돌파',
        text: '코스피는 2025년 10월 4,000을 넘어섰습니다. 2024년 8월에 손절한 사람은 -13%에서 다시 시작해야 했습니다.'
      }
    }
  ];

  /* =========================================================
     모드 1 · 폭락장 생존
     ========================================================= */
  var M1 = {
    base: 10000000, addAmt: 2000000, maxAdds: 3,
    sc: null, idx: 0, price: 1, units: 0, cash: 0, cashIn: 0,
    mental: 100, adds: 0, counts: { hold: 0, add: 0, cut: 0, watch: 0 },
    history: [], snap: null, adUsed: false, locked: false, forced: false
  };

  function m1Asset() { return M1.units * M1.price + M1.cash; }

  function m1RenderScenarios() {
    $('#m1-scenarios').innerHTML = SCENARIOS.map(function (s) {
      return '<button class="scenario" type="button" data-scenario="' + s.id + '">' +
        '<div class="scenario-top">' +
        '<span class="scenario-emoji">' + s.emoji + '</span>' +
        '<span class="scenario-name">' + s.name + '</span>' +
        '<span class="scenario-drop">' + s.dropLabel + '</span>' +
        '</div>' +
        '<p class="scenario-desc">' + s.desc + '</p>' +
        '<div class="scenario-meta">' + s.meta.map(function (m) { return '<span>' + m + '</span>'; }).join('') +
        '<span>' + s.index + '</span></div>' +
        '<div class="scenario-go">' + s.startLabel.split(' · ')[0].slice(0, 7) + '로 떠나기 →</div>' +
        '</button>';
    }).join('');
  }

  function m1Reset(id) {
    trackEvent('lab_crash_run', { screen: 'crash', preset: String(id) });
    M1.sc = SCENARIOS.filter(function (s) { return s.id === id; })[0];
    M1.idx = 0;
    M1.price = 1;
    M1.units = M1.base;
    M1.cash = 0;
    M1.cashIn = M1.base;
    M1.mental = 100;
    M1.adds = 0;
    M1.counts = { hold: 0, add: 0, cut: 0, watch: 0 };
    M1.history = [{ price: 1, label: '시작' }];
    M1.snap = null;
    M1.adUsed = false;
    M1.locked = false;
    M1.forced = false;

    $('#m1-setup').hidden = true;
    $('#m1-play').hidden = false;
    $('#m1-result').hidden = true;
    $('#m1-feedback').innerHTML = '';
    $('#m1-play-name').textContent = M1.sc.emoji + ' ' + M1.sc.name;
    m1RenderTurn();
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  function m1RenderTurn() {
    var sc = M1.sc;
    var t = sc.turns[M1.idx];
    var prevValue = M1.idx === 0 ? sc.startValue : sc.turns[M1.idx - 1].value;
    var drop = (t.value / prevValue - 1) * 100;

    M1.price = t.value / sc.startValue;
    if (M1.history.length === M1.idx + 1) {
      M1.history.push({ price: M1.price, label: t.date });
    }

    $('#m1-turn-idx').textContent = (M1.idx + 1) + ' / ' + sc.turns.length;
    $('#m1-chart-name').textContent = sc.index;
    $('#m1-turn-date').textContent = t.date;
    var move = $('#m1-turn-move');
    move.textContent = signed(drop) + '%';
    move.className = 'news-move ' + (drop > 0 ? 'up' : 'down');
    $('#m1-turn-title').textContent = t.title;
    $('#m1-turn-body').textContent = t.body;
    $('#m1-chart-start').textContent = sc.startLabel.split(' · ')[0];
    $('#m1-chart-now').textContent = t.date;
    $('#m1-tm-start').textContent = sc.startLabel.split(' · ')[0];
    $('#m1-tm-now').textContent = t.date;
    $('#m1-tm-fill').style.width = (((M1.idx + 1) / sc.turns.length) * 100).toFixed(1) + '%';

    m1RenderStats();
    m1DrawChart();
    m1RenderChoices();
    M1.locked = false;
  }

  function m1RenderStats() {
    var asset = m1Asset();
    var ret = (asset / M1.cashIn - 1) * 100;
    var pl = asset - M1.cashIn;

    var aEl = $('#m1-asset');
    aEl.textContent = won(asset);
    aEl.className = 'stat-value' + (ret > 0.05 ? ' up' : ret < -0.05 ? ' down' : '');

    var rEl = $('#m1-return');
    rEl.textContent = signed(ret) + '%';
    rEl.className = 'stat-value' + (ret > 0.05 ? ' up' : ret < -0.05 ? ' down' : '');

    var dEl = $('#m1-diff');
    dEl.textContent = (pl >= 0 ? '+' : '') + won(pl);
    dEl.style.color = pl > 0 ? '#F04452' : pl < 0 ? '#3182F6' : '#8B95A1';

    $('#m1-invested').textContent = '투입 ' + won(M1.cashIn);

    $('#m1-mental-num').textContent = M1.mental;
    var fill = $('#m1-mental-fill');
    fill.style.width = clamp(M1.mental, 0, 100) + '%';
    var c = M1.mental > 66 ? '#0FB67A' : M1.mental > 33 ? '#F5A623' : '#F04452';
    fill.style.background = c;
    $('#m1-mental-num').style.color = M1.mental > 66 ? '#0FB67A' : M1.mental > 33 ? '#C97C00' : '#F04452';
    $('#m1-mental-foot').textContent =
      M1.mental > 70 ? '아직 여유가 있어요' :
      M1.mental > 45 ? '슬슬 손이 떨립니다' :
      M1.mental > 20 ? '심장이 빨리 뛰어요' :
      M1.mental > 0 ? '한 번만 더 흔들리면 무너집니다' : '멘탈이 무너졌어요';
  }

  function m1DrawChart() {
    var svg = $('#m1-chart');
    var pts = M1.history;
    var total = M1.sc ? M1.sc.turns.length : 6;
    var W = 320, TOP = 14, BOT = 104, L = 10, R = 14;

    var prices = pts.map(function (p) { return p.price; });
    var minP = Math.min.apply(null, prices.concat([1]));
    var maxP = Math.max.apply(null, prices.concat([1]));
    var pad = Math.max(0.025, (maxP - minP) * 0.2);
    var lo = minP - pad, hi = maxP + pad;

    function X(i) { return L + (W - L - R) * (i / total); }
    function Y(p) { return BOT - (BOT - TOP) * ((p - lo) / (hi - lo)); }

    var last = prices[prices.length - 1];
    var color = last < 0.999 ? '#3182F6' : '#F04452';

    var d = '';
    pts.forEach(function (p, i) {
      d += (i === 0 ? 'M' : 'L') + X(i).toFixed(1) + ',' + Y(p.price).toFixed(1) + ' ';
    });
    var area = d + 'L' + X(pts.length - 1).toFixed(1) + ',' + BOT + ' L' + X(0).toFixed(1) + ',' + BOT + ' Z';
    var baseY = Y(1);
    var gid = 'g1';

    var out =
      '<defs><linearGradient id="' + gid + '" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="' + color + '" stop-opacity="0.22"/>' +
      '<stop offset="100%" stop-color="' + color + '" stop-opacity="0.02"/>' +
      '</linearGradient></defs>' +
      '<line x1="0" y1="' + baseY.toFixed(1) + '" x2="' + W + '" y2="' + baseY.toFixed(1) + '" stroke="#D7DCE2" stroke-width="1" stroke-dasharray="4 4"/>' +
      '<path d="' + area + '" fill="url(#' + gid + ')"/>' +
      '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>' +
      '<circle cx="' + X(pts.length - 1).toFixed(1) + '" cy="' + Y(last).toFixed(1) + '" r="4.6" fill="#fff" stroke="' + color + '" stroke-width="2.6"/>';

    svg.innerHTML = out;
  }

  function m1RenderChoices() {
    var box = $('#m1-choices');
    if (M1.units === 0) {
      box.innerHTML =
        '<button class="choice" data-act="watch" type="button">' +
        '<span class="choice-ico">👀</span>' +
        '<span class="choice-txt"><b>관망하기</b><em>이미 전량 매도했어요 · 남은 뉴스를 지켜봅니다</em></span>' +
        '</button>';
      return;
    }
    var addsLeft = M1.maxAdds - M1.adds;
    box.innerHTML =
      '<button class="choice hold" data-act="hold" type="button">' +
      '<span class="choice-ico">🛡️</span>' +
      '<span class="choice-txt"><b>버티기</b><em>그대로 들고 간다 · 아무것도 하지 않는 결정</em></span>' +
      '</button>' +
      '<button class="choice add" data-act="add" type="button"' + (addsLeft <= 0 ? ' disabled' : '') + '>' +
      '<span class="choice-ico">💰</span>' +
      '<span class="choice-txt"><b>물타기 <span style="color:#1B64DA">+200만원</span></b>' +
      '<em>' + (addsLeft > 0 ? '가상 현금으로 지금 가격에 추가 매수 · ' + addsLeft + '회 남음' : '가상 현금을 모두 썼어요') + '</em></span>' +
      '</button>' +
      '<button class="choice cut" data-act="cut" type="button">' +
      '<span class="choice-ico">✂️</span>' +
      '<span class="choice-txt"><b>전량 손절</b><em>전부 팔고 손실 확정 · 반등도 놓칩니다</em></span>' +
      '</button>';
  }

  function m1Choose(act) {
    if (M1.locked) return;
    M1.locked = true;

    var sc = M1.sc;
    var t = sc.turns[M1.idx];
    var prevValue = M1.idx === 0 ? sc.startValue : sc.turns[M1.idx - 1].value;
    var drop = (t.value / prevValue - 1) * 100;
    var delta = 0;
    var msg = '';

    if (act === 'hold') {
      M1.counts.hold++;
      delta = drop < 0 ? -Math.round(6 + Math.abs(drop) * 1.6) : 3;
      M1.mental = clamp(M1.mental + delta, 0, 100);
      msg = '그대로 들고 갑니다. 이번 뉴스로 자산이 ' + signed(drop) + '% 움직였고, 보유 수량은 그대로예요. 아무것도 하지 않는 것도 결정입니다.';
    } else if (act === 'add') {
      M1.counts.add++;
      M1.adds++;
      M1.cashIn += M1.addAmt;
      M1.units += M1.addAmt / M1.price;
      delta = 8;
      M1.mental = clamp(M1.mental + delta, 0, 100);
      msg = '가상 현금 ' + won(M1.addAmt) + '을 더 넣어 지금 가격에 샀습니다. 투입 원금은 ' + won(M1.cashIn) + '이 됐고 평균 단가는 내려갔지만, 손실 금액도 그만큼 커졌어요.';
    } else if (act === 'cut') {
      M1.snap = { units: M1.units, cash: M1.cash, mental: M1.mental };
      var realized = M1.units * M1.price;
      M1.cash += realized;
      M1.units = 0;
      M1.counts.cut++;
      delta = 15;
      M1.mental = clamp(M1.mental + delta, 0, 100);
      msg = '전량 매도했습니다. ' + won(realized) + '을 손실로 확정했어요. 남은 하락은 피하지만, 반등도 놓칩니다.';
    } else if (act === 'watch') {
      M1.counts.watch++;
      msg = '이미 전량 매도한 상태예요. 남은 뉴스만 지켜봅니다.';
    }

    var collapsed = false;
    if (M1.mental <= 0 && M1.units > 0) {
      M1.cash += M1.units * M1.price;
      M1.units = 0;
      M1.forced = true;
      collapsed = true;
      msg += ' 결국 멘탈이 바닥나 손이 먼저 움직였습니다. (전량 매도)';
    }

    m1RenderStats();
    m1DrawChart();
    m1ShowFeedback(act, msg, delta, collapsed);
  }

  function m1ShowFeedback(act, msg, delta, collapsed) {
    var labels = { hold: '버티기', add: '물타기', cut: '전량 손절', watch: '관망' };
    var isLast = M1.idx === M1.sc.turns.length - 1 || M1.forced;
    var dTxt = delta !== 0 ? '멘탈 ' + (delta > 0 ? '+' : '') + delta : (collapsed ? '멘탈 0' : '');
    var dColor = delta < 0 ? '#F04452' : '#0FB67A';

    var html = '<div class="feedback">' +
      '<div class="feedback-head">' +
      '<span class="feedback-badge">' + labels[act] + ' 완료</span>' +
      '<span style="font-size:12.5px;font-weight:800;color:' + dColor + '">' + dTxt + '</span>' +
      '</div>' +
      '<p>' + msg + '</p>';

    if (act === 'cut' && !M1.adUsed) {
      html += '<button class="btn btn-ad" data-ad="1" type="button">🎬 광고 보고 손절 무르기</button>';
    }
    html += '<button class="btn btn-primary" data-next="1" type="button">' +
      (isLast ? '결과 보기' : '다음 뉴스 →') + '</button></div>';

    var box = $('#m1-feedback');
    box.innerHTML = html;
    $$('#m1-choices .choice').forEach(function (b) { b.disabled = true; });

    setTimeout(function () { box.scrollIntoView({ behavior: 'smooth', block: 'center' }); }, 60);
  }

  function m1Next() {
    if (M1.forced || M1.idx >= M1.sc.turns.length - 1) {
      m1Finish();
      return;
    }
    M1.idx++;
    $('#m1-feedback').innerHTML = '';
    M1.locked = false;
    m1RenderTurn();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function m1OpenAd() {
    openModal(
      '<div class="modal-emoji">🎬</div>' +
      '<h3>광고 보고 손절 무르기</h3>' +
      '<p>보상형 광고를 끝까지 보면 방금 매도를 되돌릴 수 있어요.<br>' +
      '<span style="color:#8B95A1;font-size:12.5px">(베타: 3초로 재생됩니다)</span></p>' +
      '<button class="btn btn-primary" id="ad-play" type="button">광고 재생하기</button>' +
      '<button class="btn btn-ghost" data-close="1" type="button">그냥 손절 인정하고 계속</button>' +
      '<div class="hint">광고는 손절한 턴에만, 게임당 1회 나와요</div>'
    );

    var btn = $('#ad-play');
    btn.addEventListener('click', function () {
      if (this.dataset.done === '1') { m1UndoCut(); closeModal(); return; }
      if (this.dataset.running === '1') return;
      this.dataset.running = '1';
      this.disabled = true;
      var self = this;
      var n = 3;
      self.textContent = '광고 재생 중… ' + n;
      var iv = setInterval(function () {
        n--;
        if (n > 0) {
          self.textContent = '광고 재생 중… ' + n;
        } else {
          clearInterval(iv);
          self.dataset.done = '1';
          self.dataset.running = '0';
          self.disabled = false;
          self.textContent = '보상 받기 ✨';
        }
      }, 1000);
    });
  }

  function m1UndoCut() {
    if (!M1.snap) return;
    M1.units = M1.snap.units;
    M1.cash = M1.snap.cash;
    M1.mental = M1.snap.mental;
    M1.counts.cut = Math.max(0, M1.counts.cut - 1);
    M1.adUsed = true;
    M1.snap = null;
    trackEvent('ad_reward', { screen: 'crash', action: 'undo_cut' });

    m1RenderStats();
    m1DrawChart();

    var fb = $('#m1-feedback');
    var adBtn = fb.querySelector('[data-ad]');
    if (adBtn) adBtn.remove();
    var p = fb.querySelector('p');
    if (p) p.textContent = '광고 보상을 받아 방금 손절을 무를 수 있었어요. 다시 보유 상태로 돌아왔습니다.';
    toast('손절을 무를 수 있었어요 ✨');
  }

  function m1Finish() {
    var sc = M1.sc;
    var asset = m1Asset();
    var ratio = asset / M1.cashIn;
    var myRet = (ratio - 1) * 100;
    var lastTurn = sc.turns[sc.turns.length - 1];
    var holdPrice = lastTurn.value / sc.startValue;
    var holdAsset = M1.base * holdPrice;
    var holdRet = (holdPrice - 1) * 100;

    var grade;
    if (M1.forced) {
      grade = { badge: 'F', emoji: '💀', title: '멘탈 붕괴', sub: '버티지 못하고 시장에 끌려갔어요' };
    } else if (ratio >= 0.97) {
      grade = { badge: 'S', emoji: '🧊', title: '생존왕', sub: '폭락 속에서 자산을 거의 지켜냈어요' };
    } else if (ratio >= 0.88) {
      grade = { badge: 'A', emoji: '🛡️', title: '냉정한 생존자', sub: '흔들려도 결정은 흔들리지 않았어요' };
    } else if (ratio >= 0.75) {
      grade = { badge: 'B', emoji: '🌱', title: '흔들린 생존자', sub: '살아남았지만 마음은 좀 다쳤죠' };
    } else if (ratio >= 0.6) {
      grade = { badge: 'C', emoji: '😮‍💨', title: '아슬아슬 생존', sub: '겨우 버텼어요. 다음엔 다를 거예요' };
    } else {
      grade = { badge: 'D', emoji: '🚪', title: '퇴장', sub: '이번 시대는 손이 먼저 움직였어요' };
    }

    var cn = M1.counts;
    var choiceTxt = '버티기 ' + cn.hold + ' · 물타기 ' + cn.add + ' · 손절 ' + cn.cut +
      (M1.forced ? ' · 강제 매도 1' : '');

    var html =
      '<div class="grade-card">' +
      '<span class="grade-badge">등급 ' + grade.badge + '</span>' +
      '<div class="grade-emoji">' + grade.emoji + '</div>' +
      '<div class="grade-title">' + grade.title + '</div>' +
      '<div class="grade-sub">' + grade.sub + '</div>' +
      '<div class="grade-when">' + sc.startLabel.split(' · ')[0] + ' → ' + lastTurn.date + ' · ' + sc.turns.length + '개 뉴스</div>' +
      '<div class="grade-asset ' + (myRet >= 0 ? 'up' : 'down') + '">' + won(asset) + '</div>' +
      '<div class="grade-asset-lbl">최종 자산 · ' + signed(myRet) + '%</div>' +
      '</div>' +

      '<div class="card">' +
      '<div class="kv-list">' +
      '<div class="kv"><span>총 투입 원금</span><b>' + won(M1.cashIn) + '</b></div>' +
      '<div class="kv"><span>손익</span><b style="color:' + (asset - M1.cashIn >= 0 ? '#F04452' : '#3182F6') + '">' +
      (asset - M1.cashIn >= 0 ? '+' : '') + won(asset - M1.cashIn) + '</b></div>' +
      '<div class="kv"><span>남은 멘탈</span><b>' + M1.mental + ' / 100</b></div>' +
      '<div class="kv"><span>나의 선택</span><b>' + choiceTxt + '</b></div>' +
      '<div class="kv"><span>물타기 없이 버텼다면</span><b>' + won(holdAsset) + ' (' + signed(holdRet) + '%)</b></div>' +
      '</div></div>' +

      '<div class="epilogue">' +
      '<div class="e-lbl">그 후 실제로는…</div>' +
      '<div class="e-title">' + sc.epilogue.title + '</div>' +
      '<p>' + sc.epilogue.text + '</p>' +
      '</div>' +

      '<button class="btn btn-primary" data-act="retry" type="button">같은 시대로 다시 도전</button>' +
      '<button class="btn btn-secondary" data-act="share" type="button">결과 카드 만들기</button>' +
      '<button class="btn btn-ghost" data-act="menu" type="button">다른 시나리오 고르기</button>';

    $('#m1-play').hidden = true;
    var r = $('#m1-result');
    r.hidden = false;
    r.innerHTML = html;
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  function m1Share() {
    var asset = m1Asset();
    var ret = (asset / M1.cashIn - 1) * 100;
    openModal(
      '<div class="share-card dark">' +
      '<div class="s-top">🌴 은퇴할께요 · 실험실 · 폭락장 생존</div>' +
      '<div class="s-title">' + M1.sc.emoji + ' ' + M1.sc.name + '</div>' +
      '<div class="s-big">' + won(asset) + '</div>' +
      '<div class="s-sub">최종 자산 · ' + signed(ret) + '% · 원금 ' + won(M1.cashIn) + '</div>' +
      '</div>' +
      '<button class="btn btn-primary" id="share-do" type="button">공유 카드 만들기</button>' +
      '<button class="btn btn-ghost" data-close="1" type="button">닫기</button>' +
      '<div class="hint">친구에게 보내면 같은 시대로 초대됩니다</div>'
    );
    trackEvent('share_click', { screen: 'crash', action: 'open' });
    $('#share-do').addEventListener('click', function () {
      trackEvent('share_click', { screen: 'crash', action: 'create' });
      closeModal();
      toast('공유 카드를 만들었어요 · 링크 공유는 출시 버전에서 열려요');
    });
  }

  $('#m1-play').addEventListener('click', function (e) {
    var b = e.target.closest('[data-act="back"]');
    if (!b) return;
    $('#m1-play').hidden = true;
    $('#m1-result').hidden = true;
    $('#m1-setup').hidden = false;
    $('#m1-feedback').innerHTML = '';
    M1.locked = true;
    window.scrollTo({ top: 0, behavior: 'auto' });
  });
  $('#m1-scenarios').addEventListener('click', function (e) {
    var b = e.target.closest('[data-scenario]');
    if (b) m1Reset(b.dataset.scenario);
  });
  $('#m1-choices').addEventListener('click', function (e) {
    var b = e.target.closest('[data-act]');
    if (!b || b.disabled || M1.locked) return;
    m1Choose(b.dataset.act);
  });
  $('#m1-feedback').addEventListener('click', function (e) {
    if (e.target.closest('[data-next]')) m1Next();
    else if (e.target.closest('[data-ad]')) m1OpenAd();
  });
  $('#m1-result').addEventListener('click', function (e) {
    var b = e.target.closest('[data-act]');
    if (!b) return;
    var a = b.dataset.act;
    if (a === 'retry') m1Reset(M1.sc.id);
    else if (a === 'share') m1Share();
    else if (a === 'menu') {
      $('#m1-result').hidden = true;
      $('#m1-play').hidden = true;
      $('#m1-setup').hidden = false;
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  });

  /* =========================================================
     모드 2 · 소비 vs 주식
     ========================================================= */
  var SPEND_ITEMS = [
    {
      id: 'coffee', emoji: '☕', name: '스타벅스 매일 1잔', short: '커피값', unit: '하루 6,000원 × 20일',
      monthly: 120000, ticker: 'SBUX', sname: '스타벅스',
      // 연말 종가(2016~2025) + 2026.12.08 현재가 · Google Finance
      series: { 2016: 55.52, 2017: 57.43, 2018: 64.40, 2019: 87.92, 2020: 106.98, 2021: 116.97, 2022: 99.20, 2023: 96.01, 2024: 91.25, 2025: 84.21, 2026: 109.24 },
      win: '커피 대신 주식을 샀다면, 지금쯤 카페에서 계산을 걱정 없이 하셨겠네요.',
      lose: '커피값도, 주식도 사라졌습니다. 그래도 카페인은 남았죠.'
    },
    {
      id: 'iphone', emoji: '📱', name: '아이폰 신형 구매', short: '아이폰값', unit: '월 6.5만원 (2년마다 교체)',
      monthly: 65000, ticker: 'AAPL', sname: '애플',
      series: { 2016: 28.96, 2017: 42.31, 2018: 39.44, 2019: 73.41, 2020: 132.69, 2021: 177.57, 2022: 129.93, 2023: 192.53, 2024: 250.42, 2025: 271.86, 2026: 349.46 },
      win: '그때 아이폰 대신 애플 주식을 샀다면, 신형 아이폰을 한 대 더 살 수 있었습니다.',
      lose: '폰은 새것이었고, 주식은 중고가 됐습니다.'
    },
    {
      id: 'ott', emoji: '🍿', name: 'OTT 구독', short: 'OTT 구독료', unit: '월 17,000원',
      monthly: 17000, ticker: 'NFLX', sname: '넷플릭스',
      // 넷플릭스는 2025년 11월 액면분할(10:1) 반영된 조정 주가
      series: { 2016: 12.38, 2017: 19.20, 2018: 26.77, 2019: 32.36, 2020: 54.07, 2021: 60.24, 2022: 29.49, 2023: 48.69, 2024: 89.13, 2025: 93.76, 2026: 58.98 },
      win: '넷플릭스만 본 게 아니라, 넷플릭스의 주주가 될 수도 있었습니다.',
      lose: '정주행은 했지만 주주는 못 됐습니다. 시즌 2를 기다려 보죠.'
    },
    {
      id: 'chicken', emoji: '🍗', name: '치킨 · 배달', short: '치킨값', unit: '주 1회 25,000원',
      monthly: 100000, ticker: 'KO', sname: '코카콜라',
      series: { 2016: 41.46, 2017: 45.88, 2018: 47.35, 2019: 55.35, 2020: 54.84, 2021: 59.21, 2022: 63.61, 2023: 58.93, 2024: 62.26, 2025: 69.91, 2026: 96.34 },
      win: '치킨에 콜라를 곁들였다면, 콜라 주식이 치킨값을 벌어줬을 겁니다.',
      lose: '치킨은 맛있었고, 주식은 아니었습니다. 후회는 없네요.'
    }
  ];

  var M2 = { item: 'coffee', years: 3 };

  function accumulate(monthly, months, monthlyRate) {
    var value = 0;
    for (var i = 0; i < months; i++) {
      value += monthly * Math.pow(1 + monthlyRate, months - i);
    }
    return { value: value, invested: monthly * months };
  }

  function m2RenderItems() {
    $('#m2-items').innerHTML = SPEND_ITEMS.map(function (it) {
      return '<button class="chip' + (it.id === M2.item ? ' is-active' : '') + '" type="button" data-item="' + it.id + '">' +
        '<span class="chip-emoji">' + it.emoji + '</span>' +
        '<span class="chip-name">' + it.name + '</span>' +
        '<span class="chip-unit">' + it.unit + '</span>' +
        '</button>';
    }).join('');
  }

  function m2Banner(item) {
    var startY = DATA.baseYear - M2.years;
    $('#m2-span').textContent = startY + '.12 → ' + DATA.baseYear + '.12';
    $('#m2-head').innerHTML = '<b>' + M2.years + '년 전</b>부터 ' + item.short + ' 대신 ' + item.sname + ' 주식을 샀다면';
    $('#m2-start-lbl').textContent = startY + '.12';
    $('#m2-count').textContent = (M2.years * 12) + '회 납입';
    $('#m2-end-lbl').textContent = DATA.asOf + ' 실측';
  }

  function m2Render() {
    var item = SPEND_ITEMS.filter(function (i) { return i.id === M2.item; })[0];
    var years = M2.years;
    var startY = DATA.baseYear - years;
    var start = item.series[startY];
    var end = item.series[DATA.baseYear];
    var months = years * 12;
    var rate = Math.pow(end / start, 1 / months) - 1;
    var acc = accumulate(item.monthly, months, rate);
    var ret = (acc.value / acc.invested - 1) * 100;
    var dep = accumulate(item.monthly, months, 0.03 / 12);
    var diffDep = acc.value - dep.value;
    var cls = ret >= 0 ? 'up' : 'down';
    var line = ret >= 0 ? item.win : item.lose;

    m2Banner(item);

    $('#m2-result').innerHTML =
      '<div class="result-card">' +
      '<div class="result-eyebrow">' + startY + '.12 → ' + DATA.baseYear + '.12 · ' + months + '회 납입</div>' +
      '<div class="result-item"><span>' + item.emoji + '</span><b>' + item.name + '</b><em>' + item.sname + ' (' + item.ticker + ')</em></div>' +
      '<div class="result-hero">지금 내 손에</div>' +
      '<div class="result-big ' + cls + '">' + won(acc.value) + '</div>' +
      '<span class="result-ret ' + cls + '">' + signed(ret) + '%</span>' +
      '<div class="result-grid">' +
      '<div><span>쓴 돈 (납입)</span><b>' + won(acc.invested) + '</b></div>' +
      '<div><span>평가액</span><b>' + won(acc.value) + '</b></div>' +
      '<div><span>' + (acc.value - acc.invested >= 0 ? '번 돈' : '잃은 돈') + '</span><b>' +
      (acc.value - acc.invested >= 0 ? '+' : '') + won(acc.value - acc.invested) + '</b></div>' +
      '<div><span>예적금(연 3%)이면</span><b>' + won(dep.value) + '</b></div>' +
      '</div>' +
      '<div class="result-line"><span class="lbl">한 줄 평</span>' + line +
      '<div style="margin-top:6px;font-size:12px;color:#8B95A1">주가 ' + num(start) + ' → ' + num(end) +
      ' · 예적금 대비 ' + (diffDep >= 0 ? '+' : '') + won(diffDep) + '</div></div>' +
      '<div class="result-basis">' + basisLine(years) + '</div>' +
      '<button class="btn btn-primary" data-share="1" type="button">결과 카드 만들기</button>' +
      '</div>';
    m2RenderBasis(years);
  }

  function m2RenderBasis(years) {
    var el = $('#m2-basis');
    if (!el) return;
    el.innerHTML = '<b>데이터</b> ' + (DATA.baseYear - years) + '.12 ~ ' + DATA.baseYear + '.12 연말 종가 + ' +
      DATA.asOf + ' 현재가 · ' + DATA.source;
  }

  $('#m2-items').addEventListener('click', function (e) {
    var b = e.target.closest('[data-item]');
    if (!b) return;
    M2.item = b.dataset.item;
    m2RenderItems();
    m2Render();
    trackEvent('lab_spend_run', { screen: 'spend', kind: M2.item, years: M2.years });
  });

  $('#m2-years').addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) return;
    M2.years = Number(b.dataset.years);
    $$('#m2-years button').forEach(function (x) { x.classList.toggle('is-active', x === b); });
    m2Render();
    trackEvent('lab_spend_run', { screen: 'spend', kind: M2.item, years: M2.years });
  });

  $('#m2-result').addEventListener('click', function (e) {
    if (!e.target.closest('[data-share]')) return;
    var item = SPEND_ITEMS.filter(function (i) { return i.id === M2.item; })[0];
    var start = item.series[DATA.baseYear - M2.years];
    var end = item.series[DATA.baseYear];
    var rate = Math.pow(end / start, 1 / (M2.years * 12)) - 1;
    var acc = accumulate(item.monthly, M2.years * 12, rate);
    var ret = (acc.value / acc.invested - 1) * 100;
    openModal(
      '<div class="share-card">' +
      '<div class="s-top">🌴 은퇴할께요 · 실험실 · 소비 vs 주식</div>' +
      '<div class="s-title">' + item.emoji + ' ' + item.name + ' → ' + item.sname + '</div>' +
      '<div class="s-big">' + won(acc.value) + '</div>' +
      '<div class="s-sub">' + M2.years + '년 · ' + signed(ret) + '% · 납입 ' + won(acc.invested) + '</div>' +
      '<div class="s-sub" style="margin-top:2px">' + basisLine(M2.years) + '</div>' +
      '</div>' +
      '<button class="btn btn-primary" id="share-do" type="button">공유 카드 만들기</button>' +
      '<button class="btn btn-ghost" data-close="1" type="button">닫기</button>' +
      '<div class="hint">친구에게 보내면 같은 계산을 해볼 수 있어요</div>'
    );
    trackEvent('share_click', { screen: 'spend', action: 'open' });
    $('#share-do').addEventListener('click', function () {
      trackEvent('share_click', { screen: 'spend', action: 'create' });
      closeModal();
      toast('공유 카드를 만들었어요 · 링크 공유는 출시 버전에서 열려요');
    });
  });

  /* =========================================================
     모드 3 · 월급 적립식
     ========================================================= */
  var ASSETS = [
    { key: 'dep', name: '예적금', color: '#8B95A1', dep: true },
    {
      key: 'spx', name: 'S&P 500', color: '#3182F6', div: 0.015,
      series: { 2016: 2238.83, 2017: 2673.61, 2018: 2506.85, 2019: 3221.29, 2020: 3756.07, 2021: 4766.18, 2022: 3839.50, 2023: 4769.83, 2024: 5881.63, 2025: 6845.50, 2026: 7222.54 }
    },
    {
      key: 'ndx', name: '나스닥 100', color: '#7C5CFF', div: 0.005,
      series: { 2016: 4863.62, 2017: 6396.42, 2018: 6329.96, 2019: 8733.07, 2020: 12888.28, 2021: 16320.08, 2022: 10939.76, 2023: 16825.93, 2024: 21012.17, 2025: 25249.85, 2026: 26454.18 }
    },
    {
      key: 'sec', name: '삼성전자', color: '#00C2A8', div: 0.02,
      // 액면분할(2018, 50:1) 조정 주가
      series: { 2016: 36040, 2017: 50960, 2018: 38700, 2019: 55800, 2020: 81000, 2021: 78300, 2022: 55300, 2023: 78500, 2024: 53200, 2025: 119900, 2026: 184100 }
    }
  ];

  var M3 = { amount: 500000, years: 10, baseOptions: [300000, 500000, 1000000], options: [300000, 500000, 1000000] };

  function m3RenderAmounts() {
    $('#m3-amount').innerHTML = M3.options.map(function (a) {
      return '<button type="button" data-amount="' + a + '"' + (a === M3.amount ? ' class="is-active"' : '') + '>' +
        won(a) + '</button>';
    }).join('');
  }

  function m3RenderYears() {
    $$('#m3-years button').forEach(function (b) {
      b.classList.toggle('is-active', Number(b.dataset.years) === M3.years);
    });
  }

  function m3Calc(a, amount, years) {
    var months = years * 12;
    if (a.dep) {
      var d = accumulate(amount, months, 0.03 / 12);
      return { value: d.value, invested: d.invested, ret: (d.value / d.invested - 1) * 100, note: '연 3.0% 월 복리' };
    }
    var start = a.series[DATA.baseYear - years];
    var end = a.series[DATA.baseYear];
    var base = Math.pow(end / start, 1 / months) - 1;
    var rate = (1 + base) * Math.pow(1 + a.div, 1 / 12) - 1;
    var acc = accumulate(amount, months, rate);
    return {
      value: acc.value,
      invested: acc.invested,
      ret: (acc.value / acc.invested - 1) * 100,
      note: '주가 ' + num(start) + ' → ' + num(end) + ' (' + periodLabel(years) + ') · 배당 재투자 가정'
    };
  }

  function m3Banner() {
    var startY = DATA.baseYear - M3.years;
    $('#m3-span').textContent = startY + '.12 → ' + DATA.baseYear + '.12';
    $('#m3-head').innerHTML = '<b>' + M3.years + '년 전</b>으로 돌아가 매달 ' + won(M3.amount) + '씩 모았다면?';
    $('#m3-start-lbl').textContent = startY + '.12';
    $('#m3-count').textContent = (M3.years * 12) + '회 납입';
    $('#m3-end-lbl').textContent = DATA.asOf + ' 실측';
  }

  function m3RenderBasis(years) {
    var el = $('#m3-basis');
    if (!el) return;
    el.innerHTML = '<b>데이터</b> ' + (DATA.baseYear - years) + '.12 ~ ' + DATA.baseYear + '.12 연말 종가 + ' +
      DATA.asOf + ' 현재가 · ' + DATA.source;
  }

  /* 선택한 기간의 S&P 500 흐름 미니 차트 */
  function m3Spark() {
    var svg = $('#m3-spark');
    if (!svg) return;
    var series = ASSETS[1].series;
    var startY = DATA.baseYear - M3.years;
    var pts = [];
    for (var y = startY; y <= DATA.baseYear; y++) {
      if (series[y] != null) pts.push(series[y]);
    }
    var W = 300, H = 44, P = 4;
    var mn = Math.min.apply(null, pts);
    var mx = Math.max.apply(null, pts);
    var span = (mx - mn) || 1;
    var d = '';
    pts.forEach(function (v, i) {
      var x = P + (W - 2 * P) * (i / Math.max(1, pts.length - 1));
      var yy = H - P - (H - 2 * P) * ((v - mn) / span);
      d += (i === 0 ? 'M' : 'L') + x.toFixed(1) + ',' + yy.toFixed(1) + ' ';
    });
    var up = pts[pts.length - 1] >= pts[0];
    var color = up ? '#FF7A85' : '#6FA8FF';
    var lastX = W - P;
    var lastY = H - P - (H - 2 * P) * ((pts[pts.length - 1] - mn) / span);
    svg.innerHTML =
      '<defs><linearGradient id="spg" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="' + color + '" stop-opacity="0.32"/>' +
      '<stop offset="100%" stop-color="' + color + '" stop-opacity="0"/>' +
      '</linearGradient></defs>' +
      '<path d="' + d + 'L' + lastX.toFixed(1) + ',' + H + ' L' + P + ',' + H + ' Z" fill="url(#spg)"/>' +
      '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' +
      '<circle cx="' + lastX.toFixed(1) + '" cy="' + lastY.toFixed(1) + '" r="3" fill="#fff" stroke="' + color + '" stroke-width="2"/>';
    var move = (pts[pts.length - 1] / pts[0] - 1) * 100;
    var mv = $('#m3-spark-move');
    mv.textContent = signed(move) + '%';
    mv.style.color = up ? '#FF9AA2' : '#8FC0FF';
  }

  function m3Render() {
    var rows = ASSETS.map(function (a) {
      var r = m3Calc(a, M3.amount, M3.years);
      r.name = a.name;
      r.color = a.color;
      return r;
    });
    var best = rows.reduce(function (p, c) { return c.value > p.value ? c : p; }, rows[0]);
    var maxV = Math.max.apply(null, rows.map(function (r) { return r.value; }));

    var bars = rows.map(function (r) {
      var w = clamp((r.value / maxV) * 100, 4, 100);
      var cls = r.ret >= 0 ? 'color:#F04452' : 'color:#3182F6';
      return '<div class="bar-row">' +
        '<div class="bar-head">' +
        '<span class="bar-name"><i class="bar-dot" style="background:' + r.color + '"></i>' + r.name + '</span>' +
        '<span class="bar-val">' + won(r.value) + '</span>' +
        '</div>' +
        '<div class="bar-track"><div class="bar-fill" style="width:' + w + '%;background:' + r.color + '"></div></div>' +
        '<div class="bar-sub"><span style="' + cls + ';font-weight:800">' + signed(r.ret) + '%</span> · ' + r.note + '</div>' +
        '</div>';
    }).join('');

    var table = rows.map(function (r) {
      var cls = r.ret >= 0 ? 'pos' : 'neg';
      return '<tr><td>' + r.name + '</td><td>' + won(r.invested) + '</td><td>' + won(r.value) +
        '</td><td class="' + cls + '">' + signed(r.ret) + '%</td></tr>';
    }).join('');

    var startY = DATA.baseYear - M3.years;
    m3Banner();
    m3Spark();
    m3RenderBasis(M3.years);

    $('#m3-result').innerHTML =
      '<div class="card result-card" style="padding:20px 18px">' +
      '<div class="result-eyebrow">' + startY + '.12 → ' + DATA.baseYear + '.12 · ' + (M3.years * 12) + '회 납입</div>' +
      '<div class="result-hero">매달 ' + won(M3.amount) + '씩 모아 지금 내 손에</div>' +
      '<div class="result-big">' + won(best.value) + '</div>' +
      '<div class="best-line">가장 많이 늘어난 선택 · ' +
      best.name + ' <span style="color:' + (best.ret >= 0 ? '#F04452' : '#3182F6') + '">' + signed(best.ret) + '%</span></div>' +
      '<div class="result-basis">' + basisLine(M3.years) + '</div>' +
      '</div>' +
      '<div class="card"><div class="bars">' + bars + '</div></div>' +
      '<div class="card" style="padding:8px 16px 12px">' +
      '<table class="cmp"><thead><tr><th>상품</th><th>납입 원금</th><th>평가액</th><th>수익률</th></tr></thead>' +
      '<tbody>' + table + '</tbody></table></div>';
  }

  $('#m3-amount').addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) return;
    M3.amount = Number(b.dataset.amount);
    $$('#m3-amount button').forEach(function (x) { x.classList.toggle('is-active', x === b); });
    m3Render();
    trackEvent('lab_dca_run', { screen: 'dca', years: M3.years });
  });

  $('#m3-years').addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) return;
    M3.years = Number(b.dataset.years);
    m3RenderYears();
    m3Render();
    trackEvent('lab_dca_run', { screen: 'dca', years: M3.years });
  });

  /* =========================================================
     탭 2 · 🧩 ETF 조합 (배당 10 + 성장 10 = 20종)
     - 배당률·주가 성장률: 2026-12 기준 최근 분배율·과거 평균을 단순화한 가정값
     - 배당+성장 합산 = yieldPct + growthPct (배당 제외 순수 가격 성장 기준)
     - 월 단위 계산: 그달 자산 × 월 배당률 → 배당, 자산 × 월 주가 성장률 + 매달 납입
       (배당금 다시 넣기 ON이면 배당을 자산에 다시 더한다)
     ========================================================= */
  var ETF_CATALOG = [
    /* [배당 중심 10종] */
    { id: 'schd', ticker: 'SCHD', name: '미국 배당주 대표', group: 'dividend', market: 'US', pensionOk: false,
      category: '배당성장', yieldPct: 3.1, growthPct: 8.5, payout: '분기배당', risk: '보통',
      desc: '미국에서 배당을 꾸준히 주는 우량 기업 100곳에 나눠 담아요.' },
    { id: 'tdj', ticker: 'TIGER 미국배당다우존스', name: '한국판 SCHD', group: 'dividend', market: 'KR', pensionOk: true,
      category: '배당성장', yieldPct: 2.9, growthPct: 8.5, payout: '월배당', risk: '보통',
      desc: '한국에서 살 수 있는 미국 배당주 ETF예요. 매달 배당을 줘요.' },
    { id: 'jepi', ticker: 'JEPI', name: 'S&P500 월배당 커버드콜', group: 'dividend', market: 'US', pensionOk: false,
      category: '월배당 커버드콜', yieldPct: 7.8, growthPct: 1.8, payout: '월배당', risk: '보통',
      desc: 'S&P500에 투자하면서 옵션으로 매달 배당을 늘려요.' },
    { id: 'jepq', ticker: 'JEPQ', name: '나스닥100 월배당 커버드콜', group: 'dividend', market: 'US', pensionOk: false,
      category: '월배당 커버드콜', yieldPct: 12.5, growthPct: 2.5, payout: '월배당', risk: '높음',
      desc: '나스닥100에 옵션을 더해 배당을 크게 높인 ETF예요.' },
    { id: 'kcc', ticker: 'KODEX 미국배당커버드콜액티브', name: '한국판 DIVO', group: 'dividend', market: 'KR', pensionOk: true,
      category: '월배당 커버드콜', yieldPct: 10.2, growthPct: 3.0, payout: '월배당', risk: '보통',
      desc: '미국 배당주와 옵션을 섞어 매달 배당을 주는 국내 ETF예요.' },
    { id: 'tcbc', ticker: 'TIGER 미국배당다우존스타겟커버드콜2호', name: '배당주+옵션 월배당', group: 'dividend', market: 'KR', pensionOk: true,
      category: '월배당 커버드콜', yieldPct: 10.3, growthPct: 2.5, payout: '월배당', risk: '보통',
      desc: '배당주에 옵션을 더해 매달 10% 안팎 배당을 노려요.' },
    { id: 'vym', ticker: 'VYM', name: '미국 고배당 대형주', group: 'dividend', market: 'US', pensionOk: false,
      category: '고배당', yieldPct: 2.3, growthPct: 8.0, payout: '분기배당', risk: '보통',
      desc: '미국에서 배당을 많이 주는 큰 회사에 고루 투자해요.' },
    { id: 'vig', ticker: 'VIG', name: '미국 배당성장주', group: 'dividend', market: 'US', pensionOk: false,
      category: '배당성장', yieldPct: 1.5, growthPct: 9.5, payout: '분기배당', risk: '낮음',
      desc: '10년 넘게 배당을 늘려 온 회사만 모았어요.' },
    { id: 'o', ticker: 'O', name: '리얼티인컴 (부동산)', group: 'dividend', market: 'US', pensionOk: false,
      category: '고배당 리츠', yieldPct: 5.5, growthPct: 2.0, payout: '월배당', risk: '보통',
      desc: '미국 부동산에 투자하고 매달 임대료를 배당으로 줘요.' },
    { id: 'plusdiv', ticker: 'PLUS 고배당주', name: '국내 대표 고배당', group: 'dividend', market: 'KR', pensionOk: true,
      category: '고배당', yieldPct: 5.2, growthPct: 4.0, payout: '월배당', risk: '보통',
      desc: '국내 고배당 기업에 투자하는 ETF예요.' },

    /* [성장 · 안정 중심 10종] */
    { id: 'voo', ticker: 'VOO', name: '미국 S&P500 대표', group: 'growth', market: 'US', pensionOk: false,
      category: '미국 대표지수', yieldPct: 1.1, growthPct: 11.0, payout: '분기배당', risk: '보통',
      desc: '미국 S&P500 지수를 그대로 따라가요. 가장 기본이에요.' },
    { id: 'tspx', ticker: 'TIGER 미국S&P500', name: '국내 상장 S&P500', group: 'growth', market: 'KR', pensionOk: true,
      category: '미국 대표지수', yieldPct: 1.1, growthPct: 11.0, payout: '분기배당', risk: '보통',
      desc: '한국에서 사는 미국 S&P500 ETF예요.' },
    { id: 'qqqm', ticker: 'QQQM', name: '나스닥100 저보수', group: 'growth', market: 'US', pensionOk: false,
      category: '성장·기술', yieldPct: 0.5, growthPct: 14.0, payout: '분기배당', risk: '높음',
      desc: '미국 나스닥100을 저렴한 보수로 따라가요.' },
    { id: 'tndx', ticker: 'TIGER 미국나스닥100', name: '국내 상장 나스닥100', group: 'growth', market: 'KR', pensionOk: true,
      category: '성장·기술', yieldPct: 0.5, growthPct: 14.0, payout: '분기배당', risk: '높음',
      desc: '한국에서 사는 나스닥100 ETF예요.' },
    { id: 'vt', ticker: 'VT', name: '전 세계 주식', group: 'growth', market: 'US', pensionOk: false,
      category: '전세계 분산', yieldPct: 1.8, growthPct: 7.5, payout: '분기배당', risk: '보통',
      desc: '전 세계 주식에 한 번에 나눠 투자해요.' },
    { id: 'schg', ticker: 'SCHG', name: '미국 대형 성장주', group: 'growth', market: 'US', pensionOk: false,
      category: '성장·기술', yieldPct: 0.4, growthPct: 13.5, payout: '분기배당', risk: '높음',
      desc: '미국 대형 성장 기업에 집중해요.' },
    { id: 'smh', ticker: 'SMH', name: '글로벌 반도체', group: 'growth', market: 'US', pensionOk: false,
      category: '성장·기술', yieldPct: 0.5, growthPct: 16.0, payout: '분기배당', risk: '높음',
      desc: '반도체 기업에 집중하는 ETF예요. 오르내림이 커요.' },
    { id: 'ttech', ticker: 'TIGER 미국테크TOP10 INDXX', name: '미국 빅테크 10', group: 'growth', market: 'KR', pensionOk: true,
      category: '성장·기술', yieldPct: 0.3, growthPct: 15.0, payout: '분기배당', risk: '높음',
      desc: '미국 빅테크 10곳을 담았어요.' },
    { id: 'k200', ticker: 'KODEX 200', name: '한국 코스피200', group: 'growth', market: 'KR', pensionOk: true,
      category: '한국 대표지수', yieldPct: 1.9, growthPct: 5.0, payout: '분기배당', risk: '보통',
      desc: '한국 코스피200 대표 지수예요.' },
    { id: 'tlt', ticker: 'TLT', name: '미국 장기 국채', group: 'growth', market: 'US', pensionOk: false,
      category: '채권 완충', yieldPct: 4.3, growthPct: 1.0, payout: '월배당', risk: '낮음',
      desc: '미국 장기 국채에 투자해 주식이 흔들릴 때 완충해요.' }
  ];

  /* ---------------- ETF 기준 데이터 (정적 JSON + 내장 폴백) ----------------
     · 화면은 위 ETF_CATALOG(내장 기본값)만으로 즉시 그린다 — 네트워크를 기다리지 않는다.
     · GitHub Pages의 data/etf.json을 4초 안에 받아 스키마·범위를 검사하고,
       통과한 값만 카탈로그에 덮어써 기준일·수치를 조용히 갱신한다.
     · 실패·타임아웃·비정상 JSON이면 내장 기본값 그대로 동작한다.
     · eval·new Function 같은 동적 코드 실행은 쓰지 않는다 (JSON.parse만 사용).
     ========================================================= */
  var ETF_DATA_URL = 'https://freewill93.github.io/invest-timemachine/data/etf.json';
  var ETF_DATA_SCHEMA = 'retire-fit.etf/1';
  var ETF_DATA_TIMEOUT = 4000;
  var ETF_DATA_MIN_ROWS = 8;   /* 절반 가까이 유효해야 신뢰하고 반영한다 */
  var ETF_DATA = {
    state: 'fallback',          /* fallback | loading | remote | invalid | timeout */
    basisDate: '2026-12',       /* 내장 기본값이 만들어진 기준 */
    source: '앱 내장 기본값',
    applied: 0
  };

  var ETF_PRESETS = [
    { id: 'cash', emoji: '💰', name: '월배당 현금흐름', desc: '매달 배당이 들어오는 3종',
      mix: [['tdj', 40], ['kcc', 40], ['plusdiv', 20]] },
    { id: 'half', emoji: '⚖️', name: '배당+성장 반반', desc: '배당과 성장을 절반씩',
      mix: [['schd', 40], ['voo', 40], ['jepi', 20]] },
    { id: 'fast', emoji: '🚀', name: '은퇴까지 고속성장', desc: '지수·성장 중심 3종',
      mix: [['tspx', 50], ['tndx', 30], ['tdj', 20]] }
  ];

  var ETF = {
    asset: 5000 * MAN, monthly: 100 * MAN,
    yearsMode: '10', retireYears: PENSION_AGE - AGE_RANGE.def,
    reinvest: true, filter: 'all', sort: 'default',
    sel: [], target: 0, fromFree: false
  };

  function etfById(id) {
    for (var i = 0; i < ETF_CATALOG.length; i++) if (ETF_CATALOG[i].id === id) return ETF_CATALOG[i];
    return null;
  }
  function etfSelList() {
    return ETF.sel.map(function (s) { return { e: etfById(s.id), w: s.w }; })
      .filter(function (x) { return !!x.e; });
  }
  function etfWeights() {
    var list = etfSelList();
    if (!list.length) return [];
    var sum = 0;
    list.forEach(function (x) { sum += x.w; });
    if (sum <= 0) {
      var eq = 100 / list.length;
      return list.map(function (x) { return { e: x.e, w: eq, pct: eq }; });
    }
    return list.map(function (x) { return { e: x.e, w: x.w, pct: (x.w / sum) * 100 }; });
  }
  function etfMix() {
    var list = etfWeights();
    var y = 0, g = 0;
    list.forEach(function (x) { y += x.e.yieldPct * x.pct / 100; g += x.e.growthPct * x.pct / 100; });
    return { y: y, g: g, n: list.length, list: list };
  }
  function etfYears() {
    if (ETF.yearsMode === 'retire') return clamp(Math.round(ETF.retireYears), 1, 60);
    return Number(ETF.yearsMode) || 10;
  }

  /* 월 단위 시뮬레이션 → { value, principal, monthlyDiv, paid, rows[] } */
  function etfSim(years, reinvest) {
    var mix = etfMix();
    var months = Math.max(1, Math.round(years * 12));
    var rp = Math.pow(1 + mix.g / 100, 1 / 12) - 1;
    var ym = mix.y / 100 / 12;
    var value = ETF.asset, principal = ETF.asset, paid = 0;
    var rows = [{ year: 0, value: value, principal: principal, div: value * ym, paid: 0 }];
    for (var m = 1; m <= months; m++) {
      var div = value * ym;
      value = value * (1 + rp) + ETF.monthly;
      principal += ETF.monthly;
      if (reinvest) value += div; else paid += div;
      if (m % 12 === 0) {
        rows.push({ year: m / 12, value: value, principal: principal, div: value * ym, paid: paid });
      }
    }
    return {
      years: months / 12, months: months, value: value, principal: principal,
      monthlyDiv: value * ym, paid: paid, rows: rows, mix: mix, reinvest: reinvest
    };
  }
  function etfYearsTxt(sim) {
    return sim.months % 12 === 0 ? (sim.months / 12) + '년' : sim.months + '개월';
  }
  function etfSigned(v) { return (v >= 0 ? '+' : '−') + wonK(Math.abs(v)); }

  function etfSay(sim, yrsTxt) {
    if (ETF.asset <= 0 && ETF.monthly <= 0) {
      return '모아 둔 돈이나 매달 넣는 돈을 넣으면 여기에 예상 금액이 나와요.';
    }
    if (ETF.monthly > 0) {
      return '매달 <b>' + won(ETF.monthly) + '</b>씩 ' + yrsTxt + ' 모으면 약 <b>' + wonK(sim.value) +
        '</b>이 되고, 그때부터 매달 약 <b>' + won(sim.monthlyDiv) + '</b>씩 배당이 들어와요.';
    }
    return '지금 있는 <b>' + wonK(ETF.asset) + '</b>을 ' + yrsTxt + ' 두면 약 <b>' + wonK(sim.value) +
      '</b>이 되고, 그때부터 매달 약 <b>' + won(sim.monthlyDiv) + '</b>씩 배당이 들어와요.';
  }

  /* ---------------- ETF · 화면 ---------------- */
  function renderEtfPlan() {
    var ae = $('#e-asset'), me = $('#e-monthly');
    if (ae && document.activeElement !== ae) ae.value = fMan(ETF.asset / MAN);
    if (me && document.activeElement !== me) me.value = fMan(ETF.monthly / MAN);
    $$('#e-years button').forEach(function (b) {
      b.classList.toggle('is-active', String(b.dataset.years) === String(ETF.yearsMode));
    });
    var y = etfYears();
    $('#e-years-note').textContent = ETF.yearsMode === 'retire'
      ? '은퇴까지 ' + y + '년으로 계산해요'
      : y + '년 동안 모으는 것으로 계산해요';
    var tg = $('#e-drip');
    tg.classList.toggle('is-on', ETF.reinvest);
    tg.setAttribute('aria-checked', ETF.reinvest ? 'true' : 'false');
    $('#e-drip-state').textContent = ETF.reinvest ? '켜짐' : '꺼짐';
    $('#e-drip-desc').textContent = ETF.reinvest
      ? '받은 배당으로 ETF를 더 사서, 다음 배당이 늘어나요.'
      : '받은 배당은 따로 챙기고, 모은 돈은 주가 성장만큼만 늘어나요.';
    $('#e-plan-badge').hidden = !ETF.fromFree;
    $('#etf-link').hidden = !ETF.fromFree;
  }

  function renderEtfPresets() {
    var box = $('#e-presets');
    if (!box) return;
    var cur = etfSelList().map(function (x) { return x.e.id + ':' + x.w; }).sort().join(',');
    box.innerHTML = ETF_PRESETS.map(function (p) {
      var key = p.mix.map(function (m) { return m[0] + ':' + m[1]; }).sort().join(',');
      var on = key === cur;
      return '<button class="preset' + (on ? ' is-on' : '') + '" type="button" data-preset="' + p.id + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="preset-emoji" aria-hidden="true">' + p.emoji + '</span>' +
        '<span class="preset-txt"><b>' + p.name + '</b><span>' + p.desc + '</span></span>' +
        '<span class="preset-go">' + (on ? '적용됨' : '담기') + '</span>' +
        '</button>';
    }).join('') +
      '<button class="preset-reset" type="button" id="e-preset-reset">직접 고르기 초기화</button>';
  }

  function renderEtfSel() {
    var box = $('#e-sel-panel');
    if (!box) return;
    var list = etfSelList();
    var sum = 0;
    list.forEach(function (x) { sum += x.w; });
    sum = Math.round(sum);
    var mix = etfMix();
    if (!list.length) {
      box.innerHTML = '<div class="sel-head"><b>내 조합 (0종목)</b>' +
        '<span class="sel-sum is-off">아직 비어 있어요</span></div>' +
        '<div class="sel-empty"><p>고른 ETF가 없어요</p><span>위 빠른 조합을 누르거나, 아래 20종 중에서 담아 보세요.</span></div>';
      return;
    }
    var head = '<div class="sel-head"><b>내 조합 (' + list.length + '종목)</b>' +
      '<span class="sel-sum ' + (sum === 100 ? 'is-ok' : 'is-off') + '">합계 ' + sum + '%' +
      (sum === 100 ? ' · 딱 맞아요' : ' · 비율대로 계산') + '</span></div>';
    var rows = list.map(function (x) {
      return '<div class="sel-row">' +
        '<div class="sel-row-top">' +
          '<b>' + x.e.ticker + '</b>' +
          '<span class="sel-pct">' + Math.round(x.w) + '%</span>' +
          '<button class="sel-x" type="button" data-remove="' + x.e.id + '" aria-label="' + x.e.name + ' 빼기">✕</button>' +
        '</div>' +
        '<div class="sel-ctrl">' +
          '<button class="sel-step" type="button" data-step="-5" data-id="' + x.e.id + '" aria-label="' + x.e.ticker + ' 비중 5% 줄이기">−</button>' +
          '<div class="sel-track"><i style="width:' + clamp(x.w, 0, 100) + '%"></i></div>' +
          '<button class="sel-step" type="button" data-step="5" data-id="' + x.e.id + '" aria-label="' + x.e.ticker + ' 비중 5% 늘리기">+</button>' +
        '</div>' +
      '</div>';
    }).join('');
    var warn = list.some(function (x) { return x.e.category.indexOf('커버드콜') >= 0; })
      ? '<p class="sel-warn">배당이 높은 대신 주가가 많이 오르기 어렵다는 점도 같이 보세요.</p>' : '';
    box.innerHTML = head +
      '<p class="sel-sub">연 배당 ' + pctText(mix.y) + '% · 연 성장 ' + pctText(mix.g) +
      '% · 배당+성장 합산 ' + pctText(mix.y + mix.g) + '%</p>' +
      rows + warn +
      '<div class="sel-acts">' +
        '<button class="sel-act" type="button" id="e-equal">균등 배분(1/' + list.length + ')</button>' +
        '<button class="sel-act" type="button" id="e-round">100%로 맞추기</button>' +
      '</div>' +
      '<div class="sel-acts"><button class="sel-act primary" type="button" id="e-jump">예측 결과 보기 ↓</button></div>';
  }

  function renderEtfCatalog() {
    var box = $('#e-catalog');
    if (!box) return;
    var list = ETF_CATALOG.filter(function (e) {
      if (ETF.filter === 'dividend') return e.group === 'dividend';
      if (ETF.filter === 'growth') return e.group === 'growth';
      if (ETF.filter === 'pension') return e.pensionOk;
      return true;
    });
    if (ETF.sort === 'yield') list = list.slice().sort(function (a, b) { return b.yieldPct - a.yieldPct; });
    if (ETF.sort === 'growth') list = list.slice().sort(function (a, b) { return b.growthPct - a.growthPct; });
    box.innerHTML = list.map(function (e) {
      var on = ETF.sel.some(function (s) { return s.id === e.id; });
      return '<button class="etf-card' + (on ? ' is-on' : '') + '" type="button" data-etf="' + e.id + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<span class="etf-main">' +
          '<span class="etf-top">' +
            '<span class="etf-ticker">' + e.ticker + '</span>' +
            '<span class="etf-badge grp">' + (e.group === 'dividend' ? '💰 배당' : '🚀 성장') + '</span>' +
            '<span class="etf-badge' + (e.market === 'KR' ? ' kr' : '') + '">' + (e.market === 'KR' ? '국내' : '미국') + '</span>' +
            (e.pensionOk ? '<span class="etf-badge pen">연금·ISA</span>' : '') +
          '</span>' +
          '<span class="etf-name">' + e.name + '</span>' +
          '<span class="etf-cat">' + e.category + ' · ' + e.payout + ' · 위험 ' + e.risk + '</span>' +
          '<span class="etf-desc">' + e.desc + '</span>' +
        '</span>' +
        '<span class="etf-nums">' +
          '<b class="dv">' + pctText(e.yieldPct) + '%<i>연 배당</i></b>' +
          '<b>' + pctText(e.growthPct) + '%<i>연 성장</i></b>' +
        '</span>' +
      '</button>';
    }).join('');
  }

  function renderEtfFilters() {
    var box = $('#e-filters');
    if (!box) return;
    var chips = [
      { id: 'all', l: '전체 20' },
      { id: 'dividend', l: '💰 배당 중심' },
      { id: 'growth', l: '🚀 성장 중심' },
      { id: 'pension', l: '🏦 연금·ISA 가능' }
    ];
    box.innerHTML = chips.map(function (c) {
      return '<button class="ef-chip' + (ETF.filter === c.id ? ' is-active' : '') + '" type="button" data-filter="' + c.id + '">' + c.l + '</button>';
    }).join('');
    $$('#e-sort button').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.sort === ETF.sort);
    });
  }

  function etfChart(sim) {
    var svg = $('#e-chart');
    if (!svg) return;
    var rows = sim.rows;
    var years = sim.years;
    var W = 320, H = 176, padL = 10, padR = 10, top = 18, bot = 26;
    var pw = W - padL - padR, ph = H - top - bot;
    var maxDiv = 1, maxAsset = 1;
    rows.forEach(function (r) { if (r.div > maxDiv) maxDiv = r.div; if (r.value > maxAsset) maxAsset = r.value; });
    var gw = pw / years;
    var bars = '';
    for (var i = 1; i < rows.length; i++) {
      var r = rows[i];
      var cx = padL + (r.year / years) * pw;
      var bw = Math.max(3, Math.min(18, gw * 0.56));
      var h = Math.max(2, ph * (r.div / maxDiv));
      bars += '<rect x="' + (cx - bw / 2).toFixed(1) + '" y="' + (top + ph - h).toFixed(1) +
        '" width="' + bw.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="2" fill="' +
        (i === rows.length - 1 ? '#1B64DA' : '#9FC6FF') + '"/>';
    }
    var d = '';
    rows.forEach(function (r, i) {
      var x = padL + (r.year / years) * pw;
      var y = top + ph - ph * (r.value / maxAsset);
      d += (i === 0 ? 'M' : 'L') + x.toFixed(1) + ',' + y.toFixed(1) + ' ';
    });
    var lbl = '';
    lbl += '<text x="' + padL + '" y="11" font-size="9" font-weight="700" fill="#8B95A1">최대 월 ' + won(maxDiv) + '</text>';
    lbl += '<text x="' + (W - padR) + '" y="11" font-size="9" font-weight="700" fill="#8B95A1" text-anchor="end">자산 최대 ' + wonK(maxAsset) + '</text>';
    lbl += '<text x="' + (padL + pw / years).toFixed(1) + '" y="' + (H - 8) + '" font-size="9" font-weight="700" fill="#AEB6BF" text-anchor="middle">1년</text>';
    if (years >= 6) {
      lbl += '<text x="' + (padL + pw / 2).toFixed(1) + '" y="' + (H - 8) + '" font-size="9" font-weight="700" fill="#AEB6BF" text-anchor="middle">' + Math.round(years / 2) + '년</text>';
    }
    lbl += '<text x="' + (W - padR) + '" y="' + (H - 8) + '" font-size="9" font-weight="700" fill="#AEB6BF" text-anchor="end">' + years + '년</text>';
    svg.innerHTML =
      '<line x1="' + padL + '" y1="' + (top + ph) + '" x2="' + (W - padR) + '" y2="' + (top + ph) + '" stroke="#E5E8EB" stroke-width="1"/>' +
      bars +
      '<path d="' + d + '" fill="none" stroke="#00C2A8" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' +
      lbl;
  }

  function renderEtfResult() {
    var box = $('#e-result');
    if (!box) return;
    if (!ETF.sel.length) {
      box.innerHTML = '<div class="card etf-empty"><b>아직 고른 ETF가 없어요</b>' +
        '<span>빠른 조합을 고르거나 위에서 ETF를 담으면, 여기에 매달 배당이 얼마씩 쌓이는지 나와요.</span></div>';
      return;
    }
    var years = etfYears();
    var sim = etfSim(years, ETF.reinvest);
    var withD = etfSim(years, true);
    var noD = etfSim(years, false);
    var diff = withD.monthlyDiv - noD.monthlyDiv;
    var yrsTxt = etfYearsTxt(sim);
    var mix = sim.mix;
    var dripLine = ETF.reinvest
      ? '배당금을 다시 넣으면 ' + yrsTxt + ' 뒤 매달 받는 배당이 <b>' + won(Math.abs(diff)) + '</b> 더 늘어나요.' +
        (diff < 1000 ? ' 거의 차이가 없어요.' : '')
      : '지금은 배당금을 다시 넣지 않아서, 다시 넣을 때보다 매달 받는 배당이 <b>' + won(Math.abs(diff)) + '</b> 적어요.';
    var targetLine = '';
    if (ETF.target > 0) {
      var cross = null;
      for (var ci = 0; ci < sim.rows.length; ci++) {
        if (sim.rows[ci].value >= ETF.target) { cross = sim.rows[ci].year; break; }
      }
      if (cross === 0) {
        targetLine = '<div class="eh-target">은퇴 설계 목표 <b>' + wonK(ETF.target) + '</b> — 지금 가진 돈만으로 이미 넘어요 🎉</div>';
      } else if (cross !== null) {
        targetLine = '<div class="eh-target">이 조합이면 <b>' + cross + '년차</b>에 은퇴 설계 목표 <b>' + wonK(ETF.target) + '</b>을 넘어요.</div>';
      } else {
        targetLine = '<div class="eh-target">' + yrsTxt + ' 뒤에는 은퇴 설계 목표 <b>' + wonK(ETF.target) +
          '</b>까지 <b>' + wonK(ETF.target - sim.value) + '</b> 남아요.</div>';
      }
    }
    var marks = [1, 3, 5, 10, years].filter(function (v, i, a) {
      return v >= 1 && v <= years && a.indexOf(v) === i;
    }).sort(function (a, b) { return a - b; });
    var ms = marks.map(function (m) {
      var row = null;
      for (var i = 0; i < sim.rows.length; i++) if (sim.rows[i].year === m) row = sim.rows[i];
      if (!row) row = sim.rows[sim.rows.length - 1];
      var gain = row.value - row.principal;
      var sub = '원금 ' + wonK(row.principal) + ' · ' + etfSigned(gain);
      if (!ETF.reinvest) sub += ' · 따로 받은 배당 ' + wonK(row.paid);
      return '<div class="ms">' +
        '<div class="ms-yr">' + m + '년</div>' +
        '<div class="ms-body"><div class="ms-val">' + wonK(row.value) + '</div>' +
        '<div class="ms-sub">' + sub + '</div></div>' +
        '<div class="ms-div"><b>' + won(row.div) + '</b><span>매달 배당(세전)</span></div>' +
      '</div>';
    }).join('');
    var yearsLabel = ETF.yearsMode === 'retire' ? yrsTxt + ' (은퇴까지)' : yrsTxt;
    box.innerHTML =
      '<div class="card etf-hero">' +
        '<div class="eh-lbl">' + etfSelList().length + '종목 · ' + yearsLabel + ' · 배당금 다시 넣기 ' + (ETF.reinvest ? '켜짐' : '꺼짐') + '</div>' +
        '<div class="eh-stats">' +
          '<div class="eh-stat"><b>' + pctText(mix.y) + '%</b><span>연 평균 배당률</span></div>' +
          '<div class="eh-stat"><b>' + pctText(mix.g) + '%</b><span>연 평균 주가 성장률</span></div>' +
          '<div class="eh-stat"><b>' + pctText(mix.y + mix.g) + '%</b><span>배당+성장 합산</span></div>' +
        '</div>' +
        '<p class="eh-say">' + etfSay(sim, yrsTxt) + '</p>' +
        '<div class="eh-drip">' + dripLine + '</div>' +
        targetLine +
      '</div>' +
      '<h3 class="sub-title">시점별로 보면</h3>' +
      '<div class="ms-list">' + ms + '</div>' +
      '<div class="card chart-card" style="margin-top:12px">' +
        '<div class="chart-head"><span class="chart-name">매달 받는 배당금</span><span class="chart-turn">1 ~ ' + years + '년차</span></div>' +
        '<svg id="e-chart" viewBox="0 0 320 176" preserveAspectRatio="none" role="img" aria-label="연차별 월 배당금과 모인 자산"></svg>' +
        '<div class="chart-foot"><span>막대 = 매달 배당금</span><span>선 = 모인 자산</span></div>' +
      '</div>';
    etfChart(sim);
  }

  function etfRefresh() {
    renderEtfPlan();
    renderEtfPresets();
    renderEtfSel();
    renderEtfFilters();
    renderEtfCatalog();
    renderEtfResult();
  }

  /* ---------------- ETF 기준 데이터 · 원격 반영 ---------------- */
  function etfKoDate(iso) {
    var m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(iso || '');
    if (!m) return '';
    return m[1] + '년 ' + Number(m[2]) + '월' + (m[3] ? ' ' + Number(m[3]) + '일' : '');
  }
  function etfShortDate(iso) {
    var m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(iso || '');
    if (!m) return '';
    return m[1] + '.' + m[2] + (m[3] ? '.' + m[3] : '');
  }
  function etfFinite(v, lo, hi) {
    return typeof v === 'number' && isFinite(v) && v >= lo && v <= hi;
  }
  function etfIsoDate(v) {
    if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(v)) return '';
    var y = Number(v.slice(0, 4)), mo = Number(v.slice(5, 7)), d = Number(v.slice(8, 10));
    if (y < 2000 || y > 2100 || mo < 1 || mo > 12 || d < 1 || d > 31) return '';
    return v;
  }

  /* 원격 JSON 검증 → 통과한 종목만 카탈로그에 반영. 반영한 종목 수를 돌려준다. */
  function etfApplyData(raw) {
    if (!raw || typeof raw !== 'object' || Object.prototype.toString.call(raw) === '[object Array]') return 0;
    if (raw.schema !== ETF_DATA_SCHEMA) return 0;
    var basis = etfIsoDate(raw.basisDate);
    if (!basis) return 0;
    if (Object.prototype.toString.call(raw.etfs) !== '[object Array]') return 0;

    var picks = [];
    for (var i = 0; i < raw.etfs.length; i++) {
      var row = raw.etfs[i];
      if (!row || typeof row !== 'object') continue;
      if (typeof row.id !== 'string') continue;
      var e = etfById(row.id);
      if (!e) continue;
      /* 범위를 벗어난 값은 그 종목만 건너뛴다 (나머지는 반영) */
      if (!etfFinite(row.yieldPct, 0, 25)) continue;
      if (!etfFinite(row.growthPct, -15, 30)) continue;
      picks.push({ e: e, row: row });
    }
    if (picks.length < ETF_DATA_MIN_ROWS) return 0;

    for (var k = 0; k < picks.length; k++) {
      var item = picks[k], r = item.row;
      item.e.yieldPct = Math.round(r.yieldPct * 10) / 10;
      item.e.growthPct = Math.round(r.growthPct * 10) / 10;
      if (etfFinite(r.price, 0, 1000000000)) item.e.price = r.price;
      var asOf = etfIsoDate(r.priceAsOf);
      if (asOf) item.e.priceAsOf = asOf;
      if (typeof r.currency === 'string' && r.currency.length > 0 && r.currency.length <= 4) item.e.currency = r.currency;
      if (etfFinite(r.distYieldPct, 0, 100)) item.e.distYieldPct = r.distYieldPct;
      item.e.dataUpdated = true;
    }

    ETF_DATA.state = 'remote';
    ETF_DATA.basisDate = basis;
    ETF_DATA.source = (raw.source && typeof raw.source.name === 'string' && raw.source.name.length <= 40)
      ? raw.source.name : 'Yahoo Finance';
    ETF_DATA.applied = picks.length;
    return picks.length;
  }

  function renderEtfDataNote() {
    var live = ETF_DATA.state === 'remote';
    var basis = $('#e-data-basis');
    var src = $('#e-data-src');
    var disc = $('#e-disc-basis');
    var discSrc = $('#e-disc-src');
    var box = $('#e-data-note');
    if (basis) basis.textContent = '기준 ' + etfShortDate(ETF_DATA.basisDate);
    if (src) src.textContent = live ? ETF_DATA.source + ' 자동 최신화' : '앱 내장 기본값';
    if (disc) {
      disc.textContent = live
        ? etfKoDate(ETF_DATA.basisDate) + ' 기준 최근 12개월 분배율과 장기 가격 흐름을 반영한 값'
        : '2026년 12월 기준 최근 분배율과 과거 평균을 단순화한 가정값';
    }
    if (discSrc) {
      discSrc.textContent = live
        ? '출처: ' + ETF_DATA.source + ' (매주 자동 최신화)'
        : '출처: 앱 내장 기본값';
    }
    if (box) box.classList.toggle('is-live', live);
  }

  /* 원격 JSON을 받아 반영한다. 어떤 실패에도 조용히 내장 기본값을 유지한다. */
  function etfDataSync() {
    renderEtfDataNote();
    if (window.__ETF_REMOTE__ === 'off') return;
    if (typeof window.fetch !== 'function') return;

    var done = false;
    var ctrl = typeof window.AbortController === 'function' ? new window.AbortController() : null;
    var timer = setTimeout(function () {
      if (done) return;
      done = true;
      if (ctrl) { try { ctrl.abort(); } catch (err) {} }
      ETF_DATA.state = 'timeout';
      renderEtfDataNote();
    }, ETF_DATA_TIMEOUT);

    function settle(state) {
      if (done) return;
      done = true;
      clearTimeout(timer);
      ETF_DATA.state = state;
      renderEtfDataNote();
    }

    ETF_DATA.state = 'loading';
    try {
      window.fetch(ETF_DATA_URL, {
        method: 'GET',
        cache: 'no-store',
        credentials: 'omit',
        mode: 'cors',
        headers: { Accept: 'application/json' },
        signal: ctrl ? ctrl.signal : undefined
      }).then(function (res) {
        if (!res || !res.ok) throw new Error('http ' + (res && res.status));
        return res.text();
      }).then(function (text) {
        if (done) return;
        var raw = null;
        try { raw = JSON.parse(text); } catch (err) { raw = null; }
        var applied = raw ? etfApplyData(raw) : 0;
        if (!applied) { settle('invalid'); return; }
        settle('remote');
        etfRefresh();
      }).catch(function () { settle('fallback'); });
    } catch (err) {
      settle('fallback');
    }
  }

  /* QA/검증 훅 — 현재 반영 상태를 읽는다 */
  window.__ETF_DATA__ = {
    info: function () {
      return {
        state: ETF_DATA.state,
        basisDate: ETF_DATA.basisDate,
        source: ETF_DATA.source,
        applied: ETF_DATA.applied,
        url: ETF_DATA_URL
      };
    },
    reload: etfDataSync
  };

  /* ---------------- ETF · 조작 ---------------- */
  function etfBalance() {
    var n = ETF.sel.length;
    if (!n) return;
    var base = Math.floor(100 / n), rem = 100 - base * n;
    ETF.sel.forEach(function (s, i) { s.w = base + (i < rem ? 1 : 0); });
  }
  function etfNormalize() {
    if (!ETF.sel.length) return;
    var sum = 0;
    ETF.sel.forEach(function (s) { sum += s.w; });
    if (sum <= 0) { etfBalance(); return; }
    var acc = 0, parts = [];
    ETF.sel.forEach(function (s) {
      var exact = (s.w / sum) * 100;
      var fl = Math.floor(exact);
      parts.push({ s: s, f: fl, r: exact - fl });
      acc += fl;
    });
    var left = 100 - acc;
    parts.sort(function (a, b) { return b.r - a.r; });
    parts.forEach(function (p, i) { p.s.w = p.f + (i < left ? 1 : 0); });
  }
  function etfToggle(id) {
    var e = etfById(id);
    if (!e) return;
    var idx = -1;
    ETF.sel.forEach(function (s, i) { if (s.id === id) idx = i; });
    if (idx >= 0) {
      ETF.sel.splice(idx, 1);
      etfNormalize();
      toast(e.name + ' 뺐어요');
    } else {
      ETF.sel.push({ id: id, w: ETF.sel.length ? 20 : 100 });
      etfNormalize();
      toast(e.name + ' 담았어요');
    }
    etfRefresh();
    trackEvent('etf_mix_apply', { screen: 'etf', kind: 'manual', count: ETF.sel.length });
  }
  function etfApplyPreset(pid, silent) {
    var p = null;
    ETF_PRESETS.forEach(function (x) { if (x.id === pid) p = x; });
    if (!p) return;
    ETF.sel = p.mix.map(function (m) { return { id: m[0], w: m[1] }; });
    etfRefresh();
    if (!silent) {
      trackEvent('etf_mix_apply', { screen: 'etf', kind: 'preset', preset: p.id, count: ETF.sel.length });
      toast(p.emoji + ' ' + p.name + ' 조합을 담았어요');
    }
  }

  function etfMoneyInput(el, key) {
    var raw = el.value.replace(/[^0-9]/g, '');
    if (raw !== el.value) el.value = raw;
    var msg = $('#' + (key === 'asset' ? 'e-asset-msg' : 'e-monthly-msg'));
    if (raw === '') return;
    var v = Number(raw);
    var max = key === 'asset' ? 1000000 : 5000;
    if (!isFinite(v) || v > max) {
      if (msg) {
        msg.hidden = false;
        msg.className = 'lever-msg is-error';
        msg.textContent = '0만원 ~ ' + max.toLocaleString('ko-KR') + '만원 사이로 입력해 주세요';
      }
      return;
    }
    if (msg) { msg.hidden = true; msg.textContent = ''; }
    if (key === 'asset') ETF.asset = v * MAN; else ETF.monthly = v * MAN;
    renderEtfResult();
  }
  function etfMoneyBlur(el, key) {
    var msg = $('#' + (key === 'asset' ? 'e-asset-msg' : 'e-monthly-msg'));
    var max = key === 'asset' ? 1000000 : 5000;
    var v = Number(el.value.replace(/[^0-9]/g, ''));
    if (el.value === '' || !isFinite(v)) {
      var back = key === 'asset' ? ETF.asset : ETF.monthly;
      el.value = fMan(back / MAN);
      if (msg) {
        msg.hidden = false;
        msg.className = 'lever-msg is-warn';
        msg.textContent = '값이 비어 있어 ' + won(back) + '으로 되돌렸어요';
      }
      return;
    }
    if (v > max) {
      el.value = fMan(max);
      if (key === 'asset') ETF.asset = max * MAN; else ETF.monthly = max * MAN;
      if (msg) {
        msg.hidden = false;
        msg.className = 'lever-msg is-warn';
        msg.textContent = '범위를 벗어나 ' + max.toLocaleString('ko-KR') + '만원으로 맞췄어요';
      }
      renderEtfResult();
      return;
    }
    el.value = fMan(v);
    if (key === 'asset') ETF.asset = v * MAN; else ETF.monthly = v * MAN;
    if (msg) { msg.hidden = true; msg.textContent = ''; }
    renderEtfResult();
  }

  var ETFTAB = $('#tab-etf');
  ETFTAB.addEventListener('input', function (e) {
    var el = e.target;
    if (!el.classList || !el.classList.contains('num')) return;
    if (el.id === 'e-asset') etfMoneyInput(el, 'asset');
    else if (el.id === 'e-monthly') etfMoneyInput(el, 'monthly');
  });
  ETFTAB.addEventListener('focusout', function (e) {
    var el = e.target;
    if (!el.classList || !el.classList.contains('num')) return;
    if (el.id === 'e-asset') etfMoneyBlur(el, 'asset');
    else if (el.id === 'e-monthly') etfMoneyBlur(el, 'monthly');
  });
  ETFTAB.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter') return;
    var el = e.target;
    if (!el.classList || !el.classList.contains('num')) return;
    e.preventDefault();
    el.blur();
  });

  ETFTAB.addEventListener('click', function (e) {
    var help = e.target.closest('[data-help]');
    if (help) { openHelp(help.dataset.help); return; }
    if (e.target.closest('#etf-link-x')) {
      ETF.fromFree = false;
      renderEtfPlan();
      return;
    }
    var pre = e.target.closest('[data-preset]');
    if (pre) { etfApplyPreset(pre.dataset.preset); return; }
    if (e.target.closest('#e-preset-reset')) {
      ETF.sel = [];
      etfRefresh();
      toast('내 조합을 비웠어요 · ETF를 직접 담아 보세요');
      return;
    }
    var card = e.target.closest('[data-etf]');
    if (card) { etfToggle(card.dataset.etf); return; }
    var rm = e.target.closest('[data-remove]');
    if (rm) { etfToggle(rm.dataset.remove); return; }
    var st = e.target.closest('[data-step]');
    if (st) {
      var id = st.dataset.id, d = Number(st.dataset.step);
      ETF.sel.forEach(function (s) { if (s.id === id) s.w = clamp(s.w + d, 0, 100); });
      etfRefresh();
      return;
    }
    if (e.target.closest('#e-equal')) {
      etfBalance();
      etfRefresh();
      toast('비중을 똑같이 나눴어요');
      trackEvent('etf_mix_apply', { screen: 'etf', kind: 'equal', count: ETF.sel.length });
      return;
    }
    if (e.target.closest('#e-round')) {
      etfNormalize();
      etfRefresh();
      toast('합계를 100%로 맞췄어요');
      trackEvent('etf_mix_apply', { screen: 'etf', kind: 'round', count: ETF.sel.length });
      return;
    }
    if (e.target.closest('#e-jump')) {
      var t = $('#e-res-title');
      if (t) t.scrollIntoView({ behavior: 'smooth', block: 'start' });
      return;
    }
    if (e.target.closest('#e-drip')) {
      ETF.reinvest = !ETF.reinvest;
      renderEtfPlan();
      renderEtfResult();
      toast(ETF.reinvest ? '배당금을 다시 넣어 계산해요' : '배당금을 따로 받는 것으로 계산해요');
      return;
    }
    var yb = e.target.closest('#e-years button');
    if (yb) {
      ETF.yearsMode = yb.dataset.years;
      renderEtfPlan();
      renderEtfResult();
      return;
    }
    var fb = e.target.closest('[data-filter]');
    if (fb) {
      ETF.filter = fb.dataset.filter;
      renderEtfFilters();
      renderEtfCatalog();
      return;
    }
    var sb = e.target.closest('#e-sort button');
    if (sb) {
      ETF.sort = sb.dataset.sort;
      renderEtfFilters();
      renderEtfCatalog();
      return;
    }
  });

  /* ---------------- 초기화 ---------------- */
  etfApplyPreset('half', true);
  m1RenderScenarios();
  m2RenderItems();
  m2Render();
  m3RenderAmounts();
  m3RenderYears();
  m3Render();
  fRender();
  etfDataSync();   /* 첫 화면은 이미 그려졌고, 원격 최신값은 도착하는 대로 반영한다 */
})();
