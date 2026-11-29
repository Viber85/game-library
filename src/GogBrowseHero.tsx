import {useEffect,useState} from "react";
import {getGogSteamGridFallback,type GogOwnedGame} from "./GogArtwork";
import {subscribeArtworkSettingsChanged} from "./steamGridArtwork";

/** One decorative hero for the focused GOG title, never one per grid tile.
 * Reuse the account-verified shared artwork cache; delay remote fallback
 * until focus settles to avoid requests during fast controller browsing. */
export function GogBrowseHero({game,accountId}:{game:GogOwnedGame;accountId:string}){
  const [failed,setFailed]=useState<string[]>([]);
  const [remote,setRemote]=useState<{hero:string|null;cover:string|null}|null>(null);
  const [revision,setRevision]=useState(0);
  const safe=(url:string|null|undefined):url is string=>
    typeof url==="string"&&url.startsWith("https://")&&!failed.includes(url);
  const nativeHero=safe(game.background)?game.background:null;
  const remoteHero=safe(remote?.hero)?remote.hero:null;
  const cover=[game.image,game.imageFallback,remote?.cover].find(safe);
  const src=nativeHero||remoteHero||cover;
  useEffect(()=>subscribeArtworkSettingsChanged(()=>{
    setFailed([]);setRemote(null);setRevision(n=>n+1);
  }),[game.id]);
  useEffect(()=>{
    if(nativeHero||remote||!accountId)return;
    let live=true;
    const timer=window.setTimeout(()=>{
      void getGogSteamGridFallback(accountId,game).then(reply=>{
        if(live)setRemote({hero:reply.hero,cover:reply.cover});
      }).catch(()=>{if(live)setRemote({hero:null,cover:null});});
    },180);
    return ()=>{live=false;window.clearTimeout(timer);};
  },[accountId,game.id,game.title,nativeHero,remote,revision]);
  if(!src)return null;
  return <img className={"gl-hero"+(!nativeHero&&!remoteHero?" gl-browse-cover-fallback":"")}
    src={src} alt="" key={src} onError={()=>setFailed(previous=>[...previous,src])}/>;
}
