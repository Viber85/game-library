# v0.6.11-test.70 — consistent native focus
- Restore a 2px inset light outline on focused Settings rows, controls and sidebar items, including Decky Settings and hashed Steam classes.
- QAM tabs, fields, buttons and focused wrappers no longer gain an extra bright background. Preserve native toggle, slider and primary-action state.
- Avoid duplicate field outlines when a nested button is the actual focus target. No changes to controller handling, layout or installation.
- Verify on device: Accessibility switches and slider, dropdowns, left Settings rail, Decky plugin list and all QAM tabs. CSS selector coverage is not a substitute for live Steam CEF testing.
