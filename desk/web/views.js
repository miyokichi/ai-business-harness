import {h, icon, illustration} from "./icons.js";

const statuses = {
  PLAN: ["未着手", "slate", 1], COLLECT: ["資料調査", "blue", 2], FIT: ["照合中", "blue", 2],
  WAIT: ["資料待ち", "orange", 2], permission: ["許可待ち", "orange", 2],
  PREPARE: ["照合済み", "blue", 3], EXECUTE: ["計算準備済み", "blue", 3],
  VERIFY: ["検証待ち", "blue", 3], REVIEW: ["受領待ち", "orange", 4], DONE: ["受領済み", "green", 5],
  changed: ["再確認が必要", "orange", 2],
};
const label = code => (statuses[code] || [code])[0];
const badge = status => h`<span class="badge ${statuses[status]?.[1] || "slate"}">${label(status)}</span>`;
export const types = {model:"業務モデル", criterion:"判断条件", alternative:"別案", counterexample:"反例",
  condition:"成立条件", causal:"因果仮説"};
export const actions = {start:"案件を作成", plan:"仮説を作成", search:"資料を調査", fit:"根拠と照合",
  prepare:"検査項目を決定", execute:"計算を実行", verify:"検証を実施", answer:"回答を記録",
  hypothesis:"仮説を追加", allow:"試算を許可", reject:"試算を拒否", accept:"成果表を受領",
  return:"差し戻し", revise:"仮説を更新", relate:"関連業務を調査", diagnose:"原因候補を記録",
  reassess:"訂正後の再評価", business_state:"状況を確認", business_report:"成果表を確認",
  business_start:"案件を作成", derive:"検証案件を作成", feedback:"検証結果を反映"};
const actors = {ai:"AI", human:"担当者", guide:"ガイド", replay:"再生", system:"システム", program:"外部プログラム"};
export function dateTime(raw) {
  if (!raw) return "";
  const time = new Date(raw.replace(" ", "T") + "Z");
  return time.toLocaleString("ja-JP", {month:"numeric", day:"numeric", hour:"2-digit", minute:"2-digit"});
}
export const sizeText = size => size < 1024 ? `${size} B` : size < 1048576 ?
  `${Math.ceil(size / 1024)} KB` : `${(size / 1048576).toFixed(1)} MB`;
export const materialTypes = ".csv,.md,.yaml,.yml,.xlsx,.xls,.pptx,.ppt";
export const isMaterial = name => materialTypes.split(",").some(ext=>name.toLowerCase().endsWith(ext));
export const fileIcon = name => /\.(csv|xlsx?)$/i.test(name)
  ? h`<span class="fileicon green">${icon("csv")}</span>` : h`<span class="fileicon blue">${icon("file")}</span>`;
export function button(action, text, glyph="", cls="secondary", value="") {
  return h`<button class="btn ${cls}" type="button" data-act="${action}" data-value="${value}">${glyph && icon(glyph)}${text}</button>`;
}
export function round(action, title, glyph, value="") {
  return h`<button type="button" data-act="${action}" data-value="${value}" class="round" aria-label="${title}" title="${title}">${icon(glyph, 19)}</button>`;
}
export function sidebar(s) {
  const sample = s.space === "sample";
  return h`<div class="brand"><img src="/mark.svg" width="34" height="34" alt="">業務ハーネス
    <button type="button" class="round mobile" data-act="sidebar" aria-label="一覧を閉じる">${icon("close")}</button></div>
    <div class="side-tools">
      ${button("new","新しい案件","plus","primary wide")}
      <label class="search">${icon("search")}<input id="search" type="search" placeholder="案件を検索" aria-label="案件を検索" value="${s.query}"></label>
    </div>
    <div class="side-label">案件一覧 <span>${s.cases.length}</span>
      <label class="filter" title="表示する案件">
        <select aria-label="表示する案件" id="filter">
        ${[["","すべて"],["open","進行中"],["review","要確認"],["done","受領済み"]].map(([key, text]) =>
          h`<option value="${key}" ${s.filter === key ? "selected" : ""}>${text}</option>`)}
        </select>${icon("down",14)}
      </label>
    </div>
    <nav id="case-list" aria-label="案件を選択">${caseList(s)}</nav>
    <div class="side-foot">
      ${sample ? button("home","自分の案件に戻る","back","secondary wide")
        : button("sample","サンプルを試す","sample","ghost wide")}
      ${button("help","使い方","book","ghost wide")}
      <div class="divider"></div>
      <button class="local" data-act="settings">
        <span class="agenticon">${icon(sample ? "sample" : "layers",21)}</span>
        <span><strong>${sample ? "サンプル" : "作業スペース"}</strong><small>${sample ? "終了時に消去" : "この端末に保存"}</small></span>
        ${icon("settings")}
      </button>
    </div>`;
}
export function caseList(s) {
  const cases = s.cases.filter(c => (!s.filter || (s.filter === "open" && c.status !== "DONE") ||
    (s.filter === "review" && ["permission","REVIEW","changed"].includes(c.status)) ||
    (s.filter === "done" && c.status === "DONE")) &&
    (c.title + " " + c.id).toLowerCase().includes(s.query.trim().toLowerCase()));
  if (!cases.length) return h`<div class="empty-list">${icon(s.cases.length ? "search" : "tray",26)}
    <p>${s.cases.length ? "該当する案件がありません" : "まだ案件がありません"}</p>
    ${s.cases.length ? button("clear","絞り込みを解除","","plain") : h`<small>作成した案件がここに並びます</small>`}</div>`;
  return cases.map(c => h`<button type="button" data-act="open" data-value="${c.id}" title="${c.title}"
      class="case-row ${s.selected?.id === c.id ? "current" : ""}" aria-current="${s.selected?.id === c.id ? "page" : "false"}">
      <strong>${c.title}</strong><span class="case-info">${badge(c.status)}<small>${c.id}</small></span>
    </button>`);
}
export const engineName = s => s.mode === "agent" ? "Little Agent" : "ガイド";
export function topbar(s) {
  return h`<button class="round mobile" data-act="sidebar" aria-label="案件一覧を開く">${icon("menu",21)}</button>
    <div class="crumb">${icon("folder")}<span>${s.space === "sample" ? "サンプル" : "案件"}</span>${icon("right",14)}
    <strong>${s.selected?.id || "新規作成"}</strong></div>
    <div class="tools">
    ${s.space === "sample" ? button("home","自分の案件に戻る","back","ghost compact") : ""}
    ${s.selected && round("refresh","最新の状態に更新","reload")}
    <button class="mode" data-act="settings" title="実行方法を選ぶ">${icon(s.mode === "agent" ? "star" : "layers")}
    ${engineName(s)}${icon("down",15)}</button>
    <span class="v-rule"></span>${round("exit","アプリを終了","power")}</div>`;
}
export function uploader() {
  return h`<div class="dropzone" id="drop">
    <input hidden type="file" multiple id="uploadFiles" accept="${materialTypes}">
    <button type="button" class="drop-target" data-act="choose-files">
      <span class="drop-glyph">${icon("cloud",26)}</span>
      <span>資料をドロップ、または <strong>ファイルを選択</strong><small>Markdown・CSV・YAML・Excel・PowerPoint　各4 MBまで</small></span>
    </button></div>
    <div id="fileQueue"></div>
    <p class="hint scope-hint">${icon("info",15)}資料はこの作業スペースの全案件で共有されます。</p>`;
}
export function newCase(s) {
  const sources = s.files.filter(x => isMaterial(x.name));
  return h`<div class="new-page">
    <div class="welcome">
      <div><h1>新しい案件</h1><p>調べたいことを書いて、案件を始めましょう。</p></div>
      ${illustration}
    </div>
    <form id="create" autocomplete="off">
      <div class="field">
        <label for="title">案件名 <small>任意</small></label>
        <input class="input" id="title" name="title" maxlength="100" placeholder="例）読出し経路の抵抗配分">
      </div>
      <div class="field">
        <div class="field-top"><label for="request">依頼内容 <small class="required">必須</small></label>
          <input id="requestFile" type="file" hidden accept="${materialTypes},.txt">
          ${button("import","ファイルから入力","file","plain compact")}
        </div>
        <div class="text-box">
          <textarea id="request" name="request" rows="5" maxlength="20000" required
            placeholder="例）工程変更後の読出し経路 P7 の抵抗が、現行の配分に収まるか確認してください。"></textarea>
          <small id="count">0 / 20,000</small>
        </div>
        <label class="source-choice" id="sourceChoice" hidden>
          <input type="checkbox" id="saveOriginal">
          <span>依頼書を原本として共有資料にも保存する
            <small>規定や配分票を含む場合に選びます。原本は全案件で共有されます。</small></span>
        </label>
      </div>
      <div class="field">
        <label>参考資料 <small>任意</small></label>
        ${uploader()}
      </div>
      <details class="extra">
        <summary>${icon("right",15)}詳細設定</summary>
        <div class="fields">
          <label>案件ID<input class="input" name="caseKey" placeholder="自動で発行" maxlength="80"></label>
          <label>資料の保存先<input class="input" name="folder" placeholder="共有資料の直下（例　試験記録/4月）"></label>
          ${sources.length ? h`<label>受信済みの依頼文<select class="input" id="source" name="source"><option value="">直接入力</option>
            ${sources.map(f => h`<option>${f.name}</option>`)}</select></label>` : ""}
        </div></details>
      <p class="error" role="alert" hidden></p>
      <footer class="create-actions">
        ${s.space === "sample" ? h`<small class="caution">練習用です。終了後は残りません。</small>` :
           h`<span>${icon("pin",16)}作成時にAIへ送信されません</span>`}
        <button type="submit" class="btn primary large">案件を作成 ${icon("next",19)}</button>
      </footer>
    </form></div>`;
}

const summaryText = {
  PLAN:["仮説を立てましょう","依頼をもとに、何を確かめるか、どんな結果なら仮説を見直すかを整理します。"],
  COLLECT:["資料を調べましょう","測定記録や規定をもとに仮説を見直し、対象や条件を照合します。"],
  FIT:["調査した資料を照合しましょう","測定の範囲・条件・単位と照らし合わせ、根拠を確かめます。"],
  PREPARE:["計算と検証に進めます","必要な資料を照合しました。検査項目を決め、計算と独立した検算を行います。"],
  EXECUTE:["計算を始められます","選んだ根拠と検査計画で、計算と検算を行います。"],
  VERIFY:["計算を検証しましょう","独立検算が完了するまで、結果は未確定です。"],
  REVIEW:["成果表の確認をお願いします","根拠と留保事項を確認してから、この版を受領するか差し戻してください。"],
  DONE:["成果表を受領しました","資料の訂正や新しい情報がある場合は、ここから再開できます。"],
  permission:["試算を許可しますか？","現行規定が未入手です。参考規定での比較だけを許可できます。"],
  WAIT:["確認したいことがあります","不足している資料を追加するか、わかっていることを補足してください。"],
  changed:["根拠の再確認が必要です","以前の判定は保留中です。資料や関連案件の変更を確認して、調査を再開してください。"],
};
export const tabs = {overview:"概要", evidence:"仮説と根拠", materials:"資料", report:"成果表", history:"履歴"};
export const runLabel = s => s.mode === "agent" ? "AIに依頼" : "ガイドで進める";
const runButton = (s, cls="primary") => button("run",runLabel(s),s.mode === "agent" ? "star" : "bolt",cls);
const addButton = () => button("add","資料を追加","plus");
const humanButton = (code, text, cls="secondary") => button("human",text,"",cls,code);
export function jobBar(job) {
  if (!job || job.state !== "running") return "";
  const action = job.events.at(-1);
  return h`<div class="job"><span class="spinner"></span>
    <span><b>${job.case} を実行中</b>
      ${job.cancelling ? "現在の処理が終わり次第、停止します" :
        (action ? action.ok ? (actions[action.action] || "処理を完了") + "しました" : "提案を見直しています" : "応答を待っています…")}</span>
      ${!job.cancelling && button("cancel","停止","","secondary compact")}</div>`;
}
function steps(w) {
  const at = statuses[w.status]?.[2] || 1;
  return h`<ol class="progress" aria-label="進捗">
    ${["依頼", "仮説", "資料調査", "計算・検証", "確認"].map((x,i) =>
      h`<li class="${i<at ? "passed" : i===at ? "active" : ""}" aria-current="${i===at ? "step" : "false"}">
        <span>${i<at ? icon("check",13) : i+1}</span>${x}</li>`)}</ol>`;
}
export function casePage(s) {
  const w = s.selected;
  return h`<div class="case-page">
    <div class="case-title">
      <div><div class="subline">${badge(w.status)}<span>案件版 ${w.rev}</span><span>更新 ${dateTime(w.updated)}</span></div>
        <h1>${w.title}</h1></div>
      <div class="buttons">
        ${button("human","情報を補足","pen","secondary","answer")}
        ${round("advanced","詳細操作","settings")}
      </div>
    </div>
    ${steps(w)}
    <nav class="tabs" aria-label="案件の詳細">
      ${Object.entries(tabs).map(([value, name]) => h`<button data-act="tab" data-value="${value}"
        aria-current="${value===s.tab ? "page" : "false"}">${name}
        ${value==="materials" ? h`<small>${s.files.length}</small>` : ""}</button>`)}
    </nav>
    <section id="panel" aria-label="${tabs[s.tab]}">${panel(s)}</section>
  </div>`;
}
function reportSummary(w) {
  const r = w.result;
  if (!r || r.mode==="validation") return "";
  const trial = r.mode === "trial";
  const limit = (trial ? "参考" : "") + (r.comparison === "<=" ? "上限" : "下限");
  return h`<div class="numbers">
    ${[["評価値",r.total],[limit,r.limit],["余裕",r.margin]].map(([key, value]) =>
      h`<div><span>${key}</span><strong>${value}<small>${r.unit}</small></strong></div>`)}
    <div><span>${trial ? "参考比較" : "正式評価"}</span><strong class="${r.verdict === "範囲内" ? "positive" : "negative"}">
      ${trial ? r.verdict : r.formal_verdict || "保留"}</strong></div></div>`;
}
function promptPanel(s) {
  const w = s.selected;
  const trial = w.offer;
  const review = w.status === "REVIEW";
  const done = w.status === "DONE";
  const changed = w.status === "changed";
  const relation = w.available.includes("relate");
  const [title, text] = relation && done ? ["関連する案件を調べられます","対象や使用条件を照合して、併用時に確認すべきことを探します。"]
      : summaryText[w.status] || ["案件の状態を確認してください",""];
  const issue = w.status === "WAIT" || changed || !!trial;
  const pending = w.status === "WAIT" ? w.pending : [];
  return h`<section class="next-block ${issue ? "warn" : done ? "completed" : ""}">
    <div class="next-copy"><div class="next-head">
      <span class="next-symbol">${icon(issue ? "info" : done || review ? "done" : "next",21)}</span>
      <h2>${title}</h2></div>
      <p>${text}</p>
      ${trial && h`<div class="trial"><strong>${trial.doc} 第${trial.version}版　${trial.raw} ${trial.raw_unit}</strong>
        <span>${trial.use}。正式評価は保留です。</span>
        ${button("preview",trial.path,"file","plain compact",trial.path)}</div>`}
      ${w.blocked && h`<p>${w.blocked}</p>`}
      ${pending?.length && pending.length > 0 ? h`<ul>${pending.map(p => h`<li>${p}</li>`)}</ul>` : ""}
      ${s.mode==="agent" && w.status==="WAIT" && w.suggested==="fit" && !w.nextFiles.length &&
        h`<p>資料が揃っていれば、AIに条件の見直しを依頼できます。</p>`}
      ${changed && [...w.nextFiles, ...w.missingFiles].length > 0 ?
        h`<p>変更あり　${[...w.nextFiles,...w.missingFiles].join("、")}</p>` : ""}
      ${w.result?.mode==="trial" && h`<p>参考試算です。正式評価は保留です。</p>`}
    </div>
    <div class="next-actions">
      ${trial ? [humanButton("reject","拒否する"), humanButton("allow","試算を許可","primary")] :
        review ? button("tab","成果表を確認","file","primary","report") :
        done && !relation ? button("tab","成果表を開く","file","secondary","report") :
        [issue || w.state === "COLLECT" ? addButton() : "", runButton(s)]}
    </div>
  </section>`;
}
function detail(label, value) {
  return value ? h`<div class="detail"><dt>${label}</dt><dd>${value}</dd></div>` : "";
}
function overview(s) {
  const w = s.selected;
  const request = w.goal.replace(/^# /,"");
  const goal = request.split(/\r?\n/,1)[0].trim()===w.title && /^# /.test(w.goal) ?
    request.replace(/^[^\n]+\n+/, "").trim() || request : request;
  const model = w.plan?.model;
  const change = w.feedback || {};
  const ids = new Set([...Object.keys(w.parents || {}), ...Object.keys(w.relations || {}),
    ...Object.keys(change), ...(w.consider || []), ...Object.values(w.relations || {}).map(l => l.child)]);
  const related = s.cases.filter(c => ids.has(c.id));
  return h`${promptPanel(s)}
    ${w.report && reportSummary(w)}
    <section class="block"><h2>依頼内容</h2><p class="prose">${goal}</p></section>
    ${model && h`<section class="block"><div class="block-top"><h2>現在の仮説</h2>
      ${button("tab","根拠を見る","right","plain compact","evidence")}</div>
      <dl>${detail("仕組み",model.mechanism)}${detail("予測",model.prediction)}${detail("反証条件",model.falsify)}</dl>
    </section>`}
    ${w.notes?.length ? h`<section class="block"><h2>補足と回答</h2>
        ${w.notes.map(n => h`<p class="prose"><small>${actors[n.by] || n.by}　</small>${n.note}</p>`)}</section>` : ""}
    ${related.length ? h`<section class="block"><h2>関連する案件</h2>
      ${related.map(c => h`<div class="relation">
        ${button("open", c.title, "layers","plain",c.id)}${badge(c.status)}
        ${w.relations?.[c.id]?.missing?.map(t => h`<p>${t}</p>`)}
        ${change[c.id]?.revision && h`<p>未検証の修正案　${change[c.id].revision}</p>`}</div>`)}
      </section>` : ""}
    <div class="foot-row"><span>${icon("folder")}共有資料　${s.files.length}件</span>
      <div class="buttons">${!["COLLECT","WAIT","changed"].includes(w.status) && addButton()}${(w.status==="REVIEW" || w.status==="permission" || w.status==="DONE" && !w.available.includes("relate")) ? runButton(s,"secondary") : ""}</div>
    </div>`;
}

function blank(text, caption, extra="") {
  return h`<div class="blank">${icon("file",28)}<h2>${text}</h2><p>${caption}</p>${extra}</div>`;
}
function reference(row, compact=false) {
  if (!row || row.current===false) return h`<small>${row?.doc || ""} ${row?.row || ""}　旧資料</small>`;
  const doc=compact ? row.path : row.doc || row.path;
  const location=/\.xlsx?$/i.test(row.path) && row.heading && row.heading!==row.row ? row.heading+"　" : "";
  const name=String(row.row).startsWith(doc) ? row.row : [doc,row.row].filter(Boolean).join(" ");
  return h`<button type="button" class="link" data-act="preview" data-value="${row.path}" data-line="${row.line}">
    ${compact && icon("file",15)} ${location}${name}（${row.line}行目）</button>`;
}
function bindings(rows) {
  if (!rows.length) return "";
  const labels = {support:"支持", supported:"支持", refute:"反証", refuted:"反証", contradict:"反証", outside:"対象外", undecided:"未決"};
  const primary=[], other=[];
  for (const row of rows) (["outside","undecided"].includes(row.verdict) ? other : primary).push(row);
  const grid=items=>h`<div class="table-wrap" tabindex="0" role="region" aria-label="根拠と出典">
    <table><thead><tr><th>根拠</th><th>出典</th><th>理由</th></tr></thead>
      <tbody>${items.map(row=>h`<tr><td>${labels[row.verdict] || row.verdict}</td>
        <td>${reference(row)}</td><td>${row.reason}</td></tr>`)}</tbody></table></div>`;
  return h`${primary.length ? grid(primary) : ""}
    ${other.length ? h`<details class="extra"><summary>${icon("right",15)}対象外・未決の資料（${other.length}件）</summary>
      ${grid(other)}</details>` : ""}`;
}
function evidence(s) {
  const w = s.selected;
  if (!w.plan && !w.hypotheses.length) return blank("まだ仮説がありません","仮説を立てると、判断条件と調査の根拠がここに並びます。",runButton(s));
  const current = w.plan?.ids || [];
  const priority = id=>current.includes(id) ? current.indexOf(id) : current.length;
  const sorted = [...w.hypotheses].reverse().sort((a,b) => priority(a.id)-priority(b.id));
  return h`<div class="block-top"><h2>仮説と判断条件</h2>
      ${w.human.includes("hypothesis") && button("human","別案・反例を追加","plus","secondary compact","hypothesis")}</div>
    ${sorted.map(x => {
      const b = x.body;
      const linked = w.bindings.filter(row => row.hypothesis === x.id);
      const headline = b.mechanism || b.note || [b.quantity, b.kind, b.unit].filter(Boolean).join("・") || b.origin || "未確定";
      return h`<details class="hypothesis" ${current.includes(x.id) ? "open" : ""}>
        <summary>${icon("right",15)}<span class="serial">${x.id}</span>${types[x.kind] || x.kind}
          <small>${actors[x.by] || x.by}　案件版 ${x.rev}</small></summary>
        <div class="hyp-body"><p>${headline}</p>
          <dl>${detail("代替対象",x.target!==w.id ? x.target : "")}
            ${detail("前提",b.assumptions?.join("、"))}${detail("予測",b.prediction)}${detail("反証条件",b.falsify)}
            ${detail("採用候補",b.inputs?.map(t=>t.labels.join("・")).join("、"))}
            ${detail("評価位置",b.position)}${detail("判断の根拠",b.origin)}
            ${detail("比較方法",b.comparison === ">=" ? "下限以上" : b.comparison === "<=" ? "上限以下" : "")}</dl>
          ${x.refs?.filter(ref=>!linked.some(row=>row.ref===ref)).map(ref=>{
            const row = w.evidence.find(o => o.ref===ref);
            return reference(row,true);
          })}
          ${bindings(linked)}
        </div></details>`;
    })}
    ${w.sensitivity && h`<section class="block"><h2>解釈による違い</h2>
      <p>全段　${w.sensitivity.totals.all} ${w.sensitivity.unit}　　1段分　${w.sensitivity.totals.one} ${w.sensitivity.unit}</p>
      <p class="hint">${w.sensitivity.note}</p></section>`}
    ${w.upper && h`<section class="block"><h2>関連案件からの仮説</h2><dl>${detail("仕組み",w.upper.mechanism)}
       ${detail("予測",w.upper.prediction)}${detail("反証条件",w.upper.falsify)}
       ${w.upper.diagnoses?.map(x=>detail("修正案",x.revision))}</dl></section>`}
    <section class="block"><h2>調査の記録</h2>
      ${w.searches.length ? w.searches.map(x => h`<p>${x.via==="text" ? "キーワード" : "全資料"}　${x.query}　<small>${x.found}件取得</small></p>`)
        : w.questions.map(x=>h`<p>${x.question}</p>`)}</section>`;
}
export function table(rows, label="", preview={}) {
  if (!rows?.length) return h`<p>内容がありません。</p>`;
  return h`<div class="table-wrap" tabindex="0" role="region" aria-label="${label || "表"}">
    <table><thead><tr>${rows[0].map(cell=>h`<th scope="col">${cell}</th>`)}</tr></thead>
    <tbody>${rows.slice(1).map((row,i)=>h`<tr class="${preview.highlight===i+1 ? "cited" : ""}">${row.map(cell=>h`<td>${cell}</td>`)}</tr>`)}</tbody></table></div>
    ${(preview.skipped || preview.truncated) && h`<p class="hint">${preview.skipped ? "該当箇所の前後だけを表示しています。" : "先頭500行を表示しています。"}</p>`}`;
}
function materials(s) {
  const w=s.selected;
  return h`<div class="block-top"><h2>共有資料</h2>${addButton()}</div>
    <p class="hint">この作業スペースで共有する資料です。調査状況は現在の案件について表示しています。</p>
    ${s.files.length ? h`<ul class="files">${s.files.map(f => h`<li>
      ${fileIcon(f.name)}<button class="filename" data-act="preview" data-value="${f.name}">${f.name}<small>${sizeText(f.size)}</small></button>
      <span>${w.surveyed[f.name] === f.sha ? "調査済み" : w.surveyed[f.name] ? "変更あり" :
        w.nextFiles.includes(f.name) || !w.plan ? "未調査" : "対象外"}</span>
      ${button("replace","差し替え","reload","ghost compact",f.name)}</li>`)}</ul>` :
      blank("資料はまだありません","Markdown・CSV・YAML・Excel・PowerPoint を追加できます。")}
    ${w.missingFiles.map(n => h`<p class="caution">受信先に見つかりません　${n}</p>`)}
    ${s.files.length ? h`<div class="right">${runButton(s)}</div>` : ""}`;
}

// Parse only the table, list and heading conventions emitted by the verified exporter.
// All values, including raw HTML and Markdown links in untrusted documents, stay text.
export function markdown(text) {
  const lines=text.trimEnd().split("\n"), elements=[];
  const literal = t => t.replace(/\\([\\|\[])/g,"$1").replaceAll("&lt;", "<");
  const cells = t => t.slice(1,-1).split(/(?<!\\)\|/).map(literal);
  for (let n=0; n<lines.length;) {
    const line=lines[n++];
    if (!line.trim()) continue;
    if (line.startsWith("|") && /^\|[-:|]+\|$/.test(lines[n])) {
      const rows = [cells(line)];
      n++;
      while (lines[n]?.startsWith("|")) rows.push(cells(lines[n++]));
      elements.push(table(rows));
    } else if (line.startsWith("## ")) elements.push(h`<h3>${literal(line.slice(3))}</h3>`);
    else if (line.startsWith("# ")) elements.push(h`<h2>${literal(line.slice(2))}</h2>`);
    else if (line.startsWith("**") && line.endsWith("**")) elements.push(h`<p class="notice">${literal(line.slice(2,-2))}</p>`);
    else if (line.startsWith("- ")) elements.push(h`<p class="bullet">${literal(line.slice(2))}</p>`);
    else elements.push(h`<p>${literal(line)}</p>`);
  }
  return elements;
}
function reportTab(s) {
  const w=s.selected;
  if (!w.report) return blank("確認できる成果表はありません", w.status==="changed"?
    "資料や親案件が変わっています。再調査と検証が必要です。" : "資料の照合、計算、検証が終わると表示されます。",runButton(s));
  return h`<div class="block-top"><span class="version">${icon("done",17)}検証済み　第${w.edition}版</span>
    ${button("download","成果表を保存","download","secondary compact")}</div>
    <article class="report">${markdown(w.report)}</article>
    ${w.human.includes("accept") && h`<div class="review-bar"><b>第${w.edition}版の確認</b>
      <div class="buttons">${humanButton("return","差し戻す")}${humanButton("accept","受領する","primary")}</div></div>`}`;
}
export function historyList(list) {
  return h`<ol class="timeline">${list.map(x => h`<li><details>
    <summary><span class="serial">${x.rev}</span><span>${actions[x.action] || x.action || "編集"}</span>
      <small>${x.provider === "little_agent" ? "Little Agent" : actors[x.by] || x.by}　${dateTime(x.at)}</small>${icon("down",16)}</summary>
    ${x.question && h`<p>${x.question}</p>`}${x.reason && h`<p>${x.reason}</p>`}
    ${x.args && Object.keys(x.args).length ? h`<details class="extra"><summary>操作の詳細</summary><pre>${JSON.stringify(x.args,null,2)}</pre></details>` : ""}
    </details></li>`)}</ol>`;
}
function panel(s) {
  if (s.tab==="history") return h`<p>履歴を読み込んでいます…</p>`;
  if (s.tab==="evidence") return evidence(s);
  if (s.tab==="materials") return materials(s);
  if (s.tab==="report") return reportTab(s);
  return overview(s);
}
