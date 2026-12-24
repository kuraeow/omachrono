![OmaChrono](assets/omachrono.svg)

**Encrypted, incremental backups for Omarchy.** Back up your home folder to a local drive or an SMB share, then restore your desktop on a fresh Omarchy installation. OmaChrono uses [Restic](https://restic.net/) and runs from the Omarchy bar.

[Install](#install) · [First backup](#first-backup) · [Restore](#restore-your-desktop) · [Updates](#updates-and-maintenance) · [CLI](#command-line)

## Install

Run [setup.sh](setup.sh) as your regular user in an Omarchy terminal. You’ll need Git, Python 3.10+, `jq` and `util-linux`.

```bash
curl -fsSL https://raw.githubusercontent.com/kuraeow/omachrono/main/setup.sh | bash
```

Use **↑/↓** to move, **Space** to toggle and **Enter** to review changes. Run `omachrono` anytime to reopen the installer.

- **Backup panel** adds an hourglass to the bar and **Backup** to the Omarchy menu.
- **Desktop recovery** lets you replace your home folder on this computer. You can add it later.
- **Update with Omarchy** follows GitHub `main` after system updates. It’s off by default.

Installing the recovery helper or a missing Restic package requires `sudo`. For SMB shares, install `gvfs-smb`, `python-gobject` and `libsecret`. Avahi enables automatic discovery.

## First backup

1. Click the hourglass and choose **Add Backup Disk**.
2. Select a writable drive or network share. If your server isn’t listed, choose **Connect network share…** and enter `server/share`.
3. Set a backup password or unlock the existing backup. OmaChrono stores snapshots in the `OmaChrono` folder alongside your other files.
4. Choose **Back up now** or **Set up schedule**. Automatic backups run hourly, daily, weekly or monthly and require an unlocked desktop keyring.

> [!IMPORTANT]
> Keep the backup password somewhere you can reach if you lose this computer. It’s separate from your network password.

Panel backups include your home folder, hidden settings, application data, keys, saved sessions, a package list and [selected system settings](src/inventory.py). OmaChrono skips `.cache` directories and marked caches. Close apps that are writing data before a manual backup.

## Restore your desktop

> [!WARNING]
> Desktop recovery is experimental. We’ve tested it in a QEMU/KVM virtual machine. Physical hardware remains untested. Use a trusted backup and keep an independent copy of important files.

On a fresh Omarchy installation, use the **same username** and a regular home directory under `/home`. Recovery requires `greetd`, space for the uncompressed snapshot plus 4 GiB, and room for applications.

1. Install **Desktop recovery**, add the existing backup disk and leave scheduling on **Manual only**.
2. Open **Choose a backup to restore**, pick a snapshot by date and computer, then choose **Restore… → Prepare**. OmaChrono downloads and verifies the files while you’re still signed in.
3. Save your work and choose **Sign out and restore**. If prompted, sign in with the destination computer’s password.
4. Open **Settings → Restore report** to see what was skipped. Set up your schedule again when ready.

OmaChrono replaces your home folder, tries to reinstall available packages and Flathub apps, and applies supported language and time zone settings. The destination keeps its OS, bootloader, partitions and user accounts.

<details>
<summary>Where is my previous home folder?</summary>

OmaChrono keeps it under `/home/.omachrono-<uid>/<token>`. If the desktop fails to start within 150 seconds, OmaChrono attempts to switch back. Newly installed applications remain. See `journalctl -u omachrono-switch` for details.

</details>

## Updates and maintenance

| Command | What it does |
| --- | --- |
| `omachrono status` | Show the installed revision, components and pending updates |
| `omachrono check` | Check the local installation |
| `omachrono update` | Review and update installed components only |
| `omachrono --auto-update on` / `off` | Enable or disable updates with Omarchy |
| `omachrono clean` | Keep the three newest installer snapshots and remove older ones |
| `omachrono remove` | Remove components and hooks after you turn off scheduling |

Use `--dry-run` with `update` or `clean` to preview changes. **Neither cleanup nor removal deletes your Restic backups.** Old backup versions accumulate until you prune them yourself.

<details>
<summary>How updates work</summary>

Setup keeps a managed checkout in `~/.local/share/omachrono` and links the command in `~/.local/bin`. Updates stop on conflicting local edits and attempt to roll back if installation fails.

Automatic updates run as your user. If the desktop is unavailable, OmaChrono retries at the next login. Changes to the system recovery helper require a manual `omachrono update` with `sudo`.

</details>

## Command line

To inspect an existing backup or restore a snapshot into a **new folder** without replacing your desktop, mount the drive and point `--storage` at the directory containing `OmaChrono`.

```bash
disk="/path/to/mounted/drive"
omachrono --storage "$disk" list
omachrono --storage "$disk" check
omachrono --storage "$disk" restore 0123abcd "$HOME/Recovered"
```

Replace `0123abcd` with an ID from `list`. Files retain their original paths under `Recovered/`. Run `omachrono --storage "$disk" --help` for all backup commands.

---

[Tests](.github/workflows/test.yml) · [MIT license](LICENSE) · Independent community project
