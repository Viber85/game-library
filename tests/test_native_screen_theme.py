import unittest

import main


class NativeSteamScreenThemeTests(unittest.TestCase):
    def test_native_running_game_and_controller_layout_css_scopes(self):
        bundle = main._builtin_theme_bundle("midnight")
        self.assertEqual(bundle["name"], "Midnight")
        self.assertIn("mainmenuapprunning_AppColumn", bundle["css"]["overlay"])
        self.assertNotIn("mainmenuapprunning_AppColumn", bundle["css"]["main"])
        # Steam Input's pictured read-only overview keeps Valve's original
        # colors; only the separate binding editor continues to use Midnight.
        summary_css = (main.BASE / "system-theme" / "steam-input.css").read_text(encoding="utf-8")
        paint_rules = summary_css.split(
            "/* Steam Input's editable controller configuration pages. */", 1
        )[1]
        self.assertNotIn("controllerconfiguratorsummary_", paint_rules)
        for surface in ("main", "overlay"):
            # The shared DialogButton CSS opts out inside the native overview.
            self.assertIn(
                ':not(:is([class*="controllerconfiguratorsummary_ControllerConfiguratorSummary"] *))',
                bundle["css"][surface],
            )
        self.assertIn("controllerconfigurator_ControllerConfiguratorMain",
                      bundle["css"]["main"])
        self.assertIn("controllerconfigurator_ControllerConfiguratorMain",
                      bundle["css"]["overlay"])
        self.assertIn("background:var(--glm-panel-hover)", bundle["css"]["overlay"])
        self.assertIn("--glm-bg-deep", bundle["css"]["main"])
        self.assertIn("audio_VolumePopin", bundle["css"]["main"])
        self.assertIn("audio_VolumePopin", bundle["css"]["overlay"])
        self.assertIn("gamepadcontextmenu_Focused", bundle["css"]["overlay"])
        self.assertIn("gamepadcontextmenu_Focused", bundle["css"]["main"])
        self.assertIn("BasicUIContextMenu", bundle["css"]["main"])
        self.assertIn('[role="menuitem"]', bundle["css"]["main"])
        self.assertIn("data-glm-settings-root", (main.BASE / "system-theme" / "settings-focus.css").read_text(encoding="utf-8"))
        self.assertIn("border-color:transparent !important;", bundle["css"]["main"])
        self.assertIn("html:has(.BasicUI .PageListColumn):has(.BasicUI .DialogControlsSection)", bundle["css"]["main"])
        self.assertIn("--glm-decky-observed-layout:1;", bundle["css"]["main"])
        self.assertNotIn("settings-focus", bundle["css"]["overlay"])
        self.assertIn("data-glm-settings-special-row", bundle["css"]["main"])
        self.assertNotIn("data-glm-settings-special-row", bundle["css"]["overlay"])
        self.assertIn("data-glm-decky-settings", bundle["css"]["main"])
        self.assertNotIn("data-glm-decky-settings", bundle["css"]["overlay"])
        self.assertIn(".BasicUI .PageListColumn :is(", bundle["css"]["main"])
        self.assertIn("background:var(--glm-panel-hover) !important;", bundle["css"]["main"])
        self.assertNotIn("settings-gamepad-focus", bundle["css"]["overlay"])

    def test_bundled_source_files_exist_and_are_small(self):
        for filename in ("running-menu.css", "steam-input.css", "volume.css", "power-menu.css", "settings-focus.css", "settings-special.css", "decky-settings.css", "settings-gamepad-focus.css"):
            path = main.BASE / "system-theme" / filename
            self.assertTrue(path.is_file(), filename)
            self.assertLess(path.stat().st_size, 100_000)
            css = path.read_text(encoding="utf-8")
            self.assertNotIn("pointer-events:", css)
            self.assertNotIn("display:none", css)
            self.assertNotIn("position:fixed", css)

    def test_clean_midnight_paint_is_merged_without_duplicate_rules(self):
        css = main._builtin_theme_bundle("midnight")["css"]
        for scope in ("main", "overlay"):
            self.assertLess(len(css[scope]), 100_000)
            self.assertEqual(css[scope].count("--glm-accent:#74d4f4"), 1)
            self.assertIn("--glm-focus:#d8f4ff", css[scope])
            self.assertIn("background:var(--glm-panel-hover)", css[scope])
            self.assertNotIn("linear-gradient(140deg,#185488,#083058)", css[scope])
        self.assertNotIn("quickaccessmenu_", css["main"])
        self.assertNotIn("gamepadpagedsettings_", css["overlay"])

    def test_paint_merge_preserves_native_geometry_and_rejects_mismatch(self):
        source = ".native { width:40px; background:#123456 !important; display:flex; }"
        result = main._merge_midnight_paint(source, [(".native", "background:#10151d !important;")])
        self.assertIn("width:40px;", result)
        self.assertIn("display:flex;", result)
        self.assertIn("background:#10151d !important;", result)
        self.assertNotIn("#123456", result)
        with self.assertRaises(ValueError):
            main._merge_midnight_paint(source, [(".unmatched", "background:#10151d;")])

    def test_missing_file_fails_closed_without_unsafe_external_paths(self):
        with self.assertRaises(ValueError):
            main._builtin_theme_bundle("../untrusted")


if __name__ == "__main__":
    unittest.main()
