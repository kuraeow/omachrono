#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
sudo install -D -o root -g root -m755 src/restore_apply.py /usr/local/lib/omachrono/apply
./installer/install-panel.sh
