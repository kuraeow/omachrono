#!/usr/bin/env bash
# Exercise the terminal actions with scripted picker choices and a real repository.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp" RESTIC_PASSWORD=disposable RESTIC_CACHE_DIR="$tmp/cache" PATH="$tmp:$PATH"
mkdir -p "$tmp/My drive" "$tmp/Source" "$tmp/Recovered" "$tmp/Documents/.cache"
cat > "$tmp/gum" <<'GUM'
#!/usr/bin/env bash
case "$1" in
  choose)
    while [[ $1 != -- ]]; do shift; done; shift
    for arg in "$@"; do
      case "$arg" in
        *"Browse for a folder"*|*"~/Documents"|*"Skip caches") echo "$arg" ;;
        *"Add folder"*) [[ "$*" == *"/Source"* ]] || echo "$arg" ;;
        *"  ~/Source") echo "$arg" ;;
      esac
    done ;;
  file) echo "$PICK" ;;
  confirm) exit 0 ;;
  *) exit 2 ;;
esac
GUM
chmod +x "$tmp/gum"
echo doc > "$tmp/Documents/example"
echo cache > "$tmp/Documents/.cache/temp"
echo hello > "$tmp/Source/hello"
PICK="$tmp/My drive" ./panel init </dev/null
PICK="$tmp/Source" ./panel backup </dev/null
profile="$tmp/.local/state/omachrono/panel.json"
grep -q 'Documents' "$profile"
grep -q '/Source' "$profile"
cp "$profile" "$tmp/original.json"
python3 - "$profile" <<'PY2'
import json,sys
p=sys.argv[1]
data=json.load(open(p))
data['volume']='uuid:wrong'
json.dump(data,open(p,'w'))
PY2
if ./panel list </dev/null; then exit 1; fi
cp "$tmp/original.json" "$profile"
mv "$tmp/My drive/OmaChrono" "$tmp/saved"
mkdir "$tmp/My drive/OmaChrono"
echo swapped > "$tmp/My drive/OmaChrono/config"
if ./panel list </dev/null; then exit 1; fi
mv "$tmp/My drive/OmaChrono" "$tmp/wrong"
mv "$tmp/saved" "$tmp/My drive/OmaChrono"
./panel list </dev/null
./panel check </dev/null
id=$(restic -r "$tmp/My drive/OmaChrono" snapshots --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["short_id"])')
rm "$tmp/.local/state/omachrono/panel.json"
PICK="$tmp/My drive/OmaChrono" ./panel connect </dev/null
PICK="$tmp/Recovered" ./panel restore <<< "$id"
cmp "$tmp/Source/hello" "$tmp/Recovered/"OmaChrono-Restore-*"$tmp/Source/hello"
cmp "$tmp/Documents/example" "$tmp/Recovered/"OmaChrono-Restore-*"$tmp/Documents/example"
! compgen -G "$tmp/Recovered/OmaChrono-Restore-*$tmp/Documents/.cache/temp"
! grep -q disposable "$tmp/.local/state/omachrono/panel.json"
echo "Panel recovery passed"

# No access to the real keyring or user manager, even on a developer desktop.
python3 -B - <<'PY'
from pathlib import Path
from unittest.mock import patch
import json, os, runpy, subprocess
import schedule

main = runpy.run_path("panel")["main"]
home = Path.home()
profile = main.__globals__["PROFILE"]
secret = os.environ.pop("RESTIC_PASSWORD")
assert schedule.UNITS.is_relative_to(home)
for rule in [schedule.calendar("hourly"), schedule.calendar("daily", "23:59"),
             schedule.calendar("weekly", "09:00", "Mon")]:
    subprocess.run(["systemd-analyze", "calendar", rule], check=True, stdout=subprocess.DEVNULL)
try:
    schedule.calendar("daily", "24:00")
except ValueError:
    pass
else:
    raise AssertionError("invalid clock accepted")
(home / "secret-tool").write_text("#!/bin/sh\n[ \"$1\" = clear ]\n")
(home / "secret-tool").chmod(0o700)
with patch.object(schedule, "ctl") as ctl, patch.object(schedule, "store") as store, \
     patch("getpass.getpass", return_value=secret), patch.dict(main.__globals__, {
         "choose": lambda *args: [0], "sources": lambda p: ([home / "Source"], True)}):
    main("schedule")
    store.assert_called_once()
    assert "OnCalendar=hourly" in schedule.TIMER.read_text()
    assert "Persistent=true" in schedule.TIMER.read_text()
    ctl.assert_called_with("restart", "omachrono.timer")
    for path in (profile, schedule.TIMER, schedule.SERVICE):
        assert secret not in path.read_text()
    with patch.object(schedule, "password", return_value=secret) as lookup:
        main("scheduled")
        lookup.assert_called_once()
        assert json.loads(profile.read_text())["last"] > 0
        drive = home / "My drive"
        snapshots = json.loads(subprocess.check_output(
            ["restic", "-r", drive / "OmaChrono", "snapshots", "--json"],
            env=dict(os.environ, RESTIC_PASSWORD=secret)))
        assert len(snapshots) == 2
        assert any(s["paths"] == [str(home / "Source")] for s in snapshots)
        drive.rename(home / "offline")
        try:
            main("scheduled")
        except ValueError:
            pass
        else:
            raise AssertionError("missing drive accepted")
        lookup.assert_called_once()
    with patch.dict(main.__globals__, {"choose": lambda *args: [3]}):
        main("schedule")
    assert not schedule.TIMER.exists() and not schedule.SERVICE.exists()
    assert "schedule" not in json.loads(profile.read_text())
    main("scheduled")
print("Schedule passed")
PY
