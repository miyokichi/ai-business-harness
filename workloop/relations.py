"""Check a proposed common failure mode before instantiating a validation case."""
import json
import math
import re

from harness import load, require, save, string
from . import inputs, planning, sources


def peers(db, w):
    if not w.get("accepted") or w["parents"] or w["state"] not in ("DONE", "WAIT"):
        return []
    results = []
    for body, in db.execute("SELECT body FROM items WHERE id<>? ORDER BY id", (w["id"],)):
        p = json.loads(body)
        if (p.get("inbox") != w["inbox"] or p["parents"] or not p.get("accepted")
                or p["state"] not in ("DONE", "WAIT")):
            continue
        if {p["result"]["unit"], w["result"]["unit"]} != {"Ω", "fF"}:
            continue
        if any(w["scope"][k] != p["scope"][k] for k in ("product", "mode", "condition")):
            continue
        results.append({**{k: p[k] for k in ("id", "rev", "purpose", "accepted", "scope", "pending")},
                        "measurement": {k: p["result"][k] for k in ("total", "unit", "mode", "artifact")},
                        "previous": w.get("relations", {}).get(p["id"]) or p.get("relations", {}).get(w["id"])})
    return results


def needed(w, candidates, manifest):
    if w["documents"] != manifest:
        return []
    result = []
    for p in candidates:
        relation = p["previous"]
        if relation and (relation.get("child") or relation["manifest"] == sources.fingerprint(manifest)):
            continue
        result.append(p["id"])
    return result


def unique(values):
    items = list(values)
    return items[0] if len(items) == 1 else None


def find_connection(rows, r, c):
    path, terminal = r["target"], c["target"]
    first, second = r["change"], c["change"]
    pattern = (r"経路\s*" + inputs.token(path) + r"を経由した先が受信側端子\s*" +
               inputs.token(terminal) + r"である")
    unchanged = (r"変更案\s*" + inputs.token(first) + r"と(?:変更案)?\s*" +
                 inputs.token(second) + r"のどちらもこの接続を変更しない")
    destinations = [o for o in rows if inputs.mentions_scope(o["text"], r)
                    and re.search(r"経路\s*" + inputs.token(path) + r"を経由した先が受信側端子", o["text"])]
    route = unique(destinations)
    if route and re.search(pattern, route["text"]) and re.search(unchanged, route["text"]):
        return dict(path=path, terminal=terminal, source=inputs.location(route, "本文"))


def compatibility(rows, r, c):
    pattern = (r"製品\s*" + inputs.token(r["product"]) + r"の評価版\s*([\w.-]+?)では変更案\s*" +
               inputs.token(r["change"]) + r"と変更案\s*" + inputs.token(c["change"]) +
               r"を併用できる[。.]")
    matches = [(m[1], o) for o in rows if (m := re.search(pattern, o["text"]))]
    if len(matches) == 1 and not any(re.search(r"併用(?:できない|不可|禁止)", o["text"])
                                     and r["product"] in o["text"] and r["change"] in o["text"]
                                     and c["change"] in o["text"] for o in rows):
        both, o = matches[0]
        if both not in ("変更前", r["change"], c["change"]):
            return dict(change=both, source=inputs.location(o, "本文"))


def baseline(rows, r, c):
    resistance, capacitance = [], []
    for o in rows:
        cols = o["columns"]
        if (cols and inputs.csv_scope(cols, c, "変更前") and cols.get("値種別") == "抽出値"
                and cols.get("項目") == "端子合計" and cols.get("行ID") and o["doc"]):
            capacitance.append(inputs.reading(o, cols.get("値"), cols.get("単位"), "fF",
                                              cols["値種別"], c["target"], "値"))
        if cols or not inputs.mentions_scope(o["text"], r):
            continue
        pattern = (r"変更前の[^。]*から" + inputs.token(c["target"]) + r"に至る" +
                   inputs.token(r["target"]) + r"の経路抵抗は\s*(" + inputs.NUMBER + r")\s*(" + inputs.UNIT + ")")
        if match := re.search(pattern, o["text"]):
            resistance.append(inputs.reading(o, *match.groups(), "Ω", "抽出値", r["target"], "本文"))
    return unique(resistance), unique(capacitance)


def requirement(rows, r, c, both):
    number = "(" + inputs.NUMBER + ")"
    timing = (r"受信側端子\s*" + inputs.token(c["target"]) + r"で、時刻0の入力ステップから\s*" +
              number + r"\s*ps以内に最終電圧の\s*" + number + r"\s*%以上に初めて到達")
    voltages = r"初期電圧は\s*" + number + r"\s*mV、最終電圧は\s*" + number + r"\s*mV"
    variants = ["変更前", r["change"], c["change"], both]
    if len(set(variants)) != 4:
        return None
    candidates = []
    for o in rows:
        body = o["text"]
        if not inputs.mentions_scope(body, c):
            continue
        m, volts = re.search(timing, body), re.search(voltages, body)
        if not (m and volts and all(s in body for s in
                                    ("変更前", r["change"]+"のみ", c["change"]+"のみ", both+"併用"))):
            continue
        errors = [(row, value[1]) for row in rows
                  if row["path"] == o["path"] and row["doc"] == o["doc"] and row["version"] == o["version"]
                  and "絶対値" in row["text"] and "線形補間" in row["text"]
                  and (value := re.search(r"各々で\s*" + number + r"\s*ps以下", row["text"]))]
        if len(errors) != 1:
            continue
        error_doc, tol = errors[0]
        deadline, percentage = m.groups()
        initial, final = volts.groups()
        if not (0 < inputs.number(percentage) < 100 and inputs.number(initial) == 0
                and inputs.number(final) > 0 and inputs.number(deadline) > 0):
            continue
        candidates.append(dict(deadline_ps=deadline, percentage=percentage, initial_mv=initial,
                               final_mv=final, tolerance_ps=tol, variants=variants,
                               timing=inputs.location(o, "本文"), tolerance=inputs.location(error_doc, "本文")))
    return unique(candidates)


def evidence(rows, r, c):
    md = [o for o in rows if not o["columns"] and o["version"] and o["doc"]]
    route = find_connection(md, r, c)
    ticket = compatibility(md, r, c)
    R0, C0 = baseline([o for o in rows if o["version"]], r, c)
    spec = requirement(md, r, c, ticket["change"]) if ticket else None
    missing = [msg for fact, msg in ((route, "接続と両変更後の接続維持を確認"),
                                      (ticket, "変更の併用可否を確認"), (R0, "変更前の経路抵抗"),
                                      (C0, "変更前の端子合計"), (spec, "全条件の受信要求と近似許容誤差")) if not fact]
    return dict(connection=route, compatibility=ticket, R0=R0, C0=C0, spec=spec), missing


def parent_input(w):
    c = w["candidate"]
    rows = list(c["terms"].values()) + ([c["method"]] if c["method"] else [])
    return dict(work_id=w["id"], rev=w["rev"], artifact=w["edition"], basis=w["basis"],
                mode=c["mode"], value=w["result"]["total"], unit=c["unit"], refs=sorted(o["ref"] for o in rows),
                locations=[{k: o[k] for k in ("ref", "doc", "version", "path", "row", "line", "column")}
                           for o in rows])


def predict(proof, r, c):
    spec = proof["spec"]
    k = -math.log1p(-float(spec["percentage"]) / 100)
    r0, c0 = proof["R0"], proof["C0"]
    R, C = float(r["value"]), float(c["value"])
    require(R > 0 and C > 0, "近似に使用する抵抗と容量は正値が必要です")
    predictions = []
    for label, resistance, load_value in zip(spec["variants"], (r0, r, r0, r), (c0, c0, c, c)):
        ohms, ff = float(resistance["value"]), float(load_value["value"])
        predictions.append(dict(change=label, R_ohm=ohms, C_fF=ff, ps=k * ohms * ff / 1000,
                                refs=(resistance.get("refs") or [resistance["ref"]]) +
                                     (load_value.get("refs") or [load_value["ref"]]) + [spec["timing"]["ref"]],
                                status="untested"))
    budget = 1000 * float(spec["deadline_ps"]) / k
    constraints = dict(max_R_ohm=budget/C, max_C_fF=budget/R, official=False,
                       reserve_ps=None, note="必要な設計余裕は未確定。要求境界を逆算した仮説で規定には使えない",
                       expression="R ≤ 1000 × (期限ps − 余裕ps) / (−ln(1 − 到達率) × C[fF])")
    return predictions, constraints


def proof_refs(proof):
    return sorted([proof["connection"]["source"]["ref"], proof["compatibility"]["source"]["ref"],
                   proof["R0"]["ref"], proof["C0"]["ref"], proof["spec"]["timing"]["ref"],
                   proof["spec"]["tolerance"]["ref"]])


def relate(db, w, args, actor, manifest, refs):
    from .core import fresh
    from .dependencies import require_current
    planning.fields(args, ("peer", "peer_rev", "mechanism", "assumptions", "alternative",
                           "prediction", "falsify", "test", "method"))
    for k in ("peer", "mechanism", "alternative", "prediction", "falsify", "test"):
        string(args, k)
    planning.words(args["assumptions"], "assumptions")
    require(args["method"] == "first_order_rc", "未対応の物理モデル。候補の記録のみ可能です")
    peer = load(db, args["peer"])
    require(peer and type(args["peer_rev"]) is int and peer["rev"] == args["peer_rev"]
            and args["peer"] in needed(w, peers(db, w), manifest), "相手の版または関係の状態を再確認してください")
    r, c = (w, peer) if w["result"]["unit"] == "Ω" else (peer, w)
    proof, missing = evidence(sources.active(w), r["scope"], c["scope"])
    proposal = {k: v for k, v in args.items() if k not in ("peer", "peer_rev")}
    relation = dict(by=actor, rev=w["rev"] + 1, peer_rev=peer["rev"], proposal=proposal,
                    manifest=sources.fingerprint(manifest), status="waiting", missing=missing,
                    resume_on="接続台帳・変更管理情報・該当条件の要求と変更前観測を照合")
    w.setdefault("relations", {})[peer["id"]] = relation
    if missing:
        return
    cited = proof_refs(proof)
    require(set(refs) <= set(cited), "関係の証明に使えない参照が含まれています")
    sources.originals(w, cited)
    for parent in (r, c):
        require_current(db, parent)
        sources.originals(parent, parent["frozen"]["refs"])
    spec = proof["spec"]
    scope = dict(c["scope"], change=proof["compatibility"]["change"])
    identity = sources.fingerprint(["first_crossing", scope, r["scope"]["target"], spec["variants"],
                                    "linear_interpolation", args["method"]])
    child_id = "D-" + identity[:12]
    relation.update(child=child_id, status="derived", refs=cited)
    old = load(db, child_id)
    if old:
        require(old.get("identity") == identity, "派生IDが既に使用されています")
        return
    R, C = parent_input(r), parent_input(c)
    predictions, constraints = predict(proof, R, C)
    goal = (f"製品{scope['product']}の{scope['mode']}モード、条件{scope['condition']}。"
            f"経路{r['scope']['target']}と端子{scope['target']}に変更案{scope['change']}を併用した際の"
            f"{spec['percentage']}%到達時間と近似精度を独立参照波形で確認する")
    child = fresh(child_id, goal, w["inbox"])
    child.update(identity=identity, origin="model", parents={p["id"]: p["rev"] for p in (r, c)},
                 upper={**proposal, **proof, "by": actor, "status": "untested", "scope": scope,
                        "inputs": {"resistance": R, "load": C}, "proof_refs": cited,
                        "trial_parents": [p["work_id"] for p in (R, C) if p["mode"] == "trial"],
                        "use": "親の試算値は条件付き予測に限定。要求判定は独立波形のみ",
                        "assumptions": list(dict.fromkeys(args["assumptions"] + [
                            "初期電圧ゼロ", "時刻ゼロのステップ入力", "個別変更でのRとCが併用時にも維持される"])),
                        "predictions": predictions, "constraints": constraints,
                        "frozen_before_observation": not any("時刻_ps" in o["columns"] for o in sources.active(w))})
    save(db, child, dict(action="derived", from_work=w["id"], proposal=args, evidence_refs=cited), "system")
