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


def minimum_bytes(home):
    # Metadata only. Apparent sizes avoid underestimating compressed Btrfs files.
    output = subprocess.check_output(
        ["du", "-sb", "--exclude=.cache", "--", str(home)], timeout=90)
    size = int(output.split(b"\t", 1)[0])
    return size + max(256 * 1024**2, (size + 9) // 10)


def devices():
    tree = json.loads(subprocess.check_output([
        "lsblk", "-Jb", "-o", "NAME,PATH,TYPE,TRAN,MOUNTPOINTS,SIZE,FSTYPE,LABEL,PARTTYPE,UUID,RO"
    ]))["blockdevices"]

    def flatten(node):
        yield node
        for child in node.get("children", []):
            yield from flatten(child)

    for disk in tree:
        if disk["type"] != "disk" or disk["ro"]:
            continue
        nodes = list(flatten(disk))
        if any("/" in n["mountpoints"] or "/home" in n["mountpoints"] for n in nodes):
            continue
        for n in nodes:
            if n.get("children") or n["ro"] or n["fstype"] in (
                    None, "swap", "iso9660", "squashfs", "crypto_LUKS", "LVM2_member", "linux_raid_member"):
                continue
            if n["parttype"] in ("0xef", "c12a7328-f81f-11d2-ba4b-00a0c93ec93b",
                                 "de94bba4-06d1-4d40-a16a-bfd50179d6ac"):
                continue
            yield n, disk["tran"]


def drives(home):
    mounted = {Path(m["target"]): m for m in mounts() if "rw" in m["options"].split(",")}
    result = {}
    for n, transport in devices():
        for point in n["mountpoints"]:
            if point and Path(point) in mounted:
                name = n["label"] or Path(point).name
                result[Path(point)] = ("USB · " if transport == "usb" else "") + name
    for path, m in mounted.items():
        if m["fstype"] == "fuse.gvfsd-fuse":
            try:
                for share in path.iterdir():
                    if share.name.startswith(("smb-share:", "sftp:", "dav:", "afp-volume:")):
                        result[share] = smb_name(share.name) or share.name.split(",user=")[0]
            except OSError:
                continue
        elif m["fstype"] in ("cifs", "smb3", "nfs", "nfs4", "fuse.sshfs", "davfs", "fuse.rclone"):
            source = m.get("source", "")
            result[path] = source if source.startswith("//") and "@" not in source else path.name
    return {p: label for p, label in result.items() if label.isprintable() and str(p).isprintable()
            and not p.is_relative_to(home) and os.access(p, os.W_OK | os.X_OK)}


def unmounted():
    return [(n["path"], n["label"] or n["name"], n["size"], transport)
            for n, transport in devices()
            if not any(n["mountpoints"]) and n["uuid"] and (n["label"] or n["name"]).isprintable()]


def smb_name(name):
    from urllib.parse import unquote
    if not name.startswith("smb-share:"):
        return None
    fields = dict(item.split("=", 1) for item in name[10:].split(",") if "=" in item)
    host, share = (unquote(fields.get(key, "")) for key in ("server", "share"))
    if not host or not share or "/" in host + share or "@" in host or not (host + share).isprintable():
        return None
    return f"//{host}/{share}"


def saved_shares(home, mounted):
    """Read local bookmarks only. Never contact a server during discovery."""
    from urllib.parse import urlsplit, unquote
    config = home / ".config"
    entries = []
    try:
        data = json.loads((config / "folio/bookmarks.json").read_text())
        if isinstance(data, list):
            entries.extend(row.get("uri") for row in data if isinstance(row, dict))
    except (OSError, ValueError):
        pass
    for gtk in ("gtk-3.0", "gtk-4.0"):
        try:
            entries.extend(line.partition(" ")[0] for line in (config / gtk / "bookmarks").read_text().splitlines())
        except (OSError, ValueError):
            pass
    seen = {label.casefold() for label in mounted.values()}
    found = []
    for entry in entries:
        if not isinstance(entry, str) or not entry.isprintable():
            continue
        try:
            uri = urlsplit(entry)
            if uri.scheme == "file":
                share = smb_name(Path(unquote(uri.path)).name)
            elif uri.scheme == "smb" and uri.hostname and uri.password is None:
                share = "//" + uri.hostname + unquote(uri.path).rstrip("/")
            else:
                continue
        except ValueError:
            continue
        if not share or not share.isprintable() or share.count("/") != 3 or share.casefold() in seen:
            continue
        seen.add(share.casefold())
        found.append(share)
    return found
