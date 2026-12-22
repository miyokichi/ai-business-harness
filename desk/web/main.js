import {request, encodeFile, download} from "./api.js";
import {h, icon} from "./icons.js";
import {sidebar, caseList, newCase, casePage, topbar, jobBar, historyList, button, isMaterial} from "./views.js";
import {dialog, runForm, defaultPrompt, previewForm, humanForm, addForm, advanced, settings, helpForm, fileList} from "./forms.js";

const $ = id => document.getElementById(id);
const modal=$("modal");
const s={space:"home", cases:[], files:[], selected:null, tab:"overview", query:"", filter:"", mode:"agent"};
const post = (action, body={}) => request(action, {...body, space:s.space});
const current = () => ({id:s.selected.id,rev:s.selected.rev});
const session = key => "desk-"+s.space+"-"+key;
let formKind="", option="", queue=[], busy=false, timer, polling, version=0;
let priorPrompt="", imported=null, lastRequest=null;
function notify(message) {
  clearTimeout(timer);
  $("toast").textContent=message;
  $("toast").hidden=false;
  timer=setTimeout(() => $("toast").hidden=true, 4300);
}
function errorMessage(error) {
  const text=error instanceof Error ? error.message : String(error);
  const area=modal.open ? modal : $("create");
  if (!area) return notify(text);
  const field=area.querySelector(".error");
  field.textContent=text;
  field.hidden=false;
  field.scrollIntoView({block:"nearest"});
}
function isDirty() {
  const form=$("create");
  return form && (queue.length || ["title","request","caseKey","source","folder"].some(x=>form.elements.namedItem(x)?.value));
}
function canLeave() {
  return !isDirty() || window.confirm("入力中の依頼があります。保存せずに移動しますか？");
}
function show(kind, contents, arg="") {
  formKind=kind;
  option=arg;
  modal.classList.toggle("large-dialog",kind==="preview" || kind==="advanced");
  modal.innerHTML=contents;
  if (!modal.open) modal.showModal();
  modal.scrollTop=0;
  if (kind==="run") priorPrompt=$("prompt").value;
  modal.querySelector("textarea:not([disabled]),select:not([disabled])")?.focus({preventScroll:true});
}
function close() {
  if (!modal.open) return;
  if (formKind==="add") queue=[];
  modal.close();
  modal.innerHTML="";
  formKind=""; option="";
}
function openRun() {
  show("run",runForm(s));
  if (lastRequest && s.space==="home" && s.selected.id===lastRequest.id && s.selected.rev===lastRequest.rev) {
    $("through").value=lastRequest.through;
    $("prompt").value=lastRequest.prompt;
    priorPrompt=defaultPrompt(s.selected,lastRequest.through);
  }
}
modal.addEventListener("cancel", event=>{event.preventDefault(); if(!busy) close();});
function drawer(open=false) {
  if (!$("sidebar")) return;
  const wasOpen=$("app").classList.contains("drawer");
  $("app").classList.toggle("drawer",open);
  $("sidebar").inert = !open && matchMedia("(max-width: 780px)").matches;
  $("main").inert = open;
  const trigger = $("topbar").querySelector("[data-act=sidebar]");
  trigger?.setAttribute("aria-expanded",String(open));
  if (open) $("sidebar").querySelector("[data-act=sidebar]")?.focus();
  else if (wasOpen) trigger?.focus({preventScroll:true});
}
matchMedia("(max-width: 780px)").addEventListener("change",()=>drawer());
function renderJob() {
  const html=String(jobBar(s.job));
  const hadFocus=document.activeElement?.dataset?.act==="cancel";
  if (html!==$("job").innerHTML) {
    $("job").innerHTML=html;
    if (hadFocus) $("job").querySelector("button")?.focus({preventScroll:true});
  }
  const running=s.job?.state==="running";
  document.querySelectorAll('[data-act="run"],[data-act="add"],[data-act="replace"],[data-act="advanced"],[data-act="human"],#create [type="submit"]').forEach(el=>{el.disabled=running;});
}
function renderPage() {
  $("sidebar").innerHTML=sidebar(s);
  $("topbar").innerHTML=topbar(s);
  $("content").innerHTML=s.selected ? casePage(s) : newCase(s);
  document.title=(s.selected?.title || "新しい案件")+" | 業務ハーネス";
  drawer();
  renderJob();
  window.scrollTo(0,0);
  if (s.job?.state==="running") startPolling();
}
async function tabContent() {
  if (s.tab!=="history" || !s.selected) return;
  const check=version;
  const history=await post("history", current());
  if (check===version && s.tab==="history") $("panel").innerHTML=historyList(history);
}
async function load(id, tab="overview", space=s.space) {
  const check=++version;
  const data=await request("read",{id,space});
  if (check!==version) return;
  if (space!==s.space) {s.query=""; s.filter="";}
  Object.assign(s,data,{tab});
  s.mode=s.agent.enabled && sessionStorage.getItem(session("mode"))!=="guide" ? "agent" : "guide";
  sessionStorage.setItem(session("case"),s.selected?.id || "");
  queue=[];
  imported=null;
  renderPage();
  await tabContent();
}
function startPolling() {
  if (polling) return;
  polling=setTimeout(async function check() {
    const job=s.job;
    polling=null;
    if (job?.state!=="running") return;
    try {
      const next=await request("job",{key:job.key,space:"home"});
      if (s.job?.key!==job.key) return;
      s.job=next;
      renderJob();
      if (next.state==="running") return startPolling();
      if (s.space==="home" && s.selected) await load(s.selected.id,s.tab);
      if (next.state==="finished") lastRequest=null;
      const sameCase=s.space==="home" && s.selected?.id===next.case;
      if (["error","unchanged"].includes(next.state) && sameCase && !modal.open) {
        const failed=next.state==="error";
        show("failure",dialog(failed ? "処理を続けられませんでした" : "変更はありません",h`<p>${next.message}</p>
          <p>${failed ? "保存済みの案件と資料はそのままです。同じ案件から再開できます。" :
             "作業を進めたい場合は、資料と条件を確認し、記録してほしい内容を指定してください。"}</p>
          ${failed && h`<p class="hint">「実行方法」でガイドも選べます。ガイドは一部の書式のみ対応です。</p>`}`,
          "依頼を見直す"));
      } else notify(next.message || "作業を保存しました。");
    } catch(error) {
      notify(error.message);
      if (s.job?.state==="running") startPolling();
    }
  },850);
}

function updateCount() {
  $("count").textContent=$("request").value.length.toLocaleString("ja-JP")+" / 20,000";
}
function sourceChoice() {
  const saved=!!$("source")?.value;
  if (saved || !imported) $("saveOriginal").checked=false;
  $("sourceChoice").hidden=saved || !imported;
  $("request").disabled=saved;
  $("request").readOnly=$("saveOriginal").checked;
}
function drawQueue() {
  $("fileQueue").innerHTML=fileList(queue).join("");
  $("drop").hidden=Boolean(formKind==="add" && option && queue.length);
}
function enqueue(files) {
  const replace=formKind==="add" && option;
  if(replace && files.length!==1) throw new Error("差し替える資料を1つ選んでください。");
  const drafts=replace ? [] : [...queue];
  for (const file of files) {
    if (!isMaterial(file.name)) throw new Error("Markdown・CSV・YAML・Excel・PowerPoint を選んでください。");
    if (file.size===0 || file.size>4*1024*1024) throw new Error("各資料は空でない4 MB以内のものにしてください。");
    if (replace && replace.name.split(".").pop().toLowerCase()!==file.name.split(".").pop().toLowerCase())
      throw new Error("差し替え前と同じ形式の資料を選んでください。");
    if (drafts.some(x=>x.name.toLowerCase()===file.name.toLowerCase())) throw new Error("同名の資料を複数追加することはできません。");
    drafts.push({file,name:replace ? replace.name : file.name,replaces:replace ? replace.sha : undefined});
  }
  if (drafts.reduce((v,x)=>v+x.file.size,0)>16*1024*1024) throw new Error("共有資料の上限は16 MBです。");
  queue=drafts;
  document.querySelectorAll(".error").forEach(el=>el.hidden=true);
  drawQueue();
}
async function prepareFiles(folder, items=queue) {
  const prefix=folder?.trim().replace(/\/+$/,"");
  const files=[];
  for(const item of items) {
    const name=(prefix ? prefix+"/" : "")+item.name;
    if(!item.replaces && s.files.some(x=>x.name.toLowerCase()===name.toLowerCase()))
      throw new Error("同名の資料があります。共有済みの資料をそのまま使うか、「資料」から差し替えてください。");
    files.push(await encodeFile({...item,name}));
  }
  return files;
}
document.addEventListener("input", e=>{
  if (e.target.id==="search") {
    s.query=e.target.value;
    $("case-list").innerHTML=h`${caseList(s)}`;
  }
  if (e.target.id==="request") {
    imported=null;
    sourceChoice();
    updateCount();
  }
});
document.addEventListener("change", async e=>{
  const el=e.target;
  try {
    if(el.id==="filter") {s.filter=el.value; $("case-list").innerHTML=h`${caseList(s)}`;}
    if(el.id==="source" || el.id==="saveOriginal") sourceChoice();
    if(el.id==="uploadFiles") enqueue(el.files);
    if(el.id==="requestFile" && el.files[0]) {
      const f=el.files[0];
      if(!f.size || f.size>4*1024*1024) throw new Error("4 MB以内の空でない依頼書を選んでください。");
      let text;
      if (/\.txt$/i.test(f.name)) {
        try { text=new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer()); }
        catch {throw new Error("依頼ファイルをUTF-8で保存してください。");}
      } else {
        if (!isMaterial(f.name)) throw new Error("対応する形式の依頼書を選んでください。");
        const result=await post("import-request",await encodeFile({file:f,name:f.name}));
        if (el!==$("requestFile")) return;
        text=result.text;
      }
      if (!text.trim() || text.length>20000 || text.includes("\0")) throw new Error("依頼は1〜20,000文字で入力してください。");
      if ($("request").value && !confirm("現在の依頼文を置き換えますか？")) return;
      if ($("source")) $("source").value="";
      imported=isMaterial(f.name) ? f : null;
      $("saveOriginal").checked=false;
      sourceChoice();
      $("request").value=text.trim();updateCount();
    }
    if (formKind==="run" && el.name==="engine") {
      const ai=el.value==="agent";
      $("ai-options").hidden=!ai;
      $("guide-options").hidden=ai;
      $("dialog").querySelector("[type=submit]").textContent=ai ? "送信して実行" : "ガイドで実行";
    }
    if (el.id==="through") {
      const next=defaultPrompt(s.selected,el.value);
      if ($("prompt").value===priorPrompt) $("prompt").value=next;
      priorPrompt=next;
    }
    if (el.id==="operation") $("dialog").elements.json.value=JSON.stringify(s.selected.arguments[el.value],null,2);
  } catch (error) { errorMessage(error); }
  finally { if(el.type==="file") el.value=""; }
});
for (const name of ["dragover","dragleave","drop"]) document.addEventListener(name,e=>{
  if(!e.dataTransfer.types.includes("Files")) return;
  e.preventDefault();
  const zone=e.target.closest("#drop");
  if (!zone || busy) return;
  zone.classList.toggle("drag",name==="dragover");
  if(name==="drop") {
    try {enqueue(e.dataTransfer.files);} catch(error){errorMessage(error);}
  }
});

async function act(name, value, line) {
  const w=s.selected;
  if(name==="sidebar") return drawer(!$("app").classList.contains("drawer"));
  if(name==="clear") {s.query=s.filter=""; $("sidebar").innerHTML=sidebar(s);return;}
  if(name==="new") {if(w) await load(""); else {drawer(); $("request").focus();}return;}
  if(name==="open" && canLeave()) return load(value);
  if(name==="sample" && canLeave()) return load(null,"overview","sample");
  if(name==="home" && canLeave()) return load(sessionStorage.getItem("desk-home-case")||null,"overview","home");
  if(name==="refresh") return load(w?.id,s.tab);
  if(name==="settings") return show(name,settings(s));
  if(name==="help") return show(name,helpForm());
  if(name==="exit" && canLeave()) return show(name,dialog("アプリを終了",h`<p>自分の案件は保存されます。サンプルは消去されます。</p>`,"終了する"));
  if(name==="tab") {
    s.tab=value;
    $("content").innerHTML=casePage(s);
    renderJob();
    $("content").querySelector('[aria-current="page"]')?.focus({preventScroll:true});
    await tabContent();
    return;
  }
  if(name==="close") {close(); return;}
  if(name==="choose-files") { $("uploadFiles").click();return; }
  if(name==="import") {$("requestFile").click();return;}
  if(name==="remove") {queue.splice(Number(value),1);drawQueue();return;}
  if(name==="add" || name==="replace") {
    const file=name==="replace" && s.files.find(f=>f.name===value);
    queue=[];show("add",addForm(file),file);return;
  }
  if(name==="preview") {
    const file=s.files.find(f=>f.name===value);
    if(!file) throw new Error("元の資料は更新または移動されています。");
    const data=await post("preview",{name:file.name,sha:file.sha,line:line ? Number(line) : undefined});
    show(name,previewForm(file,data));
    modal.querySelector(".cited")?.scrollIntoView({block:"center",inline:"nearest"});
    return;
  }
  if(name==="download") {
    const {markdown}=await post("report",current());
    download(w.id+"-第"+w.edition+"版.md",markdown);return;
  }
  if(name==="run") return openRun();
  if(name==="cancel") {
    s.job=await request("cancel",{key:s.job.key});renderJob();return;
  }
  if(name==="human") {
    const pending=$("dialog")?.elements.note?.value;
    show(name,humanForm(w,value),value);
    if (pending && ["answer","hypothesis"].includes(value)) $("dialog").elements.note.value=pending;
    return;
  }
  if(name==="advanced") return show(name,advanced(w));
  if(name==="retry") return load(null);
}
async function submit(form) {
  const data = new FormData(form);
  const text = name=>String(data.get(name)||"").trim();
  if(form===$("create")) {
    const original=imported && $("saveOriginal").checked;
    const items=original ? [{file:imported,name:imported.name}, ...queue] : queue;
    const files=await prepareFiles(text("folder"),items);
    const source=original ? files[0].name : text("source") || undefined;
    const payload={id:text("caseKey"),title:text("title"),request:source ? "" : text("request"),files,source};
    const {id}=await post("create",payload);
    await load(id);
    notify("案件を作成しました。");return;
  }
  const w=s.selected;
  if(formKind==="failure") return openRun();
  if(formKind==="exit") {
    await request("exit",{confirm:true});
    sessionStorage.removeItem("desk-session");
    close();$("app").innerHTML=h`<div class="closed"><h1>終了しました</h1><p>このタブを閉じてください。</p></div>`;return;
  }
  if(formKind==="settings" || formKind==="run") {
    const engine=text("engine");
    s.mode=engine;
    sessionStorage.setItem(session("mode"),engine);
    $("topbar").innerHTML=topbar(s);
    if (formKind==="settings") {
      close();if(w) {$("content").innerHTML=casePage(s);renderJob();await tabContent();}
      return;
    }
    const body={...current(),through:text("through")};
    if(engine==="agent") {
      s.job=await post("run",{...body,confirmed:true,prompt:text("prompt")});
      lastRequest={...body,prompt:text("prompt")};
      close();renderJob();startPolling();return;
    }
    const {stop}=await post("guide",body);
    close();await load(w.id);
    const messages = {retry_limit:"内蔵の規則では処理しきれません。資料と条件を確認してください。",
      unchanged:"ガイドで進められる作業はありません。成果表を確認できます。",waiting:"追加の資料または人の確認が必要です。"};
    return notify(messages[stop] || "ガイドの処理を保存しました。");
  }
  if(formKind==="add") {
    if(!queue.length) throw new Error("資料を選んでください。");
    const replacing=!!option;
    await post("add",{...current(),files:await prepareFiles(text("folder"))});
    close();await load(w.id);
    return notify(replacing ? "資料を差し替えました。再調査で反映できます。" : "資料を追加しました。");
  }
  if(formKind==="human") {
    const action=option;
    const args={note:text("note")};
    for(const key of ["to","target","kind","interpretation","falsify"]) if(text(key)) args[key]=text(key);
    if(["accept","return"].includes(action)) args.artifact=w.edition;
    await post("human",{...current(),action,args,refs:data.getAll("refs")});
    close();await load(w.id);
    return notify(action==="accept" ? "第"+w.edition+"版を受領しました。" : "判断を記録しました。");
  }
  if(formKind==="advanced") {
    let args;
    try {args=JSON.parse(text("json"));}catch {throw new Error("JSONの書式を確認してください。");}
    await post("proposal",{...current(),args,action:text("action"),question:text("question"),reason:text("reason"),refs:data.getAll("refs")});
    close();await load(w.id);notify("提案を保存しました。");
  }
}

async function once(task, el) {
  if(busy) return;
  busy=true;
  if(el) el.setAttribute("aria-busy","true");
  try { await task(); } catch(error) {errorMessage(error);}
  finally {busy=false;el?.removeAttribute("aria-busy");}
}
document.addEventListener("submit",e=>{
  e.preventDefault();
  if(e.target.id==="dialog" && !e.target.querySelector("[type=submit]")) return;
  once(()=>submit(e.target),e.submitter);
});
document.addEventListener("click",e=>{
  const el=e.target.closest("[data-act]");
  if (!el || el.disabled) return;
  once(()=>act(el.dataset.act,el.dataset.value,el.dataset.line),el);
});
document.addEventListener("keydown",e=>{
  if (e.key==="Escape" && !modal.open) drawer();
  if(e.key==="Enter" && (e.metaKey || e.ctrlKey) && !e.isComposing && e.target.form===$("create") && $("create")) {
    e.preventDefault();
    e.target.form.requestSubmit();
  }
});
window.addEventListener("beforeunload",e=>{if(isDirty()){e.preventDefault();e.returnValue="";}});

async function boot() {
  try {
    const remembered=sessionStorage.getItem(session("case"));
    try {await load(remembered||null);} catch(error) {
      if(!remembered) throw error;
      await load(null);
    }
  } catch(error) {
    $("content").innerHTML=h`<div class="closed"><h1>作業先を開けませんでした</h1><p>${error.message}</p>
    ${button("retry","再読み込み","reload")}</div>`;
  }
}
boot();
