#!/usr/bin/env bash
# Exercise the terminal actions with scripted picker choices and a real repository.
set -euo pipefail
cd "$(dirname "$0")/../src"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export HOME="$tmp/home" RESTIC_PASSWORD=disposable RESTIC_CACHE_DIR="$tmp/cache" PATH="$tmp:$PATH"
mkdir -p "$tmp/My drive" "$HOME/Source" "$tmp/Recovered" "$HOME/Documents/.cache"
cat > "$tmp/gum" <<'GUM'
#!/usr/bin/env bash
case "$1" in
  choose)
    while [[ $1 != -- ]]; do shift; done; shift
    echo "$1" ;;
  file) echo "$PICK" ;;
  confirm) exit 0 ;;
  *) exit 2 ;;
esac
GUM
chmod +x "$tmp/gum"
mkdir -p "$HOME/.config/test-app" "$HOME/.var/app/example"
echo preference > "$HOME/.config/test-app/settings"
echo state > "$HOME/.var/app/example/state"
echo doc > "$HOME/Documents/example"
echo cache > "$HOME/Documents/.cache/temp"
echo hello > "$HOME/Source/hello"
mkdir -p "$tmp/conflict/OmaChrono"
# Simulate a mounted test drive without exposing real storage to the test.
add_drive() {
    PICK="$1" python3 -B - <<'PYTEST'
import os, runpy
from pathlib import Path
from unittest.mock import patch
main = runpy.run_path("panel")["main"]
with patch.dict(main.__globals__, {"drives": lambda _: {Path(os.environ["PICK"]): "Test drive"},
                                   "unmounted": lambda: [], "minimum_bytes": lambda _: 1}):
    main("add")
PYTEST
}
echo original > "$tmp/conflict/OmaChrono/info"
if add_drive "$tmp/conflict"; then exit 1; fi
test ! -e "$tmp/conflict/OmaChrono/config"
grep -qx original "$tmp/conflict/OmaChrono/info"
add_drive "$tmp/My drive"
mkdir -p "$tmp/etc/omarchy" "$tmp/etc/NetworkManager/system-connections"
echo example > "$tmp/etc/omarchy/language"
echo test > "$tmp/etc/locale.conf"
echo private > "$tmp/etc/NetworkManager/system-connections/private"
python3 -B - <<'PYBACKUP'
from pathlib import Path
import inventory, runpy
inventory.ETC = Path.home().parent / "etc"
runpy.run_path("panel")["main"]("backup")
PYBACKUP
profile="$HOME/.local/state/omachrono/panel.json"
grep -Fq "$HOME" "$profile"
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
rm "$HOME/.local/state/omachrono/panel.json"
add_drive "$tmp/My drive"
add_drive "$tmp/My drive/OmaChrono"
PICK="$tmp/Recovered" ./panel restore <<< "$id"
cmp "$HOME/Source/hello" "$tmp/Recovered/"OmaChrono-Restore-*"$HOME/Source/hello"
cmp "$HOME/Documents/example" "$tmp/Recovered/"OmaChrono-Restore-*"$HOME/Documents/example"
! compgen -G "$tmp/Recovered/OmaChrono-Restore-*$HOME/Documents/.cache/temp"
! grep -q disposable "$HOME/.local/state/omachrono/panel.json"
recovered=("$tmp/Recovered/"OmaChrono-Restore-*"$HOME")
cmp "$HOME/.config/test-app/settings" "$recovered/.config/test-app/settings"
cmp "$HOME/.var/app/example/state" "$recovered/.var/app/example/state"
jq -e '.packages.pacman and (.explicit | length > 0)' "$recovered/.local/state/omachrono/inventory.json"
cmp "$tmp/etc/omarchy/language" "$tmp/Recovered/"OmaChrono-Restore-*"$tmp/etc/omarchy/language"
cmp "$tmp/etc/locale.conf" "$tmp/Recovered/"OmaChrono-Restore-*"$tmp/etc/locale.conf"
! compgen -G "$tmp/Recovered/OmaChrono-Restore-*$tmp/etc/NetworkManager/system-connections/private"
echo "Panel recovery passed"

# No access to the real keyring or user manager, even on a developer desktop.
python3 -B - <<'PY'
from pathlib import Path
from unittest.mock import patch
import json, os, runpy, subprocess
import schedule

main = runpy.run_path("panel")["main"]
home = Path.home()
import inventory
inventory.ETC = home.parent / "etc"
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
         "choose": lambda *args: [0]}):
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
        drive = home.parent / "My drive"
        snapshots = json.loads(subprocess.check_output(
            ["restic", "-r", drive / "OmaChrono", "snapshots", "--json"],
            env=dict(os.environ, RESTIC_PASSWORD=secret)))
        assert len(snapshots) == 2
        assert all(set(s["paths"]) == {str(home), *inventory.settings()[0]} for s in snapshots)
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
