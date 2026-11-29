# v0.6.11-test.74 — GOG uninstall shortcut identity fix

- Compare resolved executable paths instead of raw strings (including SteamOS home aliases and quotes).
- Permit a pending VDF record only when the live Steam client proves the exact registered AppID, executable and empty launch options before deletion. Conflicting disk records still block uninstall.
- Report duplicate AppID, wrong account and mismatched target separately; no title-based guesses.
- Try both signed and unsigned IDs when reading native shortcut details. Preserve all existing path, process, mount and account checks.
- Regression tests cover canonical aliases, pending disk records with mandatory live proof and conflicting shortcut targets.
- Correct stale "Launch setup is not yet available" text for a Proton-ready game.
- Actual device diagnosis is not yet confirmed; this addresses plausible causes of the generic .73 error without deleting unverified data.
