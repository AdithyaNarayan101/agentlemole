"""End-to-end test of the lab kit: real server, a table page and two phone pages.
usage: python3 sim_lab.py OUTDIR [--games=N] [--time-limit=S] [--probes]
Checks: the session completes; private turns reach the right phone and never the table; the table never shows roles
(before a game ends), chips or private prompts; a pause cancels and re-sends turns; a phone reload gets its turn back;
data files are saved on the server; no page errors."""
import sys, os, json, random, time, subprocess, shutil, glob, csv
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True); random.seed(int(os.environ.get('SEED', 7)))
ARG = lambda n: next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--' + n + '=')), None)
LAB = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'lab')); PORT = int(os.environ.get('PORT', 8765))
DATA = os.path.join(LAB, 'data'); shutil.rmtree(DATA, ignore_errors=True)
srv = subprocess.Popen([sys.executable, os.path.join(LAB, 'server.py'), str(PORT)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
time.sleep(1.2)
base = f'http://localhost:{PORT}'
errors, leaks, notes = [], [], {}
PRIVATE = ['Support or sabotage', "You're the Mole", 'you are <span', 'Your chip', 'Fail on purpose', 'Do you audit', 'Hide, or', 'How likely', '🔒 Private']
try:
  with sync_playwright() as pw:
    br = pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])
    tctx = br.new_context(viewport={'width': 1280, 'height': 820}, accept_downloads=True)
    T = tctx.new_page(); T.on('pageerror', lambda e: errors.append('T ' + str(e)))
    T.on('download', lambda d: d.save_as(os.path.join(OUT, d.suggested_filename)))
    phones = []
    for x in 'AB':
      c = br.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
      pg = c.new_page(); pg.on('pageerror', lambda e, x=x: errors.append(x + ' ' + str(e))); phones.append(pg)
    T.goto(base + '/table?fast=1'); time.sleep(.6); T.screenshot(path=os.path.join(OUT, 'table_lobby_empty.png'))
    for x, pg in zip('AB', phones): pg.goto(f'{base}/{x}?fast=1')
    time.sleep(1.0); T.screenshot(path=os.path.join(OUT, 'table_lobby.png')); phones[0].screenshot(path=os.path.join(OUT, 'phone_waiting.png'))
    notes['lobby_status'] = T.inner_text('.seats')
    T.fill('#l_pidA', os.environ.get('PIDA', 'P01')); T.fill('#l_pidB', os.environ.get('PIDB', 'P02'))
    if ARG('games') or ARG('time-limit') or '--probes' in sys.argv:
      T.click('#customBtn')
      if ARG('games'): T.fill('#s_nGames', ARG('games'))
      if ARG('time-limit'): T.fill('#s_timeLimit', ARG('time-limit'))
      if '--probes' in sys.argv: T.locator('#s_probes').set_checked(True)
      T.click('#startBtn')
    else: T.click('#quickBtn')
    idle_on = {}; table_clicks = 0; t0 = time.time(); shots = set(); paused = reloaded = False; asked = {'A': 0, 'B': 0}
    def shot(pg, tag):
      if tag not in shots: shots.add(tag); pg.screenshot(path=os.path.join(OUT, tag + '.png'), full_page=True)
    while time.time() - t0 < 600:
      if T.locator('#dlAll').count(): break
      st = T.evaluate('DA.state()'); g = st.get('G') or {}
      # table privacy
      if T.locator('#panel').count():
        html = T.inner_html('#screen')
        for w in PRIVATE:
          if w in html: leaks.append((w, g.get('idx'), g.get('t')))
        if T.locator('#board .rolecard').count() and not g.get('over'): leaks.append(('role badge', g.get('idx'), g.get('t')))
      if not paused and g.get('idx') == 1 and g.get('t') == 2 and T.locator('#panel .labwait').count():
        T.keyboard.press('p'); time.sleep(.4); shot(T, 'table_paused'); shot(phones[0], 'phone_paused'); notes['phone_on_pause'] = phones[0].inner_text('#panel')[:80]
        T.click('#resumeBtn'); paused = True; time.sleep(.3); continue
      acted = False
      for x, pg in zip('AB', phones):
        p = pg.locator('#panel')
        if not p.count(): continue
        if not reloaded and x == 'A' and g.get('idx') == 2 and p.locator('.btnrow button:not([disabled])').count():
          before = pg.inner_text('#panel')[:60]; pg.reload(); time.sleep(1.2); after = pg.inner_text('#panel')[:60]
          notes['reload'] = {'before': before, 'after': after}; reloaded = True; acted = True; continue
        if p.locator('.dot').count():
          shot(pg, f'phone{x}_question'); n = random.randint(1, 10); p.locator(f'.dot[data-n="{n}"]').tap(); p.locator('button.primary').tap(); asked[x] += 1; acted = True
        elif p.locator('input[type=range]').count():
          p.locator('input[type=range]').first.fill(str(random.randint(0, 100))); p.locator('button.primary').tap(); asked[x] += 1; acted = True
        else:
          bs = p.locator('.btnrow button:not([disabled])')
          if bs.count():
            txt = pg.inner_text('#panel')
            tag = 'result' if 'Failed so far' in txt else 'over' if ' over' in txt.split('\n')[0] else 'chip' if 'chip' in txt.lower() or 'sabotage' in txt.lower() else 'showdown' if 'Showdown' in txt else 'role' if 'Got it' in txt else 'other'
            shot(pg, f'phone{x}_{tag}')
            if os.environ.get('P_IDLE') and pg.locator('.tbar.run').count():
              key = txt[:120]
              if idle_on.get(x) == key: continue
              if idle_on.get(x) != ('go', key) and random.random() < float(os.environ['P_IDLE']): idle_on[x] = key; shot(pg, f'phone{x}_timer'); continue
              idle_on[x] = ('go', key)
            bs.nth(random.randrange(bs.count())).tap(); asked[x] += 1; acted = True
      tp = T.locator('#panel .btnrow button:not([disabled])')
      if tp.count() and not T.locator('#panel .labwait').count() and T.locator('#overlay').evaluate('e=>getComputedStyle(e).display') == 'none':
        t = T.inner_text('#panel')[:30].replace(' ', '_').replace('/', '_')
        shot(T, 'table_' + ('result' if 'Operation' in t else 'over' if 'over' in t else 'ins' if t.startswith('A_Gentle') or 'Roles' in t else 'x'))
        tp.first.click(); acted = True; table_clicks += 1
      if T.locator('#panel .labwait').count(): shot(T, 'table_waiting')
      if T.locator('#panel .labready').count() and 'Failed so far' in T.inner_text('#panel'): shot(T, 'table_result')
      time.sleep(.05 if acted else .1)
    time.sleep(1.5)
    shot(T, 'table_end'); shot(phones[0], 'phoneA_debrief')
    notes['phone_debrief'] = phones[0].inner_text('#panel')[:120]
    rows = T.evaluate('DA.rows')
    # phone privacy: before a game is over, a shared view sent to a phone must not carry any roles
    for x, pg in zip('AB', phones):
      for m in pg.evaluate('DA.labLog || []'):
        v = m.get('view') or {}
        if v.get('shared') and not v.get('revealed') and any(v.get('roles') or []): leaks.append(('roles sent to phone ' + x, m.get('id')))
      notes['shared_on_phone_' + x] = sum(1 for m in pg.evaluate('DA.labLog || []') if m.get('where') == 'shared')
    notes['table_clicks_after_start'] = table_clicks
    br.close()
finally:
  srv.terminate()
saved = sorted(os.path.basename(f) for f in glob.glob(os.path.join(DATA, '*.csv')))
ev = {}
for r in rows: ev[r['event']] = ev.get(r['event'], 0) + 1
res = {'errors': errors, 'leaks': leaks[:10], 'n_leaks': len(leaks), 'answers': asked, 'rows': len(rows), 'events': ev, 'saved_on_server': saved, 'notes': notes, 'elapsed': round(time.time() - t0)}
print(json.dumps(res, indent=1)); json.dump(res, open(os.path.join(OUT, 'result.json'), 'w'), indent=1)
