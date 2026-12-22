import {h, icon} from "./icons.js";
import {button, round, actions, types, engineName, fileIcon, sizeText, table, uploader} from "./views.js";

export function dialog(title, body, ok="", danger=false) {
  return h`<form id="dialog" autocomplete="off">
    <div class="dialog-header"><h2 id="dialogTitle">${title}</h2>
      ${round("close","閉じる","close")}</div>
    <div class="dialog-body">${body}<p class="error" role="alert" hidden></p></div>
    <div class="dialog-footer">${button("close",ok ? "キャンセル" : "閉じる")}
      ${ok && h`<button class="btn ${danger ? "danger" : "primary"}" type="submit">${ok}</button>`}</div>
    </form>`;
}
const option = (value, name, chosen) => h`<option value="${value}" ${chosen ? "selected" : ""}>${name}</option>`;
const textInput = (key, name, placeholder, required=false) => h`<label class="field">${name}
      <textarea name="${key}" class="input" rows="3" maxlength="5000" placeholder="${placeholder}" ${required ? "required" : ""}></textarea></label>`;
export function fileList(files) {
  return files.map(({name, file, replaces}, i) => h`<div class="queue-row">${fileIcon(name)}
    <div><strong>${name}</strong><small>${sizeText(file.size)}${replaces ? "　差し替え" : ""}</small></div>
    ${round("remove","選択を解除","close", i)}</div>`);
}
export function addForm(target) {
  return dialog(target ? "資料を差し替える" : "資料を追加",
    h`${target && h`<div class="callout caution"><strong>${target.name}</strong><br>
        同じ名前で更新します。現在の資料は置き換わり、この資料に依存する判定は再調査が必要になります。</div>`}
      ${uploader()}
      ${!target && h`<details class="extra"><summary>${icon("right",15)}フォルダを指定</summary>
        <input class="input" name="folder" placeholder="例）追加測定/第2版"></details>`}`,
    target ? "差し替えを確定" : "追加する", !!target);
}
export function previewForm(file, data) {
  const office = /\.pptx?$/i.test(file.name);
  const heading = (office ? "抽出したテキスト　" : "") + (data.line ? "根拠の位置　"+data.line+"行目" : "共有資料の現在の内容");
  const content = data.line && !data.rows ? h`${data.before && data.before+"\n"}<mark class="cited">${data.highlight}</mark>${data.after && "\n"+data.after}` : data.text;
  return dialog(file.name, h`<p class="hint">${sizeText(file.size)}　${heading}</p>
    ${data.rows ? table(data.rows, file.name, data) : h`<pre class="document">${content}</pre>`}`);
}
export function helpForm() {
  return dialog("使い方", h`<ol class="help">
    <li><b>依頼を書いて案件を作成</b>対象、条件、知りたいことを入力します。規定を含む依頼書は「ファイルから入力」で取り込み、原本の保存を選んでください。</li>
    <li><b>仮説を立てる</b>案件の「概要」から実行します。Little Agent へ送る内容と、どこまで作業するかを選べます。</li>
    <li><b>資料を加えて調査</b>Markdown・CSV・YAML・Excel・PowerPoint を追加できます。資料は全案件で共有されます。訂正は「資料」から差し替えてください。</li>
    <li><b>成果を確認</b>「成果表」で出典と留保事項を確認し、受領または差し戻しを選びます。試算の許可や受領は製品の合否を決めません。</li></ol>
    <details class="extra"><summary>${icon("right",15)}資料の作り方</summary>
      <p>各4 MBまで、全体で16 MB・500ファイルまで。テキストはUTF-8で保存します。資料の版と対象範囲を明記してください。</p>
      <p>Excel（.xlsx / .xls）は表示シートの1行目に列名を入れます。数式は保存済みの値を使います。
        YAML（.yaml / .yml）は測定ごとに列名と値の組を並べます。PowerPoint（.pptx / .ppt）はスライドの文字を読み取ります。画像の文字は読み取れません。</p>
      <p>規定の例</p><pre># 完成径規定 第7版

## H6 行

製品B、試験、条件N、変更案Dの完成後に適用する現行の正式規定。完成したViaの実測径は0.20 µm以上とする。</pre>
      <p>測定表の例（CSV・Excel）</p><pre>資料,版,行ID,製品,対象,モード,条件,変更,項目,値種別,値,単位,測定位置
完成記録,3,H02,B,H6,試験,N,D,完成径,実測,0.18,µm,完成後</pre>
      <p>対応する比較は単独の測定、重複しない内訳の和と上限・下限、抵抗・容量と受信波形の検証です。</p>
    </details>
    <p class="hint">再開するときは一覧から案件を選んでください。操作はその都度保存されます。</p>`);
}
function choices(s) {
  return h`<div class="engine-picker">
    <label><input type="radio" name="engine" value="agent" ${s.mode==="agent" ? "checked" : ""} ${!s.agent.enabled ? "disabled" : ""}>
      <strong>${icon("star",17)}Little Agent</strong></label>
    <label><input type="radio" name="engine" value="guide" ${s.mode==="guide" ? "checked" : ""}>
      <strong>${icon("layers",17)}ガイド</strong></label></div>
    ${!s.agent.enabled && h`<p class="hint">${s.agent.reason}</p>`}`;
}
export function settings(s) {
  return dialog("実行方法", h`${choices(s)}
    ${s.agent.enabled && h`<p>Little Agent が依頼と資料から仮説を立て、根拠を探してモデルを見直します。</p>
      <div class="callout"><strong>送信先　${s.agent.host}</strong><br>モデル　${s.agent.model}
        <p class="hint">設定値を表示しています。接続は実行時に行います。</p></div>`}
    <p>ガイドは内蔵の規則で進めます。AIへの送信はありません。抵抗・容量・完成径など一部の書式に対応します。</p>
    <p class="hint">${s.space==="sample" ? "サンプルは練習専用です。アプリを終了すると消去されます。" :
      "案件と資料はこの端末に保存されます。作業先は起動ウィンドウに表示されます。"}</p>`, "適用");
}
const scopeNames = {plan:"仮説を立てるまで", fit:"資料の調査・照合まで", all:"計算・検証まで"};
export function defaultPrompt(w, scope) {
  return w.requests[scope];
}
export function runForm(s) {
  const w=s.selected;
  const scopes = Object.keys(w.requests);
  const scope = w.suggested;
  return dialog("作業を進める",h`
    ${choices(s)}
    <label class="field">進める範囲<select name="through" id="through" class="input">
       ${scopes.map(key=>option(key,scopeNames[key],key===scope))}</select></label>
    <div id="ai-options" ${s.mode!=="agent" ? "hidden" : ""}>
      <label class="field">依頼内容<textarea class="input" id="prompt" name="prompt" rows="4" maxlength="8000">${defaultPrompt(w,scope)}</textarea></label>
      <div class="callout"><strong>送信先　${s.agent.host}　${s.agent.model}</strong>
        <p>依頼、調査した資料、関連案件の情報や作業先のパスが設定先に送られます。この依頼に限り、選択した工程での記録を許可します。</p>
        ${s.files.length>0 && h`<details class="extra"><summary>${icon("right",15)}調査できる共有資料（${s.files.length}件）</summary>
          <ul>${s.files.map(file=>h`<li>${file.name}</li>`)}</ul></details>`}</div>
    </div>
    <p id="guide-options" class="callout" ${s.mode==="agent" ? "hidden" : ""}>内蔵の規則で作業を進めて記録します。AIは使いません。抵抗・容量・完成径など一部の書式に対応します。</p>
    <p class="hint">試算の許可や受領は自動で行いません。</p>`,
    s.mode==="agent" ? "送信して実行" : "ガイドで実行");
}

const nativeActions = {
  accept:["成果表を受領","出典・根拠と留保を確認したことを記録します。製品の合否は別に判断します。","出典と評価結果を確認し、この版を受領しました。","受領を確定"],
  return:["差し戻し","見直す工程と差し戻しの理由を記録します。","","差し戻す"],
  allow:["試算の許可","今回の対象・版だけ参考比較を許可します。正式な判定は引き続き保留です。","今回の対象・版に限り参考比較を許可します。","今回のみ許可"],
  reject:["試算の拒否","参考規定での試算は行わず、現行規定を待ちます。","現行規定が届くまで比較を保留します。","試算を拒否"],
  answer:["情報を補足","回答を記録し、仮説や資料を再確認できる状態に戻します。","","補足を記録"],
  hypothesis:["仮説・反例の追加","元の仮説を履歴に残し、追加した解釈を含めて再調査します。","","追加する"],
};
function refs(w) {
  return w.evidence.length ? h`<details class="extra"><summary>${icon("right",15)}根拠を指定（任意）</summary>
    <div class="ref-list">${w.evidence.map(o=>h`<label><input type="checkbox" name="refs" value="${o.ref}">
    ${o.path}　${o.row}（${o.line}行目）</label>`)}</div></details>` : "";
}
export function humanForm(w, action) {
  const [title,desc,note,ok]=nativeActions[action];
  const artifact=["return","accept"].includes(action);
  const hypothesis=action==="hypothesis";
  const supplement=hypothesis || action==="answer";
  const options=hypothesis ? w.hypotheses : w.hypotheses.filter(x=>["alternative","condition","counterexample"].includes(x.kind));
  return dialog(title,h`<div class="callout"><strong>${w.title}　${artifact ? "成果表 第"+w.edition+"版" : "案件版 "+w.rev}</strong>
    ${artifact && w.result?.mode==="trial" && h`<p>参考試算です。受領後も正式評価は保留されます。</p>`}
    ${w.offer && !supplement && h`<p>${w.offer.doc} 第${w.offer.version}版　${w.offer.raw} ${w.offer.raw_unit}</p>`}
    <p>${desc}</p>${supplement && (w.report||w.offer) && h`<p class="caution">以前の成果や許可を見直しの対象にします。</p>`}</div>
    ${action==="return" && h`<label class="field">戻す工程<select name="to" class="input">
      <option value="COLLECT">資料調査</option><option value="PLAN">仮説作成</option>
      <option value="EXECUTE">計算</option><option value="VERIFY">検証</option></select></label>`}
    ${supplement && w.human.includes("hypothesis") && h`<div class="row">
      ${button("human","回答・補足","","compact "+(hypothesis?"secondary":"tint"),"answer")}
      ${button("human","仮説・反例","","compact "+(hypothesis?"tint":"secondary"),"hypothesis")}</div>`}
    ${supplement && options.length>0 && h`<label class="field">対象の仮説<select class="input" name="target">
      ${option("",hypothesis ? "現在の業務モデル" : "案件全体",true)}
      ${options.map(o=>option(o.id,o.id+" "+(o.body.note || o.body.mechanism || o.body.quantity || o.kind),false))}
      </select>${!hypothesis && h`<small>特定の仮説に回答する場合は根拠も選択してください。</small>`}</label>`}
    ${hypothesis && h`<div class="fields">
      <label>種類<select class="input" name="kind">${["alternative","counterexample","condition","causal"].map(k=>option(k,types[k]))}</select></label>
      <label>測定範囲<select class="input" name="interpretation">
        <option value="">指定しない</option><option value="one">1段分</option><option value="all">全段分</option>
      </select></label></div>`}
    <label class="field">${supplement ? "内容" : "確認の記録・理由"}
      <textarea class="input" required rows="3" name="note" maxlength="5000" placeholder="内容を入力してください">${note}</textarea></label>
    ${hypothesis && textInput("falsify","反証条件（任意）","どんな観測ならこの仮説を見直しますか？")}
    ${supplement && refs(w)}`,ok,["reject","return"].includes(action));
}
export function advanced(w) {
  return dialog("詳細操作",h`<p>調査の一手を指定できます。許可や受領は人の確認画面で行ってください。</p>
    <label class="field">操作<select class="input" id="operation" name="action">
      ${w.available.map(key=>option(key,(actions[key] || key)+"　"+key))}</select></label>
    <label class="field">提案の引数（JSON）<textarea class="input code" name="json" rows="9" spellcheck="false">${JSON.stringify(w.arguments[w.available[0]],null,2)}</textarea></label>
    <label class="field">確認すること<input name="question" class="input" required></label>
    <label class="field">根拠・理由<input name="reason" class="input" required></label>${refs(w)}
    <p class="hint">提案の書式は引数欄の見本に合わせてください。操作元は手入力の提案として区別されます。</p>`, "提案を適用");
}
