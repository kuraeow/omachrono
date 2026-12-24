"""A disconnected disk must not fall back to its empty mount point."""
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch

import volumes

panel = runpy.run_path("src/panel")
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    with patch.dict(panel["destination"].__globals__, {
        "drives": lambda _: {root: "USB"}, "minimum_bytes": lambda _: 0, "unmounted": lambda: [], "choose": lambda *_: [0],
        "identity": lambda _: next(ids),
    }):
        ids = iter(["uuid:external", "uuid:internal"])
        try:
            panel["destination"]("init")
        except ValueError:
            pass
        else:
            raise AssertionError("disconnected disk accepted")
        ids = iter(["uuid:external"] * 2)
        assert panel["destination"]("init") == (root, "uuid:external")
    assert not (root / "OmaChrono").exists()
    mount, = volumes.mounts(root)
    with patch.object(volumes, "mounts", return_value=[mount]):
        mount.update(uuid=None, fstype="cifs", source="//nas/one")
        first = volumes.identity(root)
        mount["source"] = "//nas/two"
        assert volumes.identity(root) != first

from types import SimpleNamespace
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    stats = SimpleNamespace(f_flag=0, f_bavail=300, f_frsize=1)
    with patch("os.statvfs", return_value=stats):
        assert panel["capacity"](root, 400) == (300, 100, False)
        assert panel["capacity"](root, 300) == (300, 0, False)
        (root / "OmaChrono").mkdir()
        (root / "OmaChrono/config").touch()
        assert panel["capacity"](root, 400) == (300, 0, True)
        stats.f_flag = volumes.os.ST_RDONLY
        try:
            panel["capacity"](root, 0)
        except PermissionError:
            pass
        else:
            raise AssertionError("read-only volume accepted")
    with patch.object(volumes, "devices", return_value=[
            (dict(mountpoints=[str(root)], label="Test"), "usb")]), patch.object(
            volumes, "mounts", return_value=[dict(target=str(root), options="rw", fstype="vfat")]):
        assert volumes.drives(root.parent / "other") == {root: "USB · Test"}

with patch("builtins.input", side_effect=["smb://nas/backup", "Test User"]), patch("subprocess.run") as run:
    panel["network"]()
    run.assert_called_once_with(["gio", "mount", "smb://Test%20User@nas/backup"], check=True)

with tempfile.TemporaryDirectory() as directory:
    def inspect(header, labels):
        assert "USB test" in header
        assert not any("USB test" in item for item in labels)
        raise KeyboardInterrupt
    with patch.dict(panel["destination"].__globals__, {
        "drives": lambda _: {Path(directory): "USB test"}, "unmounted": lambda: [],
        "minimum_bytes": lambda _: 2**30, "capacity": lambda *_: (0, 2**30, False),
        "choose": inspect,
    }):
        try:
            panel["destination"]("add")
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError("Full drive offered for initialization")

for address in ("nas/backup", "//nas/backup", r"\\nas\backup", "smb://nas/backup"):
    with patch("builtins.input", side_effect=[address, "Test User"]), patch("subprocess.run") as run:
        panel["network"]()
        run.assert_called_once_with(["gio", "mount", "smb://Test%20User@nas/backup"], check=True)

with tempfile.TemporaryDirectory() as directory:
    home = Path(directory)
    folio = home / ".config/folio"
    folio.mkdir(parents=True)
    (folio / "bookmarks.json").write_text('[{"uri":"file:///run/user/1000/gvfs/smb-share:server=nas,share=docs,user=me"},{"uri":"smb://nas/My%20Drive"}]')
    assert volumes.saved_shares(home, {}) == ["//nas/docs", "//nas/My Drive"]
    assert volumes.saved_shares(home, {home: "//NAS/docs"}) == ["//nas/My Drive"]
