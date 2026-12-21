"""Validate hypotheses independently of the observations that may later test them."""
import re

from harness import require, string

DIMENSIONS = ("product", "axis", "target", "mode", "condition", "change")


def fields(obj, required, optional=()):
    require(isinstance(obj, dict) and set(required) <= set(obj) <= set(required) | set(optional),
            f"必須キー {', '.join(required)} と任意キー {', '.join(optional)} を確認してください")


def words(items, label, empty=False):
    require(isinstance(items, list) and (empty or items) and
            all(isinstance(t, str) and t.strip() for t in items), f"{label} は文字列の配列です")


def add_hypothesis(w, kind, body, actor, target=None, refs=()):
    key = "H" + str(len(w["hypotheses"]) + 1)
    w["hypotheses"].append(dict(id=key, kind=kind, by=actor, target=target or w["id"],
                                rev=w["rev"] + 1, body=body, refs=list(refs)))
    return key


def questions(items):
    require(isinstance(items, list) and items, "少なくとも1件の調査先が必要です")
    for q in items:
        fields(q, ("question", "query", "impact", "distinguishes", "cost"))
        for k in ("question", "query"):
            string(q, k)
        for k in ("impact", "distinguishes", "cost"):
            require(type(q[k]) is int and 0 <= q[k] <= 10, "優先度は0〜10の整数です")
    return sorted(items, key=lambda q: (-q["impact"], -q["distinguishes"], q["cost"]))


def plan(w, args, actor, refs=()):
    fields(args, ("purpose", "scope", "model", "criterion", "questions"))
    purpose, scope = args["purpose"], args["scope"]
    fields(purpose, ("failure", "function", "change", "deliverable", "completion", "fixed"))
    for k in ("failure", "function", "change", "deliverable", "completion"):
        string(purpose, k)
    words(purpose["fixed"], "fixed", empty=True)
    fields(scope, DIMENSIONS)
    # A model can leave a dimension unresolved. It cannot expand the request's scope.
    source = w["goal"] + "\n" + "\n".join(n["note"] for n in w["notes"] if n["by"] == "human")
    for key, value in scope.items():
        if value is not None:
            require(isinstance(value, str) and re.fullmatch(r"[\w.+µΩ/-]+", value)
                    and len(value) <= 100 and value in source and
                    (key == "axis" or re.search(r"(?<![A-Za-z0-9_])" + re.escape(value)
                    + r"(?![A-Za-z0-9_])", source)), f"依頼か人の回答にない範囲 {key}")
    if scope["axis"] and scope["target"]:
        require(re.search(re.escape(scope["axis"]) + r"\s*" + re.escape(scope["target"])
                          + r"(?![A-Za-z0-9_])", source), "対象の列名と識別子を依頼で確認してください")
    model, criterion = args["model"], args["criterion"]
    fields(model, ("mechanism", "inputs", "assumptions", "prediction", "falsify"), ("operation",))
    for k in ("mechanism", "prediction", "falsify"):
        string(model, k)
    words(model["assumptions"], "assumptions", empty=True)
    inputs = model["inputs"]
    require(isinstance(inputs, list) and len(inputs) <= 64, "inputs は入力の配列です")
    if "operation" in model:
        require(inputs and model["operation"] == ("single" if len(inputs) == 1 else "sum"),
                "計算方法と入力数を照合してください")
    keys = set()
    labels = set()
    for inp in inputs:
        fields(inp, ("key", "labels", "kind", "position", "coverage"))
        key = string(inp, "key")
        require(key not in keys and key not in ("limit", "reference", "method"), "入力名が重複・予約済みです")
        keys.add(key)
        words(inp["labels"], "labels")
        require(not labels.intersection(inp["labels"]), "同じ項目を複数入力に使えません")
        labels.update(inp["labels"])
        for k in ("kind", "position"):
            string(inp, k)
        require(inp["coverage"] in ("direct", "series"), "測定範囲は direct / series です")
    require(sum(i["coverage"] == "series" for i in inputs) <= 1, "直列範囲は一つずつ検証してください")
    fields(criterion, ("quantity", "position", "kind", "unit", "comparison", "authority",
                       "origin", "threshold"))
    for k in ("quantity", "position", "kind", "unit", "origin"):
        if criterion[k] is not None:
            string(criterion, k)
    require(criterion["comparison"] in ("<=", ">=", None), "比較は <= または >= です")
    require(criterion["authority"] in ("rule", "design", None), "規定と設計候補を区別してください")
    require(criterion["threshold"] is None, "閾値は原資料から確定します")
    if "実測" in w["goal"] and "設計値を使用" not in w["goal"]:
        require(criterion["kind"] in ("実測", None) and all(i["kind"] == "実測" for i in inputs),
                "実測の依頼に設計値や別種の値を適用できません")
    require(not criterion["kind"] or all(i["kind"] == criterion["kind"] for i in inputs),
            "判断条件と入力の値種別が異なります")
    queue = questions(args["questions"])
    prior = w.get("plan", {}).get("ids", [None, None])
    m = add_hypothesis(w, "model", model, actor, prior[0], refs)
    c = add_hypothesis(w, "criterion", dict(criterion, scope=scope), actor, prior[1], refs)
    w.update(purpose=purpose, scope=scope, plan=dict(model=model, criterion=criterion, ids=[m, c]),
             questions=queue, state="COLLECT", pending=[q["question"] for q in queue])
    w.pop("hold", None)


def alternative(w, args, actor, refs):
    fields(args, ("note",), ("target", "falsify", "interpretation", "kind"))
    text = string(args, "note")
    target = args.get("target") or w["plan"]["ids"][0]
    require(target in [h["id"] for h in w["hypotheses"]] + [w["id"]], "仮説の対象が不明です")
    interpretation = args.get("interpretation")
    if not interpretation:
        if re.search(r"(?:1|一)段(?:分|あたり|の値)", text):
            interpretation = "one"
        elif re.search(r"(?:全段|段合計)", text):
            interpretation = "all"
    require(interpretation in (None, "one", "all"), "解釈は one / all または未確定です")
    kind = args.get("kind", "alternative")
    require(kind in ("alternative", "counterexample", "condition", "causal"), "仮説種別が不正です")
    test = args.get("falsify") or ("測定端子間の段数を原図で照合" if interpretation else "識別できる観測を調査")
    require(isinstance(test, str) and test.strip(), "反証条件を記載してください")
    key = add_hypothesis(w, kind, dict(note=text, interpretation=interpretation, falsify=test),
                         actor, target, refs)
    w["notes"].append(dict(note=text, by=actor, rev=w["rev"] + 1, hypothesis=key, target=target))
    w.pop("new_span", None)
    w.update(state="COLLECT", pending=[test])
