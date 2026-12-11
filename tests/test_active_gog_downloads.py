import unittest
import gog_install

class ActiveGogDownloadsTests(unittest.TestCase):
    def test_account_isolation_and_active_only(self):
        with gog_install._LOCK:
            old=dict(gog_install._STATES)
            try:
                gog_install._STATES.clear()
                gog_install._STATES.update({
                    ("123","1"):{"status":"downloading","percent":24,"location":"/private"},
                    ("123","2"):{"status":"downloaded","percent":100},
                    ("456","3"):{"status":"paused","percent":10}})
                self.assertEqual(gog_install.active_downloads("123"),
                    [{"id":"1","status":"downloading","percent":24}])
                self.assertEqual(gog_install.active_downloads("bad"),[])
            finally:
                gog_install._STATES.clear()
                gog_install._STATES.update(old)
