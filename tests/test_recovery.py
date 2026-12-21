"""Synthetic fixtures only. No Restic, administrator action or live session."""
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import recovery
import restore_apply as helper

data = dict(packages=["linux","amd-ucode","foot","-oops","a/b","novel","missing"],
            flatpaks=["org.demo.Editor","--evil","../x"])
assert helper.package_plan(data, {"foot"}, {"linux","amd-ucode","novel"}) == (
    ["novel"],["amd-ucode","linux","missing"],["org.demo.Editor"])
with tempfile.TemporaryDirectory() as tmp, patch.object(recovery,"HOME",Path(tmp)/"home"):
    home = recovery.HOME
    new = Path(tmp)/"sandbox"
    for path in (".local/lib/omachrono",".config/omarchy/plugins/kuraeow.omachrono",
                 ".config/omarchy/plugins/kuraeow.chrono-ui"):
        (home/path).mkdir(parents=True)
        (home/path/"version").write_text("fresh")
        (new/path).mkdir(parents=True)
        (new/path/"version").write_text("old")
    timers = new / ".config/systemd/user/timers.target.wants"
    timers.mkdir(parents=True)
    (timers/"omachrono.timer").symlink_to("/missing/timer")
    state = new/".local/state/omachrono"
    state.mkdir(parents=True)
    (state/"panel.json").write_text('{"schedule":{"kind":"weekly"}}')
    profile = dict(storage="/nas/backup",fingerprint="a"*64)
    with patch("recovery.subprocess.check_output",return_value="foot\n"):
        plan=recovery.prepare_home(new,profile,dict(explicit=["foot","foreign"],foreign=["foreign"],flatpaks=[]))
    assert plan["packages"]==[] and plan["foreign"]==["foreign"]
    assert not (timers/"omachrono.timer").is_symlink()
    assert json.loads((state/"panel.json").read_text())["storage"]=="/nas/backup"
    assert "schedule" not in json.loads((state/"panel.json").read_text())
    assert (new/".local/lib/omachrono/version").read_text()=="fresh"
    assert (state/"source/omachrono/version").read_text()=="old"
    (new/"link").symlink_to(home)
    try:
        recovery.safe_folder(new,"link/unsafe")
        raise AssertionError("symlink accepted")
    except ValueError:
        assert not (home/"unsafe").exists()
    with patch.object(helper,"stop_user"), patch.object(helper,"exchange") as swap, \
         patch.object(helper,"desktop_ready",return_value=False),patch.object(helper,"quiet"), \
         patch.object(helper.os,"sync"),patch.object(helper.subprocess,"run"):
        # Model a failed desktop start without touching a real home or exchanging files.
        old=Path(tmp)/"previous"
        old.mkdir()
        try:
            helper.switch(1000,home,None,old,True)
            raise AssertionError("expected desktop failure")
        except RuntimeError:
            assert swap.call_count==2
# No package manager runs. Dependencies and repeated messages must not inflate the counter.
with patch.object(helper.subprocess, "Popen") as child, patch.object(helper, "progress") as progress:
    child.return_value.__enter__.return_value.stdout = [
        "installing dependency...", "installing alpha...", "installing alpha...", "installing beta…"]
    helper.install_packages(["alpha","beta"])
    assert [c.args for c in progress.call_args_list] == [
        ("packages","",0,2), ("packages","alpha",1,2), ("packages","beta",2,2)]
with patch.object(helper, "output", side_effect=["", "", "org.demo.Existing"]), \
     patch.object(helper.shutil, "which", return_value="/usr/bin/flatpak"), \
     patch.object(helper, "quiet", return_value=False), patch.object(helper, "progress") as progress:
    skipped = helper.install_apps(dict(packages=[],flatpaks=["org.demo.Existing","org.demo.New"]))
    progress.assert_called_once_with("flatpaks","org.demo.New",1,1)
    assert skipped == ["org.demo.New"]
print("Synthetic checks passed")

with patch("recovery.subprocess.check_output",return_value="alpha\nlinux\n"):
    assert recovery.skipped_names(dict(packages=["linux","alpha"],flatpaks=[],foreign=["amneziavpn-bin"])) == ["AmneziaVPN"]

with tempfile.TemporaryDirectory() as tmp:
    tree = Path(tmp)
    for app,host in (("chrome","old-host"),("code","new-host")):
        folder=tree/".config"/app
        folder.mkdir(parents=True)
        (folder/"SingletonLock").symlink_to(host+"-123")
        (folder/"SingletonSocket").symlink_to("/tmp/nonexistent")
        (folder/"SingletonCookie").write_text("not a symlink")
    recovery.archive_session_links(tree,tree/"saved","old-host")
    assert (tree/"saved/session-links/.config/chrome/SingletonLock").is_symlink()
    assert (tree/".config/code/SingletonLock").is_symlink()
    assert (tree/".config/chrome/SingletonCookie").is_file()

# Both physical and virtual hosts use the same trusted helper.
with patch.object(recovery, "HELPER") as binary, patch("recovery.os.access", return_value=True), \
     patch("recovery.subprocess.run") as detect:
    binary.is_file.return_value = True
    binary.is_symlink.return_value = False
    binary.stat.return_value.st_uid = 0
    binary.stat.return_value.st_mode = 0o755
    recovery.check_helper()
    detect.assert_not_called()
    for owner, mode in ((1000, 0o755), (0, 0o777)):
        binary.stat.return_value.st_uid = owner
        binary.stat.return_value.st_mode = mode
        try:
            recovery.check_helper()
            raise AssertionError("unsafe helper accepted")
        except ValueError as error:
            assert str(error) == "restoreHelper"
