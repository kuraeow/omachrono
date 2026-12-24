#!/usr/bin/env bash
# No host package manager, user session, live network, root helper or repository.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1])" "$tmp"' EXIT
export HOME="$tmp/home" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export PATH="$tmp/bin:$PATH" WAYLAND_DISPLAY=fixture
mkdir -p "$HOME" "$tmp/bin" "$tmp/main"
cp -r installer plugins src setup.sh omachrono "$tmp/main/"
cd "$tmp/main"
sed -i 's|https://github.com/kuraeow/omachrono.git|'"$tmp"'/main|g' setup.sh installer/manage.py
sed -i 's|/usr/local/lib/omachrono/apply|'"$tmp"'/system/apply|g' installer/manage.py
git init -qb main
commit() { git add .; git -c user.name=test -c user.email=test@example.org commit -qm fixture; }
commit
cat > "$tmp/bin/omarchy" <<'MOCK'
#!/bin/bash
if [[ $1 == plugin && $2 == validate && -e $HOME/incompatible ]]; then exit 1; fi
if [[ $1 == bar ]]; then echo bar >> "$HOME/bar"; fi
echo ok
MOCK
cat > "$tmp/bin/omarchy-shell" <<'MOCK'
#!/bin/bash
[[ ! -e $HOME/fail ]]
MOCK
cat > "$tmp/bin/sudo" <<'MOCK'
#!/bin/bash
echo sudo >> "$HOME/privileged"
if [[ -f $HOME/allow-helper ]]; then
  case "$1" in
    install) mkdir -p "$HOME/../system"; cp src/restore_apply.py "$HOME/../system/apply"; exit ;;
    unlink) unlink "$HOME/../system/apply"; exit ;;
  esac
fi
exit 1
MOCK
chmod +x "$tmp/bin/"*
ln -s /usr/bin/true "$tmp/bin/restic"
export PATH="$HOME/.local/bin:$PATH"
state="$HOME/.local/state/omachrono-installer"
dir="$HOME/.local/share/omachrono"
lib="$HOME/.local/lib/omachrono"
hooks="$HOME/.config/omarchy/hooks"
hook="$hooks/post-update.d/omachrono"
mkdir -p "$HOME/.local/state/omachrono" "$HOME/.config/systemd/user" "$HOME/.local/share/keyrings" "$HOME/OmaChrono/snapshots"
for f in .local/state/omachrono/panel.json .local/share/keyrings/default .config/systemd/user/omachrono.timer OmaChrono/snapshots/keep; do
  echo untouched > "$HOME/$f"
  sha256sum "$HOME/$f" >> "$tmp/sums"
done
./setup.sh install --panel-only --dry-run
test "$(readlink "$HOME/.local/bin/omachrono")" = "$dir/omachrono"
./setup.sh status
test ! -e "$lib"
# Open the real checklist in a disposable terminal and cancel before installation.
python3 - <<'END'
import os, pty, select, time
pid, fd = pty.fork()
if pid == 0:
    os.environ["TERM"]="xterm-256color"
    os.execvp("omachrono", ["omachrono"])
data=b""
end=time.monotonic()+5
while b"OmaChrono" not in data and time.monotonic() < end:
    if select.select([fd],[],[],1)[0]:
        data+=os.read(fd,4096)
assert b"OmaChrono" in data
os.write(fd,b"q")
assert os.waitpid(pid,0)[1] == 0
END
test ! -e "$lib"
(cd / && printf 'n\n' | omachrono install --panel-only)
test ! -e "$lib"
(cd / && omachrono install --panel-only --yes)
test ! -e "$hook"
omachrono check
omachrono status
omachrono --storage "$tmp" --help | grep -q storage
omachrono --auto-update on --yes
test -x "$hook"
echo '# change' >> src/shares.py; commit
env -u WAYLAND_DISPLAY "$hook"
test -f "$state/pending"
"$hooks/post-boot.d/omachrono"
cmp src/shares.py "$lib/shares.py"
test ! -e "$state/pending"
echo '# new' >> src/shares.py; commit
rev=$(git -C "$dir" rev-parse HEAD)
touch "$HOME/fail"
if omachrono update --yes; then exit 1; fi
test "$(git -C "$dir" rev-parse HEAD)" = "$rev"
cmp "$dir/src/shares.py" "$lib/shares.py"
unlink "$HOME/fail"
touch "$HOME/incompatible"
if omachrono update --yes; then exit 1; fi
unlink "$HOME/incompatible"
echo edit >> "$lib/shares.py"
if omachrono update --yes; then exit 1; fi
grep -q edit "$lib/shares.py"
cp "$dir/src/shares.py" "$lib/"
touch "$dir/local-file"
if omachrono update --yes; then exit 1; fi
unlink "$dir/local-file"
omachrono update --yes
test "$(wc -l < "$HOME/bar")" -eq 1
test ! -e "$HOME/privileged"
if omachrono install --yes; then exit 1; fi
test -f "$HOME/privileged"
touch "$HOME/allow-helper"
omachrono install --yes
cmp src/restore_apply.py "$tmp/system/apply"
echo '# helper update' >> src/restore_apply.py; commit
if "$hook"; then exit 1; fi
test "$(wc -l < "$HOME/privileged")" -eq 2
omachrono update --yes
cmp src/restore_apply.py "$tmp/system/apply"
omachrono --auto-update off --yes
test ! -e "$hook"
mkdir -p "$state/backup-12345678"
ln -s "$HOME/OmaChrono" "$state/snapshot-0000000000000000000.json"
cp "$(find "$state" -type f -name 'snapshot-*' | head -1)" "$state/snapshot-0000000000000000001.json"
omachrono clean --dry-run
test -f "$state/snapshot-0000000000000000001.json"
omachrono clean
test ! -f "$state/snapshot-0000000000000000001.json"
test -L "$state/snapshot-0000000000000000000.json"
test -d "$state/backup-12345678"
if omachrono remove --yes; then exit 1; fi
sha256sum -c "$tmp/sums"
unlink "$HOME/.config/systemd/user/omachrono.timer"
omachrono remove --yes
test ! -e "$lib/desktop.py"
test ! -e "$tmp/system/apply"
echo 2 > installer/protocol; commit
if omachrono update --yes; then exit 1; fi
test "$(cat "$dir/installer/protocol")" = 1
test -f "$HOME/OmaChrono/snapshots/keep"
echo 'Managed installation checks passed'
