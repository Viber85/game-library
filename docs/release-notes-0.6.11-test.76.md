# .76 — GOG uninstall hidden shortcuts and controller navigation
- Native shortcut details no longer require a visible app overview. Query signed and unsigned IDs. Disk-only fallback requires exact same-account, executable-verified VDF record.
- Send native shortcut removal for every approved ID, even hidden shortcuts. Wait for on-disk removal before deleting game files; report remaining AppIDs rather than silently leaving shortcuts.
- Check other shortcut references again before cleanup.
- Explicit left/right D-pad and analog focus transfer in uninstall dialog, Cancel preferred, B closes, one focus outline.
- No backup, no direct VDF edits, no removal of unverified shortcuts. Actual Steam persistence and gamepad behavior need device validation.
