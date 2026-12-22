# Pelican

iPhone to Windows file sending over the home Wi-Fi. The owner is not a developer: plain words, tap questions, code and logs out of the chat.

## Decisions (interview, December 2026)
- No AltStore, no paid Apple account: the iPhone side is a Shortcut in the Share menu, pasted with the owner's Paste helper. No Bluetooth, since Shortcuts can't use it for this.
- Several paired phones, each removable. Files are saved at once with a notification. HEIC photos stay as originals.
- Starts quietly with Windows. French or English following Windows (app) and the phone (page). Light and dark follow the system.
- Look "Airmail": pale blue paper, navy ink, one red accent, a striped envelope edge as the only ornament.
- No tracking, accounts or outside servers. The page's content policy allows only its own files and `https://*.local:48620`.

## How it works
- `windows/`: .NET 10, WPF window plus an HTTPS server (port 48620). `Identity.cs` certificates, `Pairing.cs` 6-digit code, `Receiver.cs` the only door in, `Installer.cs` self-install and firewall rule, `Dev.cs` test hooks (debug builds only).
- The PC is found by its Windows name (`name.local`), which Windows itself answers to.
- `index.html`, `js/`: the setup page. The QR code puts the certificate after `#`, so it never reaches GitHub. `js/shortcut.js` writes the Shortcut; `sw.js` hands the profile to Safari.
- The certificate must reach the phone through the QR code only. Never offer it over plain HTTP, and never keep the root's private key.

- Pasted Shortcuts: never let an If compare words. On the owner's iPhone (iOS 27) the first version stopped there. Use Match Text, then If "has any value".
- The page's scripts carry `?v=N` in `index.html` and `js/setup.js`: raise N in both whenever a script changes, or iPhones keep the old one for a while.

## Tests
- `python tests/test_receiver.py` attacks the real app on this PC only. `python tests/serve.py` serves the page; `python tests/test_shortcut.py` runs the generated Shortcut in a simulator (needs `tests/out/`, saved from the page).
- Not testable without an iPhone: installing the profile, how Shortcuts draws the pasted actions, HEIC from Photos.

## Publishing
- One branch, `gh-pages`: it is the web page, and a push touching `windows/` builds and releases `Pelican.exe` (release number = workflow run number).

## Still to do
- After the first iPhone test: Check for updates, choice of folder, startup switch, uninstall, Shelf entry.
