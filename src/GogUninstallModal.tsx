import {useState} from "react";
import {Focusable,ModalRoot} from "@decky/ui";
import {MdDeleteOutline,MdWarningAmber} from "react-icons/md";
import {type UninstallPlan} from "./gogUninstallRequests";

const size=(bytes:number|null)=>bytes===null?"Unknown":bytes>=1024**3?(bytes/1024**3).toFixed(1)+" GB":Math.round(bytes/1024**2)+" MB";
export function GogUninstallModal({title,plan,onConfirm,closeModal}:{
  title:string;plan:UninstallPlan;onConfirm:()=>Promise<void>;closeModal?:()=>void;
}){
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const dismiss=()=>{if(!busy)closeModal?.();};
  const run=()=>{
    if(busy)return;
    setBusy(true);setError("");
    void onConfirm().then(()=>closeModal?.()).catch(e=>setError(e instanceof Error?e.message:"Cleanup incomplete."))
      .finally(()=>setBusy(false));
  };
  const categories=Array.from(new Set(plan.items.map(i=>i.category)));
  const bytes=plan.items.reduce((n,item)=>n+(item.bytes??0),0);
  return <ModalRoot onCancel={dismiss} className="gl-gog-install-modal">
    <div className="gl-gog-install-dialog gl-gog-uninstall">
      <h2>Uninstall {title}</h2>
      <p className="gl-gog-dialog-lead">The following verified local data will be permanently removed.</p>
      <div className="gl-gog-uninstall-list">
        {categories.map(category=><div key={category}>
          <strong>{category}</strong>
          {plan.items.filter(i=>i.category===category).map(i=><div className="gl-gog-uninstall-path" key={i.path}>
            <span>{i.path}</span><b>{size(i.bytes)}</b>
          </div>)}
        </div>)}
        {plan.shortcuts.length>0&&<div>
          <strong>Steam shortcuts &amp; Proton assignments · {plan.shortcuts.length}</strong>
          {plan.shortcuts.map(s=><div className="gl-gog-uninstall-path" key={s.app_id}>
            <span>{s.name||title} · AppID {s.app_id}{s.duplicate?" · Duplicate":""}</span>
          </div>)}
        </div>}
      </div>
      <div className="gl-gog-dialog-size"><span>Estimated data size</span>
        <strong>{plan.items.some(i=>i.bytes===null)?"At least ":""}{size(bytes)}</strong></div>
      <p className="gl-gog-uninstall-warning"><MdWarningAmber/> Local saves and game settings inside these folders will be deleted. No backup is created.</p>
      {error&&<div className="gl-gog-dialog-error" role="alert">{error}</div>}
      <div className="gl-gog-dialog-actions">
        <Focusable noFocusRing preferredFocus className="gl-gog-dialog-cancel" onActivate={dismiss}
          onOKActionDescription="Close uninstall dialog">{plan.started?"Close":"Cancel"}</Focusable>
        <Focusable noFocusRing className="gl-gog-dialog-confirm gl-gog-uninstall-confirm"
          onActivate={run} onOKActionDescription="Permanently uninstall game">
          <MdDeleteOutline/> {busy?"Cleaning…":error?"Retry cleanup":"Uninstall"}
        </Focusable>
      </div>
    </div>
  </ModalRoot>;
}
