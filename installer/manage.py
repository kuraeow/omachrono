"""Manage OmaChrono program files only. No access to repositories or secrets."""
import argparse
import base64
import curses
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home()
STATE = HOME / ".local/state/omachrono-installer"
CONF = HOME / ".config/omarchy"
LIB = HOME / ".local/lib/omachrono"
HELPER = Path("/usr/local/lib/omachrono/apply")
HOOKS = [CONF / "hooks" / event / "omachrono" for event in ("post-update.d", "post-boot.d")]
PENDING = STATE / "pending"
RECEIPT = STATE / "installed.json"
MENU = CONF / "extensions/omarchy-menu.jsonc"
SHELL = CONF / "shell.json"
URL = "https://github.com/kuraeow/omachrono.git"
LANG = CONF / "language"
RU = LANG.read_text().strip().startswith("ru") if LANG.is_file() else os.getenv("LANG","").startswith("ru")
NAMES = "omachrono panel volumes.py schedule.py inventory.py shares.py desktop.py disk_status.py backup_job.py recovery.py restore_apply.py".split()
PLUGINS = ("kuraeow.omachrono", "kuraeow.chrono-ui")


def tr(en, ru):
    return ru if RU else en


def run(*args, **kw):
    return subprocess.run(args, cwd=ROOT, check=True, **kw)


def git(*args):
    return run("git", *args, stdout=subprocess.PIPE, text=True).stdout.strip()


def targets():
    files = {LIB / name: ROOT / "src" / name for name in NAMES}
    for plugin, qml in zip(PLUGINS, ("Chrono.qml", "Dialog.qml")):
        for name in (qml, "manifest.json", "i18n/en.json", "i18n/ru.json"):
            files[CONF / "plugins" / plugin / name] = ROOT / "plugins" / plugin / name
    return files


def safe(path):
    if path.resolve() != path or path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Unexpected path: {path}")


def digest(path):
    safe(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def write(path, data, mode=0o600):
    safe(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def clean(preview=False):
    # Only regular, self-identifying transaction records. Never descend into directories.
    records = []
    for path in STATE.iterdir():
        if (not re.fullmatch(r"snapshot-[0-9]{19}\.json", path.name) or path.is_symlink()
                or not path.is_file() or path.stat().st_nlink != 1):
            continue
        try:
            data = json.loads(path.read_bytes())
            if isinstance(data, dict) and data.get("format") == "omachrono-installer-1" and isinstance(data.get("files"), dict):
                records.append(path)
        except (ValueError, OSError):
            continue
    old = sorted(records, reverse=True)[3:]
    print(tr("Old installer copies", "Старые копии установщика"), len(old), sum(p.stat().st_size for p in old), "B")
    for path in old:
        print(path)
        if not preview:
            path.unlink()


def save(paths):
    files = {}
    for path in paths:
        safe(path)
        files[str(path)] = [base64.b64encode(path.read_bytes()).decode(), path.stat().st_mode & 0o777] if path.exists() else None
    write(STATE / f"snapshot-{time.time_ns()}.json",
          json.dumps(dict(format="omachrono-installer-1", files=files)).encode())
    return files


def restore(files):
    for name, entry in reversed(list(files.items())):
        path = Path(name)
        if entry is None:
            path.unlink(missing_ok=True)
        elif path == HELPER:
            if digest(path) != hashlib.sha256(base64.b64decode(entry[0])).hexdigest():
                with tempfile.NamedTemporaryFile(dir=STATE) as old:
                    old.write(base64.b64decode(entry[0]))
                    old.flush()
                    run("sudo", "install", "-o", "root", "-g", "root", "-m755", old.name, path)
        else:
            write(path, base64.b64decode(entry[0]), entry[1])


def installed():
    panel = any(p.exists() for p in targets())
    for path in (*targets(), *HOOKS, RECEIPT, PENDING, HELPER):
        safe(path)
    return panel, HELPER.exists(), any(h.exists() for h in HOOKS)


def known(path, source, receipt):
    now = digest(path)
    if not source.is_file():
        raise ValueError(f"Missing source: {source}")
    if now == digest(source) or (now and now == receipt.get(str(path))):
        return True
    if not now:
        return str(path) not in receipt
    if str(path) in receipt:
        return False
    # Legacy installs have no receipt. Accept only exact matches from this project's history.
    rel = str(source.relative_to(ROOT))
    blob = git("hash-object", "--", str(path))
    # Also recognize pre-move files from installations without a receipt.
    paths = [rel]
    if rel.startswith("src/"):
        paths.append(rel.removeprefix("src/"))
    elif rel.startswith("plugins/"):
        paths.append("plugin/" + rel.removeprefix("plugins/"))
    return any(line.startswith(blob + " ") for line in
               git("rev-list", "--objects", "HEAD", "--", *paths).splitlines())


def validate_checkout():
    if (ROOT != HOME / ".local/share/omachrono" or not (ROOT / ".git").is_dir()
            or git("remote","get-url","origin") != URL or git("branch","--show-current") != "main"
            or git("status","--porcelain","--untracked-files=all")):
        raise ValueError(tr("Expected a clean managed checkout on main.", "Нужна управляемая копия main без локальных изменений."))


def changes(panel, helper, auto):
    files = targets() if panel else {}
    if helper:
        files[HELPER] = ROOT / "src/restore_apply.py"
    if auto:
        files.update({h: ROOT / "installer/post-update" for h in HOOKS})
    receipt = json.loads(RECEIPT.read_text()) if RECEIPT.exists() else {}
    for path, source in files.items():
        if not known(path, source, receipt):
            raise ValueError(tr("Local change, stopped", "Локальные изменения, остановлено") + f": {path}")
    return files


def check_plugins():
    for plugin in PLUGINS:
        run("omarchy","plugin","validate",ROOT / "plugins" / plugin)


def apply(panel, helper, auto, automatic=False):
    previous = installed()
    files = changes(panel, helper, auto or previous[2])
    changed = {p for p, src in files.items() if digest(p) != digest(src)}
    refresh = bool(changed.intersection(targets()))
    if previous == (panel,helper,auto) and not changed and RECEIPT.is_file():
        PENDING.unlink(missing_ok=True)
        clean()
        return
    if automatic and HELPER in changed:
        raise ValueError("System helper changed. Run omachrono update in a terminal.")
    if refresh:
        check_plugins()
        if previous[0] and not shutil.which("restic"):
            raise ValueError("Restic is missing. Reinstall it with pacman.")
    if previous[0] and not panel:
        if MENU.exists():
            sys.path.insert(0, str(ROOT / "installer"))
            import menu
            text = MENU.read_text()
            if menu.BEGIN in text and all(menu.render(text, ru) != text for ru in (True,False)):
                raise ValueError(f"Local menu edits: {MENU}")
        if any((HOME / ".config/systemd/user" / ("omachrono." + ext)).exists() for ext in ["timer","service"]):
            raise ValueError(tr("Turn scheduling off before removing the panel.", "Перед удалением панели отключите расписание."))
    # Hold the same lock as interactive and scheduled operations.
    lock = HOME / ".local/state/omachrono/panel.lock"
    safe(lock)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        paths = [RECEIPT, *HOOKS, PENDING]
        if refresh or panel != previous[0]:
            paths.extend(targets())
        if panel != previous[0]:
            paths.extend([MENU, SHELL])
        if helper != previous[1] or HELPER in changed:
            paths.append(HELPER)
        backup = save(paths)
        try:
            if refresh:
                run("./installer/install-panel.sh", *(["--refresh"] if previous[0] else []))
            elif previous[0] and not panel:
                for plugin in PLUGINS:
                    run("omarchy","plugin","disable",plugin)
                run(sys.executable,"-B","installer/menu.py","--remove")
                for path in targets():
                    path.unlink(missing_ok=True)
                run("omarchy-shell","shell","reloadPlugins")
                run("omarchy","menu","refresh")
            for path in HOOKS:
                if auto:
                    write(path, (ROOT / "installer/post-update").read_bytes(), 0o755)
                else:
                    path.unlink(missing_ok=True)
            PENDING.unlink(missing_ok=True)
            record = {str(p):digest(src) for p, src in files.items() if auto or p not in HOOKS}
            for path, expected in record.items():
                if Path(path) != HELPER and digest(Path(path)) != expected:
                    raise ValueError(f"Installation incomplete: {path}")
            write(RECEIPT, json.dumps(record).encode())
            # Last step. Never run sudo from the automatic hook.
            if HELPER in changed:
                run("sudo","install","-D","-o","root","-g","root","-m755", ROOT / "src/restore_apply.py", HELPER)
            elif previous[1] and not helper:
                run("sudo","unlink",HELPER)
        except BaseException:
            restore(backup)
            if refresh or previous[0] != panel:
                subprocess.run(["omarchy-shell","shell","reloadPlugins"],check=False)
                subprocess.run(["omarchy","menu","refresh"],check=False)
            raise
    try:
        clean()
    except OSError as exc:
        print(f"Cleanup: {exc}", file=sys.stderr)


def review(before, after, revision=""):
    labels = [tr("Backup panel", "Панель резервных копий"),
              tr("Desktop recovery (sudo)", "Восстановление системы (sudo)"),
              tr("Update with Omarchy", "Обновлять вместе с Omarchy")]
    if revision:
        print(revision)
    for name, old, new in zip(labels, before, after):
        print("+" if new and not old else "−" if old and not new else "✓" if new else "·", name)
    if after[0] and not before[0] and not shutil.which("restic"):
        print("+ Restic (pacman, sudo)")


def choose(before):
    opts = list(before if any(before) else (True, True, False))
    names = [tr("Backup panel", "Панель резервных копий"),
             tr("Desktop recovery (sudo)", "Восстановление системы (sudo)"),
             tr("Update with Omarchy", "Обновлять вместе с Omarchy")]

    def screen(win):
        cursor = 0
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        while True:
            win.erase()
            height, width = win.getmaxyx()
            if height < 10 or width < 38:
                raise ValueError("Please enlarge your terminal.")
            win.addstr(1, 2, "OmaChrono", curses.A_BOLD)
            for i, label in enumerate(names):
                mark = "✓" if opts[i] else " "
                win.addnstr(3+i, 2, f" [{mark}] {label} ", width-3,
                            curses.A_REVERSE if cursor == i else curses.A_NORMAL)
            win.addnstr(7, 2, tr("Space Toggle · Enter Review · Esc Cancel",
                                "Пробел Выбор · Enter Проверить · Esc Отмена"), width-3)
            key = win.getch()
            if key in (27, ord("q")):
                return None
            if key in (10, 13, curses.KEY_ENTER):
                return tuple(opts)
            if key in (curses.KEY_UP,curses.KEY_DOWN):
                cursor = (cursor + (1 if key == curses.KEY_DOWN else -1)) % len(names)
            if key == 32:
                opts[cursor] = not opts[cursor]
                if cursor == 0 and not opts[0]:
                    opts[:] = [False]*3
                elif opts[cursor]:
                    opts[0] = True

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError("Use a terminal or omachrono install --yes")
    return curses.wrapper(screen)


def main():
    parser = argparse.ArgumentParser(prog="omachrono")
    parser.add_argument("action", nargs="?", choices=["status","check","clean","update","install","remove"])
    parser.add_argument("--auto-update", choices=["on","off"])
    parser.add_argument("--panel-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--automatic", action="store_true",help=argparse.SUPPRESS)
    parser.add_argument("--apply-local", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if (args.panel_only and args.action != "install" or args.automatic and args.action != "update"
            or args.auto_update and args.action not in (None, "install")):
        parser.error("Invalid combination")
    if STATE.resolve() != STATE:
        raise ValueError(f"Unexpected state directory: {STATE}")
    if args.action == "clean":
        clean(args.dry_run)
        return
    before = installed()
    if args.action in ("status","check"):
        review(before,before,git("rev-parse","--short","HEAD"))
        if PENDING.exists():
            print(tr("Update pending", "Обновление отложено"))
        if args.action == "check":
            validate_checkout()
            files = changes(*before)
            if before[0]:
                check_plugins()
                if not shutil.which("restic"):
                    raise ValueError("Missing restic")
            for path, src in files.items():
                if digest(path) != digest(src):
                    raise ValueError(f"Run omachrono update: {path}")
        return
    validate_checkout()
    changes(*before)
    old = git("rev-parse","HEAD")
    new = old
    after = before
    if args.action == "update" and not args.apply_local:
        if args.automatic and not before[2]:
            return
        os.environ["GIT_TERMINAL_PROMPT"] = "0"
        git("fetch","--no-tags","origin","main")
        new = git("rev-parse","FETCH_HEAD")
        git("merge-base","--is-ancestor",old,new)
        if old != new:
            print(git("log","--oneline","--max-count=12",old+".."+new))
            if git("show",new+":installer/protocol") != "1":
                raise ValueError("Incompatible installer. Review the new release before updating.")
    elif args.action == "install":
        after = True, before[1] or not args.panel_only, before[2]
    elif args.action == "remove":
        after = False, False, False
    elif not args.auto_update and not args.apply_local:
        after = choose(before)
        if after is None:
            return
    if args.auto_update:
        after = after[0], after[1], args.auto_update == "on"
    if after[2] and not after[0]:
        raise ValueError("Install the panel first.")
    review(before,after,old[:8]+" → "+new[:8])
    if new != old:
        print(git("diff","--stat",old,new))
    if after[2] and not before[2]:
        print(tr("Hooks will run code from GitHub main as your user.",
                 "Хуки будут запускать код из GitHub main от вашего имени."))
    if args.dry_run:
        return
    if not args.automatic and not args.yes:
        if input(tr("Apply changes? [y/N] ", "Применить изменения? [д/Н] ")).lower().strip() not in ("y","yes","д","да"):
            return
    if args.automatic and not args.apply_local and (not os.getenv("WAYLAND_DISPLAY") or
            subprocess.run(["omarchy-shell","shell","ping"], capture_output=True, timeout=10).returncode):
        write(PENDING,b"1")
        print("OmaChrono: retry at next login")
        return
    moved = new != old
    if moved:
        validate_checkout()
        if git("rev-parse","HEAD") != old:
            raise ValueError("Checkout changed during review")
        git("merge","--ff-only",new)
    try:
        if moved:
            # Reload the installer from the fast-forwarded checkout under the same outer lock.
            run(sys.executable,"-B",ROOT / "installer/manage.py","update","--yes","--apply-local",
                *(["--automatic"] if args.automatic else []))
        else:
            apply(*after, automatic=args.automatic)
    except BaseException:
        if moved and git("rev-parse","HEAD") == new and not git("status","--porcelain"):
            git("reset","--keep",old)
        if args.automatic:
            write(PENDING,b"1")
        raise


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, EOFError, subprocess.SubprocessError, curses.error) as error:
        print("OmaChrono:", error, file=sys.stderr)
        sys.exit(1)
