"""One request per process. Secrets arrive on stdin, never in shell arguments."""
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import time
from urllib.parse import unquote

import backup_job
import inventory
import schedule
import recovery
import shares
from volumes import drives, unmounted, saved_shares, fingerprint, identity, minimum_bytes

HERE = Path(__file__).resolve().parent
panel = runpy.run_path(str(HERE / "panel"))
HOME = Path.home()
PROFILE = panel["PROFILE"]


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def smb(label):
    try:
        return shares.normalize(label)
    except ValueError:
        return ""


def scan():
    required = minimum_bytes(HOME)
    mounted = drives(HOME)
    rows = []
    for path, label in mounted.items():
        try:
            volume = identity(path)
            free, short, existing = panel["capacity"](path, required)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
        uri = smb(label) if label.startswith("//") and "smb-share:" in path.name else ""
        rows.append(dict(kind="mounted", group="network" if label.startswith("//") or uri else "local",
                         name=label.removeprefix("//"), path=str(path), volume=volume,
                         free=free, short=short, existing=existing, uri=uri))
    for device, name, size, transport in unmounted():
        rows.append(dict(kind="mount", group="local", name=name, device=device, size=size))
    known = {row.get("uri", "").casefold() for row in rows}
    advertised, available = shares.bonjour()
    for key, names in (("bonjour", advertised), ("saved", saved_shares(HOME, mounted))):
        for address in names:
            uri = smb(address)
            if uri and uri.casefold() not in known:
                rows.append(dict(kind=key, group="network", name=unquote(uri[6:]), uri=uri))
                known.add(uri.casefold())
    return dict(page="add", rows=sorted(rows, key=lambda r:r["group"])[:128],
                required=required, discovery=available)


def inspect(folder, name, remote=None):
    folder = folder.resolve(strict=True)
    if folder.is_relative_to(HOME):
        raise ValueError("wrongDisk")
    free, short, existing = panel["capacity"](folder, minimum_bytes(HOME))
    if short:
        raise ValueError("spaceError")
    repo = folder / "OmaChrono"
    if repo.is_symlink() or (repo.exists() and not (repo / "config").is_file()):
        raise ValueError("wrongDisk")
    profile = dict(storage=str(folder), volume=identity(folder), last=0, name=name)
    if remote:
        profile["remote"] = remote
    if repo.exists():
        profile["fingerprint"] = fingerprint(folder)
    return dict(page="unlock" if repo.exists() else "create", target=profile, free=free)


def run(profile, password, args, progress=False):
    command = [str(HERE / "omachrono"), "--json", "--storage", profile["storage"],
               "--volume", profile["volume"]]
    if profile.get("fingerprint"):
        command.extend(["--fingerprint", profile["fingerprint"]])
    env = dict(os.environ, RESTIC_PASSWORD=password)
    env.pop("RESTIC_PASSWORD_FILE", None)
    env.pop("RESTIC_PASSWORD_COMMAND", None)
    with subprocess.Popen(command + args, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
        result = []
        error = "operationError"
        for line in proc.stdout:
            if b"wrong password" in line.lower() or b"no key found" in line.lower():
                error = "passwordError"
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, list):
                result = item
            elif progress and isinstance(item, dict) and item.get("message_type") == "status":
                emit(progress=min(1, max(0, float(item.get("percent_done", 0)))),
                     files=item.get("files_done", 0))
        code = proc.wait()
        if code:
            raise ValueError("partial" if code == 3 else error)
        return result


def backup(profile, secret="", scheduled=False):
    try:
        with backup_job.Job(profile) as job:
            if not shutil.which("restic"):
                raise ValueError("missingRestic")
            shares.reconnect(profile)
            folder = Path(profile["storage"])
            if (not folder.is_dir() or folder.resolve().is_relative_to(HOME) or
                    identity(folder) != profile["volume"] or fingerprint(folder) != profile["fingerprint"]):
                raise ValueError("wrongDisk")
            if not secret:
                try:
                    secret = schedule.password(profile)
                except (subprocess.SubprocessError, ValueError, OSError) as exc:
                    if not scheduled:
                        job.write(state="password")
                        return dict(page="password")
                    raise ValueError("keyring") from exc
            if not scheduled:
                emit(started=True)
            plan = profile["schedule"] if scheduled else {"sources":[str(HOME)], "skip_caches":True}
            paths = plan["sources"]
            if not paths or any(not Path(p).is_dir() or Path(p).resolve() != Path(p) for p in paths):
                raise ValueError("sourceMissing")
            command = [str(HERE / "omachrono"), "--json", "--storage", str(folder),
                       "--volume", profile["volume"], "--fingerprint", profile["fingerprint"], "backup"]
            if plan["skip_caches"]:
                command.append("--skip-caches")
            extra = inventory.record(HOME) if str(HOME) in paths else []
            job.run(command + paths + extra, secret)
            profile.update(last=int(time.time()*1000), hasHistory=True,
                           sources=paths, skip_caches=plan["skip_caches"])
            panel["save"](profile)
    except ValueError as exc:
        if str(exc) == "cancelled":
            return dict(page="done", message="cancelled")
        raise
    return dict(page="done", message="backedUp")


def change_password(profile, old, new):
    if not old or not new or old == new or any(c in old+new for c in ("\r","\n","\0")):
        raise ValueError("differentPassword")
    remember = bool(profile.get("schedule"))
    if not remember:
        try:
            remember = bool(schedule.password(profile))
        except (subprocess.SubprocessError, ValueError, OSError):
            pass
    env = dict(os.environ, RESTIC_PASSWORD=old)
    for name in ("RESTIC_PASSWORD_FILE", "RESTIC_PASSWORD_COMMAND"):
        env.pop(name, None)
    command = [str(HERE / "omachrono"), "--storage", profile["storage"],
               "--volume", profile["volume"], "--fingerprint", profile["fingerprint"], "passwd"]
    result = subprocess.run(command, input=new.encode(), env=env, capture_output=True)
    if result.returncode:
        raise ValueError("passwordError" if result.returncode == 12 else "changeFailed")
    if remember:
        try:
            schedule.store(profile, new)
        except (OSError, subprocess.SubprocessError):
            return dict(page="done", message="passwordWarning")
    return dict(page="done", message="passwordChanged")


def operate(req):
    op = req["action"]
    previous = json.loads(PROFILE.read_text()) if PROFILE.is_file() else {}
    if op in ("remoteInfo", "reconnect"):
        remote = previous.get("remote")
        if not remote:
            raise ValueError("wrongDisk")
        if op == "remoteInfo":
            return dict(page="reconnect", uri=remote["uri"], user=remote["user"])
        if remote["uri"] != req["uri"] or remote["user"] != req["user"]:
            raise ValueError("wrongDisk")
        path = shares.mount(remote["uri"], remote["user"], req["secret"])
        if (path != Path(previous["storage"]) or identity(path) != previous["volume"]
                or fingerprint(path) != previous["fingerprint"]):
            raise ValueError("wrongDisk")
        shares.remember(remote, req["secret"])
        return dict(page="done", message="connected")
    if op == "restoreReport":
        receipt = Path("/var/lib/omachrono") / f"restore-{os.getuid()}.json"
        return dict(page="report", report=json.loads(receipt.read_text()) if receipt.is_file() else {})
    if op == "discardStage":
        return recovery.discard(req["stageId"])
    if op == "applySystem":
        return recovery.apply(previous, req["stageId"], req["snapshot"], emit)
    if op == "state":
        plan = previous.get("schedule", {})
        schedule.remember(previous)
        return dict(page="schedule", plan={k:plan.get(k, "") for k in ("when", "kind")},
                    presets=previous.get("presets", {}))
    if op == "backup":
        return backup(previous, req.get("secret", ""))
    if op in ("scan", "probe", "mount", "connect", "save") and previous.get("schedule"):
        raise ValueError("stopSchedule")
    if op == "scan":
        return scan()
    if op == "mount":
        if req["device"] not in [item[0] for item in unmounted()]:
            raise ValueError("wrongDisk")
        subprocess.run(["udisksctl", "mount", "-b", req["device"]], capture_output=True,
                       check=True, timeout=90)
        return scan()
    if op == "probe":
        path = Path(req["path"])
        mounted = drives(HOME)
        if path not in mounted or identity(path) != req["volume"]:
            raise ValueError("wrongDisk")
        return inspect(path, mounted[path])
    if op == "connect":
        uri = shares.normalize(req["uri"])
        remote = dict(uri=uri, user=req["user"].strip())
        path = shares.mount(uri, remote["user"], req["secret"])
        result = inspect(path, unquote(uri[6:]), remote)
        if req["secret"]:
            try:
                shares.remember(remote, req["secret"])
            except (OSError, subprocess.SubprocessError) as exc:
                raise ValueError("operationError") from exc
        return result
    if op == "schedule" and req["kind"] == "off":
        schedule.configure(None)
        schedule.remember(previous)
        previous.pop("schedule", None)
        panel["save"](previous)
        return dict(page="done", message="scheduleSaved")
    if not shutil.which("restic"):
        raise ValueError("missingRestic")
    profile = req["target"] if op == "save" else previous
    if not profile:
        return scan()
    if op != "save":
        shares.reconnect(profile)
    folder = Path(profile["storage"])
    if not folder.is_dir() or identity(folder) != profile["volume"]:
        raise ValueError("wrongDisk")
    if profile.get("fingerprint") and fingerprint(folder) != profile["fingerprint"]:
        raise ValueError("wrongDisk")
    if op == "changePassword":
        return change_password(profile, req["secret"], req["newSecret"])
    secret = req.get("secret") or ""
    if not secret and op != "save":
        try:
            secret = schedule.password(profile)
        except (subprocess.SubprocessError, ValueError, OSError):
            return dict(page="password")
    if not secret:
        raise ValueError("passwordError")
    if op == "save":
        existing = bool(profile.get("fingerprint"))
        profile["hasHistory"] = bool(run(profile, secret, ["list" if existing else "init"]))
        profile["fingerprint"] = fingerprint(folder)
        if previous.get("fingerprint") == profile["fingerprint"]:
            profile["last"] = previous.get("last", 0)
        panel["save"](profile)
        if req.get("remember"):
            try:
                schedule.store(profile, secret)
            except (OSError, subprocess.SubprocessError):
                return dict(page="done", message="keyringWarning")
        return dict(page="done", message="connected")
    if op == "schedule":
        kind = req["kind"]
        when = schedule.calendar(kind, req.get("clock", ""), req.get("day", ""))
        try:
            run(profile, secret, ["list"])
        except ValueError as exc:
            if str(exc) == "passwordError" and not req.get("secret"):
                return dict(page="password")
            raise
        schedule.store(profile, secret)
        new = dict(profile, schedule=dict(kind=kind, when=when, sources=[str(HOME)], skip_caches=True))
        schedule.remember(new, previous.get("schedule"))
        schedule.remember(new)
        panel["save"](new)
        try:
            schedule.configure(when)
        except Exception:
            panel["save"](previous)
            schedule.configure(previous.get("schedule", {}).get("when"))
            raise
        return dict(page="done", message="scheduleSaved")
    if op == "check":
        run(profile, secret, ["check"])
        return dict(page="done", message="checked")
    if op == "list":
        history = sorted(run(profile, secret, ["list"]), key=lambda s:s["time"], reverse=True)
        return dict(page="history", rows=[dict(stamp=s["time"][:40], snapshot=s["id"],
                    name=s.get("hostname","")[:100]) for s in history if re.fullmatch("[a-f0-9]{64}", s["id"])])
    if op == "stageSystem":
        return recovery.stage_backup(profile, secret, req["snapshot"], run, emit)
    if op == "restore":
        parent = Path(req["parent"]).expanduser().resolve(strict=True)
        if not parent.is_dir() or not os.access(parent, os.W_OK):
            raise ValueError("pathError")
        target = parent / time.strftime("OmaChrono-Restore-%Y%m%d-%H%M%S")
        run(profile, secret, ["restore", req["snapshot"], str(target)], True)
        return dict(page="done", message="restored", path=str(target))
    raise ValueError("operationError")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        request = json.loads(sys.stdin.readline(65536))
        PROFILE.parent.mkdir(parents=True, exist_ok=True)
        lock = PROFILE.with_suffix(".lock").open("a")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        emit(**operate(request))
    except BlockingIOError:
        emit(error="busy")
    except Exception as exc:
        code = str(exc)
        known = {"wrongDisk","passwordError","operationError","partial","addressError","loginError",
                 "stopSchedule","missingRestic","spaceError","pathError"}
        emit(error=code if code in known | recovery.ERRORS | backup_job.ERRORS | {"differentPassword","changeFailed"} else "operationError")
