"""Run the graphical worker against a disposable home and a real local restic repo."""
import json
from pathlib import Path
import os
import subprocess
import tempfile
from unittest.mock import patch

import desktop
import shares
import inventory
import schedule


def exercise(tmp):
    home = tmp / "home"
    home.mkdir()
    folder = tmp / "disk"
    folder.mkdir()
    desktop.HOME = home
    desktop.PROFILE = home / ".local/state/omachrono/panel.json"
    desktop.panel["save"].__globals__["PROFILE"] = desktop.PROFILE
    desktop.PROFILE.parent.mkdir(parents=True)
    inventory.ETC = tmp / "etc"
    inventory.ETC.mkdir()
    (inventory.ETC / "locale.conf").write_text("test")
    secret = "disposable"
    (home / "example").write_text("before")
    def call(action, **kwargs):
        return desktop.operate(dict(action=action, **kwargs))
    init = desktop.inspect(folder, "example")
    assert init["page"] == "create"
    assert call("save", target=init["target"], secret=secret)["message"] == "connected"
    assert desktop.inspect(folder, "example")["page"] == "unlock"
    with patch.object(schedule, "configure") as units, patch.object(schedule, "store"):
        call("schedule", kind="monthly", day="5", clock="17:15", secret=secret)
        units.assert_called_once_with("*-*-05 17:15")
        assert call("state")["plan"]["kind"] == "monthly"
        assert not call("list", secret=secret)["rows"]
        call("schedule", kind="off")
        assert call("state")["presets"]["monthly"] == "*-*-05 17:15"
        assert not call("state")["plan"]["kind"]
        call("schedule", kind="weekly", day="Sun", clock="05:00", secret=secret)
        call("schedule", kind="off")
        assert call("state")["presets"] == {"monthly":"*-*-05 17:15", "weekly":"Sun *-*-* 05:00", "last":"05:00"}
    assert call("backup", secret=secret)["message"] == "backedUp"
    (home / "example").write_text("after")
    history = call("list", secret=secret)["rows"]
    assert len(history) == 1
    assert call("check", secret=secret)["message"] == "checked"
    try:
        call("list", secret="wrong")
    except ValueError as error:
        assert str(error) == "passwordError", str(error)
    else:
        raise AssertionError("invalid password accepted")
    with patch.object(schedule, "password", return_value=secret), patch.object(schedule, "store") as store:
        try:
            call("changePassword", secret="wrong", newSecret="new-pass")
        except ValueError as exc:
            assert str(exc) == "passwordError", exc
        else:
            raise AssertionError("wrong old password accepted")
        store.assert_not_called()
        assert call("changePassword", secret=secret, newSecret="new-pass")["message"] == "passwordChanged"
        assert store.call_args.args[1] == "new-pass"
    try:
        call("list", secret=secret)
    except ValueError:
        pass
    else:
        raise AssertionError("old password still accepted")
    secret = "new-pass"
    out = call("restore", snapshot=history[0]["snapshot"], parent=str(tmp), secret=secret)
    assert (Path(out["path"]) / home.relative_to("/") / "example").read_text() == "before"
    assert (home / "example").read_text() == "after"
    assert secret not in desktop.PROFILE.read_text()
    remote = {"uri":"smb://nas/share", "user":"test"}
    missing = tmp / "missing"
    profile = json.loads(desktop.PROFILE.read_text())
    profile.update(remote=remote, storage=str(missing))
    with patch("shares.subprocess.run") as get, patch.object(shares, "mount") as mount:
        get.return_value.returncode = 0
        get.return_value.stdout = "network-test"
        def connect(*args):
            folder.rename(missing)
            return missing
        mount.side_effect = connect
        shares.reconnect(profile)
        shares.reconnect(profile)
        mount.assert_called_once_with("smb://nas/share", "test", "network-test")


if __name__ == "__main__":
    os.umask(0o077)
    sample = '=;eth0;IPv4;NAS;Apple TimeMachine;local;NAS.local;10.0.0.1;9;"dk0=adVN=My Drive,adVF=0x82"'
    assert shares.advertised(sample + "\n" + sample) == {"smb://nas.local/My%20Drive":"My Drive"}
    assert not shares.advertised(sample.replace("0x82","0x81"))
    for bad in ("smb://user:secret@server/share", "smb://server/..", "http://server/share"):
        try:
            shares.normalize(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    with tempfile.TemporaryDirectory() as tmp:
        with patch.dict(os.environ, HOME=str(Path(tmp) / "home"), RESTIC_CACHE_DIR=tmp + "/cache"):
            exercise(Path(tmp))
    print("Graphical worker recovery passed")
