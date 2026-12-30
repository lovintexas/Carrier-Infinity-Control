"use strict";
const $=id=>document.getElementById(id);
let snapshot={systems:[]}, csrf="", editing="", busy=false, active="overview", loading=false;
const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;};
const append=(p,...children)=>{p.append(...children);return p;};
function notify(text,error=false){const m=$("message");m.hidden=!text;m.textContent=text;m.className="message"+(error?" error":"");}
async function request(path,body){
  const options=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":csrf},body:JSON.stringify(body)};
  const r=await fetch(path,options);
  if(r.status===401){location.replace("/");throw Error("Sign in again.");}
  const data=await r.json();
  if(!r.ok)throw Error(data.error||"Request failed");
  return data;
}
function page(name){active=name;document.querySelectorAll(".page").forEach(e=>e.hidden=e.id!==name);document.querySelectorAll("[data-page]").forEach(e=>e.classList.toggle("active",e.dataset.page===name));render();}
function value(s,n){return s.entities?.[n]?.value??null;}
function format(v,unit=""){if(v===null||v===undefined)return "Unavailable";if(typeof v==="boolean")return v?"Yes":"No";if(typeof v==="number")return Number(v.toFixed(2)).toLocaleString()+ (unit?" "+unit:"");if(typeof v==="object")return Object.entries(v).map(([k,a])=>k+": "+format(a)).join(", ");return String(v);}
function badge(s){return el("span",!s.config.enabled?"Disabled":s.bus?"Online":s.connected?"Bus unavailable":"Offline / connecting","badge "+(s.bus?"ok":"warn"));}
function metric(label,v,unit){return append(el("div",undefined,"metric"),el("small",label),el("strong",format(v,unit)));}
function button(label,fn,cls="secondary"){const b=el("button",label,cls);b.type="button";b.onclick=fn;return b;}
async function action(s,action,value,zone=1,confirm=false){
  if(busy)return;busy=true;notify("Sending command…");
  try{const r=await request("/api/command",{id:s.config.id,action,value,zone,confirm});notify(r.message||"Command sent. Verify reported state.");await refresh(true);}
  catch(e){notify(e.message,true);}finally{busy=false;}
}
function inputControl(label,input,b,container){append(container,append(el("div",undefined,"control"),el("label",label),input,b));}
function selectControl(container,s,label,n,act,z,options){
  const e=s.entities?.[n];if(!e||!s.bus)return;
  const select=el("select");const list=options||e.options||[];
  if(!list.length)return;
  select.append(...list.map(v=>{const op=el("option",v);op.value=v;return op;}));if(list.includes(e.value))select.value=e.value;
  inputControl(label,select,button("Apply",()=>action(s,act,select.value,z)),container);
}
function numberControl(container,s,label,min,max,step,initial,act,z){
  const i=el("input");i.type="number";i.min=min;i.max=max;i.step=step;i.value=initial??min;
  inputControl(label,i,button("Apply",()=>{if(i.reportValidity())action(s,act,Number(i.value),z);}),container);
}
function zone(s,z){
  const p="Zone "+z+" ",cl=value(s,p+"Climate")||{},a=el("section",undefined,"zone");
  append(a,el("h3",value(s,p+"Name")||"Zone "+z),append(el("div",undefined,"metrics"),
    metric("Room temperature",value(s,p+"Temperature")??cl.temperature,"°F"),metric("Humidity",value(s,p+"Humidity"),"%"),
    metric("Heat setpoint",cl.heat,"°F"),metric("Cool setpoint",cl.cool,"°F"),
    metric("Operating action",cl.action),metric("Fan",value(s,p+"Fan Mode")),metric("Hold",value(s,p+"Hold State")),
    metric("Hold minutes",value(s,p+"Hold Minutes"),"min")));
  if(s.bus&&s.entities[p+"Climate"]?.value){
    const c=el("div",undefined,"controls"),info=s.entities[p+"Climate"];
    numberControl(c,s,"Heat setpoint (°F)",Math.max(40,Math.ceil(info.min??40)),Math.min(99,Math.floor(info.max??99)),1,Math.round(cl.heat??70),"heat",z);
    numberControl(c,s,"Cool setpoint (°F)",Math.max(40,Math.ceil(info.min??40)),Math.min(99,Math.floor(info.max??99)),1,Math.round(cl.cool??76),"cool",z);
    selectControl(c,s,"Fan mode",p+"Fan Mode","fan",z);
    const hold=s.entities[p+"Hold Minutes"];if(hold)numberControl(c,s,"Timed hold (minutes)",0,hold.max,hold.step,120,"hold",z);
    const time=s.entities[p+"Hold Until"];if(time){const i=el("input");i.type="time";i.value=time.value||"19:00";inputControl("Hold until (local time)",i,button("Apply",()=>{if(i.value)action(s,"hold_until",i.value,z);}),c);}
    if(info.presets?.length){const select=el("select");select.append(...info.presets.map(v=>{const op=el("option",v);op.value=v;return op;}));if(info.presets.includes(cl.preset))select.value=cl.preset;inputControl("Comfort preset",select,button("Apply",()=>action(s,"preset",select.value,z)),c);}
    append(a,c);
    const row=el("div",undefined,"row");append(row,button("Resume schedule",()=>action(s,"schedule",null,z)),button("Hold indefinitely",()=>action(s,"permanent",null,z)));
    if(s.entities[p+"Away"])row.append(button(value(s,p+"Away")?"Cancel Away":"Away",()=>action(s,"away",!value(s,p+"Away"),z)));
    a.append(row);
  }
  return a;
}
function renderOverview(){
  const root=$("systems");root.replaceChildren();
  if(!snapshot.systems.length){root.append(append(el("div",undefined,"card"),el("h2","Add your first Carrier system"),el("p","Install firmware on a new ESP32 bridge or add an existing InfinitESP bridge.","muted"),button("Set up a system",()=>page("settings"),"primary")));return;}
  for(const s of snapshot.systems){
    const card=el("article",undefined,"card");
    append(card,append(el("div",undefined,"card-title"),el("h2",s.config.name),badge(s)),el("p",s.config.host+(s.last_update?" · Last received "+new Date(s.last_update*1000).toLocaleTimeString():""),"muted"),
      append(el("div",undefined,"metrics"),metric("System mode",value(s,"System Mode")),metric("Outdoor temperature",value(s,"Outdoor Temperature"),"°F"),metric("Bus status",s.connected?s.bus:null),metric("Wi-Fi signal",value(s,"WiFi Signal"),"dBm")));
    if(s.error&&!s.bus)card.append(el("p",s.error,"muted"));
    if(s.bus){const c=el("div",undefined,"controls");selectControl(c,s,"System mode","System Mode","mode",1);const v=s.entities["Vacation Hours"];if(v)numberControl(c,s,"Vacation duration (hours)",v.min,v.max,1,v.value,"vacation",1);
      selectControl(c,s,"Displayed zone","Displayed Zone","display_zone",1,(s.zones||[]).map(String));card.append(c);}
    for(const z of s.zones||[])card.append(zone(s,z));
    if(s.last_command)card.append(el("p","Last command: "+s.last_command.message,"muted"));
    root.append(card);
  }
}
function group(name){if(name.startsWith("Zone "))return "Zone and thermostat";if(name.startsWith("ODU ")||name.startsWith("Compressor")||name==="Outdoor Temperature")return "Outdoor unit";if(name.startsWith("IDU ")||["Airflow CFM","Blower RPM","Heat Source"].includes(name))return "Indoor unit";if(name.includes("Level"))return "Maintenance";if(name.includes("Fault"))return "Faults";return "Bridge and system";}
function reading(label,v,u){return append(el("div",undefined,"reading"),el("span",label),el("span",format(v,u),v===null||v===undefined?"missing":""));}
function renderDiagnostics(){
  const root=$("diagnostics");root.replaceChildren();const show=$("show-unavailable").checked;
  for(const s of snapshot.systems){
    const card=append(el("article",undefined,"card"),append(el("div",undefined,"card-title"),el("h2",s.config.name),badge(s)));
    const groups={};for(const [name,e] of Object.entries(s.entities||{})){if(e.kind==="Button"||(!show&&e.value==null))continue;(groups[group(name)]??=[]).push(e);}
    for(const [label,items] of Object.entries(groups)){const g=append(el("div",undefined,"reading-group"),el("h3",label));for(const e of items.sort((a,b)=>a.name.localeCompare(b.name)))g.append(reading(e.name,e.value,e.unit));card.append(g);}
    const counters=Object.entries(s.counters||{});if(counters.length){const g=append(el("div",undefined,"reading-group"),el("h3","Bus counters"),el("p","Since ESP32 boot · "+(s.report_time?new Date(s.report_time*1000).toLocaleTimeString():""),"muted"));const names={up:"Uptime (seconds)",rx:"Received frames",tx:"Transmitted frames",crc:"CRC errors",exp:"Expected replies",got:"Received replies",to:"Reply timeouts",ovf:"Overflows",rsync:"Resynchronizations",ack:"Acknowledgments",ing:"Ingress drops",hwm:"High water mark",prg:"PRG counter (raw)",pp:"PP counter (raw)"};for(const [k,v] of counters)g.append(reading(names[k]||k,v));card.append(g);}
    if(!Object.keys(groups).length)card.append(el("p","Waiting for bridge data.","muted"));
    const r=el("div",undefined,"row");
    if(s.connected&&s.entities?.Restart)r.append(button("Restart ESP32",()=>{if(window.confirm("Restart this ESP32 bridge? HVAC communication will be temporarily interrupted."))action(s,"restart_bridge",null,1,true);}));
    if(s.bus&&s.entities?.["Sync Thermostat Clock"])r.append(button("Sync thermostat clock",()=>{if(window.confirm("Synchronize the thermostat clock now?"))action(s,"sync_clock",null,1,true);}));
    card.append(r);root.append(card);
  }
}
function fill(c){editing=c?.id||"";$("edit-title").textContent=editing?"Edit system":"Add an InfinitESP bridge";$("name").value=c?.name||"";$("host").value=c?.host||"";$("port").value=c?.port??6053;$("sam-port").value=c?.sam_port??23;$("enabled").checked=c?.enabled??true;$("sam-enabled").checked=c?.sam_enabled??true;$("advanced").checked=c?.publish_advanced??true;$("encrypted").checked=c?.encrypted??false;$("key").value="";$("key-label").hidden=!$("encrypted").checked;}
function renderSettings(){const list=$("system-list");list.replaceChildren();for(const s of snapshot.systems){const c=s.config;list.append(append(el("div",undefined,"reading"),append(el("div"),el("strong",c.name),el("p",c.host,"muted")),append(el("div",undefined,"row"),badge(s),button("Edit",()=>fill(c)))));}if(!snapshot.systems.length)list.append(el("p","No systems configured.","muted"));$("restart").disabled=!snapshot.restart_supported;}
function render(){
  $("version").textContent=snapshot.version||"0.1.3";
  const n=snapshot.systems.filter(s=>s.bus).length;
  $("connection").textContent=n+" / "+snapshot.systems.length+" systems online";$("connection").className="badge "+(n?"ok":"warn");
  if(active==="overview")renderOverview();if(active==="equipment")renderDiagnostics();if(active==="settings")renderSettings();
}
async function refresh(force=false){
  if(loading||(!force&&(busy||document.activeElement?.closest("[data-live]"))))return;
  loading=true;try{snapshot=await request("/api/status");csrf=snapshot.csrf;render();}catch(e){notify(e.message,true);}finally{loading=false;}
}
document.querySelectorAll("[data-page]").forEach(b=>b.onclick=()=>page(b.dataset.page));
document.querySelectorAll(".refresh").forEach(b=>b.onclick=async()=>{try{await request("/api/refresh",{});await refresh(true);}catch(e){notify(e.message,true);}});
$("show-unavailable").onchange=renderDiagnostics;
$("add-system").onclick=()=>fill();$("cancel-edit").onclick=()=>fill();$("encrypted").onchange=()=>{$("key-label").hidden=!$("encrypted").checked;};
$("system-form").onsubmit=async e=>{e.preventDefault();if(busy)return;busy=true;try{await request("/api/save",{id:editing||undefined,name:$("name").value,host:$("host").value,port:Number($("port").value),sam_port:Number($("sam-port").value),enabled:$("enabled").checked,sam_enabled:$("sam-enabled").checked,publish_advanced:$("advanced").checked,encrypted:$("encrypted").checked,key:$("key").value});fill();notify("System saved. Discovery and node creation may take a minute.");await refresh(true);}catch(err){notify(err.message,true);}finally{busy=false;}};
$("password-form").onsubmit=async e=>{e.preventDefault();if($("new").value!==$("confirm").value){notify("Passwords do not match.",true);return;}try{await request("/api/password",{current:$("current").value,new:$("new").value});location.replace("/");}catch(err){notify(err.message,true);}};
$("logout").onclick=async()=>{try{await request("/api/logout",{});location.replace("/");}catch(e){notify(e.message,true);}};
$("restart").onclick=async()=>{if(!window.confirm("Restart this plugin?"))return;try{await request("/api/restart",{});notify("Plugin restart requested. Reconnect after it starts.");}catch(e){notify(e.message,true);}};
refresh(true);setInterval(()=>refresh(),5000);
