"""A disconnected disk must not fall back to its empty mount point."""
import runpy
import tempfile
from pathlib import Path
from unittest.mock import patch

import volumes

panel = runpy.run_path("panel")
with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    with patch.dict(panel["destination"].__globals__, {
        "drives": lambda _: [root], "choose": lambda *_: [0],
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
