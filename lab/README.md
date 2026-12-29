# A Gentle Mole — lab kit

Two players, two phones, and a laptop that starts the game. Each player takes their private turns (role, chips,
questions, showdown) on their own phone, at the same time; shared screens (results) appear on both phones, and the
laptop shows them too. The game, its rules,
settings and data columns are the same as the pass-and-play version.

## What you need
- A laptop with **Python 3** (nothing else to install). macOS and Linux have it; on Windows get it from python.org.
- Two phones (any browser) on the **same Wi-Fi** as the laptop. No internet connection is needed.

**Standard session** (lab defaults): 6 games, up to 20 operations each, showdown at 10 failed stars, no practice game and
no instruction screens (brief the players yourself). Custom changes any of these.

**No laptop?** The main project also has a two-phone version (`tasks/a-gentle-mole-phones.html` on the GitHub Pages
site): one phone hosts, the other joins with a code (needs internet), or by scanning QR codes with no internet at all
(`tasks/a-gentle-mole-local.html`, same Wi-Fi or a phone hotspot). See GUIDE.md there.

## Running a session
1. Start the server:
   - macOS: double-click `start-mac.command` (the first time: right-click › Open).
   - Windows: double-click `start-windows.bat`.
   - Or in a terminal, in this folder: `python3 server.py`
2. The table screen opens on the laptop (`http://localhost:8000/table`). It shows a QR code and an address for each player.
3. Each player scans their code (or types the address, e.g. `192.168.1.20:8000/A`). The table shows "phone connected".
4. Type the participant IDs on the table and choose **Standard** or **Custom**. The game starts when both phones are connected.
5. From here on, everything happens on the phones. Private turns appear on each player's own phone. Shared screens
   (instructions, each result, the end of each game) appear on **both** phones and on the table, and the game moves
   on when **both** players have tapped Continue. Nobody needs to touch the laptop; it just shows the shared screen
   (handy for the experimenter, or for players to glance at). Use it only to pause (P) or end a session.
6. At the end each phone shows that player's private debrief.

## Data
Every file is saved on the laptop in `data/` (and also downloaded by the table's browser):
`agentlemole-lab_<A>_<B>_<session>_game1.csv`, …, `_ALL.csv`. Columns are those of the pass-and-play version.
- Response times are measured **on the phone** (from when its screen showed the question), so network delay doesn't
  affect them. `onset_*` and `response_t` for phone answers are on that phone's clock; other rows use the laptop's clock.
- `phone_hidden` / `phone_visible` rows record a phone's screen locking or the player switching apps.
- `shared_continue` rows: when each player tapped Continue on a shared screen (one row per player).

## Analysing the data
The `analysis` folder has a notebook for these sessions, `a_gentle_mole_lab_analysis.ipynb`. It plots each player's choices
(audits, reveals, sabotage) against simple counts of what they saw, against the game's model, and summarises each player.
1. Install the tools once (on any computer, not only the lab laptop):
   `python3 -m pip install -r analysis/requirements.txt`
2. Open the notebook: `cd analysis` then `python3 -m jupyter lab a_gentle_mole_lab_analysis.ipynb`
   (or open it in VS Code), and run all cells.
3. It reads every `*_ALL.csv` in the kit's `data/` folder, one file per session. Until there are any, it uses the example
   sessions in `analysis/example_data/` (simulated players tapping at random) so you can see what the plots look like.
   To analyse files kept elsewhere, set `LAB_DATA`, e.g. `LAB_DATA=/path/to/files python3 -m jupyter lab`.

Every session saved in `data/` is included, so move practice or test runs into another folder before analysing.

## If something goes wrong
- **A phone can't connect:** check it's on the same Wi-Fi (not mobile data or a guest network). On macOS, allow
  incoming connections for Python if asked. Some university networks block devices from reaching each other:
  use a phone hotspot or a small travel router instead.
- **A phone's screen locked or the page was reloaded:** reopen the address. Its current turn comes back.
- **Pause:** press P (or ⏸) on the table. The round restarts, as in the other versions.
- **Another port:** `python3 server.py 8080`.

## For developers
`a-gentle-mole-lab.html` is generated, in the main project folder: edit `tasks/a-gentle-mole-duo.html` (the game) or `lab_layer.js` / `lab_layer.css`
(the lab parts), then run `python3 build_lab.py`. Test: `python3 ../tests/sim_lab.py /tmp/labtest --games=2`.
`vendor/qrcode.js` is qrcode-generator by Kazuhiko Arase (MIT licence), bundled so the kit works offline.
