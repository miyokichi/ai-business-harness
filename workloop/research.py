"""Bind independently stored observations to competing, revisioned hypotheses."""
from decimal import Decimal
from collections import defaultdict

from harness import require, string
from . import inputs, planning, sources


def binding(o, hypothesis, slot, verdict, reason):
    return dict(**inputs.location(o, "値" if o["columns"] else "本文"),
                hypothesis=hypothesis, slot=slot, verdict=verdict, reason=reason)


def waiting(w, missing, *, permission=False):
    if permission:
        options = ["今回の範囲と版だけ参考比較を許可する。正式評価は保留",
                   "拒否して現行規定を待つ。比較表は作成しない"]
    else:
        options = ["指定資料を追加して再調査する", "別案や反例を追加して適用を見直す",
                   "資料が揃うまで判定を保留する"]
    w.update(state="WAIT", pending=missing, hold=dict(
        reason="、".join(missing), resume_on="該当する版の資料を追加するか、担当者が判断する",
        needs=missing, options=options, tried=[s["via"] for s in w["searches"][-2:]]))


def validate_claims(w, args, refs, rows, candidate):
    planning.fields(args, (), ("claims", "interpretation"))
    claims = args.get("claims", [])
    require(isinstance(claims, list), "claims は配列です")
    observations = {o["ref"]: o for o in rows}
    for claim in claims:
        planning.fields(claim, ("ref", "value", "unit", "slot", "quote"))
        ref, slot = string(claim, "ref"), string(claim, "slot")
        require(ref in refs and ref in observations, "提案の原文参照がありません")
        o = observations[ref]
        require(string(claim, "quote") in o["text"], "引用箇所を原資料で確認できません")
        inp = next((i for i in w["plan"]["model"]["inputs"] if i["key"] == slot), None)
        if inp and candidate:
            item = candidate["terms"].get(slot)
            require(item and item["ref"] == ref, "訂正前の値や採用対象外の欄は使えません")
        elif inp:
            item, _ = inputs.measurement(o, inp, w["scope"], w["plan"]["criterion"])
        else:
            item = inputs.limit(o, w)
            require(item and item["kind"] == slot, "この版では規定の用途または入力欄が不一致です")
        require(item and claim["value"] == item["raw"] and claim["unit"] == item["raw_unit"],
                "原資料の値・単位・範囲・値種別・項目と一致しません")


def uncovered(rows, scope, cond, terms):
    """Same-scope quantities omitted by the proposed measurement model."""
    labels = {label for inp in terms for label in inp["labels"]}
    for o in rows:
        cols = o["columns"]
        label = cols.get("項目") or cols.get("ラベル")
        if (inputs.csv_scope(cols, scope) and cols.get("値種別") == cond["kind"] and label
                and label not in labels and cols.get("単位") in inputs.SCALES and
                cond["unit"] in inputs.SCALES and
                inputs.SCALES[cols["単位"]][0] == inputs.SCALES[cond["unit"]][0]):
            yield label


def analyze(w, rows):
    m, c = w["plan"]["ids"]
    cond = w["plan"]["criterion"]
    scope, model = w["scope"], w["plan"]["model"]
    bound, missing, used = [], [], {}
    conflicts = []
    if not all(scope.values()):
        missing.append("依頼の製品・対象・モード・条件・変更を特定")
    if (not model["inputs"] or not all(cond[k] for k in ("comparison", "position", "kind", "quantity", "unit"))
            or cond["authority"] != "rule"):
        missing.append("仮説の計算対象・現行規定・適用条件を明確化")
    if any(h["kind"] in ("alternative", "condition", "counterexample") and
           not h["body"]["interpretation"] and h["id"] not in w.get("resolutions", {})
           for h in w["hypotheses"]):
        missing.append("未解釈の対立仮説に対する調査・根拠付き回答")
    sources_by_id = {o["ref"]: o for o in rows}
    rules = defaultdict(list)
    for o in rows:
        if o["columns"]:
            continue
        rule = inputs.limit(o, w)
        if rule:
            rules[rule["kind"]].append(rule)
            current = rule["kind"] == "limit"
            bound.append(binding(o, c, "limit", "support" if current else "outside",
                                 "現行条件・対象と一致" if current else "旧版は参考比較に限定"))
            if not current:
                bound.append(binding(o, c, "reference", "support", "限定許可が必要な参考値"))
        else:
            bound.append(binding(o, c, "limit", "undecided", "適用版・対象・比較方向を示す規定として未確定"))
    for slot, options in rules.items():
        if len({r["value"] for r in options}) > 1:
            conflicts.append(slot + " の規定値が競合")
    rule = (rules["limit"] or rules["reference"] or [None])[0]
    for inp in model["inputs"]:
        slot, options = inp["key"], []
        for o in rows:
            if not o["columns"]:
                continue
            item, reason = inputs.measurement(o, inp, scope, cond)
            if item:
                options.append(item)
            bound.append(binding(o, m, slot, "support" if item else "outside", reason))
        if not options:
            missing.append(f"{slot} の{inp['kind']}と単位・適用範囲")
        elif len(options) > 1:
            conflicts.append(slot + " の同一範囲に複数の観測。版と採用対象の確認")
        else:
            used[slot] = options[0]
    for label in uncovered(rows, scope, cond, model["inputs"]):
        missing.append(f"同一条件の {label} が入力一覧にない。仮説と内訳を再確認")
    sensitivity = method = new_span = None
    assumptions = model["assumptions"]
    selected = m
    for inp in model["inputs"]:
        if inp["coverage"] != "series" or inp["key"] not in used:
            continue
        item = used[inp["key"]]
        row = sources_by_id[item["ref"]]
        count = inputs.stage_count(row)
        methods = [(o, info) for o in rows if (info := inputs.coverage(o, row, count))]
        if len(methods) == 1:
            proof, method = methods[0]
            selected_span = method["interpretation"]
            item["multiplier"] = method["multiplier"]
            item["position"] = method["position"]
            candidates = [(m, "all")] + [(h["id"], h["body"]["interpretation"])
                                          for h in w["hypotheses"] if h["body"].get("interpretation")]
            for hid, interpretation in candidates:
                verdict = "support" if interpretation == selected_span else "contradict"
                bound.append(binding(proof, hid, "method", verdict, method["reason"]))
            selected = next((hid for hid, span in candidates if span == selected_span), None)
            if not selected:
                new_span = dict(method=method, row=row["ref"], hypothesis=m)
                missing.append("測定端子は1段分。1段の仮説を追加して再照合")
            elif selected_span == "one":
                assumptions = [s for s in assumptions if "全体を覆う" not in s]
                assumptions.append("同一仕様の各段の抵抗を同じとみなし、1段分に直列段数を掛ける")
        else:
            missing.append("対象欄と版が一致する計測法の測定端子・段数を確認")
            bound.append(binding(row, m, "method", "undecided", missing[-1]))
            if len(methods) > 1:
                conflicts.append("複数の計測法が候補")
            if count and len(used) == len(model["inputs"]):
                rest = sum(Decimal(v["value"]) for k, v in used.items() if k != inp["key"])
                value = Decimal(item["value"])
                totals = {"all": rest + value, "one": rest + count * value}
                flips = None
                if rule:
                    limit = Decimal(rule["value"])
                    flips = len({t <= limit if cond["comparison"] == "<=" else t >= limit
                                 for t in totals.values()}) > 1
                sensitivity = dict(totals={k: inputs.fmt(v) for k, v in totals.items()},
                                   unit=cond["unit"], changes_decision=flips,
                                   note="解釈による感度のみ。試算表・正式判定には使えない")
    additional_refs = []
    for slot, item in used.items():
        observed = sources_by_id[item["ref"]]
        correction, error = inputs.correction(observed, item, method if item.get("position") ==
                                              (method or {}).get("position") else None, rows, scope)
        if error:
            conflicts.append(slot + " " + error)
        if correction:
            for b in bound:
                if b["ref"] == observed["ref"] and b["slot"] == slot:
                    b.update(verdict="outside", reason="訂正された旧値。測定範囲の裏付けのみ継続")
            bound.append(binding(sources_by_id[correction["ref"]], selected or m, slot, "support",
                                 "転記値だけを差し替え、測定方法と対象は不変"))
            additional_refs.append(observed["ref"])
            used[slot] = correction
    if not rule:
        missing.append("適用できる現行規定または許可対象の参考規定")
    return dict(bindings=bound, conflicts=conflicts, missing=missing, sensitivity=sensitivity, new_span=new_span,
                candidate=None if missing or conflicts else
                dict(model=selected, criterion=c, method=method, terms=used, limit=rule,
                     additional_refs=additional_refs,
                     mode="formal" if rule["kind"] == "limit" else "trial", scope=scope,
                     assumptions=assumptions, comparison=cond["comparison"], unit=cond["unit"]))


def fit(w, args, refs, manifest):
    from .delivery import retire
    rows = sources.active(w)
    analysis = analyze(w, rows)
    candidate = analysis["candidate"]
    validate_claims(w, args, refs, rows, candidate)
    if "interpretation" in args:
        method = (candidate or {}).get("method")
        require(method and method["ref"] in refs and method["interpretation"] == args["interpretation"],
                "測定端子から確認できる解釈と異なるか、計測法の参照がありません")
    complete = w["documents"] == manifest and any(s["via"] == "catalog" for s in w["searches"])
    before = w.pop("before_search", None) if complete else None
    if complete and w.get("signature") and (not candidate or sources.fingerprint(candidate) != w["signature"]):
        retire(w, "原資料または採用候補が変更")
    for k in ("hold", "trial_offer", "candidate", "sensitivity", "new_span"):
        w.pop(k, None)
    w.update(bindings=analysis["bindings"], conflicts=analysis["conflicts"])
    if analysis["sensitivity"]:
        w["sensitivity"] = analysis["sensitivity"]
    missing = analysis["missing"] + analysis["conflicts"]
    if not complete:
        w.update(state="COLLECT", pending=missing + ["未調査の資料を一覧で確認"])
    elif missing:
        if analysis["new_span"]:
            w["new_span"] = analysis["new_span"]
        waiting(w, missing)
    else:
        w["candidate"] = candidate
        signature = sources.fingerprint(candidate)
        if signature == w.get("signature") and before in ("DONE", "REVIEW", "PREPARE", "EXECUTE", "VERIFY"):
            w["state"] = before
            return
        if signature != w.get("signature"):
            w["basis"] += 1
            w["signature"] = signature
        if candidate["mode"] == "trial":
            if w.get("declined") == signature:
                waiting(w, ["参考比較を拒否済み。現行規定待ち"])
            elif w.get("accepted", {}).get("signature") == signature:
                waiting(w, ["試算は受領済み。現行規定待ち"])
            else:
                w["trial_offer"] = dict(**candidate["limit"], signature=signature,
                                        use="この対象・版での参考比較一回のみ", scope=w["scope"])
                waiting(w, ["現行規定が未入手。今回の参考比較だけ許可するか"], permission=True)
        else:
            w.update(state="PREPARE", pending=[])
