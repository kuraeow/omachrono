"""SMB discovery and explicit, noninteractive GVfs mounting."""
import hashlib
import re
import subprocess
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


def normalize(address):
    value = address.strip().replace("\\", "/")
    if "://" not in value:
        value = "smb://" + value.lstrip("/")
    url = urlsplit(value)
    share = unquote(url.path).strip("/")
    if (url.scheme != "smb" or not url.hostname or url.username is not None or
            url.query or url.fragment or not share or share in {".", ".."} or
            "/" in share or "\\" in share or not share.isprintable() or
            not re.fullmatch(r"[\w.-]+", url.netloc) or len(value) > 512):
        raise ValueError("addressError")
    return "smb://" + url.hostname + "/" + quote(share, safe="")


def advertised(output):
    found = {}
    for line in output.splitlines():
        fields = line.split(";", 9)
        if len(fields) != 10 or fields[0] != "=":
            continue
        host = fields[6].rstrip(".")
        for record in re.findall(r'"dk\d+=([^"]+)"', fields[9]):
            data = dict(pair.split("=", 1) for pair in record.split(",") if "=" in pair)
            try:
                share = data["adVN"]
                if not int(data["adVF"], 0) & 2 or "/" in share:
                    continue
                uri = normalize(host + "/" + quote(share))
            except (KeyError, ValueError):
                continue
            found[uri] = share
    return found


def bonjour():
    try:
        proc = subprocess.run(["avahi-browse", "-rpt", "_adisk._tcp"], capture_output=True,
                              timeout=5, text=True, errors="replace")
        return advertised(proc.stdout[:262144]), proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return {}, False


def mount(uri, user, password):
    from gi.repository import Gio, GLib
    uri = normalize(uri)
    if not user or not user.isprintable():
        raise ValueError("loginError")
    target = Gio.File.new_for_uri(uri.replace("smb://", "smb://" + quote(user, safe="") + "@", 1))
    loop = GLib.MainLoop()
    op = Gio.MountOperation()
    done = []
    def auth(obj, message, name, domain, flags):
        if done or not password:
            obj.reply(Gio.MountOperationResult.ABORTED)
            return
        done.append("attempt")
        obj.set_anonymous(False)
        obj.set_username(user)
        obj.set_domain(domain or "WORKGROUP")
        obj.set_password(password)
        obj.set_password_save(Gio.PasswordSave.NEVER)
        obj.reply(Gio.MountOperationResult.HANDLED)
    def finish(obj, result):
        try:
            obj.mount_enclosing_volume_finish(result)
            done.append("ok")
        except GLib.Error as error:
            if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.ALREADY_MOUNTED):
                done.append("ok")
        finally:
            loop.quit()
    op.connect("ask-password", auth)
    cancel = Gio.Cancellable()
    def expire():
        cancel.cancel()
        loop.quit()
        return False
    GLib.timeout_add_seconds(35, expire)
    target.mount_enclosing_volume(Gio.MountMountFlags.NONE, op, cancel, finish)
    loop.run()
    # GVfs updates its FUSE path mapping after the asynchronous mount.
    path = Gio.File.new_for_uri(target.get_uri()).get_path()
    if "ok" not in done or not path or not Path(path).is_dir():
        raise ValueError("loginError")
    return Path(path)


def attributes(remote):
    value = normalize(remote["uri"]) + "\n" + remote["user"]
    return ["application", "omachrono-smb", "share", hashlib.sha256(value.encode()).hexdigest()]


def remember(remote, secret):
    subprocess.run(["secret-tool", "store", "--label=OmaChrono SMB", *attributes(remote)],
                   input=secret, text=True, timeout=60, check=True)


def reconnect(profile):
    remote = profile.get("remote")
    if not remote or Path(profile["storage"]).is_dir():
        return
    result = subprocess.run(["secret-tool", "lookup", *attributes(remote)],
                            capture_output=True, timeout=20, text=True)
    if result.returncode or not result.stdout:
        raise ValueError("loginError")
    path = mount(remote["uri"], remote["user"], result.stdout.removesuffix("\n"))
    from volumes import fingerprint
    if path != Path(profile["storage"]) or fingerprint(path) != profile["fingerprint"]:
        raise ValueError("wrongDisk")
