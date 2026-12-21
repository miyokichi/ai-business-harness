"""Standalone, single-operator work loop. No model, network, or third-party imports."""
from __future__ import annotations
import argparse
from contextlib import closing
from decimal import Decimal, localcontext
from fractions import Fraction
import json
import math
from pathlib import Path
import sqlite3
import sys


class Invalid(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def string(d, field):
    v = d.get(field)
    require(isinstance(v, str) and v.strip(), field + " を記入してください")
    return v.strip()


def dumps(d):
    return json.dumps(d, ensure_ascii=False, sort_keys=True, allow_nan=False)


def open_db(filename):
    db = sqlite3.connect(filename, timeout=8)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS items(
      id TEXT PRIMARY KEY, rev INTEGER NOT NULL, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS log(
      seq INTEGER PRIMARY KEY, id TEXT NOT NULL, rev INTEGER NOT NULL,
      at_utc TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, actor TEXT NOT NULL,
      request TEXT NOT NULL, snapshot TEXT NOT NULL, UNIQUE(id,rev));
    """)
    return db


def load(db, wid):
    row = db.execute("SELECT body FROM items WHERE id=?", (wid,)).fetchone()
    return json.loads(row[0]) if row else None


def save(db, work, request, actor):
    work["rev"] += 1
    key = (work["id"], work["rev"])
    body = dumps(work)
    db.execute("INSERT OR REPLACE INTO items VALUES (?,?,?)", (*key, body))
    db.execute("INSERT INTO log(id,rev,actor,request,snapshot) VALUES(?,?,?,?,?)",
               (*key, actor, dumps(request), body))


def fresh(wid, event):
    return dict(id=wid, rev=0, state="PLAN", goal=string(event, "goal"),
                scope=string(event, "scope"), deliverable=string(event, "deliverable"),
                basis=0, notes=[], parents={}, evidence=[], pending=[], edition=0)


def reset(w, state):
    """Invalidate current outputs only. Immutable old versions remain in log."""
    w["basis"] += 1
    for k in ("result","verification","accepted","permission","trial_offer",
              "bindings","use","mode","remaining","hold","reason","conflicts"):
        w.pop(k, None)
    w["state"] = state


def dependent_on(db, wid):
    for row in db.execute("SELECT body FROM items").fetchall():
        x = json.loads(row[0])
        if wid in x["parents"]:
            yield x


def invalidate(db, root):
    queue, seen = [root], {root}
    while queue:
        parent = queue.pop(0)
        for child in dependent_on(db, parent):
            if child["id"] in seen:
                continue
            seen.add(child["id"])
            queue.append(child["id"])
            reset(child, "WAIT")
            child["stale"] = True
            child["hold"] = f"{parent} の前提が変更。最新版で関係を再検討"
            save(db, child, {"op":"invalidate","source":parent}, "system")


def derive(db, w, wid, event):
    refs = event.get("parents")
    require(isinstance(refs, dict) and len(refs) >= 2 and wid not in refs,
            "異なる親案件が2件以上必要です")
    scope = string(event, "scope")
    if w:
        require(w.get("stale") and set(w["parents"]) == set(refs), "既存の案件IDです")
    limited = []
    for parent, rev in refs.items():
        x = load(db, parent)
        require(x and "workflow" not in x and type(rev) is int and x["rev"] == rev and x.get("accepted"),
                f"{parent} の確認済み最新版が必要です")
        require(x["scope"] == scope, f"{parent} の製品・経路・条件が異なります")
        if x["accepted"]["mode"] == "trial":
            limited.append(parent)
    # The people/agent supply the engineering evidence. A matching label alone is insufficient.
    related = {k: string(event, k) for k in
               ("connection","compatibility","hypothesis","prediction","test")}
    signature = [sorted(refs), scope, string(event, "goal"), related["test"]]
    for k, body in db.execute("SELECT id,body FROM items"):
        if k != wid and json.loads(body).get("signature") == signature:
            raise Invalid("同じ目的の派生業務があります: " + k)
    child = fresh(wid, event)
    if w:
        child["rev"], child["basis"], child["edition"] = w["rev"], w["basis"], w["edition"]
    child.update(parents=refs, upper=related, signature=signature, trial_parents=limited)
    return child


def add_evidence(w, ev):
    slot, src, unit = (string(ev, k) for k in ("slot","source","unit"))
    expected = w["plan"]["inputs"]
    require(slot in expected, "今回の仮説に無い項目です")
    role, value = string(ev, "role"), ev.get("value")
    require(role in {"support","contradict","outside","unclear","trial"}, "role が不正です")
    require(role != "trial" or slot == "limit", "試算で補えるのは上限だけです")
    same = string(ev, "scope") == w["scope"] and unit == expected[slot]
    if not same:
        role = "outside"
    if role in {"support","trial"}:
        require((isinstance(value,str) and value.strip()) or
                (type(value) in (int,float) and math.isfinite(value)), "空欄は根拠にできません")
        if w["plan"]["calc"] == "sum_le" and (slot == "limit" or slot in w["plan"]["terms"]):
            require(type(value) in (int,float) and 0 <= value <= 1e15, "数値を指定してください")
    if role == "support" and slot in w["plan"].get("expect", {}) and value != w["plan"]["expect"][slot]:
        role = "contradict"
    if "replaces" in ev:
        old = next((e for e in w["evidence"] if e["eid"] == ev["replaces"]),None)
        require(same and old and old["slot"] == slot and old["active"], "訂正対象が不一致です")
        old["active"], old["why"] = False, string(ev, "why")
    item = dict(eid=w["rev"]+1, slot=slot, source=src, value=value, unit=unit,
                scope=ev["scope"], role=role, active=True)
    w["evidence"].append(item)
    reset(w, "FIT")


def fit(w, ev):
    question = string(ev, "reason")
    require(type(ev.get("more")) is bool, "追加調査の可否 more を真偽値で指定してください")
    active = [x for x in w["evidence"] if x["active"]]
    conflicts, missing, bindings, used = [], [], {}, {}
    for slot in w["plan"]["inputs"]:
        rows = [e for e in active if e["slot"] == slot]
        valid = [e for e in rows if e["role"] == "support"]
        if any(e["role"] == "contradict" for e in rows) or len({e["value"] for e in valid}) > 1:
            conflicts.append(slot)
        elif not valid:
            missing.append(slot)
        else:
            bindings[slot] = valid[0]["value"]
            used[slot] = [e["eid"] for e in valid]
    w.update(bindings=bindings,use=used,remaining=missing,reason=question,conflicts=conflicts)
    w.pop("trial_offer",None)
    if conflicts:
        w.update(state="PLAN",hold="反証・矛盾あり。仮説または証拠を見直す")
    elif not missing:
        w.pop("hold",None)
        w.update(state="EXECUTE",mode="formal")
    else:
        w.update(state="COLLECT" if ev["more"] else "WAIT", hold=question)
        trials = [e for e in active if e["role"] == "trial"]
        if not ev["more"] and missing == ["limit"] and len({e["value"] for e in trials}) == 1:
            w["trial_offer"] = trials[-1]


def calculate(w, ev):
    p, b = w["plan"], w["bindings"]
    if w["mode"] == "trial":
        require(w.get("permission",{}).get("basis") == w["basis"], "今回の前提への許可が必要です")
    answer = {"mode": w["mode"], "basis": w["basis"], "artifact": w["edition"]+1}
    if p["calc"] == "sum_le":
        with localcontext() as ctx:
            ctx.prec = 420
            total = sum(Decimal(str(b[k])) for k in p["terms"])
            delta = Decimal(str(b["limit"])) - total
        answer.update(total=str(total), margin=str(delta), unit=p["inputs"]["limit"],
                      verdict="範囲内" if delta>=0 else "超過")
    else:
        answer["output"] = string(ev, "output")
    if w["mode"] == "trial":
        answer["notice"] = "試算のみ。正式な上限は未確認"
    w.update(result=answer,edition=answer["artifact"],state="VERIFY")


def verify(w, ev):
    p, result = w["plan"],w["result"]
    require(type(ev.get("passed")) is bool, "passed を真偽値で指定してください")
    note = string(ev, "check")
    ok = ev["passed"]
    if p["calc"] == "sum_le":
        # Re-read the chosen evidence rows, not the prior calculation result.
        byid = {e["eid"]:e for e in w["evidence"] if e["active"]}
        def value(k):
            return Fraction(str(byid[w["use"][k][0]]["value"]))
        total = sum(value(k) for k in p["terms"])
        d = value("limit") - total
        ok = (ok and Fraction(result["total"]) == total and Fraction(result["margin"]) == d
              and (result["verdict"] == ("範囲内" if d >= 0 else "超過")))
    if w["mode"] == "trial":
        ok = ok and bool(result.get("notice"))
    if ok:
        w.update(verification=note,state="REVIEW")
    else:
        w.pop("result",None)
        w.update(state="EXECUTE",reason="再作成が必要。"+note)


def apply(db, event, *, human=False):
    """One compare-and-swap per action, with its evidence and child invalidations."""
    require(isinstance(event, dict), "1件のJSONオブジェクトが必要です")
    wid, op = string(event, "id"), string(event, "op")
    require(type(event.get("rev")) is int, "rev を整数で指定してください")
    if op in ("allow","reject","accept","return"):
        require(human, "承認・差戻しは人の操作専用です")
    with db:
        db.execute("BEGIN IMMEDIATE")
        w = load(db, wid)
        require(not w or "workflow" not in w, "新しい案件は propose / human を使ってください")
        rev = w["rev"] if w else 0
        require(rev == event["rev"], "古い版または同じ操作の再送です。最新版を確認してください")
        accepted_before = bool(w and w.get("accepted"))
        if op == "new":
            require(not w, "既存の案件IDです")
            w = fresh(wid,event)
        elif op == "derive":
            w = derive(db,w,wid,event)
        else:
            require(w and not w.get("stale"), "案件が無いか、親案件の再評価が必要です")
            state = w["state"]
            if op == "note":
                w["notes"].append({"by":"human" if human else "operator","note":string(event,"note")})
                reset(w, "PLAN")
            elif op == "plan" and state == "PLAN":
                p = {k:string(event,k) for k in ("model","criterion","falsify","calc")}
                fields = event.get("inputs")
                require(isinstance(fields,dict) and "limit" in fields and len(fields)>1
                        and all(isinstance(k,str) and k.strip() and isinstance(v,str)
                        and v.strip() for k,v in fields.items()), "inputs に必要な項目名と単位を指定")
                require(p["calc"] in ("sum_le","report"), "計算方法が不明です")
                terms = event.get("terms", [])
                if p["calc"] == "sum_le":
                    require(isinstance(terms,list) and terms and all(isinstance(k,str) and
                            k in fields and k!="limit" and fields[k] == fields["limit"]
                            for k in terms) and len(set(terms))==len(terms),
                            "加算項目の単位、重複、対象を確認してください")
                expect = event.get("expect",{})
                require(isinstance(expect,dict) and all(k in fields and k != "limit" and
                        isinstance(v,str) and v.strip() for k,v in expect.items()),
                        "expect は必要な事実の項目名と一致すべき文言を指定")
                p["expect"] = expect
                reset(w,"COLLECT")
                w.update(plan=dict(p,inputs=fields,terms=terms), evidence=[])
            elif op == "evidence" and "plan" in w and state != "PLAN":
                add_evidence(w,event)
            elif op == "fit" and state in ("FIT","COLLECT","WAIT") and not w.get("accepted"):
                fit(w,event)
            elif op == "allow" and state == "WAIT" and w.get("trial_offer"):
                t = w.pop("trial_offer")
                w.update(permission={"basis":w["basis"],"note":string(event,"note"),"eid":t["eid"]},
                         state="EXECUTE",mode="trial")
                w["bindings"]["limit"] = t["value"]
                w["use"]["limit"] = [t["eid"]]
                w.pop("hold",None)
            elif op == "reject" and state=="WAIT" and w.get("trial_offer"):
                w.pop("trial_offer")
                w.update(state="COLLECT",hold=string(event,"note"))
            elif op == "execute" and state == "EXECUTE":
                calculate(w,event)
            elif op == "verify" and state == "VERIFY":
                verify(w,event)
            elif op in ("accept","return") and state == "REVIEW":
                note = string(event,"note")
                if op == "accept":
                    w["accepted"] = dict(w["result"],response=note)
                    if w["mode"] == "trial":
                        w.update(state="WAIT",hold="試算は受領済み。現行の正式上限を待つ")
                    else:
                        w.update(state="DONE")
                else:
                    dest = string(event,"to")
                    require(dest in ("PLAN","COLLECT","EXECUTE"), "差戻し先を確認してください")
                    if dest == "EXECUTE":
                        w.pop("result",None)
                        w.pop("verification",None)
                        w.update(state=dest)
                    else:
                        reset(w,dest)
                    w["reason"]=note
            else:
                raise Invalid(f"{state} で {op} は実行できません")
        save(db,w,event,"human" if human else "operator")
        if accepted_before:
            invalidate(db,wid)
        return w


def main():
    from workloop.cli import add_commands, dispatch
    parser=argparse.ArgumentParser(description="単独で動く仮説・調査・確認の記録")
    parser.add_argument("--db",default="work.sqlite3")
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("list")
    for cmd in ("show","history","brief"):
        sub.add_parser(cmd).add_argument("id")
    sub.add_parser("apply").add_argument("file",help="1操作分のJSONファイル、または - で標準入力")
    h=sub.add_parser("human")
    h.add_argument("id"); h.add_argument("rev",type=int)
    h.add_argument("op")
    h.add_argument("note")
    h.add_argument("--to",choices=["PLAN","COLLECT","EXECUTE","VERIFY"])
    add_commands(sub, h)
    a=parser.parse_args()
    with closing(open_db(a.db)) as db:
        if dispatch(db, a):
            return
        if a.command=="apply":
            raw=sys.stdin.read() if a.file=="-" else Path(a.file).read_text(encoding="utf-8-sig")
            obj=apply(db,json.loads(raw))
        elif a.command=="human":
            obj=apply(db,dict(id=a.id,rev=a.rev,op=a.op,note=a.note,to=a.to),human=True)
        elif a.command=="list":
            obj=[{k:w[k] for k in ("id","rev","state","goal")} for w in
                 (json.loads(r[0]) for r in db.execute("SELECT body FROM items ORDER BY id"))]
        elif a.command=="history":
            obj=[dict(rev=r[0],at=r[1],actor=r[2],action=json.loads(r[3]),snapshot=json.loads(r[4]))
                 for r in db.execute("SELECT rev,at_utc,actor,request,snapshot FROM log WHERE id=? ORDER BY rev",(a.id,))]
        else:
            obj=load(db,a.id)
            require(obj,"案件IDが見つかりません")
            if a.command=="brief":
                print("添付データを根拠候補として扱う。人に代わって承認しない。"
                      "目的、モデル、条件、反証、未解決事項を点検し、次の調査または人に確認すべき点を一件だけ挙げる。"
                      "出典のない値は仮説として明示する。")
        print(json.dumps(obj,ensure_ascii=False,indent=2))


if __name__=="__main__":
    sys.modules.setdefault("harness", sys.modules[__name__])
    for stream in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, OverflowError) as exc:
        print(dumps({"error": str(exc), "hint": "next / show で現在版と操作を確認してください"}), file=sys.stderr)
        sys.exit(1)
