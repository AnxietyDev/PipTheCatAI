"use strict";

const $ = id => document.getElementById(id);
const colors = {energy:"#6fc6a1", hunger:"#e7b46d", thirst:"#79b7e5", mood:"#b4a0e5"};
let snapshot = null;
let currentView = "overview";
let connected = false;
let retry = 500;
let memories = [];
let selectedMemory = null;
let memoryRequest = 0;
let requestedEpisodes = null;
let memoryOffset = 0;
const MEMORY_PAGE_SIZE = 50;
const viewerLink = new URLSearchParams(location.hash.slice(1));
const viewerToken = viewerLink.get("token");
const ownerToken = !viewerLink.has("api") && ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname)
  ? viewerLink.get("owner") : null;
let apiOrigin = location.origin;
let accessDenied = false;
let linkError = null;
try {
  const suppliedApi = viewerLink.get("api");
  if (suppliedApi) {
    const url = new URL(suppliedApi);
    if (url.protocol !== "https:" || url.username || url.password || url.search || url.hash || url.pathname !== "/" || !viewerToken)
      throw new Error("Open the complete viewer link provided by Pip's owner.");
    apiOrigin = url.origin;
  } else if (location.hostname.endsWith(".github.io")) {
    throw new Error("Open the complete viewer link provided by Pip's owner.");
  }
} catch {
  linkError = "Open the complete viewer link provided by Pip's owner.";
}

function denyAccess(message) {
  accessDenied = true;
  $("global-error").hidden = false;
  $("global-error").textContent = message;
  setConnection("Access link required", "offline");
}

async function apiFetch(path) {
  const headers = viewerToken ? {"Authorization": "Bearer " + viewerToken} : {};
  const response = await fetch(apiOrigin + path, {headers, cache:"no-store", credentials:"omit"});
  if (response.status === 401) {
    denyAccess("This viewer link is missing, invalid or expired. Ask Pip's owner for a new link.");
  }
  return response;
}

let historySamples = [];
let historyRequest = 0;
let developerBusy = false;
const ownerButtons = [$("pause-simulation"), $("save-simulation"), $("offer-lesson"), $("developer-speed")];
$("developer-panel").hidden = !ownerToken;

function updateDeveloper(data) {
  if (!ownerToken || !data.runtime) return;
  const runtime = data.runtime;
  $("pause-simulation").textContent = runtime.paused ? "Resume" : "Pause";
  const speed = $("developer-speed");
  if (!Array.from(speed.options).some(option => Number(option.value) === runtime.multiplier)) {
    speed.add(new Option(runtime.multiplier + "x", runtime.multiplier));
  }
  if (!developerBusy) speed.value = runtime.multiplier;
  for (const button of ownerButtons) button.disabled = developerBusy || data.status !== "running";
  $("checkpoint-status").textContent = runtime.last_checkpoint === null
    ? "Waiting for checkpoint" : "Last saved " + worldTime(runtime.last_checkpoint);
}

async function developerCommand(endpoint, command) {
  if (!ownerToken || developerBusy) return;
  developerBusy = true;
  for (const button of ownerButtons) button.disabled = true;
  try {
    const headers = {"Content-Type":"application/json", "X-Pip-Owner":ownerToken};
    if (viewerToken) headers.Authorization = "Bearer " + viewerToken;
    const response = await fetch("/api/developer/" + endpoint, {
      method:"POST", headers, body:JSON.stringify(command), credentials:"omit"
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Invalid command");
    $("developer-feedback").textContent = endpoint === "lessons"
      ? "Demonstration offered in " + result.location + ". Pip can choose whether to observe." : "Request accepted.";
  } catch (error) {
    $("developer-feedback").textContent = error.message;
  } finally {
    developerBusy = false;
    if (snapshot) updateDeveloper(snapshot);
  }
}

$("pause-simulation").addEventListener("click", () => developerCommand("controls", {paused:!snapshot.runtime.paused}));
$("save-simulation").addEventListener("click", () => developerCommand("controls", {checkpoint:true}));
$("developer-speed").addEventListener("change", () => developerCommand("controls", {multiplier:Number($("developer-speed").value)}));
$("offer-lesson").addEventListener("click", () => developerCommand("lessons", {activity:$("lesson-activity").value}));

function chartHistory(data) {
  const days = Number($("history-range").value);
  if (!days) return data.history;
  const cutoff = data.clock.total_seconds - days * 86400;
  const samples = new Map();
  for (const sample of [...historySamples, ...data.history]) {
    if (sample.world_seconds >= cutoff && sample.world_seconds <= data.clock.total_seconds) samples.set(sample.world_seconds, sample);
  }
  return Array.from(samples.values()).sort((a,b) => a.world_seconds-b.world_seconds);
}

async function loadHistory() {
  const request = ++historyRequest;
  const days = Number($("history-range").value);
  if (!days) return;
  try {
    const response = await apiFetch("/api/history?days=" + days);
    if (!response.ok) throw new Error("Saved history unavailable");
    const samples = await response.json();
    if (request !== historyRequest) return;
    historySamples = samples;
    $("history-feedback").textContent = samples.length ? "Saved and recent samples" : "No saved samples in this range yet";
    if (snapshot && currentView === "overview") drawChart(chartHistory(snapshot));
  } catch (error) {
    if (request === historyRequest) $("history-feedback").textContent = error.message;
  }
}

$("history-range").addEventListener("change", () => {
  historySamples = [];
  $("history-feedback").textContent = "";
  if (snapshot) drawChart(chartHistory(snapshot));
  loadHistory();
});
setInterval(() => { if (snapshot && currentView === "overview" && !accessDenied) loadHistory(); }, 15000);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}
function human(value) {
  if (!value) return "—";
  const text = String(value).replace(/[_:]/g, " ");
  return text[0].toUpperCase() + text.slice(1);
}
function number(value, digits = 1) {
  return Number.isFinite(value) ? value.toFixed(digits) : "—";
}
function signed(value, digits = 3) {
  return Number.isFinite(value) ? (value > 0 ? "+" : "") + value.toFixed(digits) : "—";
}
function worldTime(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  const total = Math.floor(seconds);
  const hour = String(Math.floor(total / 3600) % 24).padStart(2, "0");
  const minute = String(Math.floor(total / 60) % 60).padStart(2, "0");
  return "Day " + (Math.floor(total / 86400) + 1) + " · " + hour + ":" + minute;
}
function empty(text) { return el("p", "empty", text); }
function valenceClass(value) {
  return value > .001 ? "valence-positive" : value < -.001 ? "valence-negative" : "valence-neutral";
}
function track(value, color) {
  const bar = el("div", "track");
  const fill = el("i");
  fill.style.width = Math.max(0, Math.min(100, value || 0)) + "%";
  fill.style.setProperty("--bar-color", color);
  bar.append(fill);
  return bar;
}
function barRow(label, value, percent, color, display) {
  const row = el("div", "bar-row");
  const name = el("span", "label", label);
  name.title = label;
  row.append(name, track(percent,color), el("span","value",display ?? number(value)));
  return row;
}
function miniStat(label,value) {
  const item=el("div","mini-stat");
  item.append(el("span","",label),el("strong","",value ?? "—"));
  return item;
}
function keyValues(container,pairs) {
  container.replaceChildren();
  for (const [label,value] of pairs) container.append(el("dt","",label),el("dd","",value));
}

function showView(view) {
  currentView=view;
  for (const section of document.querySelectorAll(".view")) section.hidden=section.id!==view;
  for (const button of document.querySelectorAll(".nav-button")) {
    const active=button.dataset.view===view;
    button.classList.toggle("active",active);
    button.setAttribute("aria-selected",String(active));
  }
  if (snapshot && view==="overview") renderOverview(snapshot);
  if (snapshot && view==="cognition") renderCognition(snapshot);
  if (view==="memories") loadMemories();
}
for (const button of document.querySelectorAll("[data-view]")) {
  button.addEventListener("click",()=>showView(button.dataset.view));
}
function setConnection(status,type="") {
  $("connection-status").textContent=status;
  $("connection-dot").className=type;
}
function receive(data) {
  if (data.type!=="snapshot") {
    if (data.status==="error") {
      $("global-error").hidden=false;
      $("global-error").textContent=data.error || "The simulation could not start.";
      setConnection("Simulation error","offline");
    } else setConnection(human(data.status));
    return;
  }
  if (snapshot && data.sequence < snapshot.sequence) return;
  snapshot=data;
  updateDeveloper(data);
  setConnection(data.status==="running" ? (connected?"Live":"HTTP snapshot") : human(data.status),data.status==="running"?"live":"offline");
  const warnings=[data.error,data.memory.error,data.learning.error,data.telemetry_error].filter(Boolean);
  $("global-error").hidden=warnings.length===0;
  $("global-error").textContent=warnings.join(" · ");
  $("world-clock").textContent=data.clock.season+" · Day "+data.clock.day+" · "+data.clock.time;
  $("time-speed").textContent=data.clock.multiplier+"×";
  $("sidebar-name").textContent=data.creature.name;
  $("sidebar-species").textContent=data.creature.species;
  $("sidebar-age").textContent="Age "+data.creature.age_days+(data.creature.age_days===1?" day":" days");
  const locations=$("filter-location");
  if (locations.options.length===1) {
    for (const room of Object.keys(data.world.rooms)) locations.add(new Option(room,room));
  }
  if(currentView==="overview") renderOverview(data);
  if(currentView==="cognition") renderCognition(data);
  if(currentView==="memories" && memoryOffset===0 && data.memory.stats && data.memory.stats.episodes!==requestedEpisodes) loadMemories();
}
async function getSnapshot() {
  try {
    const response=await apiFetch("/api/state");
    if(response.ok) receive(await response.json());
  } catch { setConnection("Disconnected","offline"); }
}
function connect() {
  if(accessDenied || linkError) return;
  const url=new URL("/ws",apiOrigin);
  url.protocol=url.protocol==="https:"?"wss:":"ws:";
  const socket=new WebSocket(url);
  socket.onopen=()=>{
    if(accessDenied){socket.close();return;}
    if(viewerToken) socket.send(JSON.stringify({token:viewerToken}));
    connected=true;retry=500;snapshot=null;setConnection("Connected","live");
  };
  socket.onmessage=event=>{
    try { receive(JSON.parse(event.data)); }
    catch(error) { console.error("Invalid dashboard update",error); }
  };
  socket.onclose=event=>{
    connected=false;
    if(event.code===4401){denyAccess("This viewer link is missing, invalid or expired. Ask Pip's owner for a new link.");return;}
    if(accessDenied)return;
    setConnection("Reconnecting","offline");
    getSnapshot();
    setTimeout(connect,retry);
    retry=Math.min(retry*2,8000);
  };
  socket.onerror=()=>socket.close();
}

function renderOverview(data) {
  const creature=data.creature;
  $("current-subtitle").textContent=creature.name+" is in the "+creature.location.toLowerCase()+" · "+creature.age_days+(creature.age_days===1?" simulated day old":" simulated days old");
  $("activity-status").textContent=creature.activity;
  if (data.runtime?.paused) $("activity-status").textContent = "Paused";
  $("need-cards").replaceChildren();
  const metrics=[
    ["Energy",data.needs.energy,"energy",creature.sleeping?"Resting":data.needs.energy>=65?"Rested":data.needs.energy>=40?"Energy declining":"Tired"],
    ["Hunger",data.needs.hunger,"hunger",data.needs.hunger>=60?"Needs food":data.needs.hunger>=30?"Growing hunger":"Satisfied"],
    ["Thirst",data.needs.thirst,"thirst",data.needs.thirst>=60?"Needs water":data.needs.thirst>=30?"Growing thirst":"Hydrated"],
    ["Mood",data.emotions.mood,"mood",data.mood_description]
  ];
  for(const [label,value,key,description] of metrics) {
    const card=el("article","metric");
    const valueNode=el("div","metric-value",number(value));
    valueNode.append(el("span","","%"));
    card.append(el("div","metric-label",label),valueNode,track(value,colors[key]),el("div","metric-sub",description));
    $("need-cards").append(card);
  }
  const behaviour=data.behaviour;
  $("goal-pill").textContent=human(behaviour.goal);
  $("goal-details").replaceChildren();
  for(const [label,value] of [
    ["Location",creature.location],["Destination",behaviour.target || "—"],
    ["Step remaining",behaviour.remaining_seconds>0?Math.round(behaviour.remaining_seconds)+" sim s":"—"]
  ]) {
    const field=el("div");
    field.append(el("small","",label),el("strong","",value));
    $("goal-details").append(field);
  }
  $("plan-list").replaceChildren();
  if(behaviour.plan.length) {
    for(const action of behaviour.plan) $("plan-list").append(el("li","",action.description));
  } else $("plan-list").append(el("li","",creature.sleeping?"Resting":"Choosing next goal"));
  $("goal-scores").replaceChildren();
  const highest=Math.max(1,...behaviour.scores.map(option=>option.score));
  for(const option of behaviour.scores) {
    $("goal-scores").append(barRow(human(option.name)+" · "+option.target,option.score,option.score/highest*100,
      option.name===behaviour.goal?"#efb17d":"#7896a4",number(option.score)));
  }
  if(!behaviour.scores.length) $("goal-scores").append(empty("Pip is asleep."));

  const intelligence=data.intelligence;
  $("reflection-status").textContent=intelligence.status || "Waiting";
  $("reflection-count").textContent=intelligence.completed_reflections+" reflections";
  const last=intelligence.reflections.at(-1);
  $("latest-reflection").textContent=last?.thought || "No reflection recorded yet.";
  $("reflection-context").textContent=last?worldTime(last.context_world_seconds)+" · "+last.memory_ids.length+" referenced memories":"";
  const intention=intelligence.intention,suggestion=intelligence.suggestion,outcome=intelligence.intention_history.at(-1);
  keyValues($("intention-details"),[
    ["Follow-up intention",intention?human(intention.name)+" in "+intention.target:"—"],
    ["Suggested interest",suggestion?human(suggestion.name)+" in "+suggestion.target:"—"],
    ["Last intention",outcome?human(outcome.name)+" · "+human(outcome.outcome):"—"]
  ]);
  $("location-pill").textContent=creature.location;
  $("room-grid").replaceChildren();
  for(const room of Object.keys(data.world.rooms)) {
    const card=el("div","room"+(room===creature.location?" current":""));
    const top=el("div","room-top");
    top.append(el("span","",room),el("small","",(data.world.visits[room]||0)+" visits"));
    const resources=el("div","room-resources");
    for(const [resource,place] of Object.entries(data.world.resources))
      if(place===room) resources.append(el("span","chip",human(resource)));
    card.append(top,resources); $("room-grid").append(card);
  }
  $("activity-list").replaceChildren();
  for(const item of data.activity_log) {
    const row=el("div","activity-item"),body=el("div","",item.activity);
    body.append(el("small","",item.location));
    row.append(el("time","",worldTime(item.world_seconds)),body);
    $("activity-list").append(row);
  }
  if(!data.activity_log.length) $("activity-list").append(empty("Waiting for activity."));
  const stats=data.memory.stats;
  $("memory-overview").replaceChildren(
    miniStat("Episodes",stats?.episodes),miniStat("Semantic facts",stats?.facts),
    miniStat("Emotional associations",stats?.associations),miniStat("Experiences processed",data.learning.processed_episodes));
  drawChart(chartHistory(data));
}

function drawChart(history) {
  const canvas=$("trend-chart"),bounds=canvas.getBoundingClientRect();
  if(!bounds.width||!bounds.height) return;
  $("sample-count").textContent=history.length+" samples";
  $("chart-empty").hidden=history.length>=2;
  const ratio=window.devicePixelRatio||1;
  canvas.width=bounds.width*ratio; canvas.height=bounds.height*ratio;
  const ctx=canvas.getContext("2d");
  ctx.scale(ratio,ratio);
  const left=34,right=bounds.width-12,top=12,bottom=bounds.height-26;
  ctx.font="11px Segoe UI, sans-serif";ctx.textBaseline="middle";
  ctx.fillStyle="#a3b0b8";ctx.strokeStyle="#303b43";ctx.lineWidth=1;
  for(let val=0;val<=100;val+=25) {
    const y=bottom-val/100*(bottom-top);
    ctx.fillText(String(val),2,y);ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();
  }
  if(history.length<2) return;
  const first=history[0].world_seconds,last=history.at(-1).world_seconds,span=Math.max(last-first,1);
  for(const [key,color] of Object.entries(colors)) {
    ctx.strokeStyle=color;ctx.lineWidth=2;ctx.lineJoin="round";ctx.lineCap="round";ctx.beginPath();
    history.forEach((sample,index)=>{
      const x=left+(sample.world_seconds-first)/span*(right-left);
      const y=bottom-Math.min(100,Math.max(0,sample[key]))/100*(bottom-top);
      if(index===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);
    });
    ctx.stroke();
  }
  ctx.fillStyle="#a3b0b8";ctx.textBaseline="top";ctx.textAlign="left";
  ctx.fillText(worldTime(first),left,bottom+8);ctx.textAlign="right";ctx.fillText(worldTime(last),right,bottom+8);
}
new ResizeObserver(()=>{if(snapshot&&currentView==="overview")drawChart(chartHistory(snapshot));}).observe($("trend-chart"));

function renderCognition(data) {
  $("emotion-mood").textContent=data.mood_description+" · mood "+number(data.emotions.mood)+"%";
  $("emotions-list").replaceChildren();
  for(const [name,value] of Object.entries(data.emotions)) {
    if(name==="mood") continue;
    const color=["stress","fear","boredom","frustration","loneliness"].includes(name)?"#ed8a86":"#79b7e5";
    $("emotions-list").append(barRow(human(name),value,value,color,number(value)+"%"));
  }
  $("personality-list").replaceChildren();
  for(const [name,value] of Object.entries(data.personality))
    $("personality-list").append(barRow(human(name),value,value*100,"#b4a0e5",number(value*100)+"%"));
  $("skills-list").replaceChildren();
  for(const [name,skill] of Object.entries(data.learning.skills)) {
    const item=el("div","skill-item"),top=el("div","skill-top");
    top.append(el("strong","",human(name)),el("span","green",number(skill.proficiency*100)+"%"));
    item.append(top,track(skill.proficiency*100,colors.energy),
      el("small","",skill.successes+"/"+skill.attempts+" successful attempts · "+skill.demonstrations+" demonstrations"));
    if(skill.last_performance!=null)item.append(el("small","","Latest performance "+number(skill.last_performance*100,0)+"% · difficulty "+number(skill.last_difficulty*100,0)+"%"));
    $("skills-list").append(item);
  }
  if(!Object.keys(data.learning.skills).length)$("skills-list").append(empty("No skill evidence recorded yet."));
  $("preferences-list").replaceChildren();
  for(const [name,preference] of Object.entries(data.learning.preferences)) {
    const item=el("div","preference-item"),top=el("div","skill-top");
    top.append(el("strong","",human(name)),el("span",valenceClass(preference.value),signed(preference.value,2)));
    const scale=el("div","preference-track"),fill=el("i");
    fill.style.left=(preference.value<0?50+preference.value*50:50)+"%";
    fill.style.width=Math.abs(preference.value)*50+"%";
    fill.style.background=preference.value<0?"#ed8a86":"#6fc6a1";
    scale.append(fill);
    const practice=data.learning.practice[name];
    item.append(top,scale,el("small","",preference.observations+" observations · "+Math.round((practice?.simulated_seconds||0)/60)+" sim min practice"));
    $("preferences-list").append(item);
  }
  if(!Object.keys(data.learning.preferences).length)$("preferences-list").append(empty("Preferences have not developed yet."));
  $("offers-list").replaceChildren();
  for(const offer of data.learning.offers) {
    const item=el("div","simple-item",human(offer.activity));
    item.append(el("small","",offer.location));$("offers-list").append(item);
  }
  if(!data.learning.offers.length)$("offers-list").append(empty("No demonstrations currently offered."));
  $("reflections-list").replaceChildren();
  for(const reflection of [...data.intelligence.reflections].reverse()) {
    const item=el("div","simple-item",reflection.thought);
    item.append(el("small","",worldTime(reflection.context_world_seconds)+" · "+reflection.memory_ids.length+" referenced memories"));
    $("reflections-list").append(item);
  }
  if(!data.intelligence.reflections.length)$("reflections-list").append(empty("No reflections recorded yet."));
}

function table(container,headers,rows) {
  container.replaceChildren();
  if(!rows.length){container.append(empty("No records yet."));return;}
  const node=el("table"),head=el("thead"),header=el("tr"),body=el("tbody");
  for(const text of headers)header.append(el("th","",text));
  head.append(header);
  for(const values of rows) {
    const row=el("tr");
    for(const value of values)row.append(el("td","",value));
    body.append(row);
  }
  node.append(head,body);container.append(node);
}
async function loadMemories() {
  if (linkError || accessDenied) {
    $("memory-load-status").textContent="A valid viewer link is required.";
    return;
  }
  const request=++memoryRequest;
  requestedEpisodes=snapshot?.memory.stats?.episodes ?? null;
  $("memory-load-status").textContent="Loading memories…";
  const params=new URLSearchParams({limit:String(MEMORY_PAGE_SIZE),offset:String(memoryOffset)});
  for(const [key,id] of [["action","filter-action"],["location","filter-location"],["outcome","filter-outcome"]])
    if($(id).value)params.set(key,$(id).value);
  if($("filter-sort").value==="important")params.set("important","true");
  try {
    const response=await apiFetch("/api/memory?"+params);
    if(!response.ok)throw new Error("Memory database is unavailable");
    const data=await response.json();
    if(request!==memoryRequest)return;
    memories=data.episodes;
    $("memory-load-status").textContent=memories.length
      ?"Showing "+(data.offset+1)+"–"+(data.offset+memories.length)+" · "+data.stats.episodes+" stored total"
      :"No memories on this page";
    $("previous-page").disabled=memoryOffset===0;
    $("next-page").disabled=!data.has_more;
    $("page-status").textContent="Page "+(Math.floor(memoryOffset/MEMORY_PAGE_SIZE)+1);
    $("memory-counts").replaceChildren(miniStat("Episodes",data.stats.episodes),
      miniStat("Semantic facts",data.stats.facts),miniStat("Emotional associations",data.stats.associations));
    if(!memories.some(event=>event.event_id===selectedMemory))selectedMemory=memories[0]?.event_id || null;
    renderEpisodes();
    renderMemoryDetail(memories.find(event=>event.event_id===selectedMemory));
    table($("facts-list"),["Subject","Fact","Value","Evidence"],data.facts.map(fact=>[
      human(fact.subject),human(fact.predicate),fact.value,fact.observations]));
    table($("associations-list"),["Activity","Location","Change","Evidence"],data.associations.map(item=>[
      human(item.action),item.location,signed(item.mean_valence),item.observations]));
  } catch(error) {
    if(request===memoryRequest)$("memory-load-status").textContent=error.message;
  }
}
function renderEpisodes() {
  $("episodes-list").replaceChildren();
  for(const event of memories) {
    const button=el("button","episode"+(event.event_id===selectedMemory?" selected":""));
    button.type="button";
    const head=el("div","episode-head");
    head.append(el("span","",event.summary),el("span",valenceClass(event.valence),signed(event.valence)));
    button.append(head,el("small","",worldTime(event.world_seconds)+" · "+human(event.outcome)+" · "+number(event.importance*100,0)+"% importance"));
    button.addEventListener("click",()=>{
      selectedMemory=event.event_id;renderEpisodes();renderMemoryDetail(event);
    });
    $("episodes-list").append(button);
  }
  if(!memories.length)$("episodes-list").append(empty("No experiences match these filters."));
}
function detailTable(parent,label,before,after) {
  parent.append(el("h4","",label));
  const wrapper=el("div","table-wrap");
  table(wrapper,["Measure","Before","After","Change"],Object.entries(before||{}).map(([name,value])=>[
    human(name),number(value),number(after?.[name]),signed(after?.[name]-value,1)]));
  wrapper.querySelector("table")?.classList.add("detail-table");
  parent.append(wrapper);
}
function renderMemoryDetail(event) {
  const container=$("memory-detail");
  container.replaceChildren();
  if(!event){container.append(empty("Select a memory when one is available."));return;}
  container.append(el("h3","",event.summary));
  const metadata=el("dl","key-values");
  keyValues(metadata,[
    ["Time",worldTime(event.world_seconds)],["Location",event.location],["Goal",human(event.goal)],
    ["Outcome",human(event.outcome)],["Importance",number(event.importance*100,0)+"%"],
    ["Net emotional change",signed(event.valence)],["Immediate action effect",event.effect_valence==null?"—":signed(event.effect_valence)]
  ]);
  container.append(metadata);
  detailTable(container,"Biological state",event.needs_before,event.needs_after);
  detailTable(container,"Emotional state",event.emotions_before,event.emotions_after);
  if(event.skill_evidence){
    const e=event.skill_evidence;
    container.append(el("h4","","Skill evidence"),el("p","",human(e.skill)+" · "+human(e.source)+" · performance "+number(e.performance*100,0)+"% · difficulty "+number(e.difficulty*100,0)+"%"));
  }
  if(event.observations?.length){
    container.append(el("h4","","Observed facts"));
    for(const fact of event.observations)container.append(el("p","simple-item",human(fact.subject)+" · "+human(fact.predicate)+" · "+fact.value));
  }
}
$("memory-filters").addEventListener("change",()=>{memoryOffset=0;loadMemories();});
$("memory-filters").addEventListener("submit",event=>{event.preventDefault();memoryOffset=0;loadMemories();});
$("refresh-memories").addEventListener("click",loadMemories);
$("previous-page").addEventListener("click",()=>{memoryOffset=Math.max(0,memoryOffset-MEMORY_PAGE_SIZE);loadMemories();});
$("next-page").addEventListener("click",()=>{memoryOffset+=MEMORY_PAGE_SIZE;loadMemories();});
if(linkError) denyAccess(linkError);
else {getSnapshot();connect();}
