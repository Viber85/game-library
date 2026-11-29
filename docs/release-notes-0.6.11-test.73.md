# v0.6.11-test.73 — GOG uninstall (test)

- Game options (Start / gear): Uninstall / clean leftovers. Confirmation lists actual owned paths and estimated size. Permanent removal of local saves/settings inside those paths; no backup.
- Account/product marker and recorded Steam shortcut ID required; verify Steam shortcut target and default launch options in disk metadata and live Steam API. No direct VDF edits.
- Remove verified game directories (including managed partial downloads), exact per-shortcut compatdata/shadercache in discovered Steam libraries, per-product downloader config and launch registry.
- Refuse active downloads/running game, changed inode, symlink/mount targets, shared shortcut references, unavailable recorded install locations, or custom launch options. Retry partial cleanup in the same backend session.
- Scope is mounted, verified Game Library installations only; external/untracked folders, custom prefixes, saves outside known directories, Steam-owned config/artwork caches and unplugged storage are not automatically removed. Live Steam API verification and real-device behavior require testing.

- Deletion worker runs as the Steam user's UID, never root. Parent inode/device identities are checked so a disconnected/replaced SD card cannot be mistaken for successful cleanup.

- Ask Steam to clear the shortcut's explicit compatibility tool before native shortcut removal. Refuse cleanup while known Steam libraries are missing or a downloader record points to an unavailable install. Native config persistence must still be verified on device.
