"""Explicit, account/product-scoped GOG cleanup. No backup, shell or VDF writes.
Only plugin-owned install markers and registered non-Steam IDs authorize deletion.
Unknown/custom/shared or unavailable targets fail closed. Retry plans live in memory.
"""
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

_LOCK = threading.RLock()
_PLANS = {}
_ACTIVE = ("starting", "downloading", "paused")


def _present(path):
    return path.exists() or path.is_symlink()


def _safe_under(root, path):
    if not path.is_relative_to(root) or path == root:
        raise ValueError("Unsafe cleanup location: " + str(path))
    cursor = path
    while cursor != root:
        if cursor.is_symlink():
            raise ValueError("Symbolic link in cleanup location: " + str(cursor))
        cursor = cursor.parent


def _mounts():
    # Includes bind mounts, which st_dev/is_mount alone can miss.
    result = set()
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        fields = line.split()
        if len(fields) > 4:
            result.add(Path(re.sub(r"\\([0-7]{3})",
                                   lambda m: chr(int(m[1], 8)), fields[4])))
    return result


def _check_mounts(path):
    if any(p == path or p.is_relative_to(path) for p in _mounts()):
        raise ValueError("Mounted filesystem inside cleanup target: " + str(path))


def _record(path, category):
    if path.is_symlink():
        raise ValueError("Symbolic link must be reviewed manually: " + str(path))
    parent = _open_parent(path)
    try:
        parent_info = os.fstat(parent)
        info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
    finally:
        os.close(parent)
    directory = stat.S_ISDIR(info.st_mode)
    if not directory and not (category == "Installation records" and stat.S_ISREG(info.st_mode)):
        raise ValueError("Unexpected cleanup target: " + str(path))
    _check_mounts(path)
    return {"path": str(path), "category": category, "directory": directory,
            "device": info.st_dev, "inode": info.st_ino,
            "parent_device": parent_info.st_dev, "parent_inode": parent_info.st_ino}


def _open_parent(path):
    # Never traverse a symlink, even if a parent changes after preflight.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parent.parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        return fd
    except Exception:
        os.close(fd)
        raise


def _delete(record):
    path = Path(record["path"])
    parent = _open_parent(path)
    try:
        parent_info = os.fstat(parent)
        if (parent_info.st_dev, parent_info.st_ino) != (record["parent_device"], record["parent_inode"]):
            raise ValueError("Storage disconnected or changed: " + str(path.parent))
        try:
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return
        if (info.st_dev, info.st_ino) != (record["device"], record["inode"]):
            raise ValueError("Cleanup target changed: " + str(path))
        _check_mounts(path)
        if record["directory"]:
            if not stat.S_ISDIR(info.st_mode) or not shutil.rmtree.avoids_symlink_attacks:
                raise ValueError("Safe directory removal is unavailable.")
            shutil.rmtree(path.name, dir_fd=parent)
        else:
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Cleanup record changed: " + str(path))
            os.unlink(path.name, dir_fd=parent)
    finally:
        os.close(parent)
    if _present(path):
        raise ValueError("Cleanup target still exists: " + str(path))


def _delete_as_user(record, user):
    """Decky is often root. Never perform destructive filesystem operations as root."""
    if os.geteuid() != 0:
        if os.geteuid() != user.pw_uid:
            raise ValueError("Steam user mismatch.")
        return _delete(record)
    if user.pw_uid <= 0:
        raise ValueError("Refusing root-owned game cleanup.")
    done = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--delete-record"],
                          input=json.dumps(record), text=True, capture_output=True,
                          user=user.pw_uid, group=user.pw_gid, extra_groups=[],
                          env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    if done.returncode:
        raise ValueError("Could not remove as Steam user: " + record["path"] + " — " + done.stderr[:200])


def _bytes(path, deadline):
    total = count = 0
    try:
        if path.is_file():
            return path.stat().st_size
        for folder, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(folder) / d).is_symlink()]
            for name in files:
                count += 1
                if count > 200000 or time.monotonic() > deadline:
                    return None
                info = (Path(folder) / name).lstat()
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
        return total
    except OSError:
        return None


def _idle(installer, key):
    with installer._LOCK:
        if key in installer._JOBS or installer._STATES.get(key, {}).get("status") in _ACTIVE:
            raise ValueError("Cancel the active GOG download before uninstalling.")


def _process_matches(proc, folders, ids):
    """Positive game evidence; unrelated protected desktop processes are normal."""
    def under(value):
        value = value.strip(b'"').removesuffix(b" (deleted)")
        if any(value == p or value.startswith(p + b"/") for p in folders):
            return True
        if value.startswith(b"/"):
            try:
                real = os.fsencode(str(Path(os.fsdecode(value)).resolve(strict=False)))
                return any(real == p or real.startswith(p + b"/") for p in folders)
            except (OSError, RuntimeError, ValueError):
                pass
        return False

    denied = False
    try:
        env = (proc / "environ").read_bytes().split(b"\0")
    except PermissionError:
        env = []
        denied = True
    for value in env:
        key, _, val = value.partition(b"=")
        if key in (b"SteamAppId", b"SteamGameId", b"STEAM_COMPAT_APP_ID"):
            if val in ids or (val.isdigit() and len(val) <= 20 and str(int(val) >> 32).encode() in ids):
                return True
        if key in (b"STEAM_COMPAT_DATA_PATH", b"WINEPREFIX", b"STEAM_COMPAT_INSTALL_PATH"):
            if under(val):
                return True
    names = []
    for name in ("cwd", "exe"):
        try:
            value = os.fsencode(os.readlink(proc / name))
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if under(value):
            return True
        if name == "exe":
            names.append(value.rsplit(b"/", 1)[-1].lower())
    try:
        args = (proc / "cmdline").read_bytes().split(b"\0")
        if args:
            names.append(args[0].rsplit(b"/", 1)[-1].lower())
        if any(under(arg) for arg in args if arg.startswith(b"/")):
            return True
    except PermissionError:
        denied = True
    try:
        names.append((proc / "comm").read_bytes().strip().lower())
    except PermissionError:
        pass
    try:
        cgroup = (proc / "cgroup").read_bytes()
        if any(re.search(rb"(?:app|steam)[-_.]" + re.escape(i) + rb"(?![0-9])", cgroup, re.I)
               for i in ids):
            return True
    except PermissionError:
        pass
    if denied and any(b"wine" in n or b"proton" in n or n.endswith(b".exe") for n in names):
        raise ValueError("A Wine/Proton process cannot be identified (PID " + proc.name +
                         "). Close running Windows games and retry.")
    return False


def _running(user, paths, ids):
    ids = {str(i).encode() for i in ids} | {str(i - 2**32).encode() for i in ids}
    folders = [os.fsencode(str(p)) for p in paths]
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal() or int(proc.name) == os.getpid():
            continue
        try:
            if proc.stat().st_uid != user.pw_uid:
                continue
            if _process_matches(proc, folders, ids):
                return True
        except (FileNotFoundError, ProcessLookupError):
            continue
    return False


def _owned_dirs(installer, account, product):
    found = {}
    for location in installer._locations():
        raw = Path(location["path"])
        if not raw.exists():
            continue
        if raw.is_symlink():
            raise ValueError("Unsafe GOG storage root.")
        root = raw.resolve(strict=True)
        home, user = installer._home()
        media = Path("/run/media") / user.pw_name
        if not root.is_relative_to(home.resolve()) and not root.is_relative_to(media.resolve()):
            raise ValueError("GOG storage is outside known Steam user locations.")
        candidates = [p for p in root.iterdir() if p.name != ".game-library-restarts"]
        restart = root / ".game-library-restarts" / product
        _safe_under(root, restart)
        if restart.is_dir():
            for attempt in restart.iterdir():
                _safe_under(root, attempt)
                if attempt.is_dir():
                    candidates.extend(attempt.iterdir())
        if len(candidates) > 10000:
            raise ValueError("Too many install folders to verify safely.")
        for path in candidates:
            if path.is_symlink() or not path.is_dir():
                continue
            if installer._existing_status(path, account, product) in ("complete", "resumable"):
                _safe_under(root, path)
                found[str(path)] = path
    return [found[k] for k in sorted(found)]


def _verify_libraries(roots):
    """A registered but unavailable library may contain this game's prefix.
    Never report complete cleanup while a known Steam disk is disconnected."""
    for root in roots:
        file = root / "steamapps/libraryfolders.vdf"
        if not _present(file):
            continue
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 1_000_000:
            raise ValueError("Cannot verify Steam library locations.")
        content = file.read_text(encoding="utf-8", errors="strict")
        for raw in re.findall(r'"path"\s*"([^"]{1,512})"', content, flags=re.I):
            location = Path(raw.replace("\\\\", "\\"))
            if not location.is_absolute():
                raise ValueError("Unknown Steam library location.")
            try:
                real = location.resolve(strict=True)
            except OSError:
                raise ValueError("Reconnect Steam library storage: " + str(location)) from None
            if real not in roots:
                raise ValueError("Steam library is unavailable: " + str(location))


def _shortcut_records(size_helper, roots):
    rows = []
    seen = set()
    for root in roots:
        for file in (root / "userdata").glob("[0-9]*/config/shortcuts.vdf"):
            real = file.resolve(strict=True)
            if real in seen:
                continue
            seen.add(real)
            if file.is_symlink() or not real.is_relative_to(root) or file.stat().st_size > size_helper.MAX_VDF:
                raise ValueError("Steam shortcut metadata is not safe to inspect.")
            blob = file.read_bytes()
            parsed = size_helper.parse_binary_shortcuts(blob)
            # Empty valid VDF: exact root with no children. Other empty results
            # are ambiguous; do not delete a prefix based on an unreadable file.
            if not parsed and blob not in (b"\x00shortcuts\x00\x08\x08", b"\x00shortcuts\x00\x08"):
                raise ValueError("Cannot verify Steam shortcut ownership.")
            rows.extend((file.parent.parent.name, row) for row in parsed)
    return rows


def _exe_path(raw):
    """Normalize Steam's quoting and real filesystem aliases, never guess by title."""
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    path = Path(raw)
    if not path.is_absolute():
        return None
    try:
        return path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None


def _exe_aliases(installer, game, relative):
    expected = (game / relative).resolve(strict=True)
    values = {str(expected), str(game / relative)}
    for location in installer._locations():
        raw = Path(location["path"])
        if not raw.is_dir():
            continue
        canonical = raw.resolve(strict=True)
        if game.is_relative_to(canonical):
            values.add(str(raw / game.relative_to(canonical) / relative))
    home, _ = installer._home()
    if expected.is_relative_to(home.resolve()):
        suffix = expected.relative_to(home.resolve())
        for root in (home, Path("/home") / home.name, Path("/var/home") / home.name):
            alias = root / suffix
            if _exe_path(str(alias)) == expected:
                values.add(str(alias))
    return sorted(v for v in values if _exe_path(v) == expected)


def _discover(installer, launch, gog, steam_cleanup, size_helper, account, product):
    key = installer._account_and_game(gog, account, product)
    account, product = key
    _idle(installer, key)
    home, user = installer._home()
    home = home.resolve(strict=True)
    roots = steam_cleanup.library_roots(home / "homebrew/plugins/game-library")
    games = _owned_dirs(installer, account, product)
    config = home / ".local/share/game-library/gogdl" / account / product
    registry = home / ".local/share/game-library/gog-launch" / installer._fingerprint(account) / product
    for path in (config, registry):
        _safe_under(home, path)
    shortcuts, registry_files = [], set()
    for game in games:
        registered, _, _ = launch._registry_path(installer, game, account, product)
        registered = home / registered.relative_to(installer._home()[0])
        _safe_under(home, registered)
        legacy = game / launch._LAUNCH_MARKER
        if _present(registered) or _present(legacy):
            entry = launch._read_launch(installer, game, account, product, launch._files(game))
            if not entry:
                raise ValueError("Invalid launch record; no files deleted.")
            if _present(registered):
                registry_files.add(registered)
            shortcuts.append({"app_id": entry["app_id"],
                              "exe": str((game / entry["relative"]).resolve(strict=True)),
                              "aliases": _exe_aliases(installer, game, entry["relative"])})
    if registry.is_dir():
        unknown = [p for p in registry.iterdir() if p not in registry_files]
        if unknown:
            raise ValueError("An installation record has no accessible game folder. Reconnect the original storage; no files deleted.")
    if len({s["app_id"] for s in shortcuts}) != len(shortcuts):
        raise ValueError("Multiple installations share one Steam shortcut.")
    ids = {s["app_id"] for s in shortcuts}
    if (games or ids) and not roots:
        raise ValueError("Steam libraries are unavailable.")
    if ids:
        _verify_libraries(roots)
    rows = _shortcut_records(size_helper, roots)
    for item in shortcuts:
        matches = [(owner, s) for owner, s in rows if s["appid"] == item["app_id"]]
        if len(matches) > 1:
            raise ValueError("Steam shortcut ID is shared by multiple records: " + str(item["app_id"]))
        if matches:
            owner, shortcut = matches[0]
            if owner != str(int(account)):
                raise ValueError("Steam shortcut belongs to another account: " + str(item["app_id"]))
            expected = Path(item["exe"])
            if _exe_path(shortcut["exe"]) != expected:
                raise ValueError("Steam shortcut target differs from the registered GOG executable (AppID " + str(item["app_id"]) + "). Check Game Properties → Target.")
            if shortcut.get("launchoptions", "").strip():
                raise ValueError("Custom launch options detected. Review them and restore default launch options before uninstalling.")
            # Preserve a verified spelling from disk for live API comparison.
            item["aliases"] = sorted(set(item["aliases"] + [shortcut["exe"].strip().strip('"')]))
        # A newly added shortcut can be in Steam's live app store before its
        # VDF record is persisted. Require live identity/target/options proof
        # before begin(), even when the disk record is missing. Never override
        # a conflicting disk record or use a title-based ID guess.
        item["disk_verified"] = bool(matches)
    # Include same-account duplicate shortcuts ONLY for the exact registered
    # executable, with an unambiguous ID and no custom launch options.
    # They appear in the confirmation and require the same live proof.
    for owner, row in rows:
        appid = row["appid"]
        if appid in ids:
            continue
        target = _exe_path(row["exe"])
        original = next((s for s in shortcuts if target == Path(s["exe"])), None)
        if original is None:
            continue
        if (owner != str(int(account)) or not 0x80000000 <= appid <= 0xffffffff
                or sum(1 for _, s in rows if s["appid"] == appid) != 1
                or row.get("launchoptions", "").strip()):
            raise ValueError("Conflicting duplicate shortcut: " + row["appname"] + " (AppID " + str(appid) + "). Review Steam Properties.")
        shortcuts.append({"app_id": appid, "exe": original["exe"],
                          "aliases": sorted(set(original["aliases"] + [row["exe"].strip().strip('"')])),
                          "disk_verified": True, "duplicate": True, "name": row["appname"]})
        ids.add(appid)
    records = []
    for root in roots:
        for appid in ids:
            steamapps = root / "steamapps"
            if _present(steamapps / ("appmanifest_%d.acf" % appid)):
                raise ValueError("A native Steam manifest shares this shortcut ID.")
            for kind, label in (("compatdata", "Proton prefix"), ("shadercache", "Shader cache")):
                path = steamapps / kind / str(appid)
                _safe_under(root, path)
                if _present(path):
                    records.append(_record(path, label))
    # Other registered shortcuts must not use this game directory or prefix.
    for _, row in rows:
        if row["appid"] in ids:
            continue
        exe = row["exe"].strip().strip('"')
        resolved_exe = _exe_path(exe)
        options = row.get("launchoptions", "")
        for path in games + [Path(r["path"]) for r in records]:
            if (exe == str(path) or exe.startswith(str(path) + "/") or str(path) in options
                    or (resolved_exe is not None and resolved_exe.is_relative_to(path))):
                raise ValueError("Shared cleanup target: " + row["appname"] +
                                 " (AppID " + str(row["appid"]) + ") references " + str(path) +
                                 ". Review Steam Properties before uninstalling.")
    if _present(config):
        # Config suffix is a hash of the exact original install folder.
        # A suffix not corresponding to a visible owned folder may belong
        # to an unplugged SD card. Preserve it until that disk is available.
        import hashlib
        paths = {str(game) for game in games}
        for location in installer._locations():
            raw = Path(location["path"])
            if not raw.is_dir():
                continue
            canonical = raw.resolve(strict=True)
            for game in games:
                if game.is_relative_to(canonical):
                    paths.add(str(raw / game.relative_to(canonical)))
        suffixes = {hashlib.sha256(path.encode("utf-8")).hexdigest()[:16] for path in paths}
        if any(p.name not in suffixes for p in config.iterdir()):
            raise ValueError("Download records refer to an unavailable installation. Reconnect original storage and retry.")
        records.append(_record(config, "Download leftovers"))
    for game in games:
        records.append(_record(game, "Game files"))
    if _present(registry):
        records.append(_record(registry, "Installation records"))
    if not records and not shortcuts:
        raise ValueError("No verified Game Library installation or leftovers found.")
    if _running(user, games + [Path(r["path"]) for r in records], ids):
        raise ValueError("The game is running. Exit it before uninstalling.")
    return key, user, records, shortcuts


def _public(plan):
    return {"ok": True, "token": plan["token"], "items": plan["items"],
            "shortcuts": plan["shortcuts"], "started": plan["started"]}


def prepare(installer, launch, gog, steam_cleanup, size_helper, account, product):
    try:
        key = installer._account_and_game(gog, account, product)
        with _LOCK:
            if key in _PLANS and _PLANS[key]["started"]:
                return _public(_PLANS[key])
            key, user, records, shortcuts = _discover(installer, launch, gog, steam_cleanup, size_helper, *key)
            deadline = time.monotonic() + 5
            items = []
            for r in records:
                items.append({"category": r["category"], "path": r["path"],
                              "bytes": _bytes(Path(r["path"]), deadline)})
            plan = {"token": secrets.token_urlsafe(24), "key": key, "user": user,
                    "records": records, "shortcuts": shortcuts, "items": items,
                    "started": False}
            _PLANS[key] = plan
            return _public(plan)
    except (OSError, ValueError, RuntimeError) as e:
        return {"ok": False, "reason": str(e)}


def begin(installer, launch, gog, steam_cleanup, size_helper, account, product, token, live=None):
    try:
        key = installer._account_and_game(gog, account, product)
        with _LOCK, installer._LOCK:
            plan = _PLANS.get(key)
            if not plan or plan["token"] != token:
                raise ValueError("Uninstall confirmation expired. Reopen the dialog.")
            _idle(installer, key)
            if not plan["started"]:
                _, _, records, shortcuts = _discover(installer, launch, gog, steam_cleanup, size_helper, *key)
                # Steam can persist a pending shortcut between preview and
                # confirmation. Compare identity, not VDF persistence state.
                identity = lambda items: [(x["app_id"], x["exe"]) for x in items]
                if records != plan["records"] or identity(shortcuts) != identity(plan["shortcuts"]):
                    raise ValueError("Installation changed. Reopen Uninstall to review the new targets.")
                if shortcuts:
                    if not isinstance(live, list) or len(live) != len(shortcuts):
                        raise ValueError("Live Steam shortcut verification is required.")
                    for item in shortcuts:
                        proof = [x for x in live if isinstance(x, dict) and x.get("app_id") == item["app_id"]]
                        if len(proof) != 1:
                            raise ValueError("Missing shortcut proof for AppID " + str(item["app_id"]))
                        if proof[0].get("stale_registry") is True:
                            # No live overview/details and no disk row. A stale
                            # registry ID can be retired only if an exact
                            # replacement is verified on disk and this ID has
                            # NO local prefix/cache to delete. Never issue
                            # RemoveShortcut for the stale ID.
                            replacement = any(s["app_id"] != item["app_id"] and
                                              s["exe"] == item["exe"] and s["disk_verified"]
                                              for s in shortcuts)
                            has_data = any(r["category"] in ("Proton prefix", "Shader cache") and
                                           Path(r["path"]).name == str(item["app_id"]) for r in records)
                            if item["disk_verified"] or not replacement or has_data:
                                raise ValueError("Cannot safely retire old AppID " + str(item["app_id"]) +
                                                 ". Verify the shortcut in Steam first.")
                            item["stale_registry"] = True
                        elif proof[0].get("disk_only") is True:
                            if not item["disk_verified"]:
                                raise ValueError("No verified disk record for AppID " + str(item["app_id"]))
                        elif (_exe_path(proof[0].get("exe")) != Path(item["exe"])
                                or proof[0].get("options") != ""):
                            raise ValueError("Live Steam shortcut target or launch options could not be verified (AppID " + str(item["app_id"]) + ").")
                plan["shortcuts"] = shortcuts
                plan["started"] = True
                installer._UNINSTALLING.add(key)
            return _public(plan)
    except (OSError, ValueError, RuntimeError) as e:
        return {"ok": False, "reason": str(e)}


def execute(installer, gog, account, product, token, steam_cleanup=None, size_helper=None):
    """Called only after the frontend confirms the native shortcut removal.
    Revalidate inode identities and running processes; never accept paths from RPC.
    Retain the retry plan on partial failure; remove metadata last.
    """
    try:
        key = installer._account_and_game(gog, account, product)
        with _LOCK, installer._LOCK:
            plan = _PLANS.get(key)
            if not plan or plan["token"] != token or not plan["started"]:
                raise ValueError("Uninstall must be confirmed first.")
            _idle(installer, key)
            ids = {s["app_id"] for s in plan["shortcuts"]}
            paths = [Path(r["path"]) for r in plan["records"]]
            if ids:
                if steam_cleanup is None or size_helper is None:
                    raise ValueError("Steam shortcut removal verification unavailable.")
                home, _ = installer._home()
                roots = steam_cleanup.library_roots(home.resolve(strict=True) / "homebrew/plugins/game-library")
                if not roots:
                    raise ValueError("Steam libraries are unavailable.")
                _verify_libraries(roots)
                rows = _shortcut_records(size_helper, roots)
                pending = sorted({row["appid"] for _, row in rows if row["appid"] in ids})
                if pending:
                    return {"ok": False, "pending_shortcuts": pending,
                            "reason": "Steam has not removed shortcut records: " +
                                      ", ".join(str(i) for i in pending) +
                                      ". No game files deleted. Retry cleanup."}
                # Recheck other shortcuts before deletion, including ones created
                # after the confirmation dialog opened.
                for _, row in rows:
                    exe = _exe_path(row["exe"])
                    options = row.get("launchoptions", "")
                    if any((exe is not None and exe.is_relative_to(p)) or str(p) in options for p in paths):
                        raise ValueError("Another shortcut references the cleanup target: " + row["appname"])
            if _running(plan["user"], paths, ids):
                raise ValueError("Game processes are still active. Close them and retry.")
            # Validate every extant target before deleting the first one.
            for r in plan["records"]:
                p = Path(r["path"])
                parent = _open_parent(p)
                try:
                    parent_info = os.fstat(parent)
                    if (parent_info.st_dev, parent_info.st_ino) != (r["parent_device"], r["parent_inode"]):
                        raise ValueError("Storage disconnected or changed: " + str(p.parent))
                finally:
                    os.close(parent)
                if _present(p):
                    actual = _record(p, r["category"])
                    if actual != r:
                        raise ValueError("Cleanup target changed: " + str(p))
            removed = []
            for r in plan["records"]:
                try:
                    _delete_as_user(r, plan["user"])
                    removed.append(r["path"])
                except (OSError, ValueError, RuntimeError) as e:
                    return {"ok": False, "reason": str(e), "removed": removed,
                            "remaining": [str(p) for p in paths if _present(p)]}
            remaining = [str(p) for p in paths if _present(p)]
            if remaining:
                return {"ok": False, "reason": "Cleanup incomplete.", "remaining": remaining}
            installer._STATES.pop(key, None)
            installer._UNINSTALLING.discard(key)
            _PLANS.pop(key, None)
            return {"ok": True, "removed": removed, "remaining": []}
    except (OSError, ValueError, RuntimeError) as e:
        return {"ok": False, "reason": str(e)}

if __name__ == "__main__":
    # Internal privilege-dropped worker: never expose this entrypoint as RPC.
    if sys.argv[1:] != ["--delete-record"] or os.geteuid() == 0:
        sys.exit("Refusing privileged or unknown cleanup command.")
    try:
        _delete(json.loads(sys.stdin.read(65536)))
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
