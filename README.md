# cosmic-steam-shortcuts-mover

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![Platform: Linux / COSMIC](https://img.shields.io/badge/platform-Linux%20%2F%20COSMIC-6c4df6.svg)](https://github.com/pop-os/cosmic-launcher)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

Three tiny, dependency-free Python scripts that put your Steam game shortcuts
inside the **Games** folder of the COSMIC Launcher's *Applications* grid —
in bulk, forever, or one weird edge case at a time.

> **TL;DR**
> ```bash
> python3 -m cosmic_steam_shortcuts_mover           # add all existing games now
> python3 -m cosmic_steam_shortcuts_mover.watch     # keep doing it automatically
> python3 -m cosmic_steam_shortcuts_mover.fixer     # repair shortcuts with an empty ID
> ```

## The three scripts

| Script | Use it when | Command |
| --- | --- | --- |
| **Manual** | You just installed games and want them grouped right now | `cosmic-steam-shortcuts-mover` |
| **Watch (daemon)** | You want new games to be added by themselves, always | `cosmic-steam-shortcuts-mover-watch` |
| **Fixer** | A shortcut has an empty ID (yes, this really happens) | `cosmic-steam-shortcuts-fixer` |

All three are idempotent: running them twice never duplicates anything. Before
touching your configuration, a timestamped `.bak` copy is created.

## How COSMIC actually stores "folders"

This part is the reason the project exists. The Applications grid
(`cosmic-app-library`) does **not** derive folders from subdirectories of
`~/.local/share/applications`. It reads *groups* from a RON file:

```
~/.config/cosmic/com.system76.CosmicAppLibrary/v1/groups
```

A group holds an `AppIds([...])` filter with desktop-entry IDs. COSMIC builds
each ID from the path relative to `applications`, replacing `/` with `-` and
dropping the `.desktop` suffix:

| Desktop file | COSMIC ID |
| --- | --- |
| `Balatro.desktop` | `Balatro` |
| `steam-games/Hollow Knight.desktop` | `steam-games-Hollow Knight` |

That is why these scripts **do not move files around**: renaming or relocating
a `.desktop` file would change its ID and break references already present in
the launcher. They only append missing IDs to the `Games` group.

```
Steam creates .desktop files
          │
          ▼
scan recursively for Steam entries
          │
          ▼
compute COSMIC IDs (path → id)
          │
          ▼
read groups RON → find "Games"
          │
          ▼
add missing IDs → atomic write + .bak
```

## Install

No third-party packages. Python 3.9 or newer.

```bash
# Optional: installs all three commands into ~/.local/bin
python3 -m pip install --user -e .
```

Or run straight from the checkout:

```bash
cd ~/dev/cosmic-steam-shortcuts-mover
python3 -m cosmic_steam_shortcuts_mover            # manual
python3 -m cosmic_steam_shortcuts_mover.watch      # daemon
python3 -m cosmic_steam_shortcuts_mover.fixer      # fixer
```

### 1. Manual — add everything at once

```bash
# preview, changes nothing
python3 -m cosmic_steam_shortcuts_mover --dry-run

# apply
python3 -m cosmic_steam_shortcuts_mover

# verbose
python3 -m cosmic_steam_shortcuts_mover -v
```

Typical output:

```
Config: /home/you/.config/cosmic/com.system76.CosmicAppLibrary/v1/groups
Origins: /home/you/.local/share/applications
Group: "Games"
Steam shortcuts found: 472
ADDED Balatro -> Games
ADDED picoCAD -> Games

Summary: added: 11, already present: 461.
```

### 2. Watch — automatic, set and forget

```bash
python3 -m cosmic_steam_shortcuts_mover.watch --interval 10
```

It processes everything on startup, then watches for new, modified or removed
`.desktop` files (including in subdirectories). Steam recreates shortcuts when
you install or launch games, so a short interval is enough. `Ctrl+C` stops it
cleanly.

Run it as a user service:

```bash
mkdir -p ~/.config/systemd/user
cp examples/cosmic-steam-shortcuts-mover-watch.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now cosmic-steam-shortcuts-mover-watch.service
systemctl --user status cosmic-steam-shortcuts-mover-watch.service
```

If you installed with pip, swap the `ExecStart` line as noted in the unit file.

### 3. Fixer — the "empty ID" case

Steam once generated a file literally named `.desktop` for
`ボクらの消しゴム落とし新学期`. COSMIC strips the suffix and gets an empty ID.
The fixer renames it using the app id from `steam://rungameid/2071020` and
adds the new ID to the group:

```bash
python3 -m cosmic_steam_shortcuts_mover.fixer --dry-run
python3 -m cosmic_steam_shortcuts_mover.fixer
```

```
RENAMED .desktop -> steam_2071020.desktop

Summary: renamed: 1, added to group: 1.
Backup: /home/you/.../groups.bak-20261202-124500
```

The game's display name stays untouched — only the filename changes. If
`steam_2071020.desktop` already exists, it uses `steam_2071020-2.desktop`, and
so on. Run this once; the daemon handles everything afterwards.

## Options (shared by all three scripts)

| Option | Description |
| --- | --- |
| `--config PATH` | Groups file (default: `$XDG_CONFIG_HOME/cosmic/com.system76.CosmicAppLibrary/v1/groups`) |
| `--source DIR` | Directory containing `.desktop` files (default: `$XDG_DATA_HOME/applications`); repeatable |
| `--group NAME` | Target group/folder name (default: `Games`) |
| `--icon NAME` | Icon used when the group has to be created (default: `folder-symbolic`) |
| `--include REGEX` / `--exclude REGEX` | Filter IDs |
| `--dry-run` | Simulate without writing (manual/fixer) |
| `--no-backup` | Do not create a `.bak` copy |
| `-v` / `-q` | Verbose debug output / summary only |

Exit codes: `0` success, `2` configuration error.

## Undo

Restore a backup, or simply remove the games from the group in the Applications
UI:

```bash
cp ~/.config/cosmic/com.system76.CosmicAppLibrary/v1/groups.bak-YYYYMMDD-HHMMSS \
   ~/.config/cosmic/com.system76.CosmicAppLibrary/v1/groups
```

## Development

```bash
python3 -m unittest discover -s tests -v
```

17 tests, standard library only.

## License

MIT — see [LICENSE](LICENSE).
