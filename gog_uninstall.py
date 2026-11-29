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


def _running(user, paths, ids):
    """Check same-UID process environment and actual executable/working directory.
    No process data is logged or returned. Unknown access fails closed.
    """
    ids = {str(i).encode() for i in ids} | {str(i - 2**32).encode() for i in ids}
    folders = [os.fsencode(str(p)) for p in paths]
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal() or int(proc.name) == os.getpid():
            continue
        try:
            if proc.stat().st_uid != user.pw_uid:
                continue
            try:
                env = (proc / "environ").read_bytes().split(b"\0")
            except PermissionError:
                # Same-UID inaccessible process: cannot guarantee it is idle.
                raise ValueError("Cannot verify running processes. Close the game and retry.")
            for value in env:
                key, _, val = value.partition(b"=")
                if key in (b"SteamAppId", b"SteamGameId", b"STEAM_COMPAT_APP_ID"):
                    if val in ids or (val.isdigit() and str(int(val) >> 32).encode() in ids):
                        return True
                if key in (b"STEAM_COMPAT_DATA_PATH", b"WINEPREFIX", b"STEAM_COMPAT_INSTALL_PATH"):
                    if any(val == p or val.startswith(p + b"/") for p in folders):
                        return True
            for name in ("cwd", "exe"):
                try:
                    value = os.fsencode(os.readlink(proc / name))
                except (FileNotFoundError, PermissionError, ProcessLookupError):
                    continue
                if any(value == p or value.startswith(p + b"/") for p in folders):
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
                              "exe": str(game / entry["relative"])})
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
        if (len(matches) != 1 or matches[0][0] != str(int(account)) or
                matches[0][1]["exe"].strip().strip('"') != item["exe"]):
            raise ValueError("Steam shortcut ownership cannot be verified. Restart Steam and retry.")
        if matches[0][1].get("launchoptions", "").strip():
            raise ValueError("Custom launch options detected. Review them and restore default launch options before uninstalling.")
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
        options = row.get("launchoptions", "")
        for path in games + [Path(r["path"]) for r in records]:
            if exe == str(path) or exe.startswith(str(path) + "/") or str(path) in options:
                raise ValueError("Another Steam shortcut references a cleanup target.")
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


def begin(installer, launch, gog, steam_cleanup, size_helper, account, product, token):
    try:
        key = installer._account_and_game(gog, account, product)
        with _LOCK, installer._LOCK:
            plan = _PLANS.get(key)
            if not plan or plan["token"] != token:
                raise ValueError("Uninstall confirmation expired. Reopen the dialog.")
            _idle(installer, key)
            if not plan["started"]:
                _, _, records, shortcuts = _discover(installer, launch, gog, steam_cleanup, size_helper, *key)
                if records != plan["records"] or shortcuts != plan["shortcuts"]:
                    raise ValueError("Installation changed. Reopen Uninstall to review the new targets.")
                plan["started"] = True
                installer._UNINSTALLING.add(key)
            return _public(plan)
    except (OSError, ValueError, RuntimeError) as e:
        return {"ok": False, "reason": str(e)}


def execute(installer, gog, account, product, token):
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
