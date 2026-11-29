import {callable} from "@decky/api";

type Shortcut={app_id:number;exe:string;aliases?:string[];disk_verified?:boolean;duplicate?:boolean;name?:string;stale_registry?:boolean};
type LiveProof={app_id:number;exe?:string;options?:string;disk_only?:boolean;stale_registry?:boolean};
export type UninstallPlan={ok:boolean;reason?:string;token:string;started:boolean;
  items:{category:string;path:string;bytes:number|null}[];shortcuts:Shortcut[]};
type Result={ok:boolean;reason?:string;remaining?:string[];pending_shortcuts?:number[]};
const prepare=callable<[string,string],UninstallPlan>("prepare_gog_uninstall");
const begin=callable<[string,string,string,LiveProof[]],UninstallPlan>("begin_gog_uninstall");
const execute=callable<[string,string,string],Result>("execute_gog_uninstall");

type Details={unAppID?:number;strShortcutExe?:string;strShortcutLaunchOptions?:string;strLaunchOptions?:string};
type SteamWindow=Window&{
  SteamUIStore?:{RunningApps?:Iterable<{appid?:number|string}>};
  SteamClient?:{Apps?:{
    RemoveShortcut?:(id:number)=>void;
    SpecifyCompatTool?:(id:number,tool:string)=>void;
    RegisterForAppDetails?:(id:number,cb:(details:Details)=>void)=>{unregister:()=>void};
  }};
  appStore?:{GetAppOverviewByAppID?:(id:number)=>unknown;m_mapApps?:{get?:(id:number)=>unknown}};
  appDetailsStore?:{GetAppDetails?:(id:number)=>Details|undefined};
};
const sleep=(ms:number)=>new Promise<void>(resolve=>window.setTimeout(resolve,ms));
const unquote=(s:string)=>s.trim().replace(/^"|"$/g,"");
function overviewExists(id:number):boolean{
  const store=(window as SteamWindow).appStore;
  if(!store?.GetAppOverviewByAppID)throw Error("Steam app store unavailable.");
  for(const candidate of [id,id|0]){
    const row=store.GetAppOverviewByAppID(candidate) as {appid?:number|string;unAppID?:number}|undefined;
    if(row){
      const actual=row.appid??row.unAppID;
      // An overview lookup can return a placeholder. A different explicit
      // AppID is not evidence of the requested shortcut.
      if(actual===undefined||(Number(actual)>>>0)===id)return true;
    }
    if(store.m_mapApps?.get?.(candidate))return true;
  }
  return false;
}
function usableDetails(data:Details|null|undefined,id:number):data is Details{
  return !!data&&(data.unAppID===undefined||(data.unAppID>>>0)===id)&&
    typeof data.strShortcutExe==="string"&&data.strShortcutExe.trim().length>0;
}
function cachedDetails(id:number):Details|null{
  const store=(window as SteamWindow).appDetailsStore;
  for(const candidate of [id,id|0]){
    try{
      const data=store?.GetAppDetails?.(candidate);
      if(usableDetails(data,id))return data;
    }catch{/* no cached record */}
  }
  return null;
}
function liveDetails(id:number):Promise<Details>{
  const apps=(window as SteamWindow).SteamClient?.Apps;
  return new Promise((resolve,reject)=>{
    if(!apps?.RegisterForAppDetails){reject(Error("Steam shortcut details are unavailable."));return;}
    let reg:{unregister:()=>void}|undefined;
    const timer=window.setTimeout(()=>{reg?.unregister?.();reject(Error("Steam shortcut verification timed out."));},1800);
    try{
      reg=apps.RegisterForAppDetails(id,details=>{
        if(!usableDetails(details,id>>>0))return;
        window.clearTimeout(timer);
        Promise.resolve().then(()=>reg?.unregister?.());
        resolve(details);
      });
    }catch(error){window.clearTimeout(timer);reject(error);}
  });
}
async function readDetails(id:number):Promise<Details|null>{
  // Prefer fresh data, but the same appDetailsStore used by Steam Properties
  // can contain a complete record even when the callback never fires.
  const cached=cachedDetails(id);
  try{return await liveDetails(id);}catch{}
  try{return await liveDetails(id|0);}catch{}
  return cachedDetails(id)??cached;
}
function assertSteamIdle(plan:UninstallPlan){
  if(!plan.shortcuts.length)return;
  const running=(window as SteamWindow).SteamUIStore?.RunningApps;
  if(!running||typeof running[Symbol.iterator]!=="function")
    throw Error("Steam running-game state unavailable. Reopen Game Mode and retry.");
  const ids=new Set(plan.shortcuts.map(s=>s.app_id));
  for(const row of running){
    const id=Number(row?.appid);
    if(Number.isInteger(id)&&ids.has(id>>>0))
      throw Error("This game is running or stopping. Exit it before uninstalling.");
  }
}
export async function prepareGogUninstall(account:string,product:string){
  const plan=await prepare(account,product);
  if(plan.ok)assertSteamIdle(plan);
  return plan;
}
async function verifyLive(plan:UninstallPlan):Promise<LiveProof[]>{
  const proofs:LiveProof[]=[];
  if(!plan.shortcuts.length)return proofs;
  const w=window as SteamWindow;
  const apps=w.SteamClient?.Apps,store=w.appStore;
  if(!apps?.RemoveShortcut||!apps.SpecifyCompatTool||!store?.GetAppOverviewByAppID)
    throw Error("Steam shortcut removal is unavailable. No game files were deleted.");
  for(const s of plan.shortcuts){
    if(!Number.isInteger(s.app_id)||s.app_id<0x80000000||s.app_id>0xffffffff)
      throw Error("Invalid registered shortcut ID.");
    const overview=overviewExists(s.app_id);
    const details=await readDetails(s.app_id);
    if(!details){
      // A verified VDF row is sufficient when native details are unavailable.
      // The backend revalidates exact account/EXE/options before approval and
      // waits for native removal to persist. A visible overview alone is not
      // a conflicting executable record.
      if(s.disk_verified){
        proofs.push({app_id:s.app_id,disk_only:true});
        continue;
      }
      if(!overview){
        if(plan.started)continue;
        proofs.push({app_id:s.app_id,stale_registry:true});
        continue;
      }
      throw Error("AppID "+s.app_id+": Steam shows a shortcut but has no readable details or matching disk record. Restart Steam, then retry.");
    }
    if(typeof details.strShortcutExe!=="string"||!unquote(details.strShortcutExe).startsWith("/"))
      throw Error("Steam shortcut executable unavailable (AppID "+s.app_id+"). No game files were deleted.");
    const exe=unquote(details.strShortcutExe);
    // Backend resolves this path against the verified install; on retry the
    // original file may be gone, so require one of its approved spellings.
    if(plan.started&&![s.exe,...(s.aliases||[])].includes(exe))
      throw Error("Steam shortcut executable changed. No game files were deleted.");
    const options=details.strShortcutLaunchOptions??details.strLaunchOptions;
    if(typeof options==="string"&&options.trim())
      throw Error("Custom launch options for AppID "+s.app_id+". Restore defaults and retry.");
    if(typeof options!=="string"){
      if(s.disk_verified&&[s.exe,...(s.aliases||[])].includes(exe)){
        proofs.push({app_id:s.app_id,disk_only:true});
        continue;
      }
      throw Error("Steam launch options unavailable for AppID "+s.app_id+".");
    }
    proofs.push({app_id:s.app_id,exe,options:options.trim()});
  }
  return proofs;
}
export async function uninstallGogGame(account:string,product:string,plan:UninstallPlan):Promise<void>{
  assertSteamIdle(plan);
  const proof=await verifyLive(plan);
  assertSteamIdle(plan);
  const approved=await begin(account,product,plan.token,proof);
  if(!approved.ok)throw Error(approved.reason||"Uninstall could not start.");
  plan.started=true;
  plan.shortcuts=approved.shortcuts;
  const w=window as SteamWindow,apps=w.SteamClient?.Apps,store=w.appStore;
  for(const s of approved.shortcuts){
    if(!apps?.RemoveShortcut||!apps.SpecifyCompatTool||!store?.GetAppOverviewByAppID)throw Error("Steam shortcut removal unavailable.");
    const exists=()=>overviewExists(s.app_id);
    if(s.stale_registry){
      if(exists())throw Error("Stale AppID "+s.app_id+" reappeared in Steam. Reopen Uninstall.");
      continue;
    }
    // Always send removal for verified IDs, including disk-only shortcuts.
    // Native calls use signed int32 on some Steam builds, unsigned on others.
    const remove=async(id:number)=>{
      await Promise.resolve(apps.SpecifyCompatTool!(id,""));
      await Promise.resolve(apps.RemoveShortcut!(id));
    };
    try{await remove(s.app_id);}catch{await remove(s.app_id|0);}
    for(let i=0;i<20&&exists();i++)await sleep(100);
    if(exists()){
      await remove(s.app_id|0);
      for(let i=0;i<20&&exists();i++)await sleep(100);
    }
    if(exists())throw Error("Steam did not confirm removal of AppID "+s.app_id+". Retry cleanup.");
  }
  assertSteamIdle(plan);
  // Steam can persist the VDF asynchronously; poll only the explicit pending
  // status, never retry an arbitrary destructive error.
  let result=await execute(account,product,plan.token);
  for(let i=0;i<8&&result.pending_shortcuts?.length;i++){
    await sleep(500);
    assertSteamIdle(plan);
    result=await execute(account,product,plan.token);
  }
  if(result.pending_shortcuts?.length){
    // A hidden shortcut might require the signed native ID.
    for(const id of result.pending_shortcuts){
      if(!approved.shortcuts.some(s=>s.app_id===id&&!s.stale_registry))throw Error("Unexpected or reappeared shortcut ID "+id+". Reopen Uninstall.");
      await Promise.resolve(apps!.SpecifyCompatTool!(id|0,""));
      await Promise.resolve(apps!.RemoveShortcut!(id|0));
    }
    for(let i=0;i<8&&result.pending_shortcuts?.length;i++){
      await sleep(500);
      assertSteamIdle(plan);
      if(approved.shortcuts.some(s=>overviewExists(s.app_id)))throw Error("Steam shortcut still present. Retry cleanup.");
      result=await execute(account,product,plan.token);
    }
  }
  if(!result.ok)throw Error([result.reason||"Cleanup incomplete.",...(result.remaining||[])].join("\n"));
}
