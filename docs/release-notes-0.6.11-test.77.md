# .77 — GOG uninstall details fallback and compact confirmation
- Read Steam appDetailsStore cache as well as native callback, using both signed and unsigned AppIDs. Validate returned detail ID where available.
- Allow exactly verified same-account disk shortcut when native details are missing, even if overview is present. Explicit conflicting live target or launch options still block. Native removal must persist before files are removed.
- Retire stale registered ID only if no live overview/details or disk row, exact same-EXE replacement is verified on disk, and old ID has no prefix/cache. Never remove an unverified native shortcut.
- Keep title and actions inside modal viewport; scroll list separately.
- Actual Steam native details and shortcut removal behavior still requires device testing.