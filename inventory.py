"""Record package provenance for recovery alongside a home snapshot."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def lines(*args):
    return subprocess.check_output(args, text=True, timeout=90,
                                   env=dict(os.environ, LC_ALL="C")).splitlines()


ETC = Path("/etc")
SETTINGS = (
    "omarchy", "xdg", "fonts", "environment", "environment.d", "locale.conf",
    "locale.gen", "vconsole.conf", "profile.d", "pipewire", "wireplumber",
    "pulse", "asound.conf", "modprobe.d", "modules-load.d", "udev/rules.d",
    "sysctl.d", "NetworkManager/conf.d", "NetworkManager/NetworkManager.conf",
    "systemd/system", "systemd/user", "systemd/logind.conf", "systemd/sleep.conf",
    "systemd/system.conf", "systemd/user.conf",
)


def settings():
    # Keep original paths for staged recovery. Never follow top-level links.
    paths = [ETC / name for name in SETTINGS]
    paths.extend(sorted((ETC / "systemd").glob("*.conf.d")))
    selected, skipped = [], []
    for path in paths:
        if not path.exists():
            continue
        if path.resolve() != path or not os.access(path, os.R_OK | (os.X_OK if path.is_dir() else 0)):
            skipped.append(str(path))
        elif path.is_file() or path.is_dir():
            selected.append(str(path))
    return selected, skipped


def record(home):
    packages = dict(row.split(" ", 1) for row in lines("pacman", "-Q"))
    if not packages:
        raise ValueError("Empty pacman inventory")
    explicit = lines("pacman", "-Qqe")
    # -Qqm exits with status 1 on machines with no foreign packages.
    native = set(lines("pacman", "-Qqn"))
    apps = []
    if shutil.which("flatpak"):
        fields = ["application", "arch", "branch", "origin", "installation", "version"]
        for row in lines("flatpak", "list", "--app", "--columns=" + ",".join(fields)):
            apps.append(dict(zip(fields, row.split("\t"))))
    selected, skipped = settings()
    zone = ETC / "localtime"
    data = dict(schema=2, system_settings=selected, skipped_settings=skipped,
                timezone=os.readlink(zone) if zone.is_symlink() else None, home=str(home), packages=packages, explicit=explicit,
                foreign=sorted(set(packages) - native), flatpaks=apps)
    folder = home / ".local/state/omachrono"
    folder.mkdir(parents=True, exist_ok=True)
    if folder.resolve() != folder:
        raise ValueError("Recovery inventory must be inside the home directory")
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as stream:
        json.dump(data, stream, sort_keys=True, indent=2)
        stream.write("\n")
    os.replace(stream.name, folder / "inventory.json")
    return selected
