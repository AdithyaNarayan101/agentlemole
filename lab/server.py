#!/usr/bin/env python3
"""A Gentle Mole — lab server.

Runs on the lab laptop. Serves the game to the table screen (this laptop) and to each player's phone on the same
Wi-Fi, and passes messages between them. Needs only Python 3 (no packages).

    python3 server.py            # port 8000
    python3 server.py 8080       # another port

Then open http://localhost:8000/table on this laptop. Phones open http://<laptop-ip>:8000/A and /B
(the table screen shows the addresses and QR codes). Data files are saved in the data/ folder next to this script.

How it works: the table runs the game. It sends each private turn to the right phone ("/send"); the phone answers
("/reply"). Each screen listens for its messages on "/events?seat=…" (Server-Sent Events). The server only relays:
it keeps the open question for each phone, so a phone that reconnects (screen lock, reload) gets it again.
"""
import http.server, json, os, queue, re, socket, sys, threading, time, urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
SEATS = ('T', 'A', 'B')                 # T = table screen, A and B = players' phones

lock = threading.Lock()
streams = {}                            # seat -> queue of the live connection
pending = {}                            # seat -> the question it hasn't answered yet


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))        # no packet is sent; this just picks the network interface
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


def deliver(seat, msg):
    with lock:
        q = streams.get(seat)
    if q:
        q.put(msg)
    return bool(q)


def presence():
    with lock:
        on = {s: s in streams for s in SEATS}
    deliver('T', {'type': 'presence', 'on': on, 'ip': lan_ip(), 'port': PORT})


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=ROOT, **k)

    def log_message(self, fmt, *args):            # keep the console quiet; errors still print
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def redirect(self, to):
        self.send_response(302); self.send_header('Location', to); self.end_headers()

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        short = u.path.strip('/').upper()
        if u.path in ('/', '/table', '/table/'):
            return self.redirect('/a-gentle-mole-lab.html')
        if short in ('A', 'B'):
            return self.redirect('/a-gentle-mole-lab.html?seat=' + short)
        if u.path == '/status':
            with lock:
                on = {s: s in streams for s in SEATS}
            return self.send_json({'on': on, 'ip': lan_ip(), 'port': PORT})
        if u.path == '/events':
            return self.events(urllib.parse.parse_qs(u.query).get('seat', [''])[0].upper())
        return super().do_GET()

    def events(self, seat):
        if seat not in SEATS:
            return self.send_json({'error': 'unknown seat'}, 400)
        q = queue.Queue()
        with lock:
            old = streams.get(seat)
            streams[seat] = q
            again = pending.get(seat)
        if old:
            old.put(None)                           # a newer connection for this seat replaces the old one
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream'); self.send_header('Connection', 'keep-alive'); self.end_headers()
        try:
            self.wfile.write(b'retry: 1500\n\n'); self.wfile.flush()
            q.put({'type': 'hello', 'seat': seat})
            if again:
                q.put(dict(again, resent=1))
            presence()
            while True:
                try:
                    msg = q.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b': ping\n\n'); self.wfile.flush(); continue
                if msg is None:
                    break
                self.wfile.write(b'data: ' + json.dumps(msg).encode() + b'\n\n'); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with lock:
                if streams.get(seat) is q:
                    del streams[seat]
            presence()

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        try:
            body = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self.send_json({'error': 'bad json'}, 400)
        path = urllib.parse.urlparse(self.path).path
        if path == '/send':                          # table -> a phone
            to, msg = str(body.get('to', '')).upper(), body.get('msg') or {}
            with lock:
                if msg.get('type') == 'ask':
                    pending[to] = msg
                elif msg.get('type') in ('cancel', 'idle', 'show', 'end', 'wait'):
                    if msg.get('type') != 'cancel' or (pending.get(to) or {}).get('id') == msg.get('id'):
                        pending.pop(to, None)
            return self.send_json({'delivered': deliver(to, msg)})
        if path == '/reply':                         # a phone -> table
            seat, msg = str(body.get('seat', '')).upper(), body.get('msg') or {}
            with lock:
                if msg.get('type') == 'answer' and (pending.get(seat) or {}).get('id') == msg.get('id'):
                    pending.pop(seat, None)
            return self.send_json({'delivered': deliver('T', dict(msg, seat=seat))})
        if path == '/save':                          # table -> a data file on this laptop
            name = re.sub(r'[^A-Za-z0-9._-]', '_', str(body.get('name', 'data.csv')))[:160] or 'data.csv'
            os.makedirs(DATA, exist_ok=True)
            with open(os.path.join(DATA, name), 'w', encoding='utf-8', newline='') as f:
                f.write(str(body.get('text', '')))
            return self.send_json({'saved': name})
        return self.send_json({'error': 'not found'}, 404)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == '__main__':
    ip = lan_ip()
    srv = Server(('0.0.0.0', PORT), Handler)
    print(f"""
  A Gentle Mole — lab server is running.

  Table screen (this laptop):   http://localhost:{PORT}/table
  Player A's phone:             http://{ip}:{PORT}/A
  Player B's phone:             http://{ip}:{PORT}/B

  Phones must be on the same Wi-Fi as this laptop. Data is saved in: {DATA}
  Press Ctrl+C to stop.
""", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')
