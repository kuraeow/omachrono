#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export RESTIC_PASSWORD=temporary-test-only RESTIC_CACHE_DIR="$tmp/cache"
store="$tmp/Test disk"
source_dir="$tmp/Source files"
mkdir "$store" "$source_dir"
run() { ./omachrono --storage "$store" "$@"; }
reject() { if run "$@"; then echo "Unexpected success: $*" >&2; exit 1; fi; }
run init
reject init
reject backup "$tmp"
printf 'first version' > "$source_dir/.example"
run backup "$source_dir"
id=$(restic -r "$store/OmaChrono" snapshots --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["short_id"])')
printf 'second version' > "$source_dir/.example"
run backup "$source_dir"
run check
run list
run restore "$id" "$tmp/recovered"
test "$(cat "$tmp/recovered$source_dir/.example")" = 'first version'
reject restore "$id" "$source_dir"
reject restore "$id" "$store/OmaChrono/output"
test "$(cat "$source_dir/.example")" = 'second version'
mv "$store/OmaChrono" "$tmp/disconnected"
reject backup "$source_dir"
test ! -e "$store/OmaChrono"
echo "Round trip passed"

# A separate disposable repository with an empty password.
unset RESTIC_PASSWORD
mkdir "$tmp/empty-password"
empty() { ./omachrono --storage "$tmp/empty-password" --insecure-no-password "$@"; }
empty init
empty backup "$source_dir"
empty check
id=$(restic -r "$tmp/empty-password/OmaChrono" --insecure-no-password snapshots --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["short_id"])')
empty restore "$id" "$tmp/empty-recovered"
cmp "$source_dir/.example" "$tmp/empty-recovered$source_dir/.example"
echo "Empty-password restore passed"
