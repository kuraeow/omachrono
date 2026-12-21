"""Real Restic cancellation and retry on an isolated repository."""
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

import backup_job
import desktop


def exercise(tmp):
    home = tmp / "home"
    source = home / "data"
    source.mkdir(parents=True)
    disk = tmp / "disk"
    disk.mkdir()
    password = "disposable"
    profile = desktop.inspect(disk, "Test")["target"]
    desktop.run(profile, password, ["init"])
    profile["fingerprint"] = desktop.fingerprint(disk)
    profile["schedule"] = dict(sources=[str(source)], skip_caches=True)
    with (source/"sample").open("wb") as f:
        f.truncate(2**34)
    state = backup_job.directory() / "backup.json"
    def execute():
        try:
            return desktop.backup(profile, scheduled=True)
        except Exception as exc:
            return str(exc)
    from concurrent.futures import ThreadPoolExecutor
    with patch.object(desktop.schedule, "password", return_value=password), ThreadPoolExecutor(1) as pool:
        task = pool.submit(execute)
        deadline = time.monotonic() + 20
        while not task.done() and time.monotonic() < deadline:
            if state.exists():
                current = json.loads(state.read_text())
                if current["progress"] >= 0 and any((disk/"OmaChrono/locks").iterdir()):
                    backup_job.cancel("f"*32)
                    assert not (state.parent/("stop-"+"f"*32)).exists()
                    backup_job.cancel(current["id"])
                    break
            time.sleep(0.04)
        result = task.result(timeout=20)
        assert result == dict(page="done",message="cancelled"), (result, state.read_text())
        assert json.loads(state.read_text())["state"] == "cancelled"
        assert not list((disk/"OmaChrono/locks").iterdir())
        assert not desktop.run(profile, password, ["list"])
        assert "last" not in profile or not profile["last"]
        (source/"sample").write_text("retry")
        assert execute()["message"] == "backedUp"
        assert json.loads(state.read_text())["state"] == "success"
        assert password not in state.read_text()
        assert len(desktop.run(profile, password, ["list"])) == 1
        profile["volume"] = "wrong"
        assert execute() == "wrongDisk"
        assert json.loads(state.read_text())["error"] == "wrongDisk"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, HOME=folder+"/home", RESTIC_CACHE_DIR=folder+"/cache"):
        home = Path.home()
        with patch.object(desktop, "HOME", home), patch.dict(desktop.panel["save"].__globals__, PROFILE=home/".local/state/omachrono/panel.json"):
            exercise(Path(folder))
    print("Backup progress, stop and retry passed")
