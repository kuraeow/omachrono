"""User timers for the active OmaChrono profile."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

UNITS = Path.home() / ".config/systemd/user"
TIMER = UNITS / "omachrono.timer"
SERVICE = UNITS / "omachrono.service"
MARK = "# Managed by OmaChrono\n"


def key(profile):
    fingerprint = profile["fingerprint"]
    if not re.fullmatch("[0-9a-f]{64}", fingerprint):
        raise ValueError("Invalid repository identity")
    return ["application", "omachrono", "repository", fingerprint]


def password(profile):
    result = subprocess.run(["secret-tool", "lookup", *key(profile)], check=True,
                            stdout=subprocess.PIPE, timeout=30)
    if not result.stdout:
        raise ValueError("Unlock the desktop keyring")
    return result.stdout.decode().rstrip("\n")


def store(profile, value):
    subprocess.run(["secret-tool", "store", "--label=OmaChrono", *key(profile)],
                   input=value, text=True, check=True, timeout=90)


def calendar(kind, clock="", day=""):
    if kind == "hourly":
        return "hourly"
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", clock):
        raise ValueError("Use HH:MM (00:00–23:59)")
    if kind == "daily":
        return "*-*-* " + clock
    if kind == "weekly" and day in ("Mon","Tue","Wed","Thu","Fri","Sat","Sun"):
        return day + " *-*-* " + clock
    raise ValueError("Invalid schedule")


def ctl(*args):
    subprocess.run(["systemctl", "--user", *args], check=True)


def write(path, text):
    with tempfile.NamedTemporaryFile("w", dir=UNITS, delete=False) as tmp:
        tmp.write(MARK + text)
    os.replace(tmp.name, path)


def configure(when):
    UNITS.mkdir(parents=True, exist_ok=True)
    for path in (SERVICE, TIMER):
        if path.is_symlink() or (path.exists() and not path.read_text().startswith(MARK)):
            raise ValueError(f"Unmanaged unit: {path}")
    if not when:
        if TIMER.exists():
            ctl("disable", "--now", TIMER.name)
            TIMER.unlink()
        SERVICE.unlink(missing_ok=True)
        ctl("daemon-reload")
        return
    subprocess.run(["systemd-analyze", "calendar", when], check=True, stdout=subprocess.DEVNULL)
    write(SERVICE, """[Unit]
Description=OmaChrono scheduled backup

[Service]
Type=oneshot
ExecStart="%h/.local/lib/omachrono/panel" scheduled
UMask=0077
Nice=10
TimeoutStartSec=infinity
""")
    write(TIMER, f"""[Unit]
Description=OmaChrono backup schedule

[Timer]
OnCalendar={when}
Persistent=true

[Install]
WantedBy=timers.target
""")
    ctl("daemon-reload")
    ctl("enable", TIMER.name)
    ctl("restart", TIMER.name)
