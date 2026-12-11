import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {activeSteamTransfers} from "../src/statusDownloadCore.ts";
test("status downloads: local real active items only, exclude remote/completed/queued",()=>{
 const items=[{remote_client_id:0,item_data:[{appid:12,active:true,downloaded_bytes:25,total_bytes:100},{appid:13,completed:true},{appid:14,queue_index:1}]},{remote_client_id:1,item_data:[{appid:99,active:true}]}];
 assert.deepEqual(activeSteamTransfers(items,null),[{id:12,phase:"downloading",percent:25}]);
});
test("status downloads: overview fallback, paused retained",()=>{
 assert.deepEqual(activeSteamTransfers([], {update_appid:12,update_state:"Downloading",paused:true,overall_percent_complete:50}),[{id:12,phase:"paused",percent:50}]);
});
test("status navigation routes and library cleanup",()=>{
 const read=p=>readFileSync(new URL("../"+p,import.meta.url),"utf8");
 assert.match(read("src/StatusDownloads.tsx"),/Navigation.Navigate\("\/library\/downloads"\)/);
 assert.match(read("src/StatusDownloads.tsx"),/get_active_gog_downloads/);
 assert.doesNotMatch(read("src/Dashboard.tsx"),/nativeLibraryRef/);
});

test("status controls share native directional handling",()=>{
 const s=readFileSync(new URL("../src/SystemStatusBar.tsx",import.meta.url),"utf8");
 assert.match(s,/vgp_ondirection/);
 assert.match(s,/focusNativeMenuControl\(target,button\)/);
 assert.match(s,/StatusDownloads onButtonDown=\{directionHandler\}/);
 assert.match(s,/DIR_DOWN\)\{onStatusButtonDown\(event\)/);
});
