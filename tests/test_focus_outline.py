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

    def test_compact_menu_and_composite_slider_final_paint(self):
        css = main._builtin_theme_bundle("midnight")["css"]
        overlay = css["overlay"].split("/* Compact Steam menu:", 1)[1]
        for value in ("margin:4px 14px !important", "min-height:54px !important",
                      "padding:6px 12px !important", "inset:0 !important",
                      "border:2px solid var(--glm-focus) !important"):
            self.assertIn(value, overlay)
        self.assertNotIn("quickaccessmenu_", overlay)
        composite = css["main"].split("/* Composite sliders:", 1)[1]
        self.assertIn('[role="slider"]', composite)
        self.assertIn('outline:2px solid var(--glm-focus) !important', composite)
        self.assertIn('outline:none !important', composite)
        self.assertNotIn("background:", composite)
        self.assertNotIn("pointer-events:", composite)
