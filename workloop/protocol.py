"""Self-contained action descriptions for a proposer with no knowledge of this project."""
from .delivery import REQUIRED

PLAN = dict(
    purpose=dict(failure="避ける失敗", function="守る機能", change="変更点", fixed=["固定前提"],
                 deliverable="成果物", completion="依頼者が受領するための条件"),
    scope=dict(product="製品", axis="対象を識別する列名", target="対象名", mode="モード",
               condition="条件", change="変更記号"),
    model=dict(mechanism="因果の仕組み", assumptions=["仮定"], prediction="予測", falsify="反証可能な観測",
               inputs=[dict(key="一意の入力名", labels=["項目またはラベルの候補"], kind="実測などの値種別",
                            position="測定位置", coverage="direct または直列区間の series")]),
    criterion=dict(quantity="量の名称", position="評価位置", kind="値種別", unit="単位", comparison="<= または >=",
                   authority="rule は現行規定、design は逆算候補", origin="条件の由来", threshold=None),
    questions=[dict(question="何を確かめるか", query="検索語を空白で区切る",
                    impact="0〜10の整数", distinguishes="0〜10の整数", cost="0〜10の整数")])
PASSIVE = {"hypothesis", "revise", "diagnose"}


def arguments(w, actions):
    commands = {
        "plan": PLAN, "revise": PLAN,
        "hypothesis": dict(note="別案・反例", target="対象仮説ID", kind="alternative / counterexample / condition / causal",
                           interpretation="one / all / null", falsify="反証条件"),
        "search": dict(query="探す語、または一覧確認の目的", via="text で検索後 catalog で未読の版を確認"),
        "fit": {} if w["parents"] else dict(
            claims=[dict(ref="evidence_refs に列挙した ref", slot="入力名 / limit / reference",
                         value="換算前の原値を文字列で指定", unit="原単位", quote="該当箇所の原文抜粋")],
            interpretation="端子の根拠があれば one または all。未確定ならキーを省略。claims も任意"),
        "prepare": dict(checks=[dict(method=k, risk="失敗の仕方", target="検査するもの", against="照合先",
                                     on_fail="PLAN / COLLECT / EXECUTE / VERIFY")
                                for k in (*REQUIRED, *(("waveform",) if w["parents"] else ()))]),
        "execute": {}, "verify": {},
        "relate": dict(peer="consider 内の案件ID", peer_rev="相手の現在版の整数", method="first_order_rc",
                       mechanism="共通の機能への作用", assumptions=["条件付きの仮定"], alternative="代替説明",
                       prediction="予測", falsify="反証条件", test="独立に検証する方法"),
        "reassess": dict(parent_revs={k: "parent_updates の最新の案件版（整数）" for k in w["parents"]},
                         revision="訂正した前提と、何を再検証するか。既知の波形は事後比較に限る"),
        "diagnose": dict(causes=["失敗の原因候補"], observations=["原因を区別する次の観測"],
                         revision="この仮説のどの部分を改めるか")}
    return {k: commands[k] for k in actions}


def human_actions(w):
    choices = ["answer"]
    if w.get("plan"):
        choices.append("hypothesis")
    if w["state"] == "REVIEW":
        choices.extend(("accept", "return"))
    if w["state"] == "WAIT" and w.get("trial_offer"):
        choices.extend(("allow", "reject"))
    return choices
