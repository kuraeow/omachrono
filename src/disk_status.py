"""Read volume statistics. Only an explicit panel open can request SMB reconnection."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from volumes import fingerprint, identity


def read_status(profile, reconnect=False):
    if reconnect and profile.get("remote"):
        import shares
        try:
            shares.reconnect(profile)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return {"reconnect": str(exc) != "wrongDisk"}
    folder = Path(profile["storage"])
    if not folder.is_dir() or identity(folder) != profile["volume"] or fingerprint(folder) != profile["fingerprint"]:
        return {}
    stats = shutil.disk_usage(folder)
    result = dict(used=stats.used, free=stats.free, total=stats.total)
    if profile.get("schedule"):
        try:
            states = subprocess.run(
                ["systemctl", "--user", "is-active", "omachrono.timer", "omachrono.service"],
                capture_output=True, text=True, timeout=1).stdout.splitlines()
            if len(states) == 2:
                result["timer"], result["service"] = states
                if result["timer"] == "active":
                    timers = subprocess.run(
                        ["systemctl", "--user", "list-timers", "--output=json", "--no-pager", "omachrono.timer"],
                        capture_output=True, text=True, timeout=1)
                    for timer in json.loads(timers.stdout):
                        when = timer.get("next")
                        if timer.get("unit") == "omachrono.timer" and isinstance(when, int) and when > 0:
                            result["nextMs"] = when // 1000
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            pass
    try:
        with os.scandir(folder / "OmaChrono/snapshots") as snapshots:
            result["history"] = any(re.fullmatch("[0-9a-f]{64}", s.name) and
                                    s.is_file(follow_symlinks=False) for s in snapshots)
    except OSError:
        pass
    return result


def mounted(profile):
    """Check local mount records without reading a sleeping NAS repository."""
    folder = Path(profile["storage"])
    gvfs = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "gvfs"
    if folder.is_relative_to(gvfs) and folder != gvfs:
        return folder.relative_to(gvfs).parts[0] in os.listdir(gvfs)
    return identity(folder) == profile["volume"]


if __name__ == "__main__":
    try:
        profile = json.loads((Path.home() / ".local/state/omachrono/panel.json").read_text())
        print(json.dumps({"mounted":mounted(profile)} if "--mounted" in sys.argv else read_status(profile, "--reconnect" in sys.argv)))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        print("{}")
