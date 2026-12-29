"""End-to-end test of the no-internet two-phone version (tasks/a-gentle-mole-local.html): QR handshake, then a session.
Each phone is a separate Chrome with a FAKE CAMERA that shows the other phone's QR code (screenshots turned into video),
so the real scanning code runs. Mid-game the link is cut and the phones reconnect with the copy-and-paste option.
usage: python3 sim_local.py OUTDIR     env: GAMES (short Custom session), SEED
Checks: no page errors; both scans work; the joining phone only receives Player B's turns; reconnect works; both phones
end with the same data file; no outside servers are contacted (every request goes to the local web server)."""
import sys, os, json, random, time, subprocess, csv
from playwright.sync_api import sync_playwright
OUT = sys.argv[1]; os.makedirs(OUT, exist_ok=True); random.seed(int(os.environ.get('SEED', 9)))
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
web = subprocess.Popen([sys.executable, '-m', 'http.server', '8772', '--bind', '127.0.0.1'], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
URL = 'http://localhost:8772/tasks/a-gentle-mole-local.html?fast=1'
HOSTCAM, JOINCAM = os.path.join(OUT, 'host_cam.y4m'), os.path.join(OUT, 'join_cam.y4m')
def to_cam(png, y4m):   # a still image as a short looping video for Chrome's fake camera
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-loop', '1', '-i', png, '-vf', 'scale=640:640:force_original_aspect_ratio=decrease,pad=640:640:(ow-iw)/2:(oh-ih)/2:white,format=yuv420p', '-t', '1', '-r', '10', y4m], check=True)
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x640:r=10', '-t', '1', '-pix_fmt', 'yuv420p', HOSTCAM], check=True)
errors, leaks, notes, outside = [], [], {}, []
def watch(pg, tag):
    pg.on('pageerror', lambda e: errors.append(f'{tag} {e}'))
    pg.on('console', lambda m: m.type == 'error' and not any(k in ((m.location or {}).get('url') or '') for k in ('/img/card-', 'favicon')) and errors.append(f'{tag} console {m.text}'))
    pg.on('request', lambda r: (r.url.startswith('http') and not r.url.startswith('http://localhost:8772/')) and outside.append(r.url))
def browser(pw, cam):
    return pw.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox', '--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', f'--use-file-for-fake-video-capture={cam}'])
MOB = dict(viewport={'width': 390, 'height': 844}, device_scale_factor=2, is_mobile=True, has_touch=True, accept_downloads=True)
try:
  with sync_playwright() as pw:
    bh = browser(pw, HOSTCAM); hctx = bh.new_context(**MOB); hctx.grant_permissions(['camera'], origin='http://localhost:8772'); H = hctx.new_page(); watch(H, 'host')
    H.goto(URL); time.sleep(.4); H.screenshot(path=f'{OUT}/1_home.png')
    H.tap('#hostBtn'); H.wait_for_selector('#nextBtn', timeout=20000); time.sleep(.3)
    H.screenshot(path=f'{OUT}/2_host_offer.png'); H.locator('.qr').screenshot(path=f'{OUT}/offer_qr.png')
    notes['offer_chars'] = len(H.input_value('#myCode')); notes['offer'] = H.input_value('#myCode')
    to_cam(f'{OUT}/offer_qr.png', JOINCAM)
    bj = browser(pw, JOINCAM); jctx = bj.new_context(**MOB); jctx.grant_permissions(['camera'], origin='http://localhost:8772'); J = jctx.new_page(); watch(J, 'join')
    J.goto(URL); time.sleep(.3); J.tap('#joinBtn'); J.fill('#pid', 'P02'); J.tap('#goBtn')
    time.sleep(.8); J.screenshot(path=f'{OUT}/3_join_scanning.png')
    J.wait_for_selector('.qr svg', timeout=30000); time.sleep(.3)      # the camera read the host's code; the answer is shown
    notes['join_scanned_by_camera'] = True
    J.screenshot(path=f'{OUT}/4_join_answer.png'); J.locator('.qr').screenshot(path=f'{OUT}/answer_qr.png')
    notes['answer_chars'] = len(J.input_value('#myCode'))
    to_cam(f'{OUT}/answer_qr.png', HOSTCAM)                            # the host's camera now sees the answer
    H.tap('#nextBtn')
    for _ in range(150):
        if H.evaluate("!!(window.DA_LOCAL.dc && window.DA_LOCAL.dc.readyState === 'open')") and J.evaluate("!!(window.DA_LOCAL.dc && window.DA_LOCAL.dc.readyState === 'open')"): break
        time.sleep(.2)
    notes['connected_by_camera'] = H.evaluate("window.DA_LOCAL.dc && window.DA_LOCAL.dc.readyState")
    notes['candidate_kinds'] = [l.split(' ')[4] for l in H.evaluate("window.DA_LOCAL.pc.remoteDescription.sdp").split('\r\n') if l.startswith('a=candidate')]
    time.sleep(1.2)
    eng = next(f for f in H.frames if 'p2p=1' in f.url and 'seat=' not in f.url)
    for _ in range(40):
        if eng.locator('#l_pidA').count() and eng.locator('#stB .ok').count(): break
        time.sleep(.25)
    H.screenshot(path=f'{OUT}/5_host_lobby.png'); notes['pidB_filled'] = eng.input_value('#l_pidB')
    eng.fill('#l_pidA', 'P01')
    if os.environ.get('GAMES'):
        eng.click('#customBtn'); time.sleep(.3); eng.fill('#s_nGames', os.environ['GAMES']); eng.click('#startBtn')
    else: eng.click('#quickBtn')
    time.sleep(.6)
    hands = {'A': (H, lambda: next(f for f in H.frames if 'seat=A' in f.url)), 'B': (J, lambda: next(f for f in J.frames if 'seat=B' in f.url))}
    t0 = time.time(); shots = set(); cut = False; taps = {'A': 0, 'B': 0}
    def shot(pg, tag):
        if tag not in shots: shots.add(tag); pg.screenshot(path=f'{OUT}/{tag}.png')
    def paste_reconnect():
        for cam in (HOSTCAM, JOINCAM):   # nothing in front of the cameras now: this reconnect uses copy and paste
            subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x640:r=10', '-t', '1', '-pix_fmt', 'yuv420p', cam], check=True)
        H.wait_for_selector('#reBtn'); J.wait_for_selector('#reBtn'); shot(H, '7_host_lost'); shot(J, '7_join_lost')
        H.tap('#reBtn'); H.wait_for_selector('#nextBtn', timeout=20000); offer = H.input_value('#myCode')
        J.tap('#reBtn'); J.wait_for_selector('#pasteBtn'); J.tap('#pasteBtn'); J.fill('#pasted', offer); J.tap('#useBtn')
        J.wait_for_selector('#myCode', state='attached', timeout=20000); ans = J.input_value('#myCode')
        H.tap('#nextBtn'); H.wait_for_selector('#pasteBtn'); H.tap('#pasteBtn'); H.fill('#pasted', ans); H.tap('#useBtn')
        for _ in range(100):
            if H.locator('#over.hidden').count() and J.locator('#over.hidden').count(): return True
            time.sleep(.2)
        return False
    while time.time() - t0 < 700:
        if H.locator('#bar:not(.hidden)').count():
            hb = globals().setdefault('_hb', time.time())
            if J.locator('#bar:not(.hidden)').count() or time.time() - hb > 20: break
        g = eng.evaluate('(DA.state().G) || {}')
        if not cut and g.get('idx') == 1 and g.get('t') == 3:
            J.evaluate('window.DA_LOCAL.pc.close()'); H.evaluate('window.DA_LOCAL.pc.close()'); cut = True
            notes['reconnected_by_paste'] = paste_reconnect(); notes['cut_at'] = (g.get('idx'), g.get('t')); continue
        acted = False
        for x, (pg, fr) in hands.items():
            try: f = fr()
            except StopIteration: continue
            p = f.locator('#panel')
            if not p.count(): continue
            if p.locator('.dot').count():
                n = random.randint(1, 10); p.locator(f'.dot[data-n="{n}"]').tap(); p.locator('button.primary').tap(); taps[x] += 1; acted = True
            else:
                bs = p.locator('.btnrow button:not([disabled])')
                if bs.count():
                    txt = f.inner_text('#panel'); tag = 'pick' if p.locator('.btnrow.cards').count() else 'result' if 'Failed so far' in txt else 'chip' if 'sabotage' in txt.lower() or 'chip' in txt.lower() else 'other'
                    shot(pg, f'6_{x}_{tag}'); bs.nth(random.randrange(bs.count())).tap(); taps[x] += 1; acted = True
        time.sleep(.05 if acted else .12)
    time.sleep(1); shot(H, '8_host_end'); shot(J, '8_join_end')
    rows = eng.evaluate('DA.rows')
    for x, (pg, fr) in hands.items():
        for m in fr().evaluate('DA.labLog || []'):
            v = m.get('view') or {}
            if v.get('shared') and not v.get('revealed') and any(v.get('roles') or []): leaks.append((x, 'roles in shared view'))
            if v and not v.get('shared') and v.get('me') is not None and v.get('me') != (0 if x == 'A' else 1): leaks.append((x, 'other player view'))
    files = {}
    for x, pg in (('host', H), ('join', J)):
        if pg.locator('#bar:not(.hidden)').count():
            with pg.expect_download(timeout=8000) as d: pg.tap('#saveBtn', timeout=5000)
            p = os.path.join(OUT, f'{x}_' + d.value.suggested_filename); d.value.save_as(p); files[x] = p
    bh.close(); bj.close()
finally:
    web.terminate()
ev = {}
for r in rows: ev[r['event']] = ev.get(r['event'], 0) + 1
saved = {x: {'rows': len(list(csv.DictReader(open(p)))), 'file': os.path.basename(p)} for x, p in files.items()}
res = {'errors': errors[:10], 'n_errors': len(errors), 'leaks': leaks[:5], 'outside_requests': sorted(set(outside))[:10], 'taps': taps,
       'notes': {k: v for k, v in notes.items() if k != 'offer'}, 'offer_example': notes.get('offer'), 'files': saved,
       'same_file_on_both': len(files) == 2 and open(files['host']).read() == open(files['join']).read(),
       'events': {k: ev.get(k) for k in ['game_end', 'showdown', 'role_card', 'round_restart', 'shared_continue']}, 'elapsed': round(time.time() - t0)}
print(json.dumps(res, indent=1)); json.dump(res, open(os.path.join(OUT, 'result.json'), 'w'), indent=1)
