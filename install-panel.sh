#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
lib="$HOME/.local/lib/omachrono"
plugin="$HOME/.config/omarchy/plugins/kuraeow.omachrono"
for cmd in gum omarchy omarchy-launch-tui python3 jq findmnt; do command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }; done
omarchy plugin validate "$PWD/plugin/kuraeow.omachrono"
if ! command -v restic >/dev/null; then
  echo "Installing Restic with pacman..."
  sudo pacman -S --needed --noconfirm restic
fi
restic version
install -Dm755 -t "$lib" omachrono panel
install -Dm644 -t "$lib" volumes.py schedule.py
install -Dm644 -t "$plugin/i18n" plugin/kuraeow.omachrono/i18n/*.json
install -Dm644 -t "$plugin" plugin/kuraeow.omachrono/{Chrono.qml,manifest.json}
omarchy-shell shell reloadPlugins
omarchy bar put kuraeow.omachrono --after omarchy.system-update || omarchy bar put kuraeow.omachrono --section centerEnd
python3 menu.py
# The menu IPC endpoint may still be starting after reloadPlugins.
for attempt in {1..20}; do
  if [[ $(omarchy menu refresh) == ok ]]; then exit 0; fi
  sleep 0.15
done
echo "Omarchy menu did not finish reloading" >&2
exit 1
