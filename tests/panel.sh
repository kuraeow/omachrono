#!/usr/bin/env bash
# Exercise the terminal actions with scripted picker choices and a real repository.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp" RESTIC_PASSWORD=disposable RESTIC_CACHE_DIR="$tmp/cache" PATH="$tmp:$PATH"
mkdir "$tmp/My drive" "$tmp/Source" "$tmp/Recovered"
cat > "$tmp/gum" <<'GUM'
#!/usr/bin/env bash
case "$1" in
  file) echo "$PICK" ;;
  confirm) exit 0 ;;
  *) exit 2 ;;
esac
GUM
chmod +x "$tmp/gum"
echo hello > "$tmp/Source/hello"
PICK="$tmp/My drive" ./panel init </dev/null
PICK="$tmp/Source" ./panel backup </dev/null
./panel list </dev/null
./panel check </dev/null
id=$(restic -r "$tmp/My drive/OmaChrono" snapshots --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["short_id"])')
rm "$tmp/.local/state/omachrono/panel.json"
PICK="$tmp/My drive/OmaChrono" ./panel connect </dev/null
PICK="$tmp/Recovered" ./panel restore <<< "$id"
cmp "$tmp/Source/hello" "$tmp/Recovered/"OmaChrono-Restore-*"$tmp/Source/hello"
! grep -q disposable "$tmp/.local/state/omachrono/panel.json"
echo "Panel recovery passed"
