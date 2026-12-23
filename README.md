![OmaChrono](assets/omachrono.svg)

**OmaChrono** saves encrypted snapshots of folders and restores previous versions from the Omarchy bar.

**Early prototype.** You can save a directory, list its snapshots, check the repository and recover an earlier version into a fresh folder. Keep an independent backup while testing. Desktop recovery is experimental. It has been tested in a QEMU/KVM guest. Physical hardware remains untested.

## Quick start

Run this in an Omarchy terminal as your regular desktop user. Requirements include Git, Python 3.10+, jq and util-linux. Review [setup.sh](setup.sh) before running it.

```bash
curl -fsSL https://raw.githubusercontent.com/kuraeow/omachrono/main/setup.sh | bash
```

Setup clones GitHub `main` into `~/.local/share/omachrono` and links the manager to `~/.local/bin/omachrono`. Keep `~/.local/bin` on your PATH. Your development checkout stays separate. Setup reuses an existing managed copy. Run `omachrono update` to fetch newer commits.

Run **`omachrono`** from any directory. Move with ↑/↓, toggle with Space, then press Enter to review and confirm. Esc cancels. Fresh installs select the panel and desktop recovery. Existing installations start with their current components selected. **Update with Omarchy is off by default.** Desktop recovery needs the panel. Deselecting the panel removes the managed components after confirmation.

The initial panel installation offers Restic through pacman if missing. The recovery component installs a root-owned helper at `/usr/local/lib/omachrono/apply`. Both operations require sudo. Installation does not start a backup or restore.

## Managing an installation

| Command | Effect |
| --- | --- |
| `omachrono status` | Show the managed revision, components and pending updates |
| `omachrono check` | Check checkout, installed files, plugin compatibility and Restic locally |
| `omachrono update --dry-run` | Fetch and preview changes without applying them |
| `omachrono update` | Review GitHub main and update installed components only |
| `omachrono install --panel-only` | Add the panel without adding recovery |
| `omachrono install` | Install the panel and recovery helper |
| `omachrono --auto-update on` or `off` | Enable or disable integration with Omarchy |
| `omachrono clean --dry-run` | List obsolete installer snapshots and their size |
| `omachrono clean` | Delete only those obsolete installer snapshots |
| `omachrono remove` | Remove managed components and hooks, keeping the manager for reinstallation |

Use `--yes` to approve a specific change noninteractively. The existing `omachrono --storage ...` syntax still invokes the backup CLI. In particular, `omachrono check` checks installation health, while `omachrono --storage /path/to/disk check` checks a Restic repository.

**Automatic updates** install separate scripts named `omachrono` in `~/.config/omarchy/hooks/post-update.d/` and `post-boot.d/`. Enabling them allows GitHub main to run as your user after Omarchy updates. If the desktop is unavailable, the login hook retries a pending update. A changed system helper requires a manual `omachrono update` with sudo. The hooks never approve privileged changes. Panel updates preserve the bar layout and menu customization.

Updates require a clean managed checkout, fast-forward history and a compatible installer protocol. Unknown local edits stop installation. For older installations without a receipt, the manager recognizes original files by their Git history. If a file conflicts, save your edits outside the managed paths and resolve the conflict before retrying. A failed deployment attempts to restore the previous files and checkout. A sudden power loss can still require manual repair.

The installer retains three recent transaction records in `~/.local/state/omachrono-installer` and cleans its temporary files on exit. These records can contain local menu and shell settings. Cleanup never scans backup disks. Removing the panel requires disabling its schedule first. Removal leaves the profile, keyring, Restic repositories, system packages and previous recovery homes intact.

## Omarchy panel

For a manual installation from your own checkout, use `./install.sh` or `./install-panel.sh` for backups alone. These scripts do not register a managed checkout. If Restic is removed later, reinstall it with pacman before updating.

The installer copies the helper to `~/.local/lib/omachrono` and the bar widget and native dialog to `~/.config/omarchy/plugins/kuraeow.omachrono` and `~/.config/omarchy/plugins/kuraeow.chrono-ui`. It places an hourglass after the update indicator and adds **Backup** to the end of the Omarchy menu. Open it with a click, use the arrow keys and Enter to select an action, and press Escape to go back. The panel follows your theme and supports English and Russian.

Use **Backup → Show on bar** to hide or show the hourglass. The menu remains available either way. Before a repository is connected, only setup and visibility options appear. Menu labels follow the Omarchy language at installation. Run `python3 menu.py && omarchy menu refresh` after changing language. To remove just the menu extension, run `python3 menu.py --remove && omarchy menu refresh`.

- **Add Backup Disk** opens an Omarchy dialog. Opening or refreshing it browses local Bonjour announcements for up to five seconds using Avahi. Only advertised SMB backup shares appear. The panel does not contact an advertised share until you select it and submit the login form. Choose a writable volume or a mounted share. Offline SMB bookmarks from Folio and GTK appear with a Connect action. Enter either `server/share` or `smb://server/share` for a new share. SMB requires python-gobject, gvfs-smb and libsecret. The SMB form stores network credentials in the desktop keyring. The repository password is separate. Keep an independent copy of it. Before scheduled or interactive access, OmaChrono reconnects shares configured through this form if their GVfs mount is missing and checks the repository fingerprint. Native system mounts are managed by the OS. Mounting local drives requires udisksctl. Read-only volumes and the system disk stay hidden. For a new repository, the picker estimates home size without .cache and adds 10% headroom (at least 256 MiB). It lists insufficient space separately. Existing repositories remain accessible even below this estimate. OmaChrono opens the existing repository if found, or asks before creating one. Keep the password somewhere safe.
- **Back up now** covers your home directory by default, including hidden settings, application data, SSH keys and browser sessions. Choose a repository outside your home folder and use a strong password. Close applications that write databases before copying. The panel skips directories named `.cache` and caches marked with a valid `CACHEDIR.TAG`. Use the CLI for individual folders.
- The hourglass rotates during both manual and scheduled backups. Open it to see file counts, progress and the estimated time remaining when Restic provides it. Choose **Stop backup** and confirm to interrupt the current run. The next scheduled run stays enabled. A failed run shows a reason and a retry action.
- **Settings → Change backup password** takes the current password and a new one. Restic changes the key used to unlock existing and future snapshots. OmaChrono updates the desktop keyring if the password was saved. Keep the new password separately and update other computers using this key. The SMB login stays the same.
- **Schedule** runs hourly, daily, weekly or monthly (days 1–28) in local time. Confirm password storage in your desktop keyring. Existing schedules retain their original folders until you reconfigure them. Choose **Schedule → Off** before switching drives. You can turn it off even if the drive is disconnected. The picker remembers the last saved time and day for each frequency.
- **Choose a backup to restore** lists snapshots by date and computer. Selecting one does not start recovery.

Each home backup refreshes `~/.local/state/omachrono/inventory.json` with pacman versions, explicitly installed and foreign packages, and Flatpak applications when available. This is a list for reinstallation. The same snapshot includes selected readable desktop, locale, audio, device, network and systemd settings under `/etc`. See `inventory.py` for the list. The inventory records selected and skipped paths and the timezone link. Recovery stages these files under the recovery directory. Never apply machine-specific rules or service definitions blindly. Private NetworkManager profiles, other protected files, package binaries outside your home, external symlink targets and service data under `/var/lib` are outside this backup. Inspect the recovered tree before applying settings, especially on a different machine.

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

## Desktop recovery on Omarchy

Use a trusted backup and a fresh Omarchy installation with greetd, the same username and a regular home directory under /home. Set a strong local password first. Recovered sessions, keys and autostart programs will be active on this computer.

1. Run setup and select desktop recovery on the destination computer. It installs the panel and a root-owned switching helper. The normal panel installer alone cannot switch homes.
2. Add the existing backup disk or SMB share. Leave scheduling off. Select a home snapshot and choose Restore, then Prepare. Restic downloads and verifies the files while the desktop and share are still connected. Allow the uncompressed snapshot size plus at least 4 GiB, and extra room for large applications.
3. Review the plan and save your work. Confirm sign-out and authenticate. OmaChrono attempts to install missing repository packages and system Flathub apps. It skips foreign packages and selected hardware packages.
4. A temporary system service ends the session, exchanges the home directories and starts greetd. If prompted, sign in promptly with the local password. If Hyprland and Quickshell fail to stay running within 150 seconds, the service tries to switch the old home back. Installed applications remain. Check the result in Settings or inspect `journalctl -u omachrono-switch`.

The old home remains under `/home/.omachrono-<uid>/<token>`. The destination computer keeps its OS, partitions, boot loader and accounts. Only supported locale and timezone settings are applied from system configuration. Other captured system files are kept under `~/.local/state/omachrono/source/etc`. Review scheduled jobs and application settings before using the recovered session.

## Restore individual snapshots with the CLI

Mount the original storage, get this CLI and restic, and run `list` with the same storage path. Skip `init`. Choose a snapshot ID and a destination that does not exist yet.

```sh
./omachrono --storage "$storage" restore 0123abcd "$HOME/Recovered"
```

Replace `0123abcd` with your ID. The recovered folder preserves the original absolute path beneath it. For example, look for your documents under `~/Recovered/home/<user>/Documents`. Inspect the result before moving files back. If restoration fails, the new folder may contain partial results.

For disposable CLI tests only, add `--insecure-no-password` before each subcommand, starting with `init`. Restic still encrypts the repository, but anyone with access can open it using the empty password. The panel requires a password for scheduling.

You can also open the repository directly with restic. Only back up trusted sources and restore from trusted repositories. The CLI runs with your user permissions and includes hidden files by default. Avoid sources containing mounted volumes or credentials you do not intend to archive.

## Roadmap

- One installable package with restic as a dependency.
- Custom schedules and optional backup on drive connection.
- Test removable drives and mounted network shares on more filesystems. Recovery tests currently use local directories.
- Exclusions, configurable retention, notifications and verification.
- Validate desktop migration and rollback end to end in a disposable VM.

## Development

Run `tests/managed.sh` for an isolated installation, update, rollback and cleanup test. Run `tests/installer.sh` to check dependency installation in a disposable home. Run `tests/roundtrip.sh`, `tests/panel.sh` and `python3 -B -m tests.test_desktop` with restic installed. The tests use disposable directories and scripted picker choices. They verify that an older revision can be recovered without overwriting the newer one.

Independent community project. Contributions and reproducible test reports are welcome.
