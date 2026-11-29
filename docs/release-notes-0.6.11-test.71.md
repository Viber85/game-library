# v0.6.11-test.71 — compact Steam menu and single focus frame

- Native Steam menu: reduce row minimum height from 76 to 54 CSS px, vertical margins from 12 to 4 px and horizontal margins from 22 to 14 px. Set row padding to 6px 12px and remove inset decoration clearance.
- Focused Steam menu item has one flat light outline without bright fill.
- Composite Settings sliders retain the outer field outline; suppress nested focus frames. Also suppress nested field highlight wrappers within directly focused rows.
- Preserve native slider value tracks, toggle states, menu icons, QAM layout and navigation handlers.
- Verify the real Display Brightness/UI Scale sliders and Steam menu on MSI Claw; device CSS module structure may differ from readable class fallbacks.
