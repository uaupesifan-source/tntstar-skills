// 公开脱敏增量融合候选；非生产运行原件。
/* TNTSTAR mobile-console bells. Browser Web Audio, no Windows sound card needed. */
(function () {
  'use strict';
  var ENABLED_KEY = 'tntstar_phone_bells_enabled_v1';
  var SEEN_KEY = 'tntstar_phone_bells_seen_v1';
  var LAST_ID_KEY = 'tntstar_phone_bells_last_id_v1';
  var feedTimer = null, feedBusy = false;
  var MAX_SEEN = 500;
  var enabled = localStorage.getItem(ENABLED_KEY) !== '0';
  var ctx = null, unlocked = false, button = null;
  var seen = new Set();
  try { (JSON.parse(localStorage.getItem(SEEN_KEY) || '[]') || []).forEach(function (k) { seen.add(String(k)); }); } catch (e) {}
  var PATTERNS = {
    in:    [[880.00, 0.00, 0.16, 0.18, 'sine'], [1174.66, 0.18, 0.20, 0.16, 'sine']],
    done:  [[523.25, 0.00, 0.14, 0.18, 'triangle'], [659.25, 0.14, 0.14, 0.18, 'triangle'], [783.99, 0.28, 0.22, 0.20, 'triangle']],
    fail:  [[392.00, 0.00, 0.16, 0.18, 'sawtooth'], [329.63, 0.16, 0.16, 0.18, 'sawtooth'], [261.63, 0.32, 0.26, 0.20, 'sawtooth']],
    stuck: [[880.00, 0.00, 0.12, 0.16, 'square'], [880.00, 0.20, 0.12, 0.16, 'square']],
    approve: [[523.25, 0.00, 0.14, 0.18, 'triangle'], [659.25, 0.14, 0.14, 0.18, 'triangle'], [783.99, 0.28, 0.14, 0.18, 'triangle'], [1046.50, 0.42, 0.26, 0.20, 'sine']]
  };
  function saveSeen() {
    var arr = Array.from(seen).slice(-MAX_SEEN);
    seen = new Set(arr);
    try { localStorage.setItem(SEEN_KEY, JSON.stringify(arr)); } catch (e) {}
  }
  function getCtx() {
    if (!ctx) {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      ctx = new AC();
    }
    return ctx;
  }
  function updateButton() {
    if (!button) return;
    if (!enabled) { button.textContent = '🔕 手机铃铛：关'; button.style.opacity = '0.72'; }
    else if (!unlocked) { button.textContent = '🔔 点此开启手机铃铛'; button.style.opacity = '1'; }
    else { button.textContent = '🔔 手机铃铛：开'; button.style.opacity = '1'; }
  }
  function tone(c, freq, delay, duration, volume, type) {
    var osc = c.createOscillator(), gain = c.createGain();
    var at = c.currentTime + delay;
    osc.type = type || 'sine';
    osc.frequency.setValueAtTime(freq, at);
    gain.gain.setValueAtTime(0.0001, at);
    gain.gain.exponentialRampToValueAtTime(volume || 0.16, at + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + duration);
    osc.connect(gain); gain.connect(c.destination);
    osc.start(at); osc.stop(at + duration + 0.03);
  }
  async function unlock(playTest) {
    var c = getCtx();
    if (!c) return false;
    try { await c.resume(); } catch (e) {}
    unlocked = c.state === 'running';
    updateButton();
    if (unlocked && playTest) play('in', true);
    return unlocked;
  }
  function play(kind, force) {
    if (!force && !enabled) return false;
    var c = getCtx();
    if (!c || c.state !== 'running') { updateButton(); return false; }
    var pattern = PATTERNS[kind] || PATTERNS.in;
    pattern.forEach(function (p) { tone(c, p[0], p[1], p[2], p[3], p[4]); });
    return true;
  }
  function once(key, kind) {
    key = String(key || '');
    if (!key || seen.has(key)) return false;
    seen.add(key); saveSeen();
    return play(kind, false);
  }
  function readToken() {
    try {
      if (typeof CFG !== 'undefined' && CFG && CFG.token) return String(CFG.token);
    } catch (e) {}
    try {
      var q = new URLSearchParams(location.search);
      var qt = q.get('token') || q.get('tok') || '';
      if (qt) return qt;
    } catch (e) {}
    var keys = ['codex_console_token', 'tntstar_console_token', 'console_token', 'MASTER_TOKEN'];
    for (var i = 0; i < keys.length; i++) {
      try {
        var v = localStorage.getItem(keys[i]) || sessionStorage.getItem(keys[i]);
        if (v) return String(v);
      } catch (e) {}
    }
    return '';
  }
  function messageCategory(m) {
    var kind = String((m && m.kind) || '').toLowerCase();
    var from = String((m && m.from) || '').toLowerCase();
    var body = String((m && m.body) || '');
    var ref = String((m && m.ref) || '').toLowerCase();
    if (kind === 'ack') return '';
    if (from === 'boss') {
      if ((kind === 'answer' || ref === 'boss-via-phone') &&
          /(允许|同意|批准|通过|确认|^1\b|approve)/i.test(body)) return 'approve';
      return '';
    }
    if (/^DONE\s+#/i.test(body) && /\bPASS\b/i.test(body)) return 'done';
    if (/^DONE\s+#/i.test(body) && /\bFAIL\b/i.test(body)) return 'fail';
    if (kind === 'answer' || kind === 'question' || kind === 'note' || kind === 'task' || kind === 'warning') return 'in';
    return '';
  }
  async function pollFeed() {
    if (feedBusy) return;
    feedBusy = true;
    try {
      var headers = { Accept: 'application/json' };
      var token = readToken();
      if (token) { headers['X-Coord-Token'] = token; headers['X-Auth-Token'] = token; headers['X-Console-Token'] = token; }
      var r = await fetch('/owner-feed?limit=80', { headers: headers, credentials: 'same-origin', cache: 'no-store' });
      if (!r.ok) return;
      var data = await r.json();
      var items = (data && data.items) || [];
      var msgs = [];
      items.forEach(function (it) { (it.msgs || []).forEach(function (m) { msgs.push(m); }); });
      msgs.sort(function (a, b) { return Number(a.msg_id || 0) - Number(b.msg_id || 0); });
      var maxId = msgs.reduce(function (n, m) { return Math.max(n, Number(m.msg_id || 0)); }, 0);
      var rawLast = localStorage.getItem(LAST_ID_KEY);
      if (rawLast === null) { localStorage.setItem(LAST_ID_KEY, String(maxId)); return; }
      var lastId = Number(rawLast || 0);
      msgs.forEach(function (m) {
        var id = Number(m.msg_id || 0);
        if (!id || id <= lastId) return;
        var kind = messageCategory(m);
        if (kind) once('auto:' + id + ':' + kind, kind);
      });
      if (maxId > lastId) localStorage.setItem(LAST_ID_KEY, String(maxId));
    } catch (e) {
    } finally {
      feedBusy = false;
    }
  }
  function startFeedPolling() {
    if (feedTimer) return;
    setTimeout(pollFeed, 1200);
    feedTimer = setInterval(pollFeed, 4000);
  }

  function addButton() {
    if (button || !document.body) return;
    button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('data-tntstar-bell-toggle', '1');
    button.style.cssText = 'position:fixed;right:10px;bottom:calc(130px + env(safe-area-inset-bottom));z-index:2147483647;border:1px solid rgba(255,255,255,.32);border-radius:999px;padding:8px 12px;background:#111827;color:#fff;font:600 13px -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.25)';
    button.addEventListener('click', function (ev) {
      ev.preventDefault(); ev.stopPropagation();
      if (!enabled) { enabled = true; localStorage.setItem(ENABLED_KEY, '1'); unlock(true); }
      else if (!unlocked) { unlock(true); }
      else { enabled = false; localStorage.setItem(ENABLED_KEY, '0'); updateButton(); }
    });
    document.body.appendChild(button);
    updateButton();
  }
  document.addEventListener('pointerdown', function () { if (enabled && !unlocked) unlock(false); }, { capture: true, passive: true });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', addButton, { once: true });
  else addButton();
  startFeedPolling();
  window.TntBell = { play: play, once: once, unlock: unlock, patterns: PATTERNS, pollFeed: pollFeed };
})();
