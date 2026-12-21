![OmaChrono](assets/omachrono.svg)

**OmaChrono** saves encrypted snapshots of folders and restores previous versions from the Omarchy bar.

**Early prototype.** You can save a directory, list its snapshots, check the repository and recover an earlier version into a fresh folder. Keep an independent backup while testing. Full desktop migration is still planned.

## Omarchy panel

Run the installer as your desktop user with Python 3.10+, gum and jq installed. If `restic` is missing from your PATH, the installer uses `sudo pacman -S --needed --noconfirm restic`. Only package installation requires administrator privileges.

```sh
./install-panel.sh
```

If Restic is removed later, the panel asks before reinstalling it. Cancel to leave your data untouched. The CLI exits with installation instructions and never invokes sudo.

The installer copies the helper to `~/.local/lib/omachrono` and the shell plugin to `~/.config/omarchy/plugins/kuraeow.omachrono`. It places an hourglass after the update indicator and adds **Backup** to the end of the Omarchy menu. Open it with a click, use the arrow keys and Enter to select an action, and press Escape to go back. The panel follows your theme and supports English and Russian.

Use **Backup → Show on bar** to hide or show the hourglass. The menu remains available either way. Before a repository is connected, only setup and visibility options appear. Menu labels follow the Omarchy language at installation. Run `python3 menu.py && omarchy menu refresh` after changing language. To remove just the menu extension, run `python3 menu.py --remove && omarchy menu refresh`.

- **Create repository** opens a terminal folder picker. Choose a mounted drive with its available space or browse for a custom parent directory. Keep the password somewhere safe.
- **Open existing repository** lets you reconnect on a new installation. Choose the OmaChrono folder or its parent.
- **Back up now** lets you select several directories for one snapshot. Press X to toggle a row and Enter to continue. Select **Add folder** to browse outside the list. The panel remembers successful selections. **Skip caches** excludes `.cache` directories and caches marked with a valid `CACHEDIR.TAG`.
- **Schedule** runs hourly, daily or weekly in local time. Choose folders and confirm password storage in your desktop keyring. Later manual backups do not change this selection. Choose **Schedule → Off** before switching drives. You can turn it off even if the drive is disconnected.
- **Restore to a new folder** lists snapshot IDs. Enter one, then choose where to put the recovered tree. Restic may prompt twice, once for listing and once for recovery.

The panel checks the drive UUID and a fingerprint of the Restic configuration before use. For mounts without a UUID it checks the mount source, type and path instead of a UUID. After changing mount paths or upgrading an older profile, open the existing repository again. The standalone CLI uses the path you supply.

The panel stores the selected paths, storage identity, cache setting and last successful panel backup time in `~/.local/state/omachrono/panel.json`. The password stays out of this file. Scheduled backups require `secret-tool` (libsecret) and an unlocked desktop keyring. Keep a separate copy of your password for recovery.

A persistent systemd user timer catches up once after a missed run when your user manager starts. If the drive is missing or the keyring is locked, reconnect or unlock it and use **Back up now**, or wait for the next run. Check the timer with `systemctl --user status omachrono.timer` and its logs with `journalctl --user -u omachrono.service`. Hiding the hourglass leaves the timer running.

## Try the CLI with a test folder

Use Python 3.10+ and [restic](https://restic.net/) on Linux. No Backrest service is required. Pick an existing directory on a mounted drive. Check the mount before initialization, especially for removable disks and network shares.

```sh
storage="/path/to/mounted/drive"
./omachrono --storage "$storage" init
./omachrono --storage "$storage" backup --skip-caches "$HOME/Documents" "$HOME/Pictures"
./omachrono --storage "$storage" list
./omachrono --storage "$storage" check
```

Initialization creates an encrypted restic repository in an **OmaChrono** subdirectory. Other files on the drive stay in place. Store the repository password somewhere you can still access after losing the computer.

## Restore on a fresh installation

Mount the original storage, get this CLI and restic, and run `list` with the same storage path. Skip `init`. Choose a snapshot ID and a destination that does not exist yet.

```sh
./omachrono --storage "$storage" restore 0123abcd "$HOME/Recovered"
```

Replace `0123abcd` with your ID. The recovered folder preserves the original absolute path beneath it. For example, look for your documents under `~/Recovered/home/<user>/Documents`. Inspect the result before moving files back. If restoration fails, the new folder may contain partial results.

For disposable CLI tests only, add `--insecure-no-password` before each subcommand, starting with `init`. Restic still encrypts the repository, but anyone with access can open it using the empty password. The panel requires a password for scheduling.

You can also open the repository directly with restic. Only back up trusted sources and restore from trusted repositories. The CLI runs with your user permissions and includes hidden files by default. Avoid sources containing mounted volumes or credentials you do not intend to archive.

## Roadmap

- One installable package with restic as a dependency.
- Monthly backups, custom schedules and optional backup on drive connection.
- Test removable drives and mounted network shares on more filesystems. Recovery tests currently use local directories.
- Exclusions, configurable retention, notifications and verification.
- A migration assistant for a clean Omarchy install. Preview package manifests, settings and personal files before applying changes. Test on a disposable VM before relying on recovery.

## Development

Run `tests/installer.sh` to check dependency installation in a disposable home. Run `tests/roundtrip.sh` and `tests/panel.sh` with restic installed. The tests use disposable directories and scripted picker choices. They verify that an older revision can be recovered without overwriting the newer one.

Independent community project. Contributions and reproducible test reports are welcome.
