#!/bin/bash
# From the owner's PC, in Git Bash: bash deploy/deploy.sh
# Sends Pelican to the server, tests it there, and installs it only if every test passes.
set -euo pipefail
cd "$(dirname "$0")/.."
tar -cf - --exclude=__pycache__ server web deploy tests/test_server.py | ssh -o BatchMode=yes homeserver '
  set -e; rm -rf ~/pelican-install; mkdir ~/pelican-install; cd ~/pelican-install
  tar -xmf -; sed -i "s/\r$//" deploy/* server/*'
# On its own, so that the server can ask for its password in a real terminal.
ssh -t homeserver bash pelican-install/deploy/install.sh
