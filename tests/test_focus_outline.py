import unittest
import main

class FocusOutlineTests(unittest.TestCase):
    def test_native_focus_rules_are_final_and_scoped(self):
        css = main._builtin_theme_bundle("midnight")["css"]
        for scope in ("main", "overlay"):
            source = (main.BASE / "system-theme" / ("focus-outline-" + scope + ".css")).read_text()
            self.assertTrue(css[scope].endswith(source))
            self.assertIn("outline:2px solid var(--glm-focus) !important", source)
            self.assertIn("outline-offset:-2px", source)
            self.assertIn("box-shadow:none !important", source)
            self.assertLess(len(css[scope]), 100000)
            for token in ("pointer-events:", "display:none", "position:fixed"):
                self.assertNotIn(token, source)
        self.assertNotIn("#QuickAccess-Menu", (main.BASE / "system-theme/focus-outline-main.css").read_text())
        self.assertIn("background:transparent !important", (main.BASE / "system-theme/focus-outline-overlay.css").read_text())
