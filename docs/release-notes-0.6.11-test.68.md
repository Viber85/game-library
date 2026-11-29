# Game Library v0.6.11-test.68 — Clean Midnight system and status bar

- Extend the Clean Midnight palette and flat surfaces to native Steam menus, running-game menu, Quick Access, Power, Settings, Decky Settings, Downloads, native game details, dialogs, volume and the editable Steam Input screens.
- Keep the native controller overview's existing opt-out, verified focus selectors, transparent overlay roots, native actions, and all layout dimensions.
- Correct the custom header: remove the full-width surface behind the title, use a darker artwork scrim, and give notification, wireless, battery, clock and avatar a compact single surface with consistent alignment and distinct focus.
- Increment the native CSS revision so old injected styles are refreshed.
- The new native paint declarations are merged in-place into the existing scoped styles to retain the original CSS size budget and rule order. No JavaScript navigation handlers or backend game/install functionality changed.
- Verify on MSI Claw: Home/Library/Details top bar, both native side menus, all Settings pages, Steam Input, Power and volume overlay during gameplay. The 35-point design catalogue is used as a review checklist; native markup/copy and genuinely functional gradients and status colors are not replaced.
