#!/bin/bash
# Runs on the server, from the folder sent by deploy.sh. Safe to run again: the texts and files stay.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
command -v ffmpeg >/dev/null || { echo "ffmpeg is missing." >&2; exit 1; }
python3 -B "$here/tests/test_server.py"
# Tailscale brings the owner's devices in and handles https: Pelican itself is reachable from this machine only.
name=$(tailscale status --json | python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
[ -n "$name" ] || { echo "Tailscale is not connected on this server." >&2; exit 1; }
sudo install -d -m 0755 /opt/pelican
for part in server web; do
  sudo rm -rf "/opt/pelican/$part.new"
  sudo cp -r "$here/$part" "/opt/pelican/$part.new"
  sudo chown -R root:root "/opt/pelican/$part.new"
  sudo chmod -R u=rwX,go=rX "/opt/pelican/$part.new"
  sudo rm -rf "/opt/pelican/$part"
  sudo mv "/opt/pelican/$part.new" "/opt/pelican/$part"
done
sed "s|@NAME@|$name:18500|" "$here/deploy/pelican.service" | sudo tee /etc/systemd/system/pelican.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable -q pelican
sudo systemctl restart pelican
for _ in $(seq 40); do curl -s -o /dev/null http://127.0.0.1:8500/ && break; sleep 0.5; done
rm -rf ~/pelican-install
echo "Pelican: $(systemctl is-active pelican), https://$name:18500"
