"""Identify the mounted filesystem and the selected Restic repository."""
import hashlib
import json
import os
from pathlib import Path
import subprocess


def mounts(path=None):
    args = ["findmnt", "--json", "--list", "--output",
            "TARGET,FSTYPE,SOURCE,UUID,OPTIONS,ID"]
    if path is not None:
        args += ["--target", str(path)]
    return json.loads(subprocess.check_output(args))["filesystems"]


def identity(folder):
    mount, = mounts(folder)
    fd = os.open(folder, os.O_PATH | os.O_DIRECTORY)
    try:
        info = Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines()
        if not any(line.split() == ["mnt_id:", str(mount["id"])] for line in info):
            raise ValueError("Mount changed during selection")
    finally:
        os.close(fd)
    if mount["uuid"]:
        return "uuid:" + mount["uuid"]
    # Network shares and FUSE mounts can have new device numbers after login.
    name = [mount["fstype"], mount["source"], mount["target"]]
    return "mount:" + hashlib.sha256(json.dumps(name).encode()).hexdigest()


def fingerprint(folder):
    config = folder / "OmaChrono/config"
    if config.is_symlink() or not config.is_file():
        raise ValueError("Repository missing or invalid")
    return hashlib.sha256(config.read_bytes()).hexdigest()


def drives(home):
    result = []
    for m in mounts():
        path = Path(m["target"])
        if "rw" not in m["options"].split(",") or not str(path).isprintable():
            continue
        if m["fstype"] == "fuse.gvfsd-fuse":
            try:
                result.extend(p for p in path.iterdir() if p.is_dir() and str(p).isprintable())
            except OSError:
                pass
        elif (path.is_relative_to("/mnt") or path.is_relative_to("/media")
              or path.is_relative_to("/run/media") or m["fstype"] in ("cifs","nfs","nfs4","fuse.sshfs")):
            result.append(path)
    result.append(home)
    return [p for p in dict.fromkeys(result) if os.access(p, os.W_OK | os.X_OK)]
