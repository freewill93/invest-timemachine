/* =========================================================
   ⏳ 투자 타임머신 · 3모드 프로토타입 (빌드 없는 순수 JS)
   모든 수치는 과거 데이터를 단순화한 재미용 시뮬레이션입니다.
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

  function openModal(html) {
    $('#modal-body').innerHTML = html;
    $('#modal').hidden = false;
  }
  function closeModal() { $('#modal').hidden = true; }

  $('#modal').addEventListener('click', function (e) {
    if (e.target.closest('[data-close]')) closeModal();
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !$('#modal').hidden) closeModal();
  });

  /* ---------------- 모드 탭 ---------------- */
  function setMode(m) {
    $$('.seg-item').forEach(function (b) {
      b.classList.toggle('is-active', b.dataset.mode === String(m));
    });
    $$('.mode').forEach(function (s) {
      s.classList.toggle('is-active', s.id === 'mode' + m);
    });
    window.scrollTo({ top: 0, behavior: 'auto' });
  }
  $('#segment').addEventListener('click', function (e) {
    var b = e.target.closest('.seg-item');
    if (b) setMode(b.dataset.mode);
  });

  /* =========================================================
     데이터 기준 (모드 2·3 공통)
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
        '<div class="scenario-go">이 시대로 떠나기 →</div>' +
        '</button>';
    }).join('');
  }

  function m1Reset(id) {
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
      '<span style="color:#8B95A1;font-size:12.5px">(프로토타입: 3초로 재생됩니다)</span></p>' +
      '<button class="btn btn-primary" id="ad-play" type="button">광고 재생하기</button>' +
      '<button class="btn btn-ghost" data-close="1" type="button">그냥 손절 인정하고 계속</button>' +
      '<div class="hint">보상형 광고 = 이 앱의 핵심 수익 모델</div>'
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

    m1RenderStats();
    m1DrawChart();

    var fb = $('#m1-feedback');
    var adBtn = fb.querySelector('[data-ad]');
    if (adBtn) adBtn.remove();
    var p = fb.querySelector('p');
    if (p) p.textContent = '광고 보상을 받아 방금 손절을 무를 수 있었어요. 다시 보유 상태로 돌아왔습니다. (프로토타입 시뮬레이션)';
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
      '<button class="btn btn-secondary" data-act="share" type="button">결과 카드 공유하기</button>' +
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
      '<div class="s-top">⏳ 투자 타임머신 · 폭락장 생존</div>' +
      '<div class="s-title">' + M1.sc.emoji + ' ' + M1.sc.name + '</div>' +
      '<div class="s-big">' + won(asset) + '</div>' +
      '<div class="s-sub">최종 자산 · ' + signed(ret) + '% · 원금 ' + won(M1.cashIn) + '</div>' +
      '</div>' +
      '<button class="btn btn-primary" id="share-do" type="button">공유하기 (시뮬레이션)</button>' +
      '<button class="btn btn-ghost" data-close="1" type="button">닫기</button>' +
      '<div class="hint">친구에게 보내면 같은 시대로 초대됩니다</div>'
    );
    $('#share-do').addEventListener('click', function () {
      closeModal();
      toast('공유 링크를 복사했어요 (시뮬레이션)');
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
      id: 'coffee', emoji: '☕', name: '스타벅스 매일 1잔', unit: '하루 6,000원 × 20일',
      monthly: 120000, ticker: 'SBUX', sname: '스타벅스',
      // 연말 종가(2016~2025) + 2026.12.08 현재가 · Google Finance
      series: { 2016: 55.52, 2017: 57.43, 2018: 64.40, 2019: 87.92, 2020: 106.98, 2021: 116.97, 2022: 99.20, 2023: 96.01, 2024: 91.25, 2025: 84.21, 2026: 109.24 },
      win: '커피 대신 주식을 샀다면, 지금쯤 카페에서 계산을 걱정 없이 하셨겠네요.',
      lose: '커피값도, 주식도 사라졌습니다. 그래도 카페인은 남았죠.'
    },
    {
      id: 'iphone', emoji: '📱', name: '아이폰 신형 구매', unit: '월 6.5만원 (2년마다 교체)',
      monthly: 65000, ticker: 'AAPL', sname: '애플',
      series: { 2016: 28.96, 2017: 42.31, 2018: 39.44, 2019: 73.41, 2020: 132.69, 2021: 177.57, 2022: 129.93, 2023: 192.53, 2024: 250.42, 2025: 271.86, 2026: 349.46 },
      win: '그때 아이폰 대신 애플 주식을 샀다면, 신형 아이폰을 한 대 더 살 수 있었습니다.',
      lose: '폰은 새것이었고, 주식은 중고가 됐습니다.'
    },
    {
      id: 'ott', emoji: '🍿', name: 'OTT 구독', unit: '월 17,000원',
      monthly: 17000, ticker: 'NFLX', sname: '넷플릭스',
      // 넷플릭스는 2025년 11월 액면분할(10:1) 반영된 조정 주가
      series: { 2016: 12.38, 2017: 19.20, 2018: 26.77, 2019: 32.36, 2020: 54.07, 2021: 60.24, 2022: 29.49, 2023: 48.69, 2024: 89.13, 2025: 93.76, 2026: 58.98 },
      win: '넷플릭스만 본 게 아니라, 넷플릭스의 주주가 될 수도 있었습니다.',
      lose: '정주행은 했지만 주주는 못 됐습니다. 시즌 2를 기다려 보죠.'
    },
    {
      id: 'chicken', emoji: '🍗', name: '치킨 · 배달', unit: '주 1회 25,000원',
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

  function m2Render() {
    var item = SPEND_ITEMS.filter(function (i) { return i.id === M2.item; })[0];
    var years = M2.years;
    var start = item.series[DATA.baseYear - years];
    var end = item.series[DATA.baseYear];
    var months = years * 12;
    var rate = Math.pow(end / start, 1 / months) - 1;
    var acc = accumulate(item.monthly, months, rate);
    var ret = (acc.value / acc.invested - 1) * 100;
    var dep = accumulate(item.monthly, months, 0.03 / 12);
    var diffDep = acc.value - dep.value;
    var cls = ret >= 0 ? 'up' : 'down';
    var line = ret >= 0 ? item.win : item.lose;

    $('#m2-result').innerHTML =
      '<div class="result-card">' +
      '<div class="result-eyebrow">' + years + '년 동안 ' + item.name + '</div>' +
      '<div class="result-item"><span>' + item.emoji + '</span><b>' + item.sname + ' (' + item.ticker + ')</b></div>' +
      '<div class="result-hero">그 소비를 주식으로 바꿨다면</div>' +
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
      '<button class="btn btn-primary" data-share="1" type="button">결과 공유하기</button>' +
      '</div>';
  }

  function m2RenderBasis() {
    var el = $('#m2-basis');
    if (!el) return;
    el.innerHTML = '<b>데이터 기준</b> ' + (DATA.baseYear - 10) + '.12 ~ ' + DATA.baseYear + '.12 연말 종가 + ' +
      DATA.asOf + ' 현재가 · ' + DATA.source;
  }

  function m3RenderBasis() {
    var el = $('#m3-basis');
    if (!el) return;
    el.innerHTML = '<b>데이터 기준</b> ' + (DATA.baseYear - 10) + '.12 ~ ' + DATA.baseYear + '.12 연말 종가 + ' +
      DATA.asOf + ' 현재가 · ' + DATA.source;
  }

  $('#m2-items').addEventListener('click', function (e) {
    var b = e.target.closest('[data-item]');
    if (!b) return;
    M2.item = b.dataset.item;
    m2RenderItems();
    m2Render();
  });

  $('#m2-years').addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) return;
    M2.years = Number(b.dataset.years);
    $$('#m2-years button').forEach(function (x) { x.classList.toggle('is-active', x === b); });
    m2Render();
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
      '<div class="s-top">⏳ 투자 타임머신 · 소비 vs 주식</div>' +
      '<div class="s-title">' + item.emoji + ' ' + item.name + ' → ' + item.sname + '</div>' +
      '<div class="s-big">' + won(acc.value) + '</div>' +
      '<div class="s-sub">' + M2.years + '년 · ' + signed(ret) + '% · 납입 ' + won(acc.invested) + '</div>' +
      '<div class="s-sub" style="margin-top:2px">' + basisLine(M2.years) + '</div>' +
      '</div>' +
      '<button class="btn btn-primary" id="share-do" type="button">공유하기 (시뮬레이션)</button>' +
      '<button class="btn btn-ghost" data-close="1" type="button">닫기</button>' +
      '<div class="hint">친구에게 보내면 같은 계산을 해볼 수 있어요</div>'
    );
    $('#share-do').addEventListener('click', function () {
      closeModal();
      toast('공유 링크를 복사했어요 (시뮬레이션)');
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

  var M3 = { amount: 500000, years: 10 };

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

  function m3Render() {
    var rows = ASSETS.map(function (a) {
      var r = m3Calc(a, M3.amount, M3.years);
      r.name = a.name;
      r.color = a.color;
      return r;
    });
    var best = rows.reduce(function (p, c) { return c.value > p.value ? c : p; }, rows[0]);
    var invested = rows[0].invested;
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

    $('#m3-result').innerHTML =
      '<div class="card" style="padding:20px 18px">' +
      '<div class="result-hero">매달 ' + won(M3.amount) + ' · ' + M3.years + '년 · 원금 ' + won(invested) + '</div>' +
      '<div class="result-big">' + won(best.value) + '</div>' +
      '<div style="margin-top:6px;font-size:13.5px;font-weight:700;color:#4E5968">가장 많이 늘어난 선택 · ' +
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
  });

  $('#m3-years').addEventListener('click', function (e) {
    var b = e.target.closest('button');
    if (!b) return;
    M3.years = Number(b.dataset.years);
    $$('#m3-years button').forEach(function (x) { x.classList.toggle('is-active', x === b); });
    m3Render();
  });

  /* ---------------- 초기화 ---------------- */
  m1RenderScenarios();
  m2RenderItems();
  m2RenderBasis();
  m2Render();
  m3RenderBasis();
  m3Render();
})();
