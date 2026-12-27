// Измерение только после выбора пользователя. Сбор на статическом сайте отключён.
(() => {
  const params = new URLSearchParams(location.search);
  if (params.has("s") || params.has("legal") || window.top !== window) return;

  // При расширении кампании обновить вместе с таблицей ссылок.
  // Не принимаем произвольные UTM, поисковые фразы, рефереры или пути.
  const allowed = {
    utm_source: /^(vk|telegram|dzen|yandex|direct)$/,
    utm_medium: /^(social|paid_social|cpc|referral|organic)$/,
    utm_campaign: /^(launch_2027|pilot_2027)$/,
    utm_content: /^(v(0[1-9]|1\d|2[0-5])|c(0[1-9]|1\d|20)|search0[1-3]|profile)$/,
    utm_term: /^(teacher|tutor|excel)$/
  };
  function clean(values) {
    const result = {};
    for (const [key, valid] of Object.entries(allowed)) {
      if (typeof values?.[key] === "string" && valid.test(values[key])) result[key] = values[key];
    }
    return result;
  }

  // На GitHub Pages нет приёмника. Перед запуском на новом сервере проверить
  // доступность API, политику и согласия. Параметры адреса не могут включить сбор.
  const collector=false;
  const testing=location.hostname==="127.0.0.1" && typeof window.egeTestAdapter==="function";
  const enabled=collector || testing;
  const key="ege.funnel.v2", allowedEvents=new Set(["visit","demo_view","signup_start","signup_requested",
    "signup_complete","class_created","first_student","first_exam","analysis_view","report_view","pricing_interest","import_open"]);
  const ttl=30*60*1000;
  let active=null, panel, button, timer, sending, retry, ended=false;
  const choice=()=>document.cookie.match(/(?:^|; )ege_choice=v1_(yes|no|remove)(?:;|$)/)?.[1];
  function remember(v){
    document.cookie="ege_choice=v1_"+v+"; Max-Age=15552000; Path=/; SameSite=Strict"+(location.protocol==="https:"?"; Secure":"");
    return choice()===v;
  }
  function forget(){
    active=null;
    clearTimeout(timer);
    clearTimeout(retry);
    try{ sessionStorage.removeItem(key);sessionStorage.removeItem("ege.funnel.v1"); }catch{}
  }
  function persist(){
    clearTimeout(timer);
    timer=setTimeout(forget,ttl);
    try{sessionStorage.setItem(key,JSON.stringify(active));}catch{}
  }
  function start(){
    if(ended || choice()!=="yes") return;
    let previous;
    try{previous=JSON.parse(sessionStorage.getItem(key));}catch{}
    const incoming=clean(Object.fromEntries(params));
    if(!(previous?.last>Date.now()-ttl) || (incoming.utm_source &&
        JSON.stringify(incoming)!==JSON.stringify(previous.tags))) previous=null;
    active=previous || {visit:crypto.randomUUID().replaceAll("-",""),
      tags:incoming, seen:[], pending:[],last:Date.now()};
    active.tags=clean(active.tags);
    if(!Array.isArray(active.seen)||!Array.isArray(active.pending)){forget();return;}
    active.seen=active.seen.filter(n=>allowedEvents.has(n));
    active.pending=active.pending.filter(n=>allowedEvents.has(n));
    track("visit");
    if(location.hash==="#tarify" || params.has("buy")) track("pricing_interest");
    persist();
    flush();
  }
  const post=async(path,data={})=>{
    const res=await fetch("/measure/"+path,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(data),referrerPolicy:"no-referrer",keepalive:true});
    if(!res.ok) throw Object.assign(new Error("Локальная статистика недоступна"),{status:res.status});
    return res.json();
  };
  async function flush(){
    if(!collector || !active?.pending.length || choice()!=="yes" || ended) return;
    if(sending) return sending;
    const session=active, batch=session.pending.slice();
    sending=post("events",{visit:session.visit,tags:session.tags,events:batch})
      .then(()=>{
        if(session!==active) return;
        session.pending.splice(0,batch.length);
        persist();
      }).catch(e=>{
        if(session!==active) return;
        if(e.status===403){forget();remember("no");return;}
        if(e.status===400){forget();return;}
        retry=setTimeout(()=>{retry=null;flush();},5000);
      }).finally(()=>{
        sending=null;
        if(!retry && active?.pending.length) flush();
      });
    return sending;
  }
  function track(name){
    if(!enabled || !allowedEvents.has(name) || choice()!=="yes" || ended) return;
    if(!active || active.last<=Date.now()-ttl){forget();start();}
    if(!active || active.seen.includes(name)) return;
    active.seen.push(name);
    active.last=Date.now();
    if(collector) active.pending.push(name);
    persist();
    try{if(testing)window.egeTestAdapter({name,tags:{...active.tags}});}catch{}
    flush();
  }
  if(enabled) window.egeTrack=track;
  const channel=collector && window.BroadcastChannel?new BroadcastChannel("ege.choice"):null;
  if(channel) channel.onmessage=()=>{
    if(choice()!=="yes"){forget();}
    if(panel) panel.hidden=true;
  };
  if(enabled) window.egeEndVisit=()=>{
    ended=true;
    forget();
    if(choice()==="yes"){
      document.cookie="ege_choice=; Path=/; SameSite=Strict; Max-Age=0";
      if(collector) post("end").catch(()=>{});
    }
    channel?.postMessage("exit");
  };
  async function removeReceipt(){
    if(!collector){remember("no");return;}
    try{await post("revoke");if(choice()==="remove") remember("no");}catch{}
  }
  function setup(){
    document.addEventListener("click",e=>{
      const control=e.target.closest?.("[data-analytics-settings]");
      if(control){e.preventDefault();button=control;openPanel(true);return;}
      if(!enabled) return;
      const link=e.target.closest?.("a[href]");
      if(link?.origin===location.origin && (link.hash==="#tarify" || new URL(link.href).searchParams.has("buy")))
        track("pricing_interest");
    },true);
    if(!document.body) return;
    document.documentElement.classList.add("analytics-settings-ready");
    document.querySelectorAll("[data-analytics-settings]").forEach(b=>b.hidden=false);
    const host=document.createElement("div");
    if(location.pathname.endsWith("/app.html"))host.style.setProperty("--panel-gap","calc(68px + env(safe-area-inset-bottom))");
    document.body.append(host);
    const shadow=host.attachShadow({mode:"open"});
    shadow.innerHTML=`<style>
      *{box-sizing:border-box}section{font:15px/1.45 'Golos Text',Onest,sans-serif;position:fixed;bottom:var(--panel-gap,22px);left:22px;
      width:min(440px,calc(100vw - 44px));max-height:calc(100dvh - var(--panel-gap,22px) - 12px);overflow:auto;background:white;color:#0c1212;
      z-index:9998;padding:22px 24px;border-radius:26px;box-shadow:0 10px 52px #00363530;border:1px solid #d5e7e7}
      h2{font-size:20px;letter-spacing:-.4px;margin:0 28px 8px 0}p{margin:0 0 15px;color:#425355}
      a{color:#00605d}div{display:flex;gap:8px}button{font:inherit;font-weight:600;cursor:pointer;background:#e4fdfe;
      border:1px solid #91cfcd;min-height:44px;padding:8px 12px;border-radius:40px;color:#0c1212;flex:1}
      button:hover{background:#00fdff}button:focus-visible,a:focus-visible{outline:3px solid #057572}
      #dismiss{position:absolute;right:9px;top:8px;font-size:23px;background:none;border:0;width:44px}
      small{display:block;color:#833208} @media(max-width:540px){section{bottom:var(--panel-gap,8px);left:8px;width:calc(100vw - 16px);padding:17px;font-size:14px}h2{font-size:18px}button{padding:7px;font-size:13px}}
      </style><section hidden role="region" aria-labelledby="question">
      <button id="dismiss" aria-label="Закрыть без изменений">×</button>
      <h2 id="question">Можно собирать статистику?</h2>
      <p>Хотим узнать, откуда приходят учителя и удается ли им открыть первый разбор. Имена учеников и баллы в статистику не попадают. <a href="/app.html?legal=privacy" target="_blank" rel="noopener">Подробнее</a></p>
      <div><button id="agree">Разрешить аналитику</button><button id="refuse">Только необходимые</button></div><small role="status"></small></section>`;
    panel=shadow.querySelector("section");
    const q=s=>shadow.querySelector(s);
    function close(){
      panel.hidden=true;
      button?.focus();
      button=null;
    }
    function openPanel(focus){
      if(!enabled){
        panel.hidden=false;
        q("#agree").focus();
        return;
      }
      const on=choice()==="yes";
      q("h2").textContent=on?"Аналитика включена":"Можно собирать статистику?";
      q("#agree").textContent=on?"Оставить включенной":"Разрешить аналитику";
      q("#refuse").textContent=on?"Отключить и удалить данные":"Только необходимые";
      q("small").textContent=choice()==="remove"?"Сбор остановлен. Удалим записи при восстановлении связи.":"";
      panel.hidden=false;
      if(focus) q("#agree").focus();
    }
    q("#dismiss").onclick=close;
    document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!panel.hidden)close();});
    q("#refuse").onclick=async()=>{
      const remove=["yes","remove"].includes(choice());
      remember(remove?"remove":"no");
      forget();channel?.postMessage("off");
      if(remove) await removeReceipt();
      if(choice()==="remove"){openPanel(false);return;}
      close();
    };
    q("#agree").onclick=async()=>{
      if(choice()==="yes"){close();return;}
      q("#agree").disabled=q("#refuse").disabled=true;
      try{
        if(choice()==="remove") await removeReceipt();
        if(choice()==="remove") throw Error();
        if(collector) await post("allow",{version:1});
        if(!remember("yes")) throw Error();
        start();
        if(params.get("demo")==="1") track("demo_view");
        if(document.querySelector("body.on-auth .auth-tab[data-auth-mode=signup]") && document.querySelector("#auth-pw-bar")) track("signup_start");
        channel?.postMessage("on");
        close();
      }catch{q("small").textContent="Не удалось сохранить выбор. Можно продолжить без аналитики.";}
      finally{q("#agree").disabled=q("#refuse").disabled=false;}
    };
    if(!enabled){
      q("#question").textContent="Аналитика отключена";
      q("p").replaceChildren("Сайт не использует рекламные и аналитические cookie. Для входа, настроек и черновиков используется хранилище браузера. ");
      const link=document.createElement("a");
      link.href="/app.html?legal=privacy";
      link.textContent="Политика обработки данных";
      q("p").append(link);
      q("#refuse").remove();
      q("#agree").textContent="Понятно";
      q("#agree").onclick=close;
      return;
    }
    window.addEventListener("online",()=>choice()==="remove"?removeReceipt():flush());
    window.addEventListener("pageshow",()=>{if(choice()!=="yes")forget();});
    if(!choice())openPanel(false);
    if(choice()==="remove")removeReceipt();
  }
  if(enabled && choice()==="yes") start();
  else forget();
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",setup);
  else setup();
})();
