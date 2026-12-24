#!/usr/bin/python3 -I
"""Root-owned desktop recovery helper. No repository credentials, mounts or user code run as root."""
import ctypes
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import sys
import time

PROGRAM = "/usr/local/lib/omachrono/apply"
UNIT = "omachrono-switch"
NAME = re.compile(r"[a-z0-9][a-z0-9@+._-]{0,119}")
APP = re.compile(r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_-]+){2,}")
HARDWARE = re.compile(r"^(?:linux(?:$|-)|nvidia|amd-ucode|intel-ucode|limine|grub|efibootmgr|broadcom|xf86-video|vulkan-|cuda|virtualbox|dkms|systemd(?:$|-))")


def quiet(*args, timeout=30):
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=timeout).returncode == 0


def output(*args):
    return subprocess.check_output(args, timeout=30, text=True).strip()


def exchange(a, b):
    # Both directories stay present even on power failure.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(a), -100, os.fsencode(b), 2):
        raise OSError(ctypes.get_errno(), "Cannot atomically switch home directories")


def validate(uid, token):
    if os.geteuid() or uid < 1000 or not re.fullmatch("[a-z0-9_]{8}", token):
        raise ValueError("Invalid request")
    user = pwd.getpwuid(uid)
    home = Path(user.pw_dir)
    if (home != Path("/home") / user.pw_name or home.resolve() != home or
            home.stat().st_uid != uid or home.is_mount() or home.parent.stat().st_uid != 0
            or home.parent.stat().st_mode & 0o022):
        raise ValueError("Unsupported home layout")
    if output("systemctl", "show", "display-manager.service", "-p", "Id", "--value") != "greetd.service":
        raise ValueError("Unsupported display manager")
    return home


def package_plan(data, installed, available):
    requested = {s for s in data["packages"] if NAME.fullmatch(s)} - installed
    safe = {s for s in requested & available if not HARDWARE.match(s)}
    apps = {s for s in data["flatpaks"] if len(s) < 150 and APP.fullmatch(s)}
    if len(requested) > 1000 or len(apps) > 100:
        raise ValueError("Invalid application list")
    return sorted(safe), sorted(requested-safe), sorted(apps)


def progress(phase, name, index, total):
    print(json.dumps(dict(phase=phase, item=name, index=index, total=total)), flush=True)


def install_packages(packages):
    # Keep the transaction intact. Dependencies are outside the requested list.
    pending = set(packages)
    progress("packages", "", 0, len(pending))
    command = ["pacman", "-S", "--noconfirm", "--needed", "--", *packages]
    if shutil.which("stdbuf"):
        command = ["stdbuf", "-oL", *command]
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, errors="replace") as proc:
        for line in proc.stdout:
            match = re.fullmatch(r"installing (.+?)(?:[.]{3}|…)", line.strip())
            if match and match[1] in pending:
                pending.remove(match[1])
                progress("packages", match[1], len(packages) - len(pending), len(packages))
    # The caller queries pacman for the actual result, including failed transactions.


def install_apps(data):
    print("packages", flush=True)
    installed = set(output("pacman", "-Qq").splitlines())
    available = set(output("pacman", "-Slq").splitlines())
    packages, skipped, apps = package_plan(data, installed, available)
    if packages:
        # Do not replace the clean system with an older package database.
        install_packages(packages)
        skipped += sorted(set(packages)-set(output("pacman","-Qq").splitlines()))
    if apps:
        print("flatpaks", flush=True)
        if shutil.which("flatpak"):
            present = set(output("flatpak","list","--system","--app","--columns=application").splitlines())
            missing = sorted(set(apps) - present)
            for index, app in enumerate(missing, 1):
                progress("flatpaks", app, index, len(missing))
                if not quiet("flatpak","install","--system","--noninteractive","-y","flathub",app,timeout=1200):
                    skipped.append(app)
        else:
            skipped += apps
    skipped.extend(s for s in data.get("foreign", []) if NAME.fullmatch(s))
    return skipped


def apply_region(data, skipped):
    zone = data.get("zone", "").removeprefix("/usr/share/zoneinfo/")
    if zone and re.fullmatch(r"[A-Za-z0-9_+-]+(?:/[A-Za-z0-9_+-]+)*", zone):
        if not quiet("timedatectl", "set-timezone", zone):
            skipped.append("timezone")
    lang = data.get("lang", "")
    if re.fullmatch(r"[a-zA-Z][A-Za-z0-9_.@-]{0,64}", lang):
        if not quiet("localectl", "set-locale", "LANG="+lang):
            skipped.append("LANG")


def stop_user(uid):
    subprocess.run(["systemctl","stop","greetd.service"], check=True, timeout=90)
    quiet("loginctl","terminate-user",str(uid))
    quiet("systemctl","stop",f"user@{uid}.service", timeout=90)
    for _ in range(30):
        if subprocess.run(["pgrep","-u",str(uid)],stdout=subprocess.DEVNULL).returncode == 1:
            return
        time.sleep(1)
    raise RuntimeError("User processes still running")


def desktop_ready(uid):
    stable = 0
    for _ in range(150):
        if all(quiet("pgrep","-u",str(uid),"-x",name) for name in ("Hyprland","quickshell")):
            stable += 1
            if stable >= 8:
                return True
        else:
            stable = 0
        time.sleep(1)
    return False


def switch(uid, home, stage, previous, rollback):
    moved = False
    try:
        stop_user(uid)
        if not rollback:
            source = stage / "tree" / home.relative_to("/")
            if (source.resolve() != source or not source.is_dir() or source.stat().st_uid != uid
                    or source.stat().st_dev != home.stat().st_dev or previous.exists()):
                raise ValueError("Unverified stage layout")
            source.rename(previous)
        elif not previous.is_dir() or previous.is_symlink():
            raise ValueError("No previous home")
        exchange(home, previous)
        moved = True
        os.sync()
        subprocess.run(["systemctl","start","greetd.service"], check=True, timeout=90)
        if not desktop_ready(uid):
            raise RuntimeError("Desktop did not start")
    except Exception:
        if moved:
            stop_user(uid)
            exchange(home, previous)
        raise
    finally:
        quiet("systemctl","start","greetd.service",timeout=90)


def main():
    os.umask(0o077)
    os.chdir("/")
    mode, token = sys.argv[1:3]
    uid = int(os.environ["PKEXEC_UID"] if mode == "prepare" else sys.argv[3])
    os.environ.clear()
    os.environ.update(PATH="/usr/bin:/usr/sbin", HOME="/root", LANG="C.UTF-8")
    home = validate(uid, token)
    stage = home / (".omachrono-stage-" + token)
    vault = home.parent / (".omachrono-" + str(uid))
    vault.mkdir(mode=0o700, exist_ok=True)
    if vault.is_symlink() or vault.stat().st_uid or vault.stat().st_mode & 0o077:
        raise ValueError("Unsafe recovery directory")
    previous = vault / token
    lock = (vault / "lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if mode == "prepare":
        if previous.exists() or not quiet("systemctl","is-active","--quiet","greetd.service"):
            raise ValueError("Not ready")
        # Read user data as its owner. Do not follow user-controlled paths with root privileges.
        raw = output("setpriv","--reuid",str(uid),"--regid",str(pwd.getpwuid(uid).pw_gid),
                     "--clear-groups","--no-new-privs","head","-c","65536",str(stage/"prepared.json"))
        data = json.loads(raw)
        skipped = install_apps(data)
        zone = output("timedatectl","show","--property=Timezone","--value")
        locale = Path("/etc/locale.conf")
        lang = next((v[5:] for v in locale.read_text().splitlines() if v.startswith("LANG=")), "") if locale.exists() else ""
        (vault / (token+".json")).write_text(json.dumps({"before":{"zone":zone, "lang":lang},
                  "after":{"zone":data.get("zone",""),"lang":data.get("lang","")},"skipped":skipped,"boot":Path("/proc/sys/kernel/random/boot_id").read_text().strip()}))
        print("switching", flush=True)
        fcntl.flock(lock, fcntl.LOCK_UN)
        subprocess.run(["systemd-run","--collect","--unit="+UNIT,PROGRAM,"switch",token,str(uid)],check=True)
    elif mode in ("switch","rollback"):
        if mode == "switch":
            time.sleep(3)
        report = vault / (token+".json")
        result = json.loads(report.read_text())
        try:
            switch(uid, home, stage, previous, mode=="rollback")
            result["status"] = "restored" if mode=="switch" else "rolled-back"
            try:
                apply_region(result["after" if mode=="switch" else "before"],result["skipped"])
            except (OSError, subprocess.SubprocessError):
                result["skipped"].append("region")
        except Exception:
            result["status"] = "failed"
            raise
        finally:
            result["same_boot"] = result["boot"] == Path("/proc/sys/kernel/random/boot_id").read_text().strip()
            report.write_text(json.dumps(result))
            print(json.dumps(result),flush=True)
            summary = Path("/var/lib/omachrono")
            summary.mkdir(mode=0o755, exist_ok=True)
            summary.chmod(0o755)
            tmp = summary / (token+".tmp")
            with tmp.open("x") as stream:
                json.dump(dict(result, token=token),stream)
            os.chown(tmp,uid,-1)
            tmp.replace(summary / f"restore-{uid}.json")
    else:
        raise ValueError("Invalid mode")


if __name__ == "__main__":
    main()
