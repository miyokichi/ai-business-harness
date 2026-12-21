"""Run the fictional P7 scenario. All approvals are scripted and kept in demo data only."""
import argparse
from contextlib import closing
from math import log
from pathlib import Path
from harness import apply,open_db,load

SCOPE="製品A / P7 / 読出し / 条件K"
def new(goal):
    return dict(goal=goal,scope=SCOPE,deliverable="根拠と差を添えた表")
def plan(unit="Ω"):
    return dict(model="他の抵抗にVia 2段合計を加算",criterion="経路抵抗が現行上限以下",
                falsify="評価表の値が1段分なら合計に読み替えられない",
                calc="sum_le",inputs={"rest":unit,"via":unit,"terminals":"記述","limit":unit},
                terms=["rest","via"],expect={"terminals":"Via2段合計"})
def evidence(slot,value,source,unit="Ω",role="support",scope=SCOPE):
    return dict(slot=slot,value=value,source=source,role=role,unit=unit,scope=scope)
def act(db,wid,op,human=False,**payload):
    current=load(db,wid)
    return apply(db,dict(id=wid,op=op,rev=current["rev"] if current else 0,**payload),human=human)
def fit(db,wid="W1",more=False):
    return act(db,wid,"fit",more=more,reason="不足する測定範囲または現行の上限を調査")
def prepare(db):
    def a(op,**x):return act(db,"W1",op,**x)
    a("new",**new("Via工程変更後の抵抗配分を確認"))
    a("note",human=True,note="40 Ωは1段分か、2段合計かを調べたい")
    a("plan",**plan())
    a("evidence",**evidence("rest",90,"内訳v2 P7!C8"))
    a("evidence",**evidence("via",40,"評価表v4 D12"))
    a("evidence",**evidence("limit",135,"旧配分表v1 P7行",role="trial"))
    print("W1 測定範囲が不明 →",fit(db,more=True)["state"])
    a("evidence",**evidence("terminals","Via2段合計","測定手順v3 図2","記述"))
    w=fit(db)
    print("W1 現行上限が不明 →",w["state"],"旧版で試算する許可を待つ")
    return w

def finish(db,wid):
    act(db,wid,"execute")
    act(db,wid,"verify",passed=True,check="架空の資料で範囲・単位と計算を確認")
    return act(db,wid,"accept",human=True,note="デモ上の模擬受領")

def w1(db):
    prepare(db)
    act(db,"W1","allow",human=True,note="模擬許可。旧上限135 Ωでの試算に限定")
    return finish(db,"W1")
def w2(db,scope=SCOPE):
    act(db,"W2","new",**dict(new("配線変更後の容量の確認"),scope=scope))
    act(db,"W2","plan",model="配線と負荷の合計",criterion="配線単独変更の仮想仕様内",
        falsify="異なる受信点や条件の抽出なら無効",calc="sum_le",
        inputs={"wire":"fF","load":"fF","limit":"fF"},terms=["wire","load"])
    for slot,v,src in [("wire",300,"抽出表v2 行8"),("load",100,"負荷表v2 行5"),("limit",420,"仮想の容量配分仕様v2 P7")]:
        act(db,"W2","evidence",**evidence(slot,v,src,"fF",scope=scope))
    fit(db,"W2")
    return finish(db,"W2")

def link(db):
    x,y=load(db,"W1"),load(db,"W2")
    r,c=[float(w["accepted"]["total"]) for w in (x,y)]
    t=log(10)*r*c/1000
    return dict(parents={"W1":x["rev"],"W2":y["rev"]},
        goal="同時変更したP7で90%到達時間が100 ps以内か確認",scope=SCOPE,
        deliverable="4条件の波形、要求との差、予測誤差",
        connection="架空の接続図v3の受信点P7で一致",
        compatibility="架空の変更票ABで両変更が同時適用可",
        hypothesis="一次RC近似。個別のRとCが同時変更後にも維持されると仮定",
        prediction=f"90%到達時間 {t:.1f} ps。試算からの予測、未検証",
        test="同時変更版から独立に得た波形と仕様で検証")
def run(db):
    a=w1(db)
    print("W1 試算受領 →",a["state"],"経路抵抗",a["accepted"]["total"],"Ω、正式評価は保留")
    b=w2(db)
    print("W2 模擬受領 →",b["state"],"容量",b["accepted"]["total"],"fF")
    c=act(db,"W3","derive",**link(db))
    print("W3",c["state"],c["upper"]["prediction"])
    print("次の業務 →",c["goal"])
    print("検証方法 →",c["upper"]["test"])
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--save",help="デモ専用の新規DB（任意）")
    x=p.parse_args()
    if x.save:
        Path(x.save).touch(exist_ok=False)
    print("架空のP7。承認・受領はすべて模擬操作です。")
    with closing(open_db(x.save or ":memory:")) as db:run(db)
