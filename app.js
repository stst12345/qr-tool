/* 만료 없는 QR코드 생성기 — 100% 브라우저 로컬 생성 (네트워크 전송 0건)
 * 인코딩: vendor/qrcode.min.js (node-qrcode 1.4.4, MIT) 의 QRCode.create 만 사용
 * 렌더링(Canvas/SVG): 모듈 경계를 픽셀에 맞춰 직접 그려 가장자리가 흐려지지 않게 함
 */
(function () {
  'use strict';

  var DEMO_PAYLOAD = 'https://qr.1yeol.com/';
  var MARGIN = 4; // 쿼이어트 존 (표준 4모듈)
  var PREVIEW_PX = 480;
  var MAX_BYTES_BY_ECC = { L: 2953, Q: 1663, M: 2331, H: 1273 };
  var HEX_RE = /^#[0-9a-fA-F]{6}$/;

  // ── 다국어 도우미 (i18n.js 가 없으면 한국어 기본값) ──
  function L(key, fallback, vars) {
    if (window.QRI18N && typeof window.QRI18N.t === 'function') {
      var s = window.QRI18N.t(key, vars);
      if (s != null && s !== key) return s;
    }
    if (fallback == null) return key;
    if (vars) {
      fallback = fallback.replace(/\{(\w+)\}/g, function (m, k) { return vars[k] != null ? String(vars[k]) : m; });
    }
    return fallback;
  }

  function currentLang() {
    return (window.QRI18N && typeof window.QRI18N.getLang === 'function') ? window.QRI18N.getLang() : 'ko';
  }

  function localeTag() { return currentLang() === 'en' ? 'en-US' : 'ko-KR'; }

  function fmtNum(n) {
    try { return Number(n).toLocaleString(localeTag()); } catch (e) { return String(n); }
  }

  // ────────────────────────────────────────────────────────────
  // 1. 페이로드 생성 (순수 함수)
  // ────────────────────────────────────────────────────────────

  function utf8ByteLength(str) {
    if (typeof TextEncoder !== 'undefined') return new TextEncoder().encode(str).length;
    return unescape(encodeURIComponent(str)).length;
  }

  /** 입력 주소를 QR에 넣을 최종 URL로 정규화. http/https만 허용. */
  function normalizeUrl(raw) {
    var v = String(raw == null ? '' : raw).trim();
    if (!v) return { ok: false, error: L('err.urlEmpty', '주소를 입력해 주세요.'), value: '' };
    if (/\s/.test(v)) return { ok: false, error: L('err.urlSpace', '주소에는 공백이 들어갈 수 없습니다.'), value: '' };
    if (!/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(v)) v = 'https://' + v;
    var u;
    try { u = new URL(v); } catch (e) { return { ok: false, error: L('err.urlInvalid', '올바른 주소 형식이 아닙니다. 예: naver.com'), value: '' }; }
    if (u.protocol !== 'http:' && u.protocol !== 'https:') {
      return { ok: false, error: L('err.urlScheme', 'http:// 또는 https:// 주소만 QR로 만들 수 있습니다.'), value: '' };
    }
    if (!u.hostname || (u.hostname.indexOf('.') === -1 && u.hostname !== 'localhost')) {
      return { ok: false, error: L('err.urlDomain', '도메인을 확인해 주세요. 예: naver.com'), value: '' };
    }
    return { ok: true, error: '', value: u.href };
  }

  /** ZXing Wi-Fi QR 형식 이스케이프: \ ; , : " */
  function escapeWifi(s) {
    return String(s == null ? '' : s).replace(/([\\;,":])/g, '\\$1');
  }

  function normalizeWifiSecurity(sec) {
    var s = String(sec == null ? '' : sec).toUpperCase();
    if (s === 'WEP') return 'WEP';
    if (s === 'NONE' || s === 'NOPASS' || s === 'OPEN' || s === '') return 'nopass';
    return 'WPA';
  }

  /** WIFI:T:WPA;S:이름;P:비번;; 표준 포맷 */
  function buildWifiPayload(w) {
    w = w || {};
    var ssid = String(w.ssid == null ? '' : w.ssid).trim();
    if (!ssid) return { ok: false, error: L('err.wifiSsid', '네트워크 이름(SSID)을 입력해 주세요.'), value: '' };
    var sec = normalizeWifiSecurity(w.security);
    var out = 'WIFI:T:' + sec + ';S:' + escapeWifi(ssid) + ';';
    if (sec !== 'nopass') {
      var pw = String(w.password == null ? '' : w.password);
      if (!pw) return { ok: false, error: L('err.wifiPassword', '비밀번호를 입력하거나 보안 방식을 "없음"으로 바꿔 주세요.'), value: '', soft: true };
      out += 'P:' + escapeWifi(pw) + ';';
    }
    if (w.hidden) out += 'H:true;';
    out += ';';
    return { ok: true, error: '', value: out };
  }

  function buildTextPayload(raw) {
    var v = String(raw == null ? '' : raw);
    if (!v.trim()) return { ok: false, error: L('err.textEmpty', 'QR에 담을 텍스트를 입력해 주세요.'), value: '' };
    return { ok: true, error: '', value: v };
  }

  /** vCard 3.0 값 이스케이프: \ , ; 줄바꿈 */
  function escapeVCard(s) {
    return String(s == null ? '' : s)
      .replace(/\\/g, '\\\\')
      .replace(/\r\n?/g, '\n')
      .replace(/\n/g, '\\n')
      .replace(/,/g, '\\,')
      .replace(/;/g, '\\;');
  }

  /** vCard 3.0 (명함·연락처) — 줄 구분은 CRLF */
  function buildVCardPayload(v) {
    v = v || {};
    var name = String(v.name == null ? '' : v.name).trim();
    if (!name) return { ok: false, error: L('err.vcardName', '이름을 입력해 주세요.'), value: '' };
    var parts = name.split(/\s+/);
    var family = name, given = '';
    if (parts.length >= 2) {
      given = parts.slice(0, -1).join(' ');
      family = parts[parts.length - 1];
    }
    var lines = [
      'BEGIN:VCARD',
      'VERSION:3.0',
      'N:' + escapeVCard(family) + ';' + escapeVCard(given) + ';;;',
      'FN:' + escapeVCard(name)
    ];
    var org = String(v.org == null ? '' : v.org).trim();
    var title = String(v.title == null ? '' : v.title).trim();
    var phone = String(v.phone == null ? '' : v.phone).trim();
    var email = String(v.email == null ? '' : v.email).trim();
    var address = String(v.address == null ? '' : v.address).trim();
    var memo = String(v.memo == null ? '' : v.memo).trim();
    if (org) lines.push('ORG:' + escapeVCard(org));
    if (title) lines.push('TITLE:' + escapeVCard(title));
    if (phone) lines.push('TEL;TYPE=CELL:' + escapeVCard(phone));
    if (email) lines.push('EMAIL:' + escapeVCard(email));
    if (address) lines.push('ADR;TYPE=WORK:;;' + escapeVCard(address) + ';;;;');
    if (memo) lines.push('NOTE:' + escapeVCard(memo));
    lines.push('END:VCARD');
    return { ok: true, error: '', value: lines.join('\r\n') };
  }

  /** 계좌 안내문 (텍스트 QR) */
  function buildAccountPayload(a) {
    a = a || {};
    var account = String(a.account == null ? '' : a.account).trim();
    var holder = String(a.holder == null ? '' : a.holder).trim();
    if (!account) return { ok: false, error: L('err.accountNumber', '계좌번호를 입력해 주세요.'), value: '' };
    if (!holder) return { ok: false, error: L('err.accountHolder', '예금주를 입력해 주세요.'), value: '' };
    var lines = [L('payload.accountHeader', '[계좌 안내]')];
    var bank = String(a.bank == null ? '' : a.bank).trim();
    var amount = String(a.amount == null ? '' : a.amount).trim();
    var memo = String(a.memo == null ? '' : a.memo).trim();
    if (bank) lines.push(L('payload.accountBank', '은행: ') + bank);
    lines.push(L('payload.accountNumber', '계좌번호: ') + account);
    lines.push(L('payload.accountHolder', '예금주: ') + holder);
    if (amount) lines.push(L('payload.accountAmount', '금액: ') + amount);
    if (memo) lines.push(L('payload.accountMemo', '메모: ') + memo);
    return { ok: true, error: '', value: lines.join('\n') };
  }

  function buildPayload(state) {
    if (!state) return { ok: false, error: L('err.noInput', '입력값이 없습니다.'), value: '' };
    switch (state.tab) {
      case 'url': return normalizeUrl(state.url);
      case 'wifi': return buildWifiPayload(state.wifi);
      case 'text': return buildTextPayload(state.text);
      case 'contact':
        return state.contactMode === 'account'
          ? buildAccountPayload(state.account)
          : buildVCardPayload(state.vcard);
      default: return { ok: false, error: L('err.unknownTab', '알 수 없는 QR 종류입니다.'), value: '' };
    }
  }

  // ────────────────────────────────────────────────────────────
  // 2. 색 대비 (WCAG 명도비)
  // ────────────────────────────────────────────────────────────

  function sanitizeHex(hex, fallback) {
    return HEX_RE.test(String(hex || '')) ? String(hex).toLowerCase() : fallback;
  }

  function hexToRgb(hex) {
    var h = sanitizeHex(hex, '#000000').slice(1);
    return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
  }

  function luminance(hex) {
    var rgb = hexToRgb(hex).map(function (c) {
      var s = c / 255;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
  }

  function contrastRatio(a, b) {
    var l1 = luminance(a), l2 = luminance(b);
    var hi = Math.max(l1, l2), lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }

  function formatRatio(r) {
    var rounded = Math.round(r * 10) / 10;
    return (Math.abs(rounded - Math.round(rounded)) < 1e-9 ? String(Math.round(rounded)) : rounded.toFixed(1)) + ':1';
  }

  // ────────────────────────────────────────────────────────────
  // 3. 렌더링 (qrcode.create 로 인코딩 → 직접 그리기)
  // ────────────────────────────────────────────────────────────

  function createModel(text, ecc) {
    if (typeof QRCode === 'undefined' || typeof QRCode.create !== 'function') {
      throw new Error(L('err.qrLibMissing', 'QR 라이브러리를 불러오지 못했습니다.'));
    }
    var e = ['L', 'M', 'Q', 'H'].indexOf(ecc) >= 0 ? ecc : 'M';
    var qr = QRCode.create(text, { errorCorrectionLevel: e });
    var n = qr.modules.size;
    var data = qr.modules.data;
    return { version: qr.version, count: n, data: data };
  }

  /** 정확히 size×size 픽셀의 캔버스에 모듈 경계를 픽셀 반올림해 선명하게 그린다. */
  function renderToCanvas(canvas, text, opts) {
    opts = opts || {};
    var model = createModel(text, opts.ecc || 'M');
    var margin = opts.margin == null ? MARGIN : opts.margin;
    var total = model.count + margin * 2;
    var px = Math.max(21, Math.round(opts.size || 600));
    var fg = sanitizeHex(opts.fg, '#000000');
    var bg = sanitizeHex(opts.bg, '#ffffff');
    canvas.width = px;
    canvas.height = px;
    var ctx = canvas.getContext('2d');
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, px, px);
    ctx.fillStyle = fg;
    var n = model.count;
    for (var r = 0; r < n; r++) {
      var y0 = Math.round((margin + r) * px / total);
      var y1 = Math.round((margin + r + 1) * px / total);
      for (var c = 0; c < n; c++) {
        if (!model.data[r * n + c]) continue;
        var x0 = Math.round((margin + c) * px / total);
        var x1 = Math.round((margin + c + 1) * px / total);
        ctx.fillRect(x0, y0, x1 - x0, y1 - y0);
      }
    }
    return { version: model.version, modules: n, total: total, pixels: px };
  }

  /** 확대해도 깨지지 않는 SVG 벡터 문자열 (viewBox = 모듈 수 + 여백) */
  function renderSvgString(text, opts) {
    opts = opts || {};
    var model = createModel(text, opts.ecc || 'M');
    var margin = opts.margin == null ? MARGIN : opts.margin;
    var n = model.count;
    var total = n + margin * 2;
    var fg = sanitizeHex(opts.fg, '#000000');
    var bg = sanitizeHex(opts.bg, '#ffffff');
    var d = '';
    for (var r = 0; r < n; r++) {
      var c = 0;
      while (c < n) {
        if (!model.data[r * n + c]) { c++; continue; }
        var start = c;
        while (c < n && model.data[r * n + c]) c++;
        var run = c - start;
        d += 'M' + (margin + start) + ' ' + (margin + r) + 'h' + run + 'v1h-' + run + 'z';
      }
    }
    return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' + total + ' ' + total +
      '" shape-rendering="crispEdges" role="img" aria-label="QR code">' +
      '<rect width="' + total + '" height="' + total + '" fill="' + bg + '"/>' +
      '<path fill="' + fg + '" d="' + d + '"/></svg>';
  }

  // ────────────────────────────────────────────────────────────
  // 4. DOM 상태
  // ────────────────────────────────────────────────────────────

  var state = {
    tab: 'url',
    url: '',
    wifi: { ssid: '', password: '', security: 'WPA', hidden: false },
    text: '',
    contactMode: 'vcard',
    vcard: { name: '', org: '', title: '', phone: '', email: '', address: '', memo: '' },
    account: { bank: '', account: '', holder: '', amount: '', memo: '' },
    size: 600,
    ecc: 'M',
    fg: '#000000',
    bg: '#ffffff',
    printTitle: ''
  };

  var lastInfo = null;
  var renderTimer = null;

  function $(id) { return document.getElementById(id); }
  function on(el, ev, fn) { if (el) el.addEventListener(ev, fn); }

  function hasAnyInput() {
    if (state.tab === 'url') return state.url.trim().length > 0;
    if (state.tab === 'wifi') return state.wifi.ssid.trim().length > 0 || state.wifi.password.length > 0;
    if (state.tab === 'text') return state.text.trim().length > 0;
    if (state.tab === 'contact') {
      if (state.contactMode === 'account') {
        var a = state.account;
        return !!(a.bank || a.account || a.holder || a.amount || a.memo);
      }
      var v = state.vcard;
      return !!(v.name || v.org || v.title || v.phone || v.email || v.address || v.memo);
    }
    return false;
  }

  function tabHint() {
    switch (state.tab) {
      case 'url': return L('ui.tabHint.url', '주소를 입력하면 QR코드가 바로 만들어집니다.');
      case 'wifi': return L('ui.tabHint.wifi', '네트워크 이름(SSID)을 입력하면 Wi-Fi QR이 만들어집니다.');
      case 'text': return L('ui.tabHint.text', '텍스트를 입력하면 QR코드가 바로 만들어집니다.');
      case 'contact': return state.contactMode === 'account'
        ? L('ui.tabHint.account', '계좌번호와 예금주를 입력하면 안내 QR이 만들어집니다.')
        : L('ui.tabHint.vcard', '이름을 입력하면 연락처(vCard) QR이 만들어집니다.');
    }
    return '';
  }

  function autoTitle(payload, ok) {
    if (state.tab === 'wifi') {
      var ssid = state.wifi.ssid.trim();
      return ssid ? L('title.wifiSsid', '{ssid} Wi-Fi', { ssid: ssid }) : L('title.wifiConnected', 'Wi-Fi 연결');
    }
    if (state.tab === 'url' && ok) {
      try { return new URL(payload).hostname.replace(/^www\./, ''); } catch (e) { return L('title.open', 'QR로 바로 열기'); }
    }
    if (state.tab === 'contact') {
      if (state.contactMode === 'account') {
        var bank = state.account.bank.trim();
        return bank ? L('title.accountBank', '{bank} 계좌 안내', { bank: bank }) : L('title.account', '계좌 안내');
      }
      return state.vcard.name.trim() || L('title.vcardSave', '연락처 저장');
    }
    if (state.tab === 'text') return L('title.text', 'QR 텍스트');
    return L('title.open', 'QR로 바로 열기');
  }

  function autoSub() {
    switch (state.tab) {
      case 'url': return L('sub.url', '휴대폰 카메라로 QR을 비추면 웹페이지가 바로 열립니다');
      case 'wifi': return L('sub.wifi', '카메라로 QR을 비추면 Wi-Fi에 자동으로 연결됩니다');
      case 'text': return L('sub.text', '휴대폰 카메라로 QR을 비춰 텍스트를 확인하세요');
      case 'contact': return state.contactMode === 'account'
        ? L('sub.account', '카메라로 QR을 비추면 계좌 안내가 열립니다')
        : L('sub.vcard', '카메라로 QR을 비추면 연락처를 바로 저장할 수 있습니다');
    }
    return '';
  }

  function slugify(str) {
    return String(str || '')
      .toLowerCase()
      .replace(/[^a-z0-9가-힣]+/g, '-')
      .replace(/^-+|-+$/g, '')
      .slice(0, 24);
  }

  function exportBaseName() {
    var slug = '';
    if (state.tab === 'url') {
      var p = image_payloadCache.value;
      if (p) { try { slug = slugify(new URL(p).hostname.replace(/^www\./, '')); } catch (e) { slug = ''; } }
    } else if (state.tab === 'wifi') {
      slug = slugify(state.wifi.ssid.trim());
    } else if (state.tab === 'contact') {
      slug = slugify(state.contactMode === 'account' ? (state.account.bank || state.account.holder) : state.vcard.name);
    }
    return 'qr-' + state.tab + (slug ? '-' + slug : '');
  }

  // 마지막으로 유효하게 그려진 페이로드 캐시 (파일 이름용)
  var image_payloadCache = { ok: false, value: '' };

  function refreshPreview() {
    var payload = buildPayload(state);
    var preview = $('qr-preview');
    var badge = $('qr-badge');
    var status = $('qr-status');
    var meta = $('qr-meta');
    var pill = $('contrast-pill');
    var warn = $('contrast-warn');
    var ratio = contrastRatio(state.fg, state.bg);
    var lowContrast = ratio < 4.5;

    pill.textContent = L('ui.contrast', '대비 {ratio}', { ratio: formatRatio(ratio) });
    pill.classList.toggle('is-warn', lowContrast);
    warn.hidden = !lowContrast;

    var ok = payload.ok;
    var bytes = 0;
    var shownText = payload.value;
    var error = payload.error || '';

    if (ok) {
      bytes = utf8ByteLength(payload.value);
      var limit = MAX_BYTES_BY_ECC[state.ecc] || 2331;
      if (bytes > limit) {
        ok = false;
        error = L('err.tooLongBytes', '내용이 너무 깁니다. {ecc}등급 최대 {limit}바이트인데 현재 {bytes}바이트입니다.',
          { ecc: state.ecc, limit: fmtNum(limit), bytes: fmtNum(bytes) });
      }
    }

    try {
      if (ok) {
        var info = renderToCanvas(preview, payload.value, {
          size: PREVIEW_PX, fg: state.fg, bg: state.bg, ecc: state.ecc, margin: MARGIN
        });
        preview.classList.remove('is-demo');
        badge.textContent = L('ui.badgeLive', '실시간 미리보기');
        badge.classList.add('is-live');
        status.textContent = L('ui.readyBytes', 'QR코드가 만들어졌습니다 · {bytes}바이트', { bytes: fmtNum(bytes) });
        status.classList.remove('is-error');
        meta.textContent = L('ui.meta', '정적 QR · 버전 {version} · 모듈 {modules}×{modules} · 대비 {contrast} · {ecc}등급',
          { version: info.version, modules: info.modules, contrast: formatRatio(ratio), ecc: state.ecc });
        image_payloadCache = { ok: true, value: payload.value };
        lastInfo = {
          ok: true, error: '', payload: payload.value, bytes: bytes, version: info.version,
          modules: info.modules, pixels: info.pixels, ecc: state.ecc, fg: state.fg, bg: state.bg,
          size: state.size, contrast: ratio
        };
      } else {
        throw new Error(error || L('err.pleaseCheck', '입력값을 확인해 주세요.'));
      }
    } catch (err) {
      var msg = (err && err.message) || L('err.cannotCreate', 'QR코드를 만들 수 없습니다.');
      if (/too big|too large|overflow|code length/i.test(msg)) {
        msg = L('err.tooLongLib', '내용이 너무 길어 QR코드로 만들 수 없습니다. 텍스트를 줄이거나 오류복원등급을 낮춰 보세요.');
      }
      var demoInfo = renderToCanvas(preview, DEMO_PAYLOAD, {
        size: PREVIEW_PX, fg: '#000000', bg: '#ffffff', ecc: 'M', margin: MARGIN
      });
      preview.classList.add('is-demo');
      badge.textContent = L('ui.badgeDemo', '예시 미리보기');
      badge.classList.remove('is-live');
      status.textContent = hasAnyInput() ? msg : tabHint();
      status.classList.toggle('is-error', hasAnyInput());
      meta.textContent = L('ui.meta', '정적 QR · 버전 {version} · 모듈 {modules}×{modules} · 대비 {contrast} · {ecc}등급',
        { version: demoInfo.version, modules: demoInfo.modules, contrast: formatRatio(ratio), ecc: state.ecc });
      image_payloadCache = { ok: false, value: '' };
      lastInfo = {
        ok: false, error: msg, payload: '', bytes: 0, version: demoInfo.version,
        modules: demoInfo.modules, pixels: demoInfo.pixels, ecc: state.ecc, fg: state.fg, bg: state.bg,
        size: state.size, contrast: ratio
      };
    }

    var disabled = !lastInfo.ok;
    ['btn-png', 'btn-svg', 'btn-print'].forEach(function (id) {
      var b = $(id);
      if (b) { b.disabled = disabled; b.setAttribute('aria-disabled', disabled ? 'true' : 'false'); }
    });
    $('png-size-label').textContent = state.size + 'px';

    refreshPrintSheet();
    return lastInfo;
  }

  function scheduleRender() {
    if (renderTimer) clearTimeout(renderTimer);
    renderTimer = setTimeout(function () { renderTimer = null; refreshPreview(); }, 40);
  }

  function refreshPrintSheet() {
    var ok = lastInfo && lastInfo.ok;
    var payload = ok ? lastInfo.payload : DEMO_PAYLOAD;
    var title = state.printTitle.trim() || autoTitle(payload, ok);
    $('ps-title').textContent = title;
    $('ps-sub').textContent = autoSub();
    var qrBox = $('ps-qr');
    try {
      qrBox.innerHTML = renderSvgString(payload, {
        fg: ok ? state.fg : '#000000', bg: ok ? state.bg : '#ffffff', ecc: state.ecc, margin: MARGIN
      });
    } catch (e) {
      qrBox.textContent = '';
    }

    var detail = $('ps-detail');
    detail.textContent = '';
    function addRow(label, value) {
      if (!value) return;
      var row = document.createElement('p');
      row.className = 'ps-row';
      var b = document.createElement('b');
      b.textContent = label;
      var span = document.createElement('span');
      span.textContent = value;
      row.appendChild(b); row.appendChild(span);
      detail.appendChild(row);
    }
    if (state.tab === 'wifi') {
      addRow(L('print.network', '네트워크'), state.wifi.ssid.trim());
      if (normalizeWifiSecurity(state.wifi.security) !== 'nopass') addRow(L('print.password', '비밀번호'), state.wifi.password);
      addRow(L('print.security', '보안 방식'), state.wifi.security === 'none' ? L('print.securityNone', '없음 (개방형)') : state.wifi.security);
    } else if (state.tab === 'url' && ok) {
      addRow(L('print.address', '주소'), payload);
    } else if (state.tab === 'contact' && state.contactMode === 'vcard' && ok) {
      addRow(L('print.name', '이름'), state.vcard.name.trim());
      addRow(L('print.company', '회사'), state.vcard.org.trim());
      addRow(L('print.phone', '휴대폰'), state.vcard.phone.trim());
    } else if (state.tab === 'contact' && state.contactMode === 'account' && ok) {
      addRow(L('print.bank', '은행'), state.account.bank.trim());
      addRow(L('print.account', '계좌번호'), state.account.account.trim());
      addRow(L('print.holder', '예금주'), state.account.holder.trim());
      addRow(L('print.amount', '금액'), state.account.amount.trim());
    } else if (state.tab === 'text' && ok) {
      addRow(L('print.content', '내용'), payload.length > 120 ? payload.slice(0, 120) + '…' : payload);
    }
  }

  // ────────────────────────────────────────────────────────────
  // 5. 다운로드 · 인쇄
  // ────────────────────────────────────────────────────────────

  function downloadBlob(blob, filename) {
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.style.display = 'none';
    document.body.appendChild(a);
    a.click();
    setTimeout(function () {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 4000);
  }

  function downloadPng() {
    if (!lastInfo || !lastInfo.ok) return;
    var canvas = document.createElement('canvas');
    try {
      renderToCanvas(canvas, lastInfo.payload, {
        size: state.size, fg: state.fg, bg: state.bg, ecc: state.ecc, margin: MARGIN
      });
    } catch (e) { return; }
    canvas.toBlob(function (blob) {
      if (!blob) return;
      downloadBlob(blob, exportBaseName() + '-' + state.size + 'px.png');
    }, 'image/png');
  }

  function downloadSvg() {
    if (!lastInfo || !lastInfo.ok) return;
    var svg;
    try {
      svg = renderSvgString(lastInfo.payload, {
        fg: state.fg, bg: state.bg, ecc: state.ecc, margin: MARGIN
      });
    } catch (e) { return; }
    var out = '<?xml version="1.0" encoding="UTF-8"?>\n' + svg + '\n';
    downloadBlob(new Blob([out], { type: 'image/svg+xml;charset=utf-8' }), exportBaseName() + '.svg');
  }

  function printSheet() {
    if (!lastInfo || !lastInfo.ok) return;
    refreshPrintSheet();
    window.print();
  }

  // ────────────────────────────────────────────────────────────
  // 6. 이벤트 연결
  // ────────────────────────────────────────────────────────────

  function selectTab(name) {
    if (['url', 'wifi', 'text', 'contact'].indexOf(name) === -1) return;
    state.tab = name;
    var tabs = document.querySelectorAll('.tab[data-tab]');
    Array.prototype.forEach.call(tabs, function (t) {
      var on = t.getAttribute('data-tab') === name;
      t.classList.toggle('is-on', on);
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.setAttribute('tabindex', on ? '0' : '-1');
    });
    var panels = document.querySelectorAll('.panel[data-panel]');
    Array.prototype.forEach.call(panels, function (p) {
      p.hidden = p.getAttribute('data-panel') !== name;
    });
    refreshPreview();
  }

  function selectContactMode(mode) {
    state.contactMode = mode === 'account' ? 'account' : 'vcard';
    Array.prototype.forEach.call(document.querySelectorAll('[data-contact-mode]'), function (b) {
      var on = b.getAttribute('data-contact-mode') === state.contactMode;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    var vp = document.querySelector('[data-contact-panel="vcard"]');
    var ap = document.querySelector('[data-contact-panel="account"]');
    if (vp) vp.hidden = state.contactMode !== 'vcard';
    if (ap) ap.hidden = state.contactMode !== 'account';
    refreshPreview();
  }

  function syncPresetState() {
    Array.prototype.forEach.call(document.querySelectorAll('.swatch[data-preset]'), function (b) {
      var on = b.getAttribute('data-fg').toLowerCase() === state.fg.toLowerCase() &&
               b.getAttribute('data-bg').toLowerCase() === state.bg.toLowerCase();
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function bindInput(id, setter) {
    var el = $(id);
    if (!el) return;
    on(el, 'input', function () { setter(el.value); scheduleRender(); });
    on(el, 'change', function () { setter(el.value); scheduleRender(); });
  }

  function init() {
    // 탭
    Array.prototype.forEach.call(document.querySelectorAll('.tab[data-tab]'), function (t) {
      on(t, 'click', function () { selectTab(t.getAttribute('data-tab')); });
      on(t, 'keydown', function (e) {
        if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
        e.preventDefault();
        var all = Array.prototype.slice.call(document.querySelectorAll('.tab[data-tab]'));
        var i = all.indexOf(t);
        var next = all[(i + (e.key === 'ArrowRight' ? 1 : all.length - 1)) % all.length];
        selectTab(next.getAttribute('data-tab'));
        next.focus();
      });
    });

    // 링크
    bindInput('input-url', function (v) { state.url = v; });
    // 와이파이
    bindInput('input-ssid', function (v) { state.wifi.ssid = v; });
    bindInput('input-wifi-password', function (v) { state.wifi.password = v; });
    bindInput('input-security', function (v) { state.wifi.security = v; });
    var hiddenEl = $('input-hidden');
    on(hiddenEl, 'change', function () { state.wifi.hidden = !!hiddenEl.checked; scheduleRender(); });
    // 텍스트
    bindInput('input-text', function (v) { state.text = v; });
    // 연락처
    Array.prototype.forEach.call(document.querySelectorAll('[data-contact-mode]'), function (b) {
      on(b, 'click', function () { selectContactMode(b.getAttribute('data-contact-mode')); });
    });
    bindInput('input-name', function (v) { state.vcard.name = v; });
    bindInput('input-org', function (v) { state.vcard.org = v; });
    bindInput('input-title', function (v) { state.vcard.title = v; });
    bindInput('input-phone', function (v) { state.vcard.phone = v; });
    bindInput('input-email', function (v) { state.vcard.email = v; });
    bindInput('input-address', function (v) { state.vcard.address = v; });
    bindInput('input-memo', function (v) { state.vcard.memo = v; });
    // 계좌
    bindInput('input-bank', function (v) { state.account.bank = v; });
    bindInput('input-account', function (v) { state.account.account = v; });
    bindInput('input-holder', function (v) { state.account.holder = v; });
    bindInput('input-amount', function (v) { state.account.amount = v; });
    bindInput('input-account-memo', function (v) { state.account.memo = v; });
    // 옵션
    bindInput('select-size', function (v) {
      state.size = parseInt(v, 10) || 600;
    });
    bindInput('select-ecc', function (v) {
      state.ecc = ['L', 'M', 'Q', 'H'].indexOf(v) >= 0 ? v : 'M';
    });
    Array.prototype.forEach.call(document.querySelectorAll('.swatch[data-preset]'), function (b) {
      on(b, 'click', function () {
        state.fg = sanitizeHex(b.getAttribute('data-fg'), '#000000');
        state.bg = sanitizeHex(b.getAttribute('data-bg'), '#ffffff');
        $('input-fg').value = state.fg;
        $('input-bg').value = state.bg;
        syncPresetState();
        refreshPreview();
      });
    });
    on($('input-fg'), 'input', function () {
      state.fg = sanitizeHex($('input-fg').value, '#000000');
      syncPresetState(); scheduleRender();
    });
    on($('input-bg'), 'input', function () {
      state.bg = sanitizeHex($('input-bg').value, '#ffffff');
      syncPresetState(); scheduleRender();
    });
    bindInput('input-print-title', function (v) { state.printTitle = v; });
    // 실행 버튼
    on($('btn-png'), 'click', downloadPng);
    on($('btn-svg'), 'click', downloadSvg);
    on($('btn-print'), 'click', printSheet);
    on(window, 'beforeprint', function () { refreshPrintSheet(); $('print-sheet').setAttribute('aria-hidden', 'false'); });
    on(window, 'afterprint', function () { $('print-sheet').setAttribute('aria-hidden', 'true'); });
    on(document, 'qr:langchange', function () { refreshPreview(); });

    syncPresetState();
    refreshPreview();
  }

  // ────────────────────────────────────────────────────────────
  // 7. 공개 (단위 테스트 · 디버그용)
  // ────────────────────────────────────────────────────────────

  window.QRCore = {
    DEMO_PAYLOAD: DEMO_PAYLOAD,
    MARGIN: MARGIN,
    MAX_BYTES_BY_ECC: MAX_BYTES_BY_ECC,
    utf8ByteLength: utf8ByteLength,
    normalizeUrl: normalizeUrl,
    escapeWifi: escapeWifi,
    buildWifiPayload: buildWifiPayload,
    buildTextPayload: buildTextPayload,
    escapeVCard: escapeVCard,
    buildVCardPayload: buildVCardPayload,
    buildAccountPayload: buildAccountPayload,
    buildPayload: buildPayload,
    hexToRgb: hexToRgb,
    luminance: luminance,
    contrastRatio: contrastRatio,
    createModel: createModel,
    renderToCanvas: renderToCanvas,
    renderSvgString: renderSvgString
  };

  window.__QRTOOL = {
    state: state,
    selectTab: selectTab,
    render: refreshPreview,
    getInfo: function () { return lastInfo; },
    previewToDataURL: function () { return $('qr-preview').toDataURL('image/png'); },
    printSheetHtml: function () { return $('print-sheet').innerHTML; }
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
