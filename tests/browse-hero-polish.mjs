import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
const read=p=>readFileSync(new URL("../"+p,import.meta.url),"utf8");
test("one focus-driven scene is available in both carousel and library grid",()=>{
  const dash=read("src/Dashboard.tsx");
  const css=read("src/theme.ts");
  assert.match(dash,/\(selected\|\|selectedGog\) && <div className=\{"gl-scene"\+\(viewAll\?" gl-scene-library":" gl-scene-home"\)/);
  assert.doesNotMatch(dash,/!viewAll && \(selected\|\|selectedGog\)/);
  assert.match(dash,/homeSelection=gridShown\.find\(entry=>entry\.key===selectedGridKey\)/);
  assert.match(dash,/<HeroBackdrop key=\{selected\.id\} game=\{selected\}/);
  assert.match(dash,/<GogBrowseHero key=\{selectedGog\.id\}/);
  const newCss=css.slice(css.indexOf("/* v0.6.11-test.69"));
  assert.match(newCss,/\.gl-main > \.gl-scene\s*\{[^}]*pointer-events:none/);
  assert.match(newCss,/\.gl-scene-home \.gl-scene-shade\s*\{[^}]*linear-gradient\(0deg,#10151d/);
  assert.match(newCss,/\.gl-scene-library \.gl-scene-shade\s*\{[^}]*linear-gradient\(0deg,#10151d/);
  assert.match(newCss,/\.gl-main \.gl-feature\s*\{[^}]*background:transparent/);
});
test("GOG hero prefers native art then shared cached SGDB then cover and cancels stale fetch",()=>{
  const art=read("src/GogBrowseHero.tsx");
  assert.match(art,/const src=nativeHero\|\|remoteHero\|\|cover/);
  assert.match(art,/getGogSteamGridFallback\(accountId,game\)/);
  assert.match(art,/window\.setTimeout/);
  assert.match(art,/live=false;window\.clearTimeout\(timer\)/);
  assert.match(art,/setFailed\(previous=>\[\.\.\.previous,src\]\)/);
});
test("Updates fullscreen gets scoped custom surfaces, QAM and update verification stay intact",()=>{
  const settings=read("src/PluginSettingsPage.tsx");
  const updates=read("src/UpdatesPanel.tsx");
  const css=read("src/theme.ts");
  assert.match(settings,/<UpdatesPanel standalone\/>/);
  assert.match(updates,/if\(standalone\)return <section className="gl-update-panel"/);
  assert.match(updates,/return <PanelSection title="Game Library Updates">/);
  assert.match(updates,/release\.sha256/);
  assert.match(css,/\.gl-root \.gl-plugin-settings-tool-content \.gl-update-primary button:enabled/);
});
