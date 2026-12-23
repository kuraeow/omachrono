#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
lib="$HOME/.local/lib/omachrono"
plugin="$HOME/.config/omarchy/plugins/kuraeow.omachrono"
for cmd in omarchy python3 jq findmnt; do command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }; done
ui="$HOME/.config/omarchy/plugins/kuraeow.chrono-ui"
omarchy plugin validate "$PWD/plugin/kuraeow.chrono-ui"
omarchy plugin validate "$PWD/plugin/kuraeow.omachrono"
if ! command -v restic >/dev/null; then
  [[ ${1:-} != --refresh ]] || { echo "Missing restic" >&2; exit 1; }
  echo "Installing Restic with pacman..."
  sudo pacman -S --needed --noconfirm restic
fi
restic version
install -Dm755 -t "$lib" omachrono panel
install -Dm644 -t "$lib" volumes.py schedule.py inventory.py shares.py desktop.py disk_status.py backup_job.py recovery.py restore_apply.py
install -Dm644 -t "$plugin/i18n" plugin/kuraeow.omachrono/i18n/*.json
install -Dm644 -t "$plugin" plugin/kuraeow.omachrono/{Chrono.qml,manifest.json}
install -Dm644 -t "$ui/i18n" plugin/kuraeow.chrono-ui/i18n/*.json
install -Dm644 -t "$ui" plugin/kuraeow.chrono-ui/{Dialog.qml,manifest.json}
omarchy-shell shell reloadPlugins
omarchy-shell shell rescanPlugins
if [[ ${1:-} == --refresh ]]; then
  exit 0
fi
for try in {1..10}; do
  if omarchy plugin enable kuraeow.chrono-ui; then break; fi
  if [[ $try == 10 ]]; then exit 1; fi
  sleep 0.2
done
omarchy bar put kuraeow.omachrono --after omarchy.system-update || omarchy bar put kuraeow.omachrono --section centerEnd
python3 menu.py
# The menu IPC endpoint may still be starting after reloadPlugins.
for attempt in {1..20}; do
  if [[ $(omarchy menu refresh) == ok ]]; then exit 0; fi
  sleep 0.15
done
echo "Omarchy menu did not finish reloading" >&2
exit 1
