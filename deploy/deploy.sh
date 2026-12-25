#!/bin/bash
# From the owner's PC, in Git Bash: bash deploy/deploy.sh
# Sends Pelican to the server, tests it there, and installs it only if every test passes.
set -euo pipefail
cd "$(dirname "$0")/.."
tar -cf - --exclude=__pycache__ server web deploy tests/test_server.py | ssh -o BatchMode=yes homeserver '
  set -e; d=$(mktemp -d); trap "rm -rf $d" EXIT
  tar -xmf - -C "$d"; sed -i "s/\r$//" "$d"/deploy/* "$d"/server/*
  bash "$d/deploy/install.sh"'
