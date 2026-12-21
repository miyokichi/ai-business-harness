"""A reference trace, never an RC prediction, determines observed arrival time."""
from collections import defaultdict
from decimal import Decimal, DecimalException, localcontext
from fractions import Fraction
import math

from harness import Invalid, load, require, save, string
from . import delivery, inputs, planning, relations, research, sources

NOTICE = "条件付き予測の検証。受信要求は独立波形だけで判定。正式な配分・製品判定には使用不可"
REVIEW = "波形の条件、初回通過位置、要求と近似の分離を確認し、検証表を受領または差戻ししてください"


def sample(o, scope, changes):
    cols = o["columns"]
    change = cols.get("変更")
    if not (change in changes and o["doc"] and o["version"] and cols.get("行ID")
            and inputs.csv_scope(cols, scope, change)):
        return None
    time = [k for k in cols if k.startswith("時刻_")]
    voltage = [k for k in cols if k.startswith("電圧_")]
    if len(time) != 1 or len(voltage) != 1:
        return None
    t, v = time[0], voltage[0]
    return dict(**inputs.location(o, f"{t} / {v}"), change=change,
                ps=inputs.convert(cols[t], t.split("_")[1], "ps"),
                mv=inputs.convert(cols[v], v.split("_")[1], "mV"))


def threshold(spec):
    return Fraction(spec["final_mv"]) * Fraction(spec["percentage"]) / 100


def crossing(samples, level):
    for left, right in zip(samples, samples[1:]):
        lo, hi = Fraction(left["mv"]), Fraction(right["mv"])
        if lo < level <= hi:
            t1, t2 = Fraction(left["ps"]), Fraction(right["ps"])
            return t1 + (level - lo) * (t2 - t1) / (hi - lo), [left, right]
    raise Invalid("参照波形に初回通過がありません")


def collect(w):
    spec = w["upper"]["spec"]
    groups = defaultdict(list)
    versions = set()
    bound = []
    missing = []
    for o in sources.active(w):
        if not any(col.startswith("時刻_") for col in o["columns"]):
            continue
        point = sample(o, w["scope"], spec["variants"])
        if point:
            groups[point["change"]].append(point)
            versions.add((o["doc"], o["version"]))
        bound.append(research.binding(o, w["plan"]["ids"][1], "wave",
                                      "support" if point else "outside",
                                      "参照波形の対象・版・単位を確認" if point else "波形の対象・変更条件が異なる"))
    if len(versions) > 1:
        missing.append("参照波形の資料と版を統一")
    for key in spec["variants"]:
        points = groups[key]
        points.sort(key=lambda s: Decimal(s["ps"]))
        if (len(points) < 2 or len({p["ps"] for p in points}) != len(points)
                or Decimal(points[0]["ps"]) != 0 or Decimal(points[0]["mv"]) != Decimal(spec["initial_mv"])
                or Decimal(points[-1]["mv"]) != Decimal(spec["final_mv"])):
            missing.append(key + " の参照波形・時刻順・初期値・最終値を確認")
    return dict(groups), bound, missing


def fit(w, args, refs, manifest):
    planning.fields(args, ())
    upper = w["upper"]
    require(w["scope"] == upper["scope"], "上位仮説と検証対象が異なります")
    groups, bound, missing = collect(w)
    w["bindings"] = bound
    if manifest != w["documents"]:
        w.update(state="COLLECT", pending=["未確認の波形版を調査"])
        return
    w.pop("hold", None)
    active = {o["ref"] for o in sources.active(w)}
    if not set(upper["proof_refs"]) <= active:
        missing.append("接続・併用・時間要求の原資料を再確認")
    # A later contradictory document can coexist with the original proof.
    # Reapply the same applicability gates before any waveform is admitted.
    _, r_change, c_change, _ = upper["spec"]["variants"]
    r_scope = dict(w["scope"], target=upper["connection"]["path"], change=r_change)
    c_scope = dict(w["scope"], change=c_change)
    proof, gaps = relations.evidence(sources.active(w), r_scope, c_scope)
    if gaps or relations.proof_refs(proof) != upper["proof_refs"]:
        missing.extend(gaps or ["接続・併用条件・適用版が変わったため再調査"])
    if missing:
        if w.get("candidate"):
            delivery.retire(w, "参照波形または仕様の変更")
        if upper["status"] != "refuted":
            upper["status"] = "undecided" if any(groups.values()) else "untested"
        research.waiting(w, missing)
        return
    candidate = dict(mode="validation", scope=w["scope"], samples=groups, spec=upper["spec"],
                     predictions=upper["predictions"], trial_parents=upper["trial_parents"],
                     use=upper["use"], proof_refs=upper["proof_refs"], unit="ps", comparison="<=")
    signature = sources.fingerprint(candidate)
    before = w.pop("before_search", None)
    if w.get("signature") == signature and before in ("REVIEW", "DONE", "EXECUTE", "VERIFY", "PREPARE"):
        w["state"] = before
        return
    if w.get("candidate"):
        delivery.retire(w, "参照波形を更新")
    w.update(candidate=candidate, signature=signature, basis=w["basis"] + 1, state="PREPARE", pending=[])


def prepare(w, args):
    checks = delivery.check_plan(args, (*delivery.REQUIRED, "waveform"))
    c = w["candidate"]
    refs = sorted({p["ref"] for points in c["samples"].values() for p in points} | set(c["proof_refs"]))
    sources.originals(w, refs)
    w.update(state="EXECUTE", frozen=dict(candidate=c, signature=w["signature"], basis=w["basis"],
             rev=w["rev"] + 1, scope=w["scope"], refs=refs, checks=checks, assumptions=w["upper"]["assumptions"]))


def display(fraction):
    with localcontext() as ctx:
        ctx.prec = 45
        return inputs.fmt(Decimal(fraction.numerator) / Decimal(fraction.denominator))


def model_outcome(w, timing):
    if not all(row["within_tolerance"] for row in timing):
        return "refuted"
    # A corrected prediction can be compared with the old trace. Fitting the
    # same evidence after refutation cannot by itself restore the model.
    past = w.get("reassessments", [])
    if any(repair["previous_status"] == "refuted" for repair in past):
        known = past[-1]["known_waveforms"]
        if any([point["doc"], point["version"]] in known for row in timing for point in row["bracket"]):
            return "undecided"
    return "supported"


def restrictions(w, candidate):
    notes = [candidate["use"], "検証した条件の外へ近似を一般化しない"]
    if w.get("reassessments") and w["reassessments"][-1]["after_observation"]:
        notes.append("既知の波形での事後比較。予測を修正した後の独立検証とは区別する")
    return notes


def execute(w):
    c = w["frozen"]["candidate"]
    require(sources.fingerprint(c) == w["signature"], "波形・予測の基準版が異なります")
    sources.originals(w, w["frozen"]["refs"])
    spec = c["spec"]
    level = threshold(spec)
    deadline = Fraction(spec["deadline_ps"])
    timing = []
    for pred in c["predictions"]:
        label = pred["change"]
        observed, bracket = crossing(c["samples"][label], level)
        error = abs(pred["ps"] - float(observed))
        timing.append(dict(change=label, bracket=bracket, observed_ps=display(observed),
                           predicted_ps=pred["ps"], margin_ps=display(deadline-observed),
                           within_requirement=observed <= deadline, error_ps=error,
                           within_tolerance=error <= float(spec["tolerance_ps"])))
    w["edition"] += 1
    w.update(result=dict(
        mode="validation", artifact=w["edition"], basis=w["basis"], signature=w["signature"],
        timing=timing, scope=c["scope"], unit="ps", comparison="<=", spec=spec, threshold_mv=display(level),
        requirement="範囲内" if all(r["within_requirement"] for r in timing) else "超過",
        model_status=model_outcome(w, timing),
        notice=NOTICE, review=REVIEW, holds=restrictions(w, c),
        trial_parents=c["trial_parents"]), state="VERIFY")


def check_interpolation(samples, level):
    """Independent computation from adjacent samples using decimal weights."""
    with localcontext() as ctx:
        ctx.prec = 70
        i = next(i for i, p in enumerate(samples) if Decimal(p["mv"]) >= level)
        a, b = samples[i - 1], samples[i]
        lo, hi = Decimal(a["mv"]), Decimal(b["mv"])
        time = ((hi-level) * Decimal(a["ps"]) + (level-lo) * Decimal(b["ps"])) / (hi-lo)
        return time, [a, b]


def inspect_timing(w, result):
    f = w["frozen"]
    c, spec = f["candidate"], f["candidate"]["spec"]
    rows = result.get("timing", [])
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        rows = []
    checks = []
    fresh = sources.originals(w, f["refs"])
    reconstructed = defaultdict(list)
    for o in fresh.values():
        if point := sample(o, c["scope"], spec["variants"]):
            reconstructed[point["change"]].append(point)
    for points in reconstructed.values():
        points.sort(key=lambda x: Decimal(x["ps"]))
    checks.append(delivery.outcome("source", dict(reconstructed) == c["samples"] and result.get("spec") == spec,
                                   sorted(fresh), f["refs"]))
    names = [r.get("change") for r in rows]
    checks.append(delivery.outcome("coverage", names == spec["variants"], names, spec["variants"]))
    level = Decimal(spec["final_mv"]) * Decimal(spec["percentage"]) / 100
    conditions = dict(scope=c["scope"], unit="ps", comparison="<=", threshold_mv=inputs.fmt(level))
    actual = {k: result.get(k) for k in conditions}
    checks.append(delivery.outcome("conditions", conditions == actual, actual, conditions))
    recorded, recomputed = [], []
    correct_wave = correct_math = names == spec["variants"]
    for i, pred in enumerate(c["predictions"]):
        row = rows[i] if i < len(rows) else {}
        t, bracket = check_interpolation(reconstructed[pred["change"]], level)
        ratio = float(spec["percentage"]) / 100
        predicted = math.log(1 / (1 - ratio)) * (pred["R_ohm"] * pred["C_fF"]) / 1000
        error = abs(float(t) - predicted)
        deadline = Decimal(spec["deadline_ps"])
        within, close = t <= deadline, error <= float(spec["tolerance_ps"])
        recomputed.append(dict(bracket=bracket, within_requirement=within, within_tolerance=close))
        try:
            observed = Decimal(row["observed_ps"])
            correct_wave &= abs(t - observed) < Decimal("1e-20") and bracket == row.get("bracket")
        except (KeyError, TypeError, ValueError, DecimalException):
            correct_wave = False
        try:
            correct_math &= (math.isclose(predicted, row["predicted_ps"], rel_tol=1e-12) and
                             math.isclose(error, row["error_ps"], rel_tol=1e-12, abs_tol=1e-12) and
                             abs((deadline - t) - Decimal(row["margin_ps"])) < Decimal("1e-20")
                             and within is row["within_requirement"] and close is row["within_tolerance"])
        except (KeyError, TypeError, ValueError, OverflowError, DecimalException):
            correct_math = False
        recorded.append(dict(change=pred["change"], ps=inputs.fmt(t), error_ps=error))
    checks.append(delivery.outcome("waveform", correct_wave, recorded, "隣接点の重みによる初回通過の再計算"))
    checks.append(delivery.outcome("arithmetic", correct_math, recorded, "予測式・要求差・絶対誤差を再計算"))
    expected = dict(mode="validation", notice=NOTICE, artifact=w["edition"], signature=f["signature"],
                    trial_parents=c["trial_parents"], review=REVIEW, basis=w["basis"],
                    requirement="範囲内" if all(r["within_requirement"] for r in recomputed) else "超過",
                    model_status=model_outcome(w, recomputed))
    actual = {k: result.get(k) for k in expected}
    disclosed = actual == expected and result.get("holds") == restrictions(w, c)
    checks.append(delivery.outcome("disclosure", disclosed, actual, expected))
    return checks


def verify(db, w):
    result = w["result"]
    delivery.record_checks(w, inspect_timing(w, result))
    if w["state"] != "REVIEW":
        return
    upper = w["upper"]
    status = result["model_status"]
    upper["status"] = status
    upper["causes"] = (["個別変更での抽出値を併用時も維持する前提", "駆動の非線形性または分布定数の無視"]
                       if status == "refuted" else [])
    upper["next_observations"] = (["併用版のRとCを再抽出し単独時と比較", "駆動点と中間節点の過渡応答を同時観測"]
                                  if status == "refuted" else [])
    if status == "undecided":
        upper["next_observations"] = ["旧反証を保留。訂正後の予測を固定してから別版の独立波形で再検証"]
    w["observed"] = {r["change"]: {k: r[k] for k in ("bracket", "observed_ps", "within_requirement")}
                     for r in result["timing"]}
    upper["assessments"] = {r["change"]: "supported" if r["within_tolerance"] else "refuted"
                            for r in result["timing"]}
    for row in result["timing"]:
        w["bindings"].append(dict(hypothesis=w["plan"]["ids"][0], slot=row["change"],
                                  ref=row["bracket"][1]["ref"], row=row["bracket"][1]["row"],
                                  verdict="support" if row["within_tolerance"] else "contradict",
                                  reason=f"独立波形との差 {row['error_ps']:.6g} ps"))
    for parent in w["parents"]:
        p = load(db, parent)
        p.setdefault("feedback", {})[w["id"]] = dict(status=status, artifact=w["edition"], scope=w["scope"],
            assessment=upper["assessments"], next_observations=upper["next_observations"],
            requirement=result["requirement"], reason="独立波形で近似を検証。局所の観測と配分は維持")
        save(db, p, dict(action="feedback", child=w["id"], status=status), "system")


def diagnose(db, w, args, refs, actor):
    """A proposed repair is not another observation or a successful revalidation."""
    planning.fields(args, ("causes", "observations", "revision"), ("change", "direction"))
    planning.words(args["causes"], "原因候補")
    planning.words(args["observations"], "識別する観測")
    string(args, "revision")
    u = w["upper"]
    require(u["status"] == "refuted" and w.get("observed"), "近似の反証記録が必要です")
    failed = [{o["ref"] for o in w["observed"][label]["bracket"]}
              for label, status in u["assessments"].items() if status == "refuted"]
    require(any(pair <= set(refs) for pair in failed), "反証した波形の通過前後の2点を参照してください")
    if "direction" in args or "change" in args:
        label = string(args, "change")
        require(u["assessments"].get(label) == "refuted" and
                all(o["ref"] in refs for o in w["observed"][label]["bracket"]),
                "反証された変更記号と対応する通過前後の2点を指定してください")
        row = next(r for r in w["result"]["timing"] if r["change"] == label)
        direction = "earlier" if float(row["observed_ps"]) < row["predicted_ps"] else "later"
        require(args.get("direction") == direction,
                "誤差の向きを再確認してください。観測時刻が予測より小さいなら earlier、大きいなら later")
    sources.originals(w, refs)
    require(not any(item["revision"] == args["revision"] for item in u.get("diagnoses", [])),
            "同じ修正案が登録済みです")
    suggestion = dict(**args, refs=refs, by=actor, rev=w["rev"] + 1, status="untested")
    u.setdefault("diagnoses", []).append(suggestion)
    u["causes"] = args["causes"]
    u["next_observations"] = args["observations"]
    for parent in w["parents"]:
        p = load(db, parent)
        p["feedback"][w["id"]].update(revision=args["revision"], next_observations=args["observations"],
                                      causes=args["causes"], source_rev=w["rev"] + 1)
        save(db, p, dict(action="diagnosis", child=w["id"], source_rev=w["rev"] + 1), "system")
