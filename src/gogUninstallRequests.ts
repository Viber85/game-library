import {callable} from "@decky/api";

type Shortcut={app_id:number;exe:string;aliases?:string[];disk_verified?:boolean;duplicate?:boolean;name?:string};
type LiveProof={app_id:number;exe:string;options:string};
export type UninstallPlan={ok:boolean;reason?:string;token:string;started:boolean;
  items:{category:string;path:string;bytes:number|null}[];shortcuts:Shortcut[]};
type Result={ok:boolean;reason?:string;remaining?:string[]};
const prepare=callable<[string,string],UninstallPlan>("prepare_gog_uninstall");
const begin=callable<[string,string,string,LiveProof[]],UninstallPlan>("begin_gog_uninstall");
const execute=callable<[string,string,string],Result>("execute_gog_uninstall");

type Details={strShortcutExe?:string;strShortcutLaunchOptions?:string;strLaunchOptions?:string};
type SteamWindow=Window&{
  SteamUIStore?:{RunningApps?:Iterable<{appid?:number|string}>};
  SteamClient?:{Apps?:{
    RemoveShortcut?:(id:number)=>void;
    SpecifyCompatTool?:(id:number,tool:string)=>void;
    RegisterForAppDetails?:(id:number,cb:(details:Details)=>void)=>{unregister:()=>void};
  }};
  appStore?:{GetAppOverviewByAppID?:(id:number)=>unknown};
};
const sleep=(ms:number)=>new Promise<void>(resolve=>window.setTimeout(resolve,ms));
const unquote=(s:string)=>s.trim().replace(/^"|"$/g,"");
function liveDetails(id:number):Promise<Details>{
  const apps=(window as SteamWindow).SteamClient?.Apps;
  return new Promise((resolve,reject)=>{
    if(!apps?.RegisterForAppDetails){reject(Error("Steam shortcut details are unavailable."));return;}
    let reg:{unregister:()=>void}|undefined;
    const timer=window.setTimeout(()=>{reg?.unregister?.();reject(Error("Steam shortcut verification timed out."));},3000);
    try{
      reg=apps.RegisterForAppDetails(id,details=>{
        window.clearTimeout(timer);
        // Defer unregister in case Steam called back synchronously.
        Promise.resolve().then(()=>reg?.unregister?.());
        resolve(details);
      });
    }catch(error){window.clearTimeout(timer);reject(error);}
  });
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
    const overview=store.GetAppOverviewByAppID(s.app_id)||store.GetAppOverviewByAppID(s.app_id|0);
    if(!overview){
      if(plan.started)continue;
      throw Error("Steam shortcut could not be verified. Restart Steam and retry.");
    }
    // Try the canonical unsigned ID, then the signed ID used by some CEF stores.
    const details=await liveDetails(s.app_id).catch(()=>liveDetails(s.app_id|0));
    if(typeof details.strShortcutExe!=="string"||!unquote(details.strShortcutExe).startsWith("/"))
      throw Error("Steam shortcut executable unavailable (AppID "+s.app_id+"). No game files were deleted.");
    const exe=unquote(details.strShortcutExe);
    // Backend resolves this path against the verified install; on retry the
    // original file may be gone, so require one of its approved spellings.
    if(plan.started&&![s.exe,...(s.aliases||[])].includes(exe))
      throw Error("Steam shortcut executable changed. No game files were deleted.");
    const options=details.strShortcutLaunchOptions??details.strLaunchOptions;
    if(typeof options!=="string"||options.trim())
      throw Error("Steam launch options are custom or unavailable. Restore default launch options and retry.");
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
  const w=window as SteamWindow,apps=w.SteamClient?.Apps,store=w.appStore;
  for(const s of approved.shortcuts){
    if(!apps?.RemoveShortcut||!apps.SpecifyCompatTool||!store?.GetAppOverviewByAppID)throw Error("Steam shortcut removal unavailable.");
    const exists=()=>Boolean(store.GetAppOverviewByAppID!(s.app_id)||store.GetAppOverviewByAppID!(s.app_id|0));
    if(exists()){
      // Steam's native empty tool name clears the app's explicit Proton assignment.
      // Do this before removing the shortcut; no direct config.vdf writes.
      await Promise.resolve(apps.SpecifyCompatTool(s.app_id,""));
      await Promise.resolve(apps.RemoveShortcut(s.app_id));
    }
    for(let i=0;i<40&&exists();i++)await sleep(100);
    if(exists())throw Error("Steam did not confirm shortcut removal. Retry cleanup.");
  }
  assertSteamIdle(plan);
  const result=await execute(account,product,plan.token);
  if(!result.ok)throw Error([result.reason||"Cleanup incomplete.",...(result.remaining||[])].join("\n"));
}
