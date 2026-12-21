"""Freeze evidence, compute an artifact, recheck, and take a separate human decision."""
from decimal import Decimal, localcontext
from fractions import Fraction

from harness import Invalid, require, string
from . import inputs, planning, research, sources

TRIAL = "試算のみ。現行規定は未確認。製品判定に使用不可"
FORMAL = "依頼範囲での評価。製品の採否は別途判断"
REVIEW = "適用対象・根拠位置・単位・差と留保を確認し、この成果物版を受領または差戻ししてください"
REQUIRED = ("source", "arithmetic", "coverage", "conditions", "disclosure")
ROUTES = ("PLAN", "COLLECT", "EXECUTE", "VERIFY")


def refs_for(candidate):
    items = [*candidate["terms"].values(), candidate["limit"], candidate.get("method")]
    return sorted({o["ref"] for o in items if o} | set(candidate.get("additional_refs", [])))


def validate_use(w, candidate):
    rule = candidate["limit"]
    if candidate["mode"] == "formal":
        require(rule["kind"] == "limit", "参考条件は正式判定に使用できません")
    else:
        auth = w.get("permission", {})
        require(candidate["mode"] == "trial" and rule["kind"] == "reference" and
                auth.get("signature") == sources.fingerprint(candidate) and
                auth.get("basis") == w["basis"] and auth.get("scope") == candidate["scope"] and
                auth.get("ref") == rule["ref"] and auth.get("by") == "human",
                "この対象・前提版を使う試算の限定許可が必要です")


def retire(w, reason):
    if any(w.get(k) for k in ("candidate", "result", "accepted", "permission", "trial_offer", "frozen")):
        w["invalidations"].append(dict(rev=w["rev"] + 1, reason=reason, basis=w["basis"],
                                       artifact=w.get("result", {}).get("artifact"),
                                       signature=w.get("signature"), accepted=bool(w.get("accepted")),
                                       permission=w.get("permission", {}).get("rev"),
                                       refs=w.get("frozen", {}).get("refs", [])))
    for key in ("candidate", "accepted", "result", "verification", "permission", "trial_offer",
                "frozen", "signature", "reusable", "hold"):
        w.pop(key, None)


def check_plan(args, required):
    planning.fields(args, ("checks",))
    checks = args["checks"]
    require(isinstance(checks, list) and len(checks) == len(required), "必要な検査を一つずつ提案してください")
    for item in checks:
        planning.fields(item, ("method", "target", "risk", "against", "on_fail"))
        for k in item:
            string(item, k)
        require(item["on_fail"] in ROUTES, "検査に失敗したときの戻り先が不正です")
    require({c["method"] for c in checks} == set(required), "検査方法が不足しているか未対応です")
    return checks


def prepare(w, args):
    checks = check_plan(args, REQUIRED)
    candidate = w["candidate"]
    validate_use(w, candidate)
    require(sources.fingerprint(candidate) == w["signature"], "前提版が一致しません")
    refs = refs_for(candidate)
    sources.originals(w, refs)
    w.update(state="EXECUTE", frozen=dict(candidate=candidate, signature=w["signature"],
             basis=w["basis"], checks=checks, refs=refs, scope=w["scope"],
             permission=w.get("permission"), rev=w["rev"] + 1))


def rows(candidate):
    return [dict(slot=k, **item) for k, item in sorted(candidate["terms"].items())] + [
        dict(slot="limit", **candidate["limit"])]


def execute(w):
    f = w["frozen"]
    c = f["candidate"]
    validate_use(w, c)
    require(w["signature"] == f["signature"] == sources.fingerprint(c), "計算前提が変わりました")
    sources.originals(w, f["refs"])
    upper = c["comparison"] == "<="
    with localcontext() as ctx:
        ctx.prec = 80
        total = sum(Decimal(t["value"]) * t["multiplier"] for t in c["terms"].values())
        limit = Decimal(c["limit"]["value"])
        margin = limit - total if upper else total - limit
        verdict = "範囲内" if margin >= 0 else ("超過" if upper else "不足")
    trial = c["mode"] == "trial"
    w["edition"] += 1
    w["result"] = dict(
        mode=c["mode"], signature=f["signature"], basis=f["basis"], artifact=w["edition"],
        total=inputs.fmt(total), limit=inputs.fmt(limit), margin=inputs.fmt(margin), unit=c["unit"],
        scope=c["scope"], rows=rows(c), method=c["method"], comparison=c["comparison"],
        assumptions=c["assumptions"], adopted=[c["model"], c["criterion"]],
        rejected=[b for b in w["bindings"] if b["verdict"] == "contradict"],
        verdict=verdict, formal_verdict=None if trial else verdict, notice=TRIAL if trial else FORMAL,
        holds=(["現行規定を待つ"] if trial else []) + ["機能や物理モデルの妥当性は別の観測が必要"],
        review=REVIEW)
    w.update(state="VERIFY")


def outcome(method, passed, actual, target):
    return dict(method=method, passed=bool(passed), measured=actual, target=target)


def inspect_table(w, result):
    """Check the emitted table. Re-read original rows, then recompute using exact rationals."""
    f = w["frozen"]
    c = f["candidate"]
    expected = rows(c)
    table = result.get("rows", [])
    checks = []
    ok = True
    try:
        original = sources.originals(w, f["refs"])
        original_fit = research.analyze(w, list(original.values()))
        ok = original_fit["candidate"] == c
        detail = [{"ref": k, "version": o["version"], "row": o["row"]} for k, o in original.items()]
    except (Invalid, OSError, UnicodeError) as exc:
        ok = False
        detail = str(exc)
    checks.append(outcome("source", ok and expected == table and result.get("method") == c["method"],
                          detail, f["refs"]))
    wanted = sorted(c["terms"]) + ["limit"]
    observed = [r.get("slot") for r in table if isinstance(r, dict)] if isinstance(table, list) else []
    checks.append(outcome("coverage", observed == wanted, observed, wanted))
    cond = {k: c[k] for k in ("unit", "scope", "comparison")}
    actual = {k: result.get(k) for k in cond}
    checks.append(outcome("conditions", cond == actual and all(
        isinstance(r, dict) and r.get("unit") == c["unit"] for r in (table or [])), actual, cond))
    # Use the observed value before decimal conversion and the unit scale separately.
    def rational(item):
        raw = Fraction(item["raw"])
        scale = Fraction(inputs.SCALES[item["raw_unit"]][1]) / Fraction(inputs.SCALES[c["unit"]][1])
        return raw * scale * item.get("multiplier", 1)

    total = sum(rational(item) for item in c["terms"].values())
    threshold = rational(c["limit"])
    upper = c["comparison"] == "<="
    delta = threshold - total if upper else total - threshold
    expected_verdict = "範囲内" if delta >= 0 else ("超過" if upper else "不足")
    try:
        correct = (Fraction(result["total"]) == total and Fraction(result["margin"]) == delta and
                   Fraction(result["limit"]) == threshold and result["verdict"] == expected_verdict)
    except (KeyError, ValueError, TypeError, ZeroDivisionError):
        correct = False
    checks.append(outcome("arithmetic", correct, {k: result.get(k) for k in ("total", "limit", "margin", "verdict")},
                          dict(total=str(total), limit=str(threshold), margin=str(delta), verdict=expected_verdict)))
    trial = c["mode"] == "trial"
    disclosure = dict(mode=c["mode"], notice=TRIAL if trial else FORMAL,
                      formal_verdict=None if trial else expected_verdict, signature=f["signature"],
                      basis=f["basis"], artifact=w["edition"], adopted=[c["model"], c["criterion"]])
    shown = {k: result.get(k) for k in disclosure}
    holds = (["現行規定を待つ"] if trial else []) + ["機能や物理モデルの妥当性は別の観測が必要"]
    explanations = (result.get("holds") == holds and result.get("review") == REVIEW and
                    result.get("assumptions") == c["assumptions"] and
                    result.get("rejected") == [b for b in w["bindings"] if b["verdict"] == "contradict"])
    checks.append(outcome("disclosure", disclosure == shown and explanations, shown, disclosure))
    return checks


def record_checks(w, checks):
    proposed = {check["method"]: check for check in w["frozen"]["checks"]}
    require(len(checks) == len(proposed) and {x["method"] for x in checks} == set(proposed),
            "未実施の検査があります")
    failed = next((x for x in checks if not x["passed"]), None)
    w["verification"] = dict(artifact=w["edition"], basis=w["basis"], rev=w["rev"] + 1,
                             passed=not failed, checks=checks, by="controller")
    if failed:
        dest = proposed[failed["method"]]["on_fail"]
        w["pending"] = [failed["method"] + " の検査に失敗"]
        w["state"] = dest
        if dest in ("COLLECT", "PLAN"):
            w.setdefault("failed_checks", []).append(w["verification"])
            retire(w, "検査に失敗")
        elif dest == "EXECUTE":
            w.pop("result", None)
    else:
        w.update(state="REVIEW", pending=[w["result"]["review"]])


def verify(w):
    validate_use(w, w["frozen"]["candidate"])
    record_checks(w, inspect_table(w, w["result"]))


def decide(w, action, args, refs):
    note = string(args, "note")
    if action == "answer":
        planning.fields(args, ("note",), ("target",))
        target = args.get("target")
        if target:
            require(refs and any(h["id"] == target and h["kind"] in ("alternative", "counterexample", "condition")
                                 for h in w["hypotheses"]), "解釈の回答には対象仮説と原資料が必要です")
            sources.originals(w, refs)
            w.setdefault("resolutions", {})[target] = dict(note=note, refs=refs, by="human", rev=w["rev"] + 1)
        w["notes"].append(dict(by="human", note=note, refs=refs, rev=w["rev"] + 1))
        retire(w, "担当者の回答を反映")
        w["state"] = "COLLECT" if w.get("plan") and all(w["scope"].values()) else "PLAN"
        return
    if action in ("allow", "reject"):
        planning.fields(args, ("note",))
        require(w["state"] == "WAIT" and w.get("trial_offer"), "有効な試算提案がありません")
        offer = w.pop("trial_offer")
        require(offer["signature"] == w["signature"] == sources.fingerprint(w["candidate"]),
                "許可対象の版が変わっています")
        if action == "reject":
            w["declined"] = w["signature"]
            research.waiting(w, ["参考比較を拒否済み。現行規定を待つ"])
        else:
            w["permission"] = dict(**offer, by="human", note=note, rev=w["rev"] + 1, basis=w["basis"])
            w.update(state="PREPARE", pending=[])
            w.pop("hold", None)
        return
    planning.fields(args, ("note", "artifact"), ("to",) if action == "return" else ())
    require(w["state"] == "REVIEW" and w.get("verification", {}).get("passed"), "確認可能な成果がありません")
    require(type(args["artifact"]) is int and args["artifact"] == w["edition"], "旧い成果物版は受領できません")
    result = w["result"]
    require(result["artifact"] == w["verification"]["artifact"] == w["edition"] and
            result["signature"] == w["signature"] and w["basis"] == w["verification"]["basis"],
            "検査した版と一致しません")
    if action == "return":
        dest = string(args, "to")
        require(dest in ROUTES, "差戻し先が不正です")
        if dest in ("PLAN", "COLLECT"):
            retire(w, note)
        else:
            w.pop("verification", None)
            if dest == "EXECUTE":
                w.pop("result")
        w.update(state=dest, pending=[note])
        return
    if w["parents"]:
        require(result["mode"] == "validation", "派生案件は検証表のみ受領できます")
    else:
        validate_use(w, w["candidate"])
    w["accepted"] = dict(by="human", rev=w["rev"] + 1, artifact=result["artifact"],
                         basis=w["basis"], mode=result["mode"], note=note, signature=w["signature"])
    w.pop("permission", None)
    if result["mode"] == "trial":
        research.waiting(w, ["試算は受領済み。現行規定を待つ"])
    else:
        w.update(state="DONE", pending=[], reusable=dict(scope=w["scope"], artifact=w["edition"]))
        if w["parents"]:
            w["reusable"].update(observations=list(w["observed"]), approximation=w["upper"]["status"] == "supported")
