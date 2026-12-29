"""End-to-end test of the two-phone version (tasks/a-gentle-mole-phones.html): one phone hosts, the other joins.
Runs a local PeerJS server (node package `peer`, path given by PEER_MODULES) and a static web server, then plays a
whole Standard session with random taps on both phones.
usage: python3 sim_phones.py OUTDIR      env: SEED, PEER_MODULES (folder containing node_modules/peer)
Checks: no page errors; the joining phone only ever receives Player B's turns (never a role in a shared view before
the game ends); the game frame is hidden on the host after Start; a dropped connection recovers mid-game; both phones
get the session file; the Standard defaults (no practice, no instructions, 10★, 20 rounds)."""
import sys, os, json, random, time, subprocess, csv, io
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True); random.seed(int(os.environ.get('SEED', 5)))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
PM = os.environ.get('PEER_MODULES', '/tmp/pj')
PEER_JS = "const e=require('express'),{ExpressPeerServer}=require('peer');const a=e();const s=a.listen(9123,'127.0.0.1');a.use('/',ExpressPeerServer(s,{path:'/'}));console.log('peer up')"
peer = subprocess.Popen(['node', '-e', PEER_JS], cwd=PM, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
web = subprocess.Popen([sys.executable, '-m', 'http.server', '8771', '--bind', '127.0.0.1'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1.5)
Q = 'peerhost=127.0.0.1&peerport=9123&peerpath=/&peersecure=0&fast=1'
URL = f'http://localhost:8771/tasks/a-gentle-mole-phones.html?{Q}'
errors, leaks, notes = [], [], {}
def watch(pg, tag):
    pg.on('pageerror', lambda e: errors.append(f'{tag} {e}'))
    pg.on('console', lambda m: m.type == 'error' and '/img/card-' not in ((m.location or {}).get('url') or '') and 'favicon' not in ((m.location or {}).get('url') or '') and errors.append(f'{tag} console {m.text}'))
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--disable-features=WebRtcHideLocalIpsWithMdns'])
    H = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, accept_downloads=True).new_page(); watch(H, 'host')
    J = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, accept_downloads=True).new_page(); watch(J, 'join')
    H.goto(URL); time.sleep(.5); H.screenshot(path=f'{OUT}/host_home.png')
    H.tap('#hostBtn')
    code = None
    for _ in range(60):
        code = H.evaluate('window.DA_PHONES.code'); eng = [f for f in H.frames if 'room=' in f.url]
        if code and eng and eng[0].locator('#l_pidA').count(): break
        time.sleep(.25)
    eng = [f for f in H.frames if 'room=' in f.url][0]
    time.sleep(.5); H.screenshot(path=f'{OUT}/host_lobby.png'); notes['code'] = code
    J.goto(f'http://localhost:8771/tasks/a-gentle-mole-phones.html?join={code}&{Q}'); time.sleep(.4); J.screenshot(path=f'{OUT}/join_form.png')
    J.fill('#pid', 'P02'); J.tap('#goJoin')
    for _ in range(80):
        if eng.locator('#stB .ok').count(): break
        time.sleep(.25)
    notes['partner_status'] = eng.inner_text('#stB'); notes['pidB_filled'] = eng.input_value('#l_pidB')
    H.screenshot(path=f'{OUT}/host_lobby_joined.png'); J.screenshot(path=f'{OUT}/join_waiting.png')
    eng.fill('#l_pidA', 'P01')
    if os.environ.get('GAMES'):   # shorter session for quick checks: Custom with N games (other settings = Standard)
        eng.click('#customBtn'); time.sleep(.3); eng.fill('#s_nGames', os.environ['GAMES']); notes['custom_defaults'] = {k: eng.input_value('#s_' + k) for k in ['rounds', 'target']} | {k: eng.is_checked('#s_' + k) for k in ['practice', 'instructions']}; eng.click('#startBtn')
    else: eng.click('#quickBtn')
    time.sleep(.6)
    notes['engine_hidden_after_start'] = H.evaluate("[...document.querySelectorAll('iframe')].find(f => f.src.includes('room=')).className")
    hands = {'A': (H, lambda: next(f for f in H.frames if 'seat=A' in f.url)), 'B': (J, lambda: next(f for f in J.frames if 'seat=B' in f.url))}
    t0 = time.time(); shots = set(); dropped = False; taps = {'A': 0, 'B': 0}
    def shot(pg, tag):
        if tag not in shots: shots.add(tag); pg.screenshot(path=f'{OUT}/{tag}.png')
    while time.time() - t0 < 900:
        if H.locator('#bar:not(.hidden)').count():
            hb = globals().setdefault('_host_bar_at', time.time())
            if J.locator('#bar:not(.hidden)').count() or time.time() - hb > 20: break
        g = eng.evaluate('(DA.state().G) || {}')
        if time.time() - globals().get('_lastlog', 0) > 4:
            globals()['_lastlog'] = time.time()
            def ptxt(fr):
                try: return fr().evaluate("(document.querySelector('#panel')||{}).innerText||''")[:70].replace('\n', ' | ')
                except Exception as e: return 'ERR ' + str(e)[:40]
            st = {'t': round(time.time() - t0), 'g': g.get('idx'), 'r': g.get('t'), 'over': g.get('over'),
                  'hostConn': H.evaluate('!!(DA_PHONES.conn && DA_PHONES.conn.open)'), 'joinConn': J.evaluate('!!(DA_PHONES.conn && DA_PHONES.conn.open)'),
                  'pending': H.evaluate('Object.keys(DA_PHONES.pending)'), 'A': ptxt(hands['A'][1]), 'B': ptxt(hands['B'][1]),
                  'eng': eng.evaluate("(document.querySelector('#panel')||{}).innerText||''")[:60].replace('\n', ' | '),
                  'bars': [H.locator('#bar:not(.hidden)').count(), J.locator('#bar:not(.hidden)').count()]}
            open(f'{OUT}/progress.log', 'a').write(json.dumps(st) + '\n')
        if not dropped and g.get('idx') == 2 and g.get('t') == 3:
            J.evaluate('window.DA_PHONES.conn.close()'); dropped = True; time.sleep(.3); shot(J, 'join_dropped'); notes['drop_at'] = (g.get('idx'), g.get('t')); continue
        acted = False
        for x, (pg, fr) in hands.items():
            try: f = fr()
            except StopIteration: continue
            p = f.locator('#panel')
            if not p.count(): continue
            if p.locator('.dot').count():
                n = random.randint(1, 10); p.locator(f'.dot[data-n="{n}"]').tap(); p.locator('button.primary').tap(); taps[x] += 1; acted = True; shot(pg, f'{x}_question')
            else:
                bs = p.locator('.btnrow button:not([disabled])')
                if bs.count():
                    txt = f.inner_text('#panel')
                    tag = 'pick' if p.locator('.btnrow.cards').count() else 'result' if 'Failed so far' in txt else 'chip' if 'sabotage' in txt.lower() or 'chip' in txt.lower() else 'showdown' if 'Showdown' in txt else 'other'
                    shot(pg, f'{x}_{tag}')
                    bs.nth(random.randrange(bs.count())).tap(); taps[x] += 1; acted = True
        time.sleep(.05 if acted else .12)
    time.sleep(1)
    shot(H, 'host_end'); shot(J, 'join_end')
    rows = eng.evaluate('DA.rows')
    for x, (pg, fr) in hands.items():
        for m in fr().evaluate('DA.labLog || []'):
            v = m.get('view') or {}
            if v.get('shared') and not v.get('revealed') and any(v.get('roles') or []): leaks.append((x, 'roles in shared view', m.get('id')))
            if v and not v.get('shared') and v.get('me') is not None and v.get('me') != (0 if x == 'A' else 1): leaks.append((x, 'other player view', m.get('id')))
    notes['B_msgs'] = len(fr().evaluate('DA.labLog || []'))
    files = {}
    for x, pg in (('host', H), ('join', J)):
        if pg.locator('#bar:not(.hidden)').count():
            notes[x + '_on_top_of_save'] = pg.evaluate("(()=>{const b=document.querySelector('#saveBtn').getBoundingClientRect(); const e=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2); return [e.tagName, e.id || e.className, Math.round(b.y), innerHeight]})()")
            print(x, 'on top of Save:', notes[x + '_on_top_of_save'], pg.evaluate("[...document.querySelectorAll('iframe')].map(f => [f.className, getComputedStyle(f).zIndex, getComputedStyle(f).opacity])"), flush=True)
            with pg.expect_download(timeout=8000) as d: pg.tap('#saveBtn', timeout=5000)
            p = os.path.join(OUT, f'{x}_' + d.value.suggested_filename); d.value.save_as(p); files[x] = p
    br.close()
finally:
    peer.terminate(); web.terminate()
ev = {}
for r in rows: ev[r['event']] = ev.get(r['event'], 0) + 1
saved = {}
for x, p in files.items():
    rs = list(csv.DictReader(open(p)))
    saved[x] = {'file': os.path.basename(p), 'rows': len(rs), 'practice_rows': sum(r['is_practice'] == '1' for r in rs),
                'settings': {k: rs[0].get(k) for k in ['target', 'rounds', 'practice_on', 'instructions_on', 'role_mode', 'n_games']}}
res = {'errors': errors[:10], 'n_errors': len(errors), 'leaks': leaks[:10], 'taps': taps, 'notes': notes, 'files': saved,
       'events': {k: ev.get(k) for k in ['game_end', 'showdown', 'role_card', 'instructions', 'shared_continue', 'round_restart', 'susp_showdown', 'susp_end']},
       'same_file_on_both': len(files) == 2 and open(files['host']).read() == open(files['join']).read(), 'elapsed': round(time.time() - t0)}
print(json.dumps(res, indent=1)); json.dump(res, open(os.path.join(OUT, 'result.json'), 'w'), indent=1)
