#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
lib="$HOME/.local/lib/omachrono"
plugin="$HOME/.config/omarchy/plugins/kuraeow.omachrono"
for cmd in gum omarchy omarchy-launch-tui python3; do command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }; done
command -v restic >/dev/null || test -x "$lib/restic" || { echo 'Install restic first'; exit 1; }
omarchy plugin validate "$PWD/plugin/kuraeow.omachrono"
install -Dm755 -t "$lib" omachrono panel
install -Dm644 -t "$plugin/i18n" plugin/kuraeow.omachrono/i18n/*.json
install -Dm644 -t "$plugin" plugin/kuraeow.omachrono/{Chrono.qml,manifest.json}
omarchy-shell shell reloadPlugins
omarchy bar put kuraeow.omachrono --before kuraeow.agenda || omarchy bar put kuraeow.omachrono --section centerBegin
