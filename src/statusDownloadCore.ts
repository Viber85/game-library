import {readSteamDownloadItems,readSteamDownloadOverview,type GameTransfer} from "./steamDownloadProgressCore.ts";
export type SteamStatusTransfer=GameTransfer&{id:number};
export function activeSteamTransfers(items:unknown,overview:unknown):SteamStatusTransfer[]{
  const rows=Array.isArray(items)?items:[];
  const local=rows.some(x=>Array.isArray(x?.item_data))?
    rows.filter(x=>String(x?.remote_client_id??"0")==="0").flatMap(x=>x.item_data??[]):rows;
  const ids=new Set<number>(local.map(x=>Number(x?.appid)));
  const o=overview as {update_appid?:number}|null;
  if(o?.update_appid)ids.add(Number(o.update_appid));
  const result:SteamStatusTransfer[]=[];
  for(const id of ids){
    if(!Number.isInteger(id)||id<=0||id>=0x80000000)continue;
    const queue=readSteamDownloadItems(items,id);
    const current=readSteamDownloadOverview(overview,id);
    const transfer=current?{...current,percent:current.percent??queue?.percent??null}:queue;
    if(transfer&&transfer.phase!=="queued")result.push({id,...transfer});
  }
  return result.sort((a,b)=>Number(a.phase==="paused")-Number(b.phase==="paused")||a.id-b.id);
}
