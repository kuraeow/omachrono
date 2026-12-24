#!/usr/bin/env bash
# Run with an isolated PATH so the host's sudo, pacman and restic cannot run.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap '/usr/bin/rm -r -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/home/.local/lib/omachrono" "$tmp/store/OmaChrono"
for cmd in bash python3 install dirname jq findmnt sleep; do ln -s "$(command -v "$cmd")" "$tmp/bin/$cmd"; done
printf '%s\n' '#!/bin/bash' 'echo ok' > "$tmp/bin/omarchy"
chmod +x "$tmp/bin/omarchy"
for cmd in omarchy-shell omarchy-launch-tui; do ln -s /usr/bin/true "$tmp/bin/$cmd"; done
cat > "$tmp/bin/sudo" <<'MOCK'
#!/usr/bin/env bash
[[ "$*" == "pacman -S --needed --noconfirm restic" ]] || exit 2
echo install >> "$HOME/log"
[[ ! -e "$HOME/fail" ]] || exit 1
/usr/bin/ln -s /usr/bin/true "$HOME/../bin/restic"
MOCK
cat > "$tmp/bin/gum" <<'MOCK'
#!/usr/bin/env bash
[[ "$1" == confirm && "$*" == *Restic* ]] || exit 2
exit "$ANSWER"
MOCK
chmod +x "$tmp/bin/"{sudo,gum}
ln -s /usr/bin/true "$tmp/home/.local/lib/omachrono/restic"
touch "$tmp/store/OmaChrono/config" "$tmp/home/fail"
export HOME="$tmp/home" PATH="$tmp/bin"
if ./installer/install-panel.sh; then exit 1; fi
test ! -e "$HOME/.local/lib/omachrono/panel"
/usr/bin/unlink "$HOME/fail"
: > "$HOME/log"
./installer/install-panel.sh
./installer/install-panel.sh
[[ $(<"$HOME/log") == install ]]
/usr/bin/unlink "$tmp/bin/restic"
if ./src/omachrono --storage "$tmp/store" restore 12345678 "$tmp/target" 2>"$tmp/error"; then exit 1; fi
[[ $(<"$tmp/error") == *"sudo pacman -S restic"* && ! -e "$tmp/target" ]]
PYTHONPATH="$PWD/src" python3 -B - <<'PY'
import json, os, subprocess, pathlib
home = pathlib.Path.home()
profile = home / ".local/state/omachrono/panel.json"
profile.parent.mkdir(parents=True)
from volumes import identity, fingerprint
store = home.parent/'store'
original = json.dumps(dict(storage=str(store), last=1, volume=identity(store), fingerprint=fingerprint(store)))
profile.write_text(original)
master, slave = os.openpty()
for answer, code in [('1',130), ('0',0)]:
    os.write(master,b'\n')
    result = subprocess.run([home/'.local/lib/omachrono/panel','list'], stdin=slave,
                            env=dict(os.environ,ANSWER=answer),timeout=5)
    assert result.returncode == code
    assert profile.read_text() == original
    assert (home/'log').read_text().count('install') == (1 if answer=='1' else 2)
PY
echo "Installer and missing Restic checks passed"
