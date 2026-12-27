# Pelican

Share texts and files between the devices of your home, through your own server. What you add on one device shows up on all the others at once.

- **Text:** type or paste, share, copy on the other device.
- **Files:** photos, videos, documents, anything. Choose, drop or paste them.
- **iPhone Share menu:** in any app, **Share**, then **Send with Pelican** (set it up once in Pelican's settings, on the iPhone).

It is a web page served by the home server, reached through [Tailscale](https://tailscale.com), at home and away: `https://server-name.your-tailnet.ts.net:18500`. It can be added to the Home Screen.

## Privacy

- Everything stays on the server at home. No account, no tracking, no outside service.
- Encrypted between the devices and the server, with the certificate Tailscale gives the server.
- One shared space, no password: anyone on your Tailscale network can read, add and delete. Never open it to the internet (no Tailscale Funnel).
- Texts and files stay until someone deletes them. There is no backup: keep the originals of what matters.

## Install or update

Needs a Debian server with Python 3.13 and ffmpeg, connected to Tailscale with HTTPS turned on, and an SSH shortcut named `homeserver`.

1. `bash deploy/deploy.sh` sends Pelican to the server, tests it there and installs it only if every test passes.
2. The first time, let Tailscale bring your devices in: `sudo tailscale serve --bg --https=18500 http://localhost:8500`

## Remove

1. `sudo systemctl disable --now pelican`
2. `sudo rm -r /opt/pelican /etc/systemd/system/pelican.service`, then `sudo systemctl daemon-reload`
3. `sudo tailscale serve --https=18500 off`
4. The shared texts and files stay in `/var/lib/private/pelican` until you delete them.

Up to version 3, Pelican was a Windows program. Its code is in this repository's history.
