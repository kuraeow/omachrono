# OmaChrono

Encrypted backups for Omarchy, with a choice of where to keep them and when to run them.

**Early CLI prototype.** You can save a directory, list its snapshots, check the repository and recover an earlier version into a fresh folder. Keep an independent backup while testing. Full desktop migration is still planned.

## Try it with a test folder

Use Python 3.10+ and [restic](https://restic.net/) on Linux. No Backrest service is required. Pick an existing directory on a mounted drive. Check the mount before initialization, especially for removable disks and network shares.

```sh
storage="/path/to/mounted/drive"
./omachrono --storage "$storage" init
./omachrono --storage "$storage" backup "$HOME/Documents"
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

You can also open the repository directly with restic. Only back up trusted sources and restore from trusted repositories. The current CLI runs with your user permissions and includes hidden files. Avoid sources containing mounted volumes or credentials you do not intend to archive.

## Roadmap

- One installable package with a native Omarchy menu and restic as a dependency.
- Manual mode, hourly through monthly presets, custom schedules and optional backup on drive connection.
- Local folders, USB drives, internal disks and mounted network shares. Validate each filesystem and detect the expected device before writing. Only local test directories have been exercised so far.
- Exclusions, configurable retention, notifications and verification.
- A migration assistant for a clean Omarchy install. Preview package manifests, settings and personal files before applying changes. Test on a disposable VM before relying on recovery.

## Development

Run `tests/roundtrip.sh` with restic installed. It uses disposable directories, saves two revisions and verifies the older one without overwriting the newer one.

Independent community project. Contributions and reproducible test reports are welcome.
