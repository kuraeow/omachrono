#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
sudo install -D -o root -g root -m755 restore_apply.py /usr/local/lib/omachrono/apply
./install-panel.sh
