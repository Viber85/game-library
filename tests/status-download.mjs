import test from "node:test";
import assert from "node:assert/strict";
import {activeStatusDownload} from "../src/steamDownloadProgressCore.ts";
test("status download picks active local transfer and actual progress",()=>{
 const item={appid:123,active:true,downloaded_bytes:44,total_bytes:100};
 assert.deepEqual(activeStatusDownload([{remote_client_id:"5",item_data:[{...item,appid:456}]},{remote_client_id:"0",item_data:[item]}],null),{appId:123,phase:"downloading",percent:44});
 assert.equal(activeStatusDownload([{...item,paused:true}],null),null);
 assert.equal(activeStatusDownload([{...item,completed:true}],null),null);
 assert.equal(activeStatusDownload([{...item,active:false,queue_index:0}],null),null);
});
test("status download uses native overview and does not invent progress",()=>{
 assert.deepEqual(activeStatusDownload([], {update_appid:123,update_state:"Downloading"}),{appId:123,phase:"downloading",percent:null});
 assert.equal(activeStatusDownload([], {update_appid:123,update_state:"None"}),null);
});
