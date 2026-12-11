# .78 — compact details and status downloads
- Raise shared Steam/GOG Details content, reduce HLTB strip and action spacing, keep overflow scroll.
- Remove redundant Steam Library button from populated Library header and its dead focus target.
- Add compact cover and real progress for one current Steam transfer and one current GOG transfer. Pause shown in amber. Steam opens native Downloads; GOG opens its own Details controls.
- GOG active-job RPC is account-scoped and reads only in-memory job status. No scanning every game or exposing credentials.
- No changes to uninstall. Actual layout, Steam queue discovery and controller navigation need device confirmation.