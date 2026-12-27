#!/bin/bash
# Runs on the server, from the folder sent by deploy.sh. Safe to run again: the texts and files stay.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
command -v ffmpeg >/dev/null || { echo "ffmpeg is missing." >&2; exit 1; }
sudo test -e /etc/homecert/server.key || { echo "No certificate on this server yet." >&2; exit 1; }
python3 -B "$here/tests/test_server.py"
# The names in the certificate are the only ones Pelican answers to; the network is the one the server's cable is on.
hosts=$(sudo openssl x509 -in /etc/homecert/server.crt -noout -ext subjectAltName | grep -oE '(IP Address|DNS):[^,[:space:]]+' | sed -E 's/^(IP Address|DNS)://' | paste -sd,)
ip=${hosts%%,*}
network=$(ip -4 route show scope link | awk -v ip="$ip" '$0 ~ "src "ip"( |$)" {print $1; exit}')
[ -n "$hosts" ] && [ -n "$network" ] || { echo "Could not read the server's names or network." >&2; exit 1; }
# With Tailscale, also the private address it gives this server, for the owner's own devices (port 18500).
tailnet=$(tailscale status --json 2>/dev/null | python3 -c 'import json, sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || true)
[ -z "$tailnet" ] || hosts="$hosts,$tailnet:18500"
sudo install -d -m 0755 /opt/pelican
for part in server web; do
  sudo rm -rf "/opt/pelican/$part.new"
  sudo cp -r "$here/$part" "/opt/pelican/$part.new"
  sudo chown -R root:root "/opt/pelican/$part.new"
  sudo chmod -R u=rwX,go=rX "/opt/pelican/$part.new"
  sudo rm -rf "/opt/pelican/$part"
  sudo mv "/opt/pelican/$part.new" "/opt/pelican/$part"
done
sed -e "s|@HOSTS@|$hosts|" -e "s|@NETWORK@|$network|" "$here/deploy/pelican.service" | sudo tee /etc/systemd/system/pelican.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable -q pelican
sudo systemctl restart pelican
for _ in $(seq 40); do curl -sk -o /dev/null "https://$ip:8500/app/" && break; sleep 0.5; done
rm -rf ~/pelican-install
echo "Pelican: $(systemctl is-active pelican), https://$ip:8500"
