import {createContext,useContext,useEffect,useState} from "react";
import {callable} from "@decky/api";
import {Focusable,Navigation,type GamepadEvent} from "@decky/ui";
import {MdDownload} from "react-icons/md";
import {getActiveUserId} from "./steam";
import {nativeStore} from "./useSteamGameDownload";
import {activeSteamTransfers,type SteamStatusTransfer} from "./statusDownloadCore";
import type {GogOwnedGame} from "./GogArtwork";
import {armGogDetailsReturn} from "./gogDetailsReturn";

export const GogDownloadNavigation=createContext<((id:string)=>void)|null>(null);
type GogTransfer={id:string;status:"starting"|"downloading"|"paused";percent:number|null};
const activeGog=callable<[string],GogTransfer[]>("get_active_gog_downloads");
const library=callable<[string],{ok:boolean;games:GogOwnedGame[]}>("get_gog_library");
type Download={key:string;title:string;image:string;percent:number|null;phase:string;open:()=>void};
function DownloadTile({item,onButtonDown}:{item:Download;onButtonDown:(e:GamepadEvent)=>void}){
  const [failed,setFailed]=useState(false);
  useEffect(()=>setFailed(false),[item.image]);
  const label=item.title+" · "+item.phase+(item.percent===null?"":" "+Math.round(item.percent)+"%");
  return <Focusable className="gl-status-download" noFocusRing focusClassName="gl-focused"
    title={label} aria-label={label} onOKActionDescription="Open download"
    onActivate={item.open} onButtonDown={onButtonDown}>
    <span className="gl-status-download-art">{item.image&&!failed?
      <img src={item.image} alt="" onError={()=>setFailed(true)}/>:<MdDownload/>}</span>
    <span className={"gl-status-download-track"+(item.phase==="paused"?" is-paused":"")}
      role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100}
      aria-valuenow={item.percent??undefined}>
      <span style={{width:Math.max(0,Math.min(100,item.percent??0))+"%"}}/>
    </span>
  </Focusable>;
}
export function StatusDownloads({onButtonDown}:{onButtonDown:(e:GamepadEvent)=>void}){
  const openGog=useContext(GogDownloadNavigation);
  const [steam,setSteam]=useState<SteamStatusTransfer[]>([]);
  const [gog,setGog]=useState<GogTransfer[]>([]);
  const [art,setArt]=useState<GogOwnedGame[]>([]);
  const [account,setAccount]=useState(getActiveUserId);
  useEffect(()=>{
    const host=window as any,api=host.SteamClient?.Downloads;
    let alive=true,items:unknown,overview:unknown;
    const read=()=>{
      if(!alive)return;
      const store=nativeStore(host);
      const next=activeSteamTransfers(items??store?.AllTransfers??store?.m_DownloadItems,
        overview??store?.DownloadOverview??store?.m_DownloadOverview);
      setSteam(old=>JSON.stringify(old)===JSON.stringify(next)?old:next);
    };
    const subs:{unregister?:()=>void}[]=[];
    try{const sub=api?.RegisterForDownloadItems?.((a:unknown,b:unknown)=>{
      if(Array.isArray(b)||Array.isArray(a))items=Array.isArray(b)?b:a;read();
    });if(sub)subs.push(sub);}catch{}
    try{const sub=api?.RegisterForDownloadOverview?.((value:unknown)=>{overview=value;read();});
      if(sub)subs.push(sub);}catch{}
    read();const timer=window.setInterval(read,1000);
    return ()=>{alive=false;window.clearInterval(timer);for(const s of subs)try{s.unregister?.();}catch{}};
  },[]);
  useEffect(()=>{
    let alive=true,pending=false;
    const refresh=async()=>{
      const id=getActiveUserId();
      if(id!==account){setAccount(id);setGog([]);return;}
      if(pending||!id)return;
      pending=true;
      try{const next=await activeGog(id);if(alive&&getActiveUserId()===id&&Array.isArray(next))
        setGog(old=>JSON.stringify(old)===JSON.stringify(next)?old:next);
      }catch{if(alive)setGog([]);}finally{pending=false;}
    };
    void refresh();const timer=window.setInterval(refresh,1500);
    return ()=>{alive=false;window.clearInterval(timer);};
  },[account]);
  const gogIds=gog.map(x=>x.id).join(",");
  useEffect(()=>{
    let alive=true;setArt([]);
    if(account&&gogIds)void library(account).then(r=>{if(alive&&r.ok&&Array.isArray(r.games))setArt(r.games);}).catch(()=>{});
    return ()=>{alive=false;};
  },[account,gogIds]);
  const native=steam[0],other=gog.find(x=>x.status!=="paused")??gog[0];
  const downloads:Download[]=[];
  if(native){
    const overview=(window as any).appStore?.GetAppOverviewByAppID?.(native.id);
    downloads.push({key:"steam-"+native.id,title:overview?.display_name??"Steam download",
      image:"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/"+native.id+"/library_600x900.jpg",
      phase:native.phase,percent:native.percent,open:()=>Navigation.Navigate("/library/downloads")});
  }
  if(other){
    const game=art.find(g=>g.id===other.id);
    downloads.push({key:"gog-"+other.id,title:game?.title??"GOG download",
      image:game?.image||game?.imageFallback||"",phase:other.status,percent:other.percent,
      open:()=>{if(openGog)openGog(other.id);
        else if(armGogDetailsReturn("/library/home",other.id,0))Navigation.Navigate("/library/home");}});
  }
  return <>{downloads.map(item=><DownloadTile key={item.key} item={item} onButtonDown={onButtonDown}/>)}</>;
}
