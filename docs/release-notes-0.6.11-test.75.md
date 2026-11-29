# .75 — GOG uninstall process and duplicate shortcut fixes
- Unreadable unrelated process environments no longer block cleanup. Check exact IDs, real paths, command line and Steam cgroups; protected unidentified Wine/Proton processes still block.
- Check SteamUIStore.RunningApps at preview, confirmation and before file removal.
- Include same-account unique non-Steam IDs pointing to the exact same registered executable, with empty launch options, in the explicit uninstall preview and live validation. Clean each verified ID's prefix/cache.
- Different executables, custom options and shared targets remain blocked, now with shortcut name, ID and path.
- Real device behavior still needs verification.