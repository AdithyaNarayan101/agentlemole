'use strict';
/* =====================================================================
   LAB LAYER — A Gentle Mole with a table screen and one phone per player.
   The same page runs in two modes:
     table  (no ?seat): runs the game; shows the shared screens; sends each private turn to the right phone.
     phone  (?seat=A or ?seat=B): shows that player's private turns and sends the answers back.
   Everything above this layer is the pass-and-play game (see build_lab.py). This layer replaces:
     ask     → send the turn to the phone and wait for its answer (the phone times the response itself)
     each    → both players take their private turns at the same time
     handTo  → nothing to hand over
     shared  → also tells both phones a shared moment is coming
     cont    → a shared screen (instructions, results, game over) is shown on BOTH phones and moves on when both
               players tap Continue; the table only displays it, so after setup nobody needs to touch the table
   Two transports (the game code is the same):
     server (lab kit): the laptop's server.py relays messages (/events, /send, /reply, /save).
     p2p (?p2p=1, the two-phone version): this page runs inside a frame of a-gentle-mole-phones.html, which relays
       messages by postMessage and, between the phones, over a direct WebRTC connection. The host phone runs the game
       (table mode, in an invisible frame) and its own hand; the other phone is the second hand.
   Privacy: the table only ever renders the public view (pubView). It doesn't say which player is still answering,
   so how long a partner takes stays private, as in pass and play.
   ===================================================================== */
const SEAT = (QS.get('seat') || '').toUpperCase();
const HAND = SEAT === 'A' || SEAT === 'B';
const P2P = QS.get('p2p') === '1';
let post = async (path, body, tries = 1) => {
  for (let i = 0; i < tries; i++) {
    try { const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); if (r.ok) return await r.json(); } catch (e) { }
    await new Promise(r => setTimeout(r, 400 * (i + 1)));
  }
  return null;
};
let LIVE = false, CONN = { T: false, A: false, B: false }, NET = { ip: location.hostname, port: location.port || '80' };
let listen = function (seat, onMsg) {
  const es = new EventSource('/events?seat=' + seat);
  es.onopen = () => { LIVE = true; netBadge(); };
  es.onerror = () => { LIVE = false; netBadge(); };
  es.onmessage = e => { let m; try { m = JSON.parse(e.data); } catch (_) { return; } onMsg(m); };
  return es;
};
if (P2P) {   // relay through the two-phone page that holds this frame
  post = async (path, body) => { parent.postMessage({ labPost: path, body }, location.origin); return { delivered: true }; };
  listen = function (seat, onMsg) {
    window.addEventListener('message', e => { if (e.origin === location.origin && e.data && e.data.labMsg) onMsg(e.data.labMsg); });
    parent.postMessage({ labReady: seat }, location.origin); LIVE = true; return null;
  };
}
document.body.insertAdjacentHTML('beforeend', '<div id="labnet" aria-live="polite"></div>');
function netBadge() {
  const b = $('#labnet'); if (!b) return;
  if (HAND) { b.innerHTML = `Player ${SEAT} <i class="${LIVE ? 'on' : ''}"></i>`; return; }
  b.innerHTML = `${LIVE ? '' : '<b>server?</b> '}📱 A <i class="${CONN.A ? 'on' : ''}"></i> B <i class="${CONN.B ? 'on' : ''}"></i>`;
}
const phoneURL = x => `http://${NET.ip}:${NET.port}/${x}`;

if (!HAND) {
  /* ---------------- TABLE ---------------- */
  document.body.classList.add('lab-table');
  const waiters = new Map(); let askSeq = 0;
  const names = () => [P[0].pid || '', P[1].pid || ''];
  const topOf = () => G ? { counter: `${G.isPractice ? 'Practice' : 'Game ' + G.idx + '/' + S.nGames} · Round ${G.t}/${G.T}`, fs: G.fs, target: S.target } : null;
  listen('T', m => {
    if (m.type === 'presence') { CONN = m.on; if (m.ip) { NET.ip = m.ip; NET.port = String(m.port); NET.known = true; } if (m.pidB && $('#l_pidB') && !$('#l_pidB').value) $('#l_pidB').value = m.pidB; netBadge(); lobbyRefresh(); }
    else if (m.type === 'answer') { const w = waiters.get(m.id); if (w) { waiters.delete(m.id); w.resolve(m.result); } }
    else if (m.type === 'note' && SESSION.id && G) logRow(m.seat === 'B' ? 1 : 0, { event: 'phone_' + m.what, detail: 'reported by the phone' });
  });
  if (!P2P) fetch('/status').then(r => r.json()).then(m => { CONN = m.on; NET.ip = m.ip; NET.port = String(m.port); NET.known = true; netBadge(); lobbyRefresh(); })
    .catch(() => { $('#screen').insertAdjacentHTML('afterbegin', `<div class="card" style="border-color:var(--fail)"><b>The lab server isn't running.</b> Start it with <code>python3 server.py</code> in the lab folder, then open <code>http://localhost:8000/table</code>.</div>`); });

  const waitHTML = `<div class="labwait"><div class="big">📱</div><h2>Private turns</h2><p class="prompt">Both players: use <b>your own phone</b> now, and keep its screen to yourself.</p><p class="small muted">The table moves on when you're both done.</p></div>`;
  function showWaiting(where) {
    const want = where === 'game' && G ? 'game' : 'card';
    if (document.querySelector('#panel .labwait') && document.body.dataset.wait === want) return;
    if (want === 'game') gameScreen(pubView()); else cardScreen();
    document.body.dataset.wait = want; panel().innerHTML = waitHTML;
  }
  // the shared view with nothing private in it: both roles stay blank until the game is over
  const safePub = () => { const v = pubView(); if (!v.revealed) v.roles = [null, null]; return v; };
  function sendAsk(p, kind, args, where, view) {
    const id = ++askSeq, seat = AB(p);
    const msg = { type: 'ask', id, kind, where, args, view, S, names: names(), top: topOf() };
    let done = false;
    const answer = new Promise(res => waiters.set(id, { resolve: v => { done = true; res(v); } }));
    post('/send', { to: seat, msg }, 5);
    return { answer, cancel: () => { if (!done) { waiters.delete(id); post('/send', { to: seat, msg: { type: 'cancel', id } }, 3); } } };
  }
  // a private turn: on player p's phone
  ask = async function (p, kind, args, where = 'game') {
    (DA.debug.asks = DA.debug.asks || []).push({ g: G && G.idx, t: G && G.t, p, kind, role: G ? roleOf(p) : '' });
    showWaiting(where);
    const a = sendAsk(p, kind, args, where, where === 'game' && G ? privView(p) : null);
    try { return await guard(a.answer); } finally { a.cancel(); }
  };
  // a shared screen: shown here (display only) and on both phones; it moves on when both players have tapped Continue.
  // Returns the later of the two answers (when the game moved on); each player's own timing is logged as shared_continue.
  cont = async function (html, label = 'Continue') {
    delete document.body.dataset.wait;
    if (!$('#panel')) cardScreen();
    panel().innerHTML = html + `<p class="small muted labready">📱 Both players: tap <b>${label}</b> on your phone.</p>`;
    const onGame = !!($('#board') && G);
    const board = onGame && G.rounds.length ? { result: G.rounds[G.rounds.length - 1].F } : {};
    const asks = [0, 1].map(p => sendAsk(p, 'cont', { html, label, board }, onGame ? 'shared' : 'card', onGame ? safePub() : null));
    try {
      const rs = await guard(Promise.all(asks.map(x => x.answer)));
      rs.forEach((r, p) => logRow(p, { event: 'shared_continue', detail: label, ...RT(r) }));
      return rs[0].rt >= rs[1].rt ? rs[0] : rs[1];
    } finally { asks.forEach(x => x.cancel()); }
  };
  each = async function (fn) { const out = []; await Promise.all([0, 1].map(async p => { out[p] = await fn(p); })); return out; };
  handTo = async function () { holder = -1; };
  shared = async function (where = 'game', board = {}) {
    delete document.body.dataset.wait;
    if (where === 'game') gameScreen(pubView(), board); else cardScreen();
    onScreen = { p: -1, where };
    [0, 1].forEach(p => post('/send', { to: AB(p), msg: { type: 'idle', view: G ? privView(p) : null, S, names: names(), top: topOf() } }));
  };
  timeoutNotice = async function () { };              // shown on the phone instead (it would reveal the choice here)
  const _download = download;
  download = function (name, text) { if (!P2P) _download(name, text); post('/save', { name, text }, 5); };   // two phones: the page around this frame offers the file
  const _end = endSession;
  endSession = function (reason) {
    const was = SESSION.ended; _end(reason); if (was) return;
    [0, 1].forEach(p => post('/send', { to: AB(p), msg: { type: 'show', names: names(), S, html: `<h2>Session over — your debrief</h2><p class="small muted">Private: ${NAME(p)} only.</p>${playerSummary(p)}` } }, 5));
  };
  // lobby: the pass-and-play start page, plus a QR code and status for each phone
  const _landing = landingScreen;
  landingScreen = function () {
    _landing();
    if (P2P) return p2pLobby();
    const sh = $('.shades, .hqcards'); if (sh) sh.remove();
    const sub = $('.hqsub'); if (sub) sub.innerHTML = 'Two players, two phones, <b>one table</b>.';
    const br = $('.hqbrief'); if (br) br.innerHTML = 'Each player scans their code with their own phone (same Wi-Fi as this laptop). Private turns happen on the phones; results appear here, on the table screen.';
    const ids = $('.hqids'); if (ids) ids.insertAdjacentHTML('beforebegin', `<div class="seats">${['A', 'B'].map(x => `<div class="seatbox"><div class="who">PLAYER ${x}</div><div class="qr" id="qr${x}"></div><div class="url" id="url${x}"></div><div class="st" id="st${x}"></div></div>`).join('')}</div>`);
    const ft = $('.hqfoot'); if (ft) ft.innerHTML = 'LAB SESSION · Data is saved on this laptop (data folder) and downloaded here';
    lobbyRefresh();
  };
  // two phones: this phone hosts (Player A); the partner joins with the code or the QR code
  const ROOM = QS.get('room') || '', JOIN = QS.get('join_url') || '';
  function p2pLobby() {
    ['.shades', '.hqcards'].forEach(q => { const e = $(q); if (e) e.remove(); });
    const sub = $('.hqsub'); if (sub) sub.innerHTML = 'Two phones. You are <b>hosting</b>.';
    const br = $('.hqbrief'); if (br) br.innerHTML = 'Your partner opens the game on their phone, taps <b>Join</b> and enters this code (or scans the QR code). You are Player A.';
    if (!ROOM && br) br.innerHTML = 'Your partner\'s phone is connected. You are Player A: enter the IDs and start.';   // local version: the phones already connected by QR handshake
    const ids = $('.hqids'); if (ids) ids.insertAdjacentHTML('beforebegin', ROOM ? `<div class="seats one"><div class="seatbox"><div class="who">JOIN CODE</div><div class="room" id="roomCode">${esc(ROOM)}</div><div class="qr" id="qrJoin"></div><div class="st" id="stB"></div></div></div>`
      : `<div class="seats one"><div class="seatbox"><div class="who">PARTNER</div><div class="st" id="stB"></div></div></div>`);
    const la = $('#l_pidA'); if (la) la.parentElement.firstChild.textContent = 'YOU (PLAYER A) ';
    const lb = $('#l_pidB'); if (lb) lb.parentElement.firstChild.textContent = 'PARTNER (PLAYER B) ';
    const ft = $('.hqfoot'); if (ft) ft.innerHTML = 'TWO PHONES · Nothing is uploaded · You\'ll get the data file to save at the end';
    const q = $('#qrJoin'); if (q && JOIN && typeof qrcode === 'function') { const c = qrcode(0, 'M'); c.addData(JOIN); c.make(); q.innerHTML = c.createSvgTag({ cellSize: 4, margin: 2, scalable: true }); }
    lobbyRefresh();
  }
  function lobbyRefresh() {
    if (P2P) { const st = $('#stB'); if (st) st.innerHTML = CONN.B ? '<span class="ok">● partner connected</span>' : '<span class="no">○ waiting for your partner…</span>'; const w = $('#labGate'); if (w) gateRefresh(); return; }
    ['A', 'B'].forEach(x => {
      const q = $('#qr' + x), u = $('#url' + x), st = $('#st' + x); if (!q) return;
      const url = phoneURL(x);
      if (q.dataset.url !== url && typeof qrcode === 'function') { const c = qrcode(0, 'M'); c.addData(url); c.make(); q.innerHTML = c.createSvgTag({ cellSize: 4, margin: 2, scalable: true }); q.dataset.url = url; }
      u.textContent = url.replace(/^http:\/\//, '');
      st.innerHTML = CONN[x] ? '<span class="ok">● phone connected</span>' : '<span class="no">○ waiting for phone…</span>';
    });
    const m = $('#lobbyMsg'); if (m && NET.known) m.textContent = NET.ip === '127.0.0.1' ? "This laptop doesn't seem to be on a network: phones won't be able to connect." : '';
    const w = $('#labGate'); if (w) gateRefresh();
  }
  // start only when both phones are connected (or the experimenter says so)
  const _launch0 = launch;
  const _launch = () => { if (P2P) parent.postMessage({ labStarted: 1 }, location.origin); _launch0(); };
  launch = function () {
    if (CONN.A && CONN.B) return _launch();
    const o = $('#overlay'); o.style.display = 'flex';
    $('#overlayCard').innerHTML = `<div id="labGate"><h2>Waiting for phones</h2><p id="gateSt"></p><p class="small muted">The game starts by itself when both phones are connected.</p><div class="btnrow"><button class="btn" id="gateBack">Back</button><button class="btn" id="gateAnyway">Start anyway</button></div></div>`;
    $('#gateBack').onclick = () => { o.style.display = 'none'; };
    $('#gateAnyway').onclick = () => { o.style.display = 'none'; _launch(); };
    gateRefresh();
  };
  function gateRefresh() {
    const st = $('#gateSt'); if (!st) return;
    st.innerHTML = P2P ? (CONN.B ? 'Partner: <b style="color:var(--pass)">connected</b>' : `Partner: <b>not yet</b> — they join with code <b>${esc(ROOM)}</b>`)
      : ['A', 'B'].map(x => `Player ${x}: ${CONN[x] ? '<b style="color:var(--pass)">connected</b>' : `<b>not yet</b> — open <code>${phoneURL(x).replace(/^http:\/\//, '')}</code>`}`).join('<br>');
    if (CONN.A && CONN.B) { $('#overlay').style.display = 'none'; _launch(); }
  }
  if (P2P) {
    pause = function () { };      // the host phone's screen may lock; the game waits for answers instead of pausing
    window.addEventListener('message', e => { if (e.origin === location.origin && e.data && e.data.labCmd === 'end') endSession('ended by the host'); });
  }
  netBadge();
  if (QS.get('mode') === 'custom') setupScreen(); else landingScreen();
} else {
  /* ---------------- PHONE ---------------- */
  document.body.classList.add('lab-hand');
  currentPhase = 'hand';                                  // the phone never pauses the game; the table does
  let cur = null;
  const applyCtx = m => { if (m.S) S = Object.assign({}, S, m.S); if (m.names) { P[0].pid = m.names[0] || ''; P[1].pid = m.names[1] || ''; } };
  function setTop(m) {
    if (!m.top) { $('#top').classList.add('hidden'); return; }
    $('#top').classList.remove('hidden'); $('#counter').textContent = m.top.counter;
    $('#score').innerHTML = `<span class="lbl">Failed </span><span style="color:var(--fail)">${m.top.fs}★</span> / ${m.top.target}★`; $('#progFill').style.width = '0';
  }
  function screenFor(m, board = {}) {
    if (m.view) { gameScreen(m.view, board); setTop(m); if (m.view.shared) { const c = $('#board .tbl + .small.muted'); if (c) c.textContent = '👀 Shared: your partner sees the same screen'; } } else { cardScreen(m.args && m.args.cls || ''); $('#top').classList.add('hidden'); }
  }
  const lookUp = (m, what) => { screenFor(m); panel().innerHTML = `<div class="labwait"><div class="big">${what === 'done' ? '✓' : '👀'}</div><h2>${what === 'done' ? 'Done' : 'Get ready'}</h2><p class="prompt">${what === 'done' ? 'Waiting for your partner…' : 'Results coming up.'}</p></div>`; };
  async function onAsk(m) {
    if (cur === m.id) return;                           // the same question again after a reconnect: it's still on screen
    applyCtx(m);
    if (abortCtl) abortCtl.reject(new Abort('replaced'));
    newAbortCtl(); cur = m.id; keyHandler = null;
    screenFor(m, (m.args && m.args.board) || {});
    try {
      const r = await runAsk(m.kind, m.args);
      if (cur !== m.id) return;
      if (r.timedOut) { panel().innerHTML = `<h2>⏱ Time's up</h2><p class="prompt">Time ran out, so you ${(m.args.timer && m.args.timer.what) || 'took the default choice'}.</p>`; await sleep(dur(1200)); }
      const result = { value: r.value, rt: r.rt, input: r.input, onset: r.onset, t: r.t, timedOut: !!r.timedOut, scale: r.scale };
      panel().innerHTML = '<p class="prompt">Sending…</p>';
      const ok = await post('/reply', { seat: SEAT, msg: { type: 'answer', id: m.id, result } }, 8);
      if (cur !== m.id) return;
      cur = null; abortCtl = null;
      if (ok) lookUp(m, 'done'); else panel().innerHTML = `<h2>Can't reach the table</h2><p class="prompt">${P2P ? 'Check your connection. Your turn will come back when the phones reconnect.' : 'Check the Wi-Fi, then reload this page. Your turn will come back.'}</p>`;
    } catch (e) { if (!(e instanceof Abort)) throw e; }
  }
  DA.labLog = [];
  listen(SEAT, m => {
    DA.labLog.push(m); if (DA.labLog.length > 2000) DA.labLog.shift();
    if (m.type === 'hello') { LIVE = true; netBadge(); if (!cur && !$('#panel .labwait, #panel .btnrow')) { cardScreen(); panel().innerHTML = `<div class="labwait"><div class="big">📱</div><h2>Player ${SEAT}</h2><p class="prompt">${P2P ? 'Connected. Keep this screen to yourself. The game starts when the host taps Start.' : 'Connected. Keep this screen to yourself. The game starts when the experimenter presses Start on the table.'}</p></div>`; } }
    else if (m.type === 'ask') onAsk(m);
    else if (m.type === 'cancel') { if (cur === m.id) { cur = null; if (abortCtl) abortCtl.reject(new Abort('cancel')); abortCtl = null; cardScreen(); panel().innerHTML = `<div class="labwait"><div class="big">⏸</div><h2>Paused</h2><p class="prompt">The table paused the game. This round will start again.</p></div>`; } }
    else if (m.type === 'idle') { if (cur) return; applyCtx(m); lookUp(m, 'look'); }
    else if (m.type === 'show') { cur = null; if (abortCtl) abortCtl.reject(new Abort('end')); abortCtl = null; applyCtx(m); cardScreen(); $('#top').classList.add('hidden'); panel().innerHTML = m.html; }
  });
  document.addEventListener('visibilitychange', () => post('/reply', { seat: SEAT, msg: { type: 'note', what: document.hidden ? 'hidden' : 'visible' } }));
  cardScreen(); panel().innerHTML = `<div class="labwait"><div class="big">📱</div><h2>Player ${SEAT}</h2><p class="prompt">Connecting to the table…</p></div>`;
  netBadge();
}
