# Pelican

Shares texts and files between all the devices of the home, through the home server. The owner is not a developer: plain words, tap questions, code and logs out of the chat.

## Decisions
- **Version 4 (December 2026) replaced the Windows program:** it runs on the home server only. The Windows version is in the history (commit ac286b9) and must not come back by itself.
- **One shared space for all devices.** No pairing, no device names, no password: anyone on the home Wi-Fi. The owner chose this knowing that guests can read and delete. Never open the port to the internet.
- **Two tabs only, Text and Files.** No tab per type of file.
- Everything stays until deleted. No size limit; new files are refused when the server's disk has less than 5 GB left. Deleting always asks first, "Select" handles several at once.
- HEIC photos stay as originals.
- One certificate for all the apps of the server (`/etc/homecert`), made outside this repo. The iPhone trusts it through a single profile.
- **Tailscale (December 2026):** the installer also accepts the private name Tailscale gives the server, on port 18500, so the owner's own devices reach Pelican away from home. Tailscale brings its own certificate. Still nothing open to the internet.
- Look "Airmail": pale blue paper, navy ink, one red accent, a striped envelope edge as the only ornament. Light and dark follow the system. French or English following the device.
- No tracking, accounts or outside servers. This repo is public: no address, name or key in it. `install.sh` reads the server's address from its certificate.

## How it works
- `server/`: Python only, no extra package. `app.py` the web server and who may ask, `form.py` reads uploads piece by piece, `store.py` the list (SQLite), the files and the small pictures (ffmpeg).
- `web/`: the page, plain HTML, CSS and JavaScript, served under `/app/`. Files are under `/files/`, outside the app's scope on purpose: from the Home Screen icon, a file opens in a sheet with a Done button instead of trapping the person.
- Requests need the header `X-Pelican: 1`, the right server name and no foreign origin, so another website can't read or send anything.
- Only pictures, videos, sounds, PDF and plain text open in the browser. Everything else, web pages and SVG above all, can only be saved: opened, it would run as if it were Pelican.
- The page asks `/api/items?since=…` and the server answers when something changes (25 seconds at most).
- iPhone photos are a grid of tiles, and ffmpeg 7 alone shows one tile or the depth map. `heic_layout` puts them together. Compared with real samples: keep doing that after any change there.
- The Home Screen icon is written inside `web/index.html`: iPhone does not fetch it from a server with a homemade certificate (seen with Gamelle, a plain letter instead of the icon).
- Saving on iPhone goes through the Share sheet, which iPhone opens only right after a tap: when fetching takes too long, the button asks for one more tap.
- **Shortcut** (`web/js/shortcut.js`): one item at a time, words and links as text, the rest as files. It stays simple, `take_shared` in `app.py` decides, so most fixes need no new pasting. Never let an If compare words: once pasted on iOS 27 it loses them. Use Match Text, then If "has any value".
- Names and texts never go in the server's log.

## Change it
1. Raise the version in `web/js/app.js`, `web/sw.js` and `web/version.json` (same number, with one line on what's new, in plain words).
2. `python tests/test_server.py` (seconds) and `python tests/test_page.py` (needs `pip install playwright`, uses Edge).
3. `bash deploy/deploy.sh` from Git Bash on the owner's PC: tests on the server, then installs. Texts and files stay. When the server asks for its password, the owner runs the last command himself in his terminal: `ssh -t homeserver bash pelican-install/deploy/install.sh`.
4. Push to `main`, the only branch. The public page (GitHub Pages) was turned off in December 2026, at the owner's request: `index.html` at the root is no longer published. Never create a branch named `gh-pages`: it could bring the page back.
- No copy of this repo is kept on the owner's PC, at their request: clone it to a temporary folder.
- After the server's certificate is renewed: `sudo systemctl restart pelican`.

## Not testable without an iPhone
How Shortcuts draws the pasted actions, the names "Get Type" gives (list `WORDY` in `shortcut.js`), Save through the Share sheet.
