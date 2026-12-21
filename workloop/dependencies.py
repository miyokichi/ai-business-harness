"""Track precisely the observations used by a prediction and its verification."""
import json

from harness import load, require, save, string
from . import delivery, inputs, planning, relations, sources


def relevant(w, row, needs_links):
    c = w.get("candidate")
    if not c or not w.get("signature"):
        return True
    cols = row["columns"]
    if w["parents"]:
        if cols:
            return (cols.get("変更") in c["spec"]["variants"] and
                    inputs.csv_scope(cols, w["scope"], cols.get("変更"))
                    and (any(k.startswith("時刻_") for k in cols) or
                         (cols.get("変更") == "変更前" and cols.get("項目") == "端子合計")))
        # A later veto, route or timing specification need not use the old title.
        proof_docs = {o["doc"] for o in w["observations"] if o["ref"] in c["proof_refs"]}
        return row["doc"] in proof_docs or (
            w["scope"]["product"] in row["text"] and
            any(key in row["text"] for key in ("受信側端子", "変更前の", "併用")))
    if cols:
        return ("値" in cols and inputs.csv_scope(cols, w["scope"]) or
                (needs_links and inputs.csv_scope(cols, w["scope"], "変更前")))
    if needs_links and any(word in row["text"] for word in ("接続", "変更管理", "併用", "到達", "変更前")):
        return True
    rows = c["terms"].values()
    if "訂正" in row["heading"] and any(row["doc"] == item["doc"] and
                                         item.get("original_row", item["row"]) in row["text"] for item in rows):
        return True
    return bool(inputs.limit(row, w) or (c.get("method") and row["doc"] == c["method"]["doc"]))


def manifest(w, related):
    if not w.get("plan") and not w.get("stale"):
        return {}
    catalog = sources.inventory(w["inbox"])
    if not w.get("signature") or not w.get("candidate"):
        return catalog
    last = w["documents"]
    needs_links = any(not p["previous"] or not p["previous"].get("child") for p in related)
    # A partial text search enters FIT; keep the files it surveyed in scope
    # until the catalog pass has captured all matching and non-matching rows.
    scanning = (w["searches"][-1]["paths"] if w["state"] in ("FIT", "COLLECT")
                and w["searches"] and w["searches"][-1]["via"] == "text" else [])
    chosen = {}
    for name, sha in catalog.items():
        if name in last or name in scanning or any(
                relevant(w, o, needs_links) for o in sources.extract(w["inbox"], name, sha)):
            chosen[name] = sha
    return chosen


def require_current(db, w):
    """A frozen result cannot outrun an amendment still waiting in an inbox."""
    require(not w.get("stale") and w["documents"] == manifest(w, ()),
            "資料の版が変化しました。run / search で再調査してください")
    if w.get("frozen"):
        sources.originals(w, w["frozen"]["refs"])
    for parent_id in w["parents"]:
        parent = load(db, parent_id)
        require(parent and parent.get("accepted") and parent["state"] in ("WAIT", "DONE")
                and parent["documents"] == manifest(parent, ()),
                f"親案件 {parent_id} の資料と受領結果を先に再確認してください")
        old = next(item for item in w["upper"]["inputs"].values() if item["work_id"] == parent_id)
        sources.originals(parent, old["refs"])
        require(parent["result"]["total"] == old["value"], "親の計算値が変わりました")


def invalidate_predictions(db, parent, previous):
    """Do not walk through unrelated children, limits or independent trace observations."""
    if not previous or parent["parents"]:
        return
    current = parent.get("candidate")
    retained = set()
    if current:
        retained = {item["ref"] for item in current["terms"].values()}
        if current.get("method"):
            retained.add(current["method"]["ref"])
    for body, in db.execute("SELECT body FROM items").fetchall():
        child = json.loads(body)
        if parent["id"] not in child.get("parents", {}) or not child.get("upper", {}).get("inputs"):
            continue
        upper = child["upper"]
        old = next(item for item in upper["inputs"].values() if item["work_id"] == parent["id"])
        changed = set(old["refs"]) - retained
        if not changed:
            continue
        invalid = set(child.get("stale_predictions", []))
        for prediction in upper["predictions"]:
            if changed.intersection(prediction["refs"]):
                invalid.add(prediction["change"])
                prediction["status"] = "stale"
        if invalid == set(child.get("stale_predictions", [])):
            continue
        child["stale_predictions"] = [k for k in upper["spec"]["variants"] if k in invalid]
        upper["constraints"]["stale"] = sorted(set(upper["constraints"].get("stale", [])) |
                                               {"max_C_fF" if old["unit"] == "Ω" else "max_R_ohm"})
        if upper["status"] != "refuted":
            upper["status"] = "undecided"
        if child.get("verification", {}).get("passed"):
            child["retained_checks"] = [c for c in child["verification"]["checks"]
                                        if c["method"] in ("source", "waveform", "conditions")]
        message = f"{parent['id']} で参照値を訂正・再調査。影響した予測を保留"
        delivery.retire(child, message)
        child.update(stale=True, state="WAIT", pending=[message],
                     hold=dict(reason=message, resume_on="親の再確認と修正モデルの提案",
                               options=["併用時の再抽出", "別の近似を検討"], needs=sorted(changed)))
        save(db, child, dict(action="invalidate_predictions", parent=parent["id"],
                             affected=child["stale_predictions"], refs=sorted(changed)), "system")


def parent_updates(db, w):
    """Expose only received input versions to a suspended validation case."""
    if not w.get("stale"):
        return {}
    updates = {}
    for key in w["parents"]:
        p = load(db, key)
        if (p and p.get("inbox") == w["inbox"] and p.get("accepted")
                and p["state"] in ("WAIT", "DONE")):
            updates[key] = relations.parent_input(p)
    return updates


def reassess(db, w, args, actor, manifest):
    """Reopen the same test after an explicit, version-bound repair proposal."""
    planning.fields(args, ("parent_revs", "revision"))
    revision = string(args, "revision")
    versions = args["parent_revs"]
    updates = parent_updates(db, w)
    require(isinstance(versions, dict) and set(versions) == set(w["parents"]) == set(updates)
            and all(type(v) is int and v == updates[k]["rev"] for k, v in versions.items()),
            "全親案件の受領済みの最新版を指定してください")
    u = w["upper"]
    r, c = (load(db, u["inputs"][key]["work_id"]) for key in ("resistance", "load"))
    for parent, unit in ((r, "Ω"), (c, "fF")):
        require_current(db, parent)
        require(parent["result"]["unit"] == unit and all(
            parent["scope"][k] == u["scope"][k] for k in ("product", "mode", "condition")),
            "親の単位・製品・モード・条件が変わりました")
    require(r["scope"]["target"] == u["connection"]["path"] and
            c["scope"]["target"] == u["connection"]["terminal"] and
            [r["scope"]["change"], c["scope"]["change"]] == u["spec"]["variants"][1:3],
            "親の評価対象または変更条件が異なります")
    rows = []
    for name, digest in manifest.items():
        for entry in sources.extract(w["inbox"], name, digest):
            rows.append(entry)
            require(len(rows) <= 10000, "資料の行数を分けてください")
    proof, gaps = relations.evidence(rows, r["scope"], c["scope"])
    require(not gaps and relations.proof_refs(proof) == u["proof_refs"],
            "接続・併用許可・要求または変更前の根拠が変化しました。再確認してください")
    R, C = updates[r["id"]], updates[c["id"]]
    predictions, limits = relations.predict(proof, R, C)
    affected = w.pop("stale_predictions")
    for i, prior in enumerate(u["predictions"]):
        if prior["change"] not in affected:
            require(prior == predictions[i], "更新対象外の前提が変化しました")
            predictions[i] = prior
    known = sorted({(o["doc"], o["version"]) for o in rows + w["observations"]
                    if o["doc"] and o["version"] and any(k.startswith("時刻_") for k in o["columns"])
                    and inputs.csv_scope(o["columns"], u["scope"], o["columns"].get("変更"))})
    after_observation = bool(known) or not u["frozen_before_observation"]
    w.setdefault("reassessments", []).append(dict(
        by=actor, rev=w["rev"] + 1, revision=revision, affected=affected, parent_revs=versions,
        previous_edition=w["edition"], previous_status=u["status"], prior_inputs=u["inputs"],
        after_observation=after_observation, known_waveforms=[list(k) for k in known]))
    u.update(inputs={"resistance": R, "load": C}, predictions=predictions, constraints=limits,
             trial_parents=[p["work_id"] for p in (R, C) if p["mode"] == "trial"],
             frozen_before_observation=not after_observation,
             status="refuted" if u["status"] == "refuted" else "untested")
    for key in ("stale", "hold", "before_search"):
        w.pop(key, None)
    w.update(parents=versions, state="COLLECT" if w.get("plan") else "PLAN",
             pending=["訂正後の予測を独立波形と照合。既知の観測との一致だけで近似を再採用しない"])
