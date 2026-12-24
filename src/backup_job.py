"""Shared progress and cooperative cancellation for one profile-locked backup."""
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import threading
import time

ERRORS = {"wrongDisk", "passwordError", "loginError", "missingRestic", "partial",
          "diskFull", "locked", "keyring", "sourceMissing", "permission", "operationError"}


def directory():
    return Path.home() / ".cache/omachrono"


def cancel(token):
    state = json.loads((directory() / "backup.json").read_text())
    if state["state"] == "running" and token == state["id"] and len(token) == 32 and all(c in "0123456789abcdef" for c in token):
        (directory() / ("stop-" + token)).touch(mode=0o600)


class Job:
    def __init__(self, profile):
        self.folder = directory()
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.data = dict(id=secrets.token_hex(16), fingerprint=profile["fingerprint"],
                         state="running", progress=-1, files=0, eta=0)
        self.stop = self.folder / ("stop-" + self.data["id"])
        self.done = threading.Event()
        self.proc = None
        self.interrupted = False
        self.lock = threading.Lock()

    def write(self, **changes):
        with self.lock:
            self.data.update(changes, updated=int(time.time()*1000))
            tmp = self.folder / (self.data["id"] + ".tmp")
            tmp.write_text(json.dumps(self.data))
            tmp.replace(self.folder / "backup.json")

    def monitor(self):
        while not self.done.wait(0.3):
            proc = self.proc
            if self.stop.exists() and not self.interrupted:
                if self.data["state"] != "stopping":
                    self.write(state="stopping")
                if proc is not None:
                    self.interrupted = True
                    proc.send_signal(signal.SIGINT)
            elif time.time()*1000 - self.data["updated"] > 5000:
                self.write()

    def __enter__(self):
        self.write()
        self.thread = threading.Thread(target=self.monitor, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, kind, exc, tb):
        self.done.set()
        self.thread.join()
        self.stop.unlink(missing_ok=True)
        if exc is None:
            if self.data["state"] != "password":
                self.write(state="success", progress=1)
        elif str(exc) == "cancelled":
            self.write(state="cancelled")
        else:
            self.write(state="error", error=str(exc) if str(exc) in ERRORS else "operationError")

    def run(self, command, password):
        if self.stop.exists():
            raise ValueError("cancelled")
        env = dict(os.environ, RESTIC_PASSWORD=password, RESTIC_PROGRESS_FPS="1", LC_ALL="C")
        for key in ("RESTIC_PASSWORD_FILE", "RESTIC_PASSWORD_COMMAND"):
            env.pop(key, None)
        error = "operationError"
        with subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            self.proc = proc
            for line in proc.stdout:
                try:
                    item = json.loads(line)
                except ValueError:
                    item = {}
                if item.get("message_type") == "status":
                    self.write(progress=min(1, max(0, float(item.get("percent_done", 0)))),
                               files=item.get("files_done", 0), eta=item.get("seconds_remaining") or 0)
                elif item.get("message_type") != "summary":
                    if b"no space left" in line.lower() or b"quota exceeded" in line.lower():
                        error = "diskFull"
                    elif b"permission denied" in line.lower() and error == "operationError":
                        error = "permission"
            code = proc.wait()
            self.proc = None
        if code:
            if self.interrupted:
                raise ValueError("cancelled")
            raise ValueError({3:"partial", 10:"wrongDisk", 11:"locked", 12:"passwordError"}.get(code, error))


if __name__ == "__main__":
    import sys
    cancel(sys.argv[1])
