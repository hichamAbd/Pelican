# Pelican

Share texts and files between the devices of your home, through your own server. What you add on one device shows up on all the others at once.

- **Text:** type or paste, share, copy on the other device.
- **Files:** photos, videos, documents, anything. Choose, drop or paste them.
- **iPhone Share menu:** in any app, **Share**, then **Send with Pelican** (set it up once in Pelican's settings, on the iPhone).

It is a web page served by the home server: `https://server-address:8500`. It can be added to the Home Screen.

## Privacy

- Everything stays on the server at home. No account, no tracking, no outside service.
- Encrypted between the devices and the server, with the server's own certificate.
- One shared space, no password: anyone on the home Wi-Fi can read, add and delete. Never open its port to the internet.
- Texts and files stay until someone deletes them. There is no backup: keep the originals of what matters.

## Install or update

Needs a Debian server with Python 3.13, ffmpeg and OpenSSL, a certificate in `/etc/homecert` (`server.crt`, `server.key`) and an SSH shortcut named `homeserver`.

1. `bash deploy/deploy.sh` sends Pelican to the server, tests it there and installs it only if every test passes.
2. The first time, open the port for the home network only: `sudo ufw allow from 192.168.1.0/24 to any port 8500 proto tcp comment 'Pelican from home'`

## Remove

1. `sudo systemctl disable --now pelican`
2. `sudo rm -r /opt/pelican /etc/systemd/system/pelican.service`, then `sudo systemctl daemon-reload`
3. `sudo ufw delete allow from 192.168.1.0/24 to any port 8500 proto tcp`
4. The shared texts and files stay in `/var/lib/private/pelican` until you delete them.

Up to version 3, Pelican was a Windows program. Its code is in this repository's history.
