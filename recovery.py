"""Unprivileged restore preparation. Only the verified home changes sessions."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import secrets

HELPER = Path("/usr/local/lib/omachrono/apply")
HOME = Path.home()
LIB = Path(__file__).resolve().parent
TOKEN = re.compile(r"[a-z0-9_]{8}")
ERRORS = {"restoreHelper", "restoreSpace", "restoreSource", "restoreStage", "restoreAuth",
          "restoreApply", "restoreBusy", "restoreVerify", "restoreApps", "restoreStopped"}


def check_helper():
    if (not HELPER.is_file() or HELPER.is_symlink() or not os.access(HELPER, os.X_OK)
            or HELPER.stat().st_uid != 0 or HELPER.stat().st_mode & 0o022):
        raise ValueError("restoreHelper")


def directory(token):
    if not TOKEN.fullmatch(token):
        raise ValueError("restoreStage")
    stage = HOME / (".omachrono-stage-" + token)
    if stage.resolve() != stage or not stage.is_dir() or stage.stat().st_uid != os.getuid():
        raise ValueError("restoreStage")
    return stage


def discard(token):
    stage = directory(token)
    if not (stage / "prepared.json").is_file():
        raise ValueError("restoreStage")
    shutil.rmtree(stage)
    return dict(page="history")


def safe_folder(base, relative):
    target = base / relative
    if target.resolve() != target:
        raise ValueError("restoreSource")
    target.mkdir(parents=True, exist_ok=True)
    return target


def read_inventory(new):
    path = new / ".local/state/omachrono/inventory.json"
    if (not path.is_file() or path.resolve() != path or path.stat().st_size > 8_000_000
            or not (new / ".config/hypr/hyprland.lua").is_file()):
        raise ValueError("restoreSource")
    data = json.loads(path.read_text())
    if data.get("home") != str(HOME) or data.get("schema") != 2:
        raise ValueError("restoreSource")
    return data


def archive_session_links(new, preserved, source_host=None):
    # Never follow the symlinks to their socket paths or touch a shared profile.
    for pattern in (".config/*", ".config/BraveSoftware/*", ".var/app/*/config/*"):
        for folder in new.glob(pattern):
            lock = folder / "SingletonLock"
            if folder.resolve() != folder or not lock.is_symlink():
                continue
            host, _, pid = os.readlink(lock).rpartition("-")
            if not host or not pid.isdigit() or (source_host and host != source_host):
                continue
            dest = safe_folder(preserved, Path("session-links") / folder.relative_to(new))
            for name in ("SingletonSocket", "SingletonCookie", "SingletonLock"):
                link = folder / name
                if link.is_symlink() and not os.path.lexists(dest / name):
                    link.rename(dest / name)


def prepare_home(new, profile, inventory):
    # Keep the target's current restore UI, even if the snapshot predates it.
    state = safe_folder(new, ".local/state/omachrono")
    preserved = safe_folder(state, "source")
    if any(preserved.iterdir()):
        preserved.rename(state / ("source-" + secrets.token_hex(4)))
        preserved.mkdir(mode=0o700)
    archive_session_links(new, preserved)
    for name in ("panel.json", "panel.lock"):
        original = state / name
        if original.is_symlink():
            raise ValueError("restoreSource")
        if original.exists():
            original.replace(preserved / name)
    local = dict(profile, hasHistory=True, last=0)
    local.pop("schedule", None)
    (state / "panel.json").write_text(json.dumps(local))
    units = safe_folder(new, ".config/systemd/user")
    for rel in ("timers.target.wants/omachrono.timer", "omachrono.service", "omachrono.timer"):
        path = units / rel
        if path.parent.resolve() != path.parent:
            raise ValueError("restoreSource")
        if path.exists() or path.is_symlink():
            path.replace(preserved / ("enabled.timer" if "/" in rel else path.name))
    for relative in (".local/lib/omachrono", ".config/omarchy/plugins/kuraeow.omachrono",
                     ".config/omarchy/plugins/kuraeow.chrono-ui"):
        src = HOME / relative
        dst = safe_folder(new, str(Path(relative).parent)) / src.name
        if dst.exists() or dst.is_symlink():
            dst.replace(preserved / src.name)
        shutil.copytree(src, dst, symlinks=True)
    installed = set(subprocess.check_output(["pacman", "-Qq"], text=True).splitlines())
    missing = sorted(set(inventory["explicit"]) - installed)
    flatpaks = sorted({a["application"] for a in inventory["flatpaks"]
                       if a.get("installation") == "system" and a.get("origin") == "flathub"})
    foreign = set(inventory["foreign"])
    return dict(packages=[p for p in missing if p not in foreign],
                foreign=[p for p in missing if p in foreign], flatpaks=flatpaks,
                zone=inventory.get("timezone") or "")


def skipped_names(plan):
    from restore_apply import HARDWARE, package_plan
    available = set(subprocess.check_output(["pacman", "-Slq"], text=True).splitlines())
    _, skipped, apps = package_plan(plan, set(), available)
    skipped = [name for name in skipped if not HARDWARE.match(name)] + plan["foreign"]
    if not shutil.which("flatpak"):
        skipped += apps
    def label(name):
        if name in ("amneziavpn", "amneziavpn-bin"):
            return "AmneziaVPN"
        if "." in name and name in apps:
            return name.split(".")[-1]
        return name.removesuffix("-bin").replace("-", " ").capitalize()
    return sorted({label(name) for name in skipped}, key=str.casefold)


def stage_backup(profile, secret, snapshot, run, emit):
    check_helper()
    if profile.get("schedule"):
        raise ValueError("restoreBusy")
    if not re.fullmatch(r"[a-f0-9]{64}", snapshot):
        raise ValueError("restoreSource")
    snaps = run(profile, secret, ["list"])
    chosen = next((s for s in snaps if s["id"] == snapshot), None)
    if not chosen or str(HOME) not in chosen["paths"]:
        raise ValueError("restoreSource")
    size = int(chosen.get("summary", {}).get("total_bytes_processed", 0))
    if size <= 0 or shutil.disk_usage(HOME).free < size + 4 * 1024**3:
        raise ValueError("restoreSpace")
    token = secrets.token_hex(4)
    stage = HOME / (".omachrono-stage-" + token)
    stage.mkdir(mode=0o700)
    try:
        emit(phase="downloading")
        tree = stage / "tree"
        try:
            run(profile, secret, ["restore", snapshot, str(tree)], True)
        except ValueError as exc:
            raise ValueError("restoreVerify") from exc
        emit(phase="checkingHome")
        new = tree / HOME.relative_to("/")
        inventory = read_inventory(new)
        plan = prepare_home(new, profile, inventory)
        # Keep backed-up system configuration for reference, never execute OS hooks from it.
        if (tree / "etc").is_dir():
            (tree / "etc").rename(new / ".local/state/omachrono/source/etc")
        # Only LANG is eligible for automatic application, never shell directives.
        locale = new / ".local/state/omachrono/source/etc/locale.conf"
        if locale.resolve() == locale and locale.is_file():
            for line in locale.read_text().splitlines():
                if re.fullmatch(r"LANG=[A-Za-z0-9_@.-]+", line):
                    plan["lang"] = line[5:]
        plan.update(fingerprint=profile["fingerprint"], snapshot=snapshot)
        (stage / "prepared.json").write_text(json.dumps(plan))
        return dict(page="applyRestore", stageId=token, skipped=skipped_names(plan))
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def apply(profile, token, snapshot, emit):
    check_helper()
    stage = directory(token)
    plan = json.loads((stage / "prepared.json").read_text())
    if (plan["snapshot"] != snapshot or plan["fingerprint"] != profile["fingerprint"]
            or profile.get("schedule")):
        raise ValueError("restoreStage")
    cmd = [str(HELPER), "prepare", token]
    language = HOME / ".config/omarchy/language"
    ru = language.is_file() and language.read_text().strip().startswith("ru")
    reason = ("OmaChrono установит приложения и заменит домашнюю папку пользователя" if ru else
              "OmaChrono will install applications and replace your home directory")
    emit(phase="authorizing")
    subprocess.run(["omarchy-shell", "-q", "omarchy.polkit", "expect", " ".join(cmd), reason],
                   capture_output=True, timeout=8)
    with subprocess.Popen(["pkexec", *cmd], stdout=subprocess.PIPE, text=True) as proc:
        for line in proc.stdout:
            if line.strip() in ("packages", "flatpaks", "switching"):
                emit(phase=line.strip())
            elif line.startswith("{"):
                event = json.loads(line)
                if event.get("phase") in ("packages", "flatpaks"):
                    emit(phase=event["phase"], item=event["item"], index=event["index"], total=event["total"])
        code = proc.wait()
    if code:
        raise ValueError("restoreAuth" if code in (126,127) else "restoreApply")
    return dict(page="done", message="switching")
