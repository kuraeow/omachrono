import tempfile
from pathlib import Path
from unittest.mock import patch
from disk_status import read_status

with tempfile.TemporaryDirectory() as tmp, patch("disk_status.identity",return_value="disk"), patch("disk_status.fingerprint",return_value="match"):
    repo = Path(tmp)/"OmaChrono/snapshots"
    repo.mkdir(parents=True)
    profile = dict(storage=tmp,volume="disk",fingerprint="match")
    assert read_status(profile)["history"] is False
    (repo/("f"*64)).touch()
    result = read_status(profile)
    assert result["history"] and result["total"] >= result["used"] + result["free"]
    assert read_status(dict(profile,volume="other")) == {}

remote = dict(profile, remote={"uri":"smb://test/share","user":"guest"})
with patch("shares.reconnect",side_effect=ValueError("loginError")) as attempt:
    assert read_status(remote) == {}
    attempt.assert_not_called()
    assert read_status(remote,reconnect=True) == {"reconnect":True}
    attempt.assert_called_once_with(remote)
with patch("shares.reconnect",side_effect=ValueError("wrongDisk")):
    assert read_status(remote,reconnect=True) == {"reconnect":False}
