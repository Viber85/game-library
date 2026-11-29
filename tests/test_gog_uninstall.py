import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent

def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / (name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj

cleanup = module("gog_uninstall")
installer = module("gog_install")
launch = module("gog_launch")
size = module("nonsteam_size")

class GogUninstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.user = types.SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid(), pw_name="test")
        self.root = self.home / "Games/GOG"
        self.root.mkdir(parents=True)
        self.steam = self.home / "Steam"
        (self.steam / "steamapps").mkdir(parents=True)
        self.steam_helper = types.SimpleNamespace(library_roots=lambda _: [self.steam])
        self.gog = types.SimpleNamespace(_account=lambda a:a,
            library=lambda a:{"ok":True,"games":[{"id":"730"}]})
        self.account = "1234"
        self.product = "730"
        cleanup._PLANS.clear()
        installer._STATES.clear()
        installer._JOBS.clear()
        installer._UNINSTALLING.clear()
        for mock in (patch.object(installer,"_home",return_value=(self.home,self.user)),
                     patch.object(installer,"_locations",return_value=[{"path":str(self.root)}]),
                     patch.object(cleanup,"_running",return_value=False),
                     patch.object(cleanup,"_delete_as_user",side_effect=lambda r,u:cleanup._delete(r))):
            mock.start()
            self.addCleanup(mock.stop)

    def game(self,name,product="730"):
        path=self.root/name
        path.mkdir()
        (path/installer._INSTALL_MARKER).write_text(json.dumps(
            {"store":"gog","product":product,"account":installer._fingerprint(self.account),"completed":True}))
        (path/"Game.exe").write_bytes(b"game")
        return path

    def prepare(self):
        return cleanup.prepare(installer,launch,self.gog,self.steam_helper,size,self.account,self.product)

    def begin(self,token):
        plan=cleanup._PLANS.get((self.account,self.product),{})
        live=[{"app_id":s["app_id"],"exe":s["exe"],"options":""} for s in plan.get("shortcuts",[])]
        return cleanup.begin(installer,launch,self.gog,self.steam_helper,size,self.account,self.product,token,live)

    def execute(self,token,remove_shortcuts=True):
        # Simulate Steam persisting native shortcut removal before filesystem cleanup.
        if remove_shortcuts:
            vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
            if vdf.exists():
                vdf.write_bytes(b"\x00shortcuts\x00\x08\x08")
        return cleanup.execute(installer,self.gog,self.account,self.product,token,self.steam_helper,size)

    def registered(self,game,appid=0x80000001,options=""):
        reg,_,_=launch._registry_path(installer,game,self.account,self.product)
        reg.parent.mkdir(parents=True)
        reg.write_text(json.dumps({"product":self.product,"account":installer._fingerprint(self.account),
            "app_id":appid,"relative":"Game.exe","tool":"proton_experimental"}))
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        vdf.parent.mkdir(parents=True)
        import struct
        def string(k,v):return b"\x01"+k.encode()+b"\0"+v.encode()+b"\0"
        vdf.write_bytes(b"\x00shortcuts\0\x000\0\x02appid\0"+struct.pack("<I",appid)+
            string("appname","Game")+string("exe",'"'+str(game/"Game.exe")+'"')+
            string("launchoptions",options)+b"\x08\x08\x08")
        return appid

    def test_confirmation_and_exact_owned_paths(self):
        game=self.game("Owned")
        other=self.game("Other","999")
        foreign=self.root/"Untracked"
        foreign.mkdir()
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        self.assertFalse(self.execute(plan["token"])["ok"])
        self.assertTrue(game.exists())
        self.assertTrue(self.begin(plan["token"])["ok"])
        self.assertTrue(self.execute(plan["token"])["ok"])
        self.assertFalse(game.exists())
        self.assertTrue(other.exists())
        self.assertTrue(foreign.exists())

    def test_registered_prefix_cache_and_downloader(self):
        game=self.game("Owned")
        appid=self.registered(game)
        prefix=self.steam/"steamapps/compatdata"/str(appid)
        shader=self.steam/"steamapps/shadercache"/str(appid)
        other=self.steam/"steamapps/compatdata/999"
        config=self.home/".local/share/game-library/gogdl"/self.account/self.product
        for p in (prefix,shader,other,config):p.mkdir(parents=True)
        (prefix/"pfx").mkdir()
        # Typical Wine dosdevices symlink; remove link only, never its destination.
        (prefix/"pfx"/"z:").symlink_to(other,target_is_directory=True)
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        self.assertEqual(len(plan["shortcuts"]),1)
        self.assertEqual({i["category"] for i in plan["items"]},
            {"Game files","Proton prefix","Shader cache","Download leftovers","Installation records"})
        self.assertTrue(self.begin(plan["token"])["ok"])
        self.assertTrue(self.execute(plan["token"])["ok"])
        for p in (game,prefix,shader,config):self.assertFalse(p.exists(),p)
        self.assertTrue(other.exists())

    def test_custom_options_and_running_download_fail_closed(self):
        game=self.game("Owned")
        self.registered(game,options="WINEPREFIX=/shared %command%")
        self.assertFalse(self.prepare()["ok"])
        installer._STATES[(self.account,self.product)]={"status":"downloading"}
        self.assertFalse(self.prepare()["ok"])
        self.assertTrue(game.exists())

    def test_changed_parent_identity_and_symlink_refused(self):
        game=self.game("Owned")
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        self.assertTrue(self.begin(plan["token"])["ok"])
        game.rename(self.root/"Moved")
        outside=self.home/"Outside"
        outside.mkdir()
        game.symlink_to(outside,target_is_directory=True)
        self.assertFalse(self.execute(plan["token"])["ok"])
        self.assertTrue(outside.exists())
        self.assertTrue(game.is_symlink())

    def test_partial_failure_retains_plan_for_retry(self):
        game=self.game("Owned")
        plan=self.prepare()
        self.assertTrue(self.begin(plan["token"])["ok"])
        with patch.object(cleanup,"_delete_as_user",side_effect=OSError("busy")):
            failed=self.execute(plan["token"])
        self.assertFalse(failed["ok"])
        self.assertIn(str(game),failed["remaining"])
        self.assertEqual(self.prepare()["token"],plan["token"])
        self.assertTrue(self.execute(plan["token"])["ok"])

    def test_unavailable_steam_library_refuses_cleanup(self):
        game=self.game("Owned")
        self.registered(game)
        (self.steam/"steamapps/libraryfolders.vdf").write_text(
            '"libraryfolders" {"1" {"path" "' + str(self.home/"Offline SD") + '"}}')
        self.assertFalse(self.prepare()["ok"])
        self.assertTrue(game.exists())

    def test_unmatched_download_record_refuses_cleanup(self):
        game=self.game("Owned")
        config=self.home/".local/share/game-library/gogdl"/self.account/self.product/"unmatched"
        config.mkdir(parents=True)
        self.assertFalse(self.prepare()["ok"])
        self.assertTrue(config.exists())
        self.assertTrue(game.exists())

    def test_alias_path_matches_real_executable(self):
        game=self.game("Owned")
        self.registered(game)
        alias=self.home/"Alias"
        alias.symlink_to(self.root,target_is_directory=True)
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        vdf.write_bytes(vdf.read_bytes().replace(str(game/"Game.exe").encode(),str(alias/"Owned/Game.exe").encode()))
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        self.assertIn(str(alias/"Owned/Game.exe"),plan["shortcuts"][0]["aliases"])

    def test_missing_disk_shortcut_requires_live_proof(self):
        game=self.game("Owned")
        appid=self.registered(game)
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        vdf.unlink()
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        self.assertFalse(plan["shortcuts"][0]["disk_verified"])
        args=(installer,launch,self.gog,self.steam_helper,size,self.account,self.product,plan["token"])
        self.assertFalse(cleanup.begin(*args)["ok"])
        self.assertFalse(cleanup.begin(*args,[{"app_id":appid,"exe":str(self.game("Other","999")/"Game.exe"),"options":""}])["ok"])
        self.assertTrue(game.exists())
        self.assertTrue(self.begin(plan["token"])["ok"])

    def test_conflicting_disk_target_never_overridden(self):
        game=self.game("Owned")
        self.registered(game)
        other=self.game("Other","999")
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        vdf.write_bytes(vdf.read_bytes().replace(str(game/"Game.exe").encode(),str(other/"Game.exe").encode()))
        plan=self.prepare()
        self.assertFalse(plan["ok"])
        self.assertIn("target differs",plan["reason"])
        self.assertTrue(game.exists())

    def add_duplicate(self, game, target=None, options="", appid=0x80000002):
        import struct
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        def string(k,v):return b"\x01"+k.encode()+b"\0"+v.encode()+b"\0"
        entry=(b"\x001\0\x02appid\0"+struct.pack("<I",appid)+string("appname","Second shortcut")+
               string("exe",'"'+str(target or game/"Game.exe")+'"')+string("launchoptions",options)+b"\x08")
        vdf.write_bytes(vdf.read_bytes()[:-2]+entry+b"\x08\x08")
        return appid

    def test_exact_duplicate_has_separate_prefix_and_confirmation(self):
        game=self.game("Owned")
        self.registered(game)
        duplicate=self.add_duplicate(game)
        prefix=self.steam/"steamapps/compatdata"/str(duplicate)
        prefix.mkdir(parents=True)
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        self.assertEqual(len(plan["shortcuts"]),2)
        self.assertTrue(plan["shortcuts"][1]["duplicate"])
        self.assertIn(str(prefix),[i["path"] for i in plan["items"]])
        self.assertTrue(self.begin(plan["token"])["ok"])
        self.assertTrue(self.execute(plan["token"])["ok"])
        self.assertFalse(prefix.exists())

    def test_other_exe_in_same_directory_is_not_absorbed(self):
        game=self.game("Owned")
        self.registered(game)
        other=game/"Other.exe"
        other.write_bytes(b"other")
        self.add_duplicate(game,target=other)
        plan=self.prepare()
        self.assertFalse(plan["ok"])
        self.assertIn("Second shortcut",plan["reason"])
        self.assertTrue(game.exists())

    def test_duplicate_with_custom_options_refused(self):
        game=self.game("Owned")
        self.registered(game)
        self.add_duplicate(game,options="WINEPREFIX=/shared %command%")
        self.assertFalse(self.prepare()["ok"])
        self.assertTrue(game.exists())

    def test_protected_unrelated_process_does_not_block(self):
        proc=self.home/"12345"
        proc.mkdir()
        (proc/"comm").write_bytes(b"steamwebhelper\n")
        (proc/"cmdline").write_bytes(b"/usr/bin/steamwebhelper\0")
        (proc/"cgroup").write_bytes(b"0::/user.slice/browser.scope")
        read=Path.read_bytes
        def restricted(path):
            if path.name=="environ":
                raise PermissionError("protected")
            return read(path)
        with patch.object(Path,"read_bytes",restricted):
            self.assertFalse(cleanup._process_matches(proc,[b"/game"],{b"123"}))
            (proc/"comm").write_bytes(b"wine64\n")
            with self.assertRaises(ValueError):
                cleanup._process_matches(proc,[b"/game"],{b"123"})
            (proc/"cmdline").write_bytes(b"/game/Game.exe\0")
            self.assertTrue(cleanup._process_matches(proc,[b"/game"],{b"123"}))

    def test_process_with_exact_appid_is_running(self):
        proc=self.home/"12345"
        proc.mkdir()
        (proc/"environ").write_bytes(b"SteamAppId=2147483649\0")
        self.assertTrue(cleanup._process_matches(proc,[b"/game"],{b"2147483649"}))

    def test_disk_only_shortcut_requires_verified_disk_record(self):
        game=self.game("Owned")
        appid=self.registered(game)
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        args=(installer,launch,self.gog,self.steam_helper,size,self.account,self.product,plan["token"])
        self.assertTrue(cleanup.begin(*args,[{"app_id":appid,"disk_only":True}])["ok"])
        waiting=self.execute(plan["token"],remove_shortcuts=False)
        self.assertFalse(waiting["ok"])
        self.assertEqual(waiting["pending_shortcuts"],[appid])
        self.assertTrue(game.exists())
        self.assertTrue(self.execute(plan["token"])["ok"])
        self.assertFalse(game.exists())

    def test_disk_only_claim_without_disk_record_is_refused(self):
        game=self.game("Owned")
        appid=self.registered(game)
        (self.steam/"userdata"/self.account/"config/shortcuts.vdf").unlink()
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        args=(installer,launch,self.gog,self.steam_helper,size,self.account,self.product,plan["token"])
        self.assertFalse(cleanup.begin(*args,[{"app_id":appid,"disk_only":True}])["ok"])
        self.assertTrue(game.exists())

    def test_stale_registry_with_exact_replacement_no_prefix(self):
        game=self.game("Owned")
        old=self.registered(game)
        replacement=self.add_duplicate(game)
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        import struct
        # Simulate Steam retaining the replacement but no longer the old ID.
        blob=vdf.read_bytes()
        start=blob.index(b"\x001\0\x02appid\0")
        vdf.write_bytes(b"\x00shortcuts\0"+blob[start:])
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        args=(installer,launch,self.gog,self.steam_helper,size,self.account,self.product,plan["token"])
        proof=[{"app_id":old,"stale_registry":True},{"app_id":replacement,"disk_only":True}]
        result=cleanup.begin(*args,proof)
        self.assertTrue(result["ok"],result)
        self.assertTrue(result["shortcuts"][0]["stale_registry"])
        self.assertTrue(self.execute(plan["token"])["ok"])

    def test_stale_registry_with_prefix_is_not_retired(self):
        game=self.game("Owned")
        old=self.registered(game)
        replacement=self.add_duplicate(game)
        vdf=self.steam/"userdata"/self.account/"config/shortcuts.vdf"
        blob=vdf.read_bytes()
        vdf.write_bytes(b"\x00shortcuts\0"+blob[blob.index(b"\x001\0\x02appid\0"):])
        prefix=self.steam/"steamapps/compatdata"/str(old)
        prefix.mkdir(parents=True)
        plan=self.prepare()
        self.assertTrue(plan["ok"],plan)
        args=(installer,launch,self.gog,self.steam_helper,size,self.account,self.product,plan["token"])
        self.assertFalse(cleanup.begin(*args,[{"app_id":old,"stale_registry":True},{"app_id":replacement,"disk_only":True}])["ok"])
        self.assertTrue(prefix.exists())
