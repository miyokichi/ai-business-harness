import io
import unittest
from contextlib import redirect_stdout, closing
from tempfile import TemporaryDirectory
from pathlib import Path
from harness import open_db, apply, load, Invalid
from examples.demo import act, new, plan, prepare, w1, w2, link, run, fit, evidence, finish

class Loops(unittest.TestCase):
    def setUp(self):
        self.output=redirect_stdout(io.StringIO())
        self.output.__enter__()
        self.addCleanup(self.output.__exit__,None,None,None)
        self.db=open_db(":memory:")
        self.addCleanup(self.db.close)
    def a(self,op,**kw):
        return act(self.db,"W1",op,**kw)
    def begin(self):
        self.a("new",**new("抵抗配分"))
        return self.a("plan",**plan())
    def allow(self):
        prepare(self.db)
        return self.a("allow",human=True,note="この試算のみ")
    def get(self,wid="W1"):
        return load(self.db,wid)
    def test_cold_start_and_no_model(self):
        self.assertEqual("COLLECT",self.begin()["state"])
    def test_version_rollback(self):
        self.begin()
        with self.assertRaises(Invalid):apply(self.db,dict(id="W1",op="note",note="再送",rev=0))
        self.assertEqual(2,self.get()["rev"])
    def test_no_trial_without_input(self):
        self.begin()
        self.a("evidence",**evidence("limit",135,"旧版",role="trial"))
        self.assertEqual("WAIT",fit(self.db)["state"])
        with self.assertRaises(Invalid):self.a("allow",human=True,note="許可")
    def test_scope_excluded(self):
        self.begin()
        self.a("evidence",**evidence("rest",90,"F1",scope="他経路"))
        self.assertIn("rest",fit(self.db,more=True)["remaining"])
    def test_unit_excluded(self):
        self.begin()
        self.a("evidence",**evidence("rest",90,"F1","kΩ"))
        self.assertIn("rest",fit(self.db)["remaining"])
    def test_conflicting_current(self):
        self.begin()
        for x in [40,50]:self.a("evidence",**evidence("via",x,"測定結果"))
        self.assertEqual("PLAN",fit(self.db)["state"])
    def test_wrong_measurement_reopens(self):
        self.begin()
        self.a("evidence",**evidence("terminals","1段","図1","記述"))
        self.assertEqual(["terminals"],fit(self.db)["conflicts"])
    def test_human_permission_only(self):
        prepare(self.db)
        with self.assertRaises(Invalid):self.a("allow",note="自動承認")
    def test_refusal(self):
        prepare(self.db)
        self.assertEqual("COLLECT",self.a("reject",human=True,note="現行を探す")["state"])
    def test_trial_limited(self):
        x=w1(self.db)
        self.assertEqual(("130","5","WAIT","trial"),(x["result"]["total"],
            x["result"]["margin"],x["state"],x["accepted"]["mode"]))
    def test_new_source_revokes(self):
        self.allow()
        w=self.a("evidence",**evidence("limit",135,"現行配分表"))
        self.assertNotIn("permission",w)
        self.assertEqual("formal",fit(self.db)["mode"])
    def test_trial_then_formal_equal(self):
        w1(self.db)
        self.a("evidence",**evidence("limit",130,"現行配分表"))
        fit(self.db)
        final=finish(self.db,"W1")
        self.assertEqual("DONE",final["state"])
        self.assertEqual("範囲内",final["accepted"]["verdict"])
        self.assertEqual("0",final["accepted"]["margin"])
    def test_one_bad_check(self):
        self.allow()
        self.a("execute")
        w=self.a("verify",passed=False,check="位置不明")
        self.assertEqual("EXECUTE",w["state"])
        self.assertNotIn("result",w)
    def test_wrong_output_detected(self):
        from harness import verify
        self.allow()
        w=self.a("execute")
        w["result"]["total"]="170"
        verify(w,dict(passed=True,check="誤りを混入"))
        self.assertEqual("EXECUTE",w["state"])
    def test_receipt_is_human(self):
        self.allow()
        self.a("execute")
        self.a("verify",passed=True,check="外部照合")
        with self.assertRaises(Invalid):self.a("accept",note="自動")
    def test_outdated_receipt(self):
        self.allow()
        self.a("execute")
        rev=self.a("verify",passed=True,check="確認")["rev"]
        self.a("return",human=True,to="EXECUTE",note="追記")
        self.a("execute")
        self.a("verify",passed=True,check="再確認")
        with self.assertRaises(Invalid):apply(self.db,dict(id="W1",rev=rev,op="accept",note="旧版"),human=True)
        self.assertEqual(2,self.get()["edition"])
    def test_human_hypothesis_after_result(self):
        w1(self.db)
        x=self.a("note",human=True,note="直列とは限らない")
        self.assertEqual("PLAN",x["state"])
        self.assertNotIn("accepted",x)
    def test_stored_wait_reopen(self):
        with TemporaryDirectory() as tmp:
            path=str(Path(tmp)/"test.db")
            with closing(open_db(path)) as db:prepare(db)
            with closing(open_db(path)) as db:
                self.assertEqual("WAIT",load(db,"W1")["state"])
                self.assertEqual("EXECUTE",act(db,"W1","allow",human=True,note="今回限り")["state"])
    def test_derive_foreign_scope(self):
        w1(self.db)
        w2(self.db,scope="別経路")
        with self.assertRaises(Invalid):act(self.db,"W3","derive",**link(self.db))
    def test_derive_missing_link(self):
        w1(self.db);w2(self.db)
        req=link(self.db)
        req["connection"]=""
        with self.assertRaises(Invalid):act(self.db,"W3","derive",**req)
    def test_derive_only_hypothesis(self):
        run(self.db)
        w=self.get("W3")
        self.assertEqual("PLAN",w["state"])
        self.assertEqual(["W1"],w["trial_parents"])
        self.assertIn("119.7",w["upper"]["prediction"])
        self.assertNotIn("result",w)
    def test_derive_idempotent(self):
        run(self.db)
        with self.assertRaises(Invalid):act(self.db,"W4","derive",**link(self.db))
        self.assertIsNone(self.get("W4"))
    def test_invalidate_and_rederive(self):
        run(self.db)
        old=self.get("W2")["rev"]
        row=next(e for e in self.get()["evidence"] if e["slot"]=="via")
        self.a("evidence",**evidence("via",48,"改訂表"),replaces=row["eid"],why="旧値を訂正")
        self.assertTrue(self.get("W3")["stale"])
        self.assertEqual(old,self.get("W2")["rev"])
        fit(self.db)
        self.a("allow",human=True,note="再試算")
        w=finish(self.db,"W1")
        self.assertEqual("-3",w["result"]["margin"])
        a=act(self.db,"W3","derive",**link(self.db))
        self.assertNotIn("stale",a)
        self.assertIn("127.1",a["upper"]["prediction"])
    def test_report_without_domain_calculation(self):
        self.a("new",**new("帳票の確認"))
        self.a("plan",model="適用版が一致",criterion="対象一覧が全件",falsify="表に差分",calc="report",
               inputs={"source":"文","limit":"文"})
        for slot in ["source","limit"]:
            self.a("evidence",**evidence(slot,"指定欄","資料の位置","文"))
        fit(self.db)
        self.a("execute",output="照合表を作成")
        self.a("verify",check="元の一覧と対照した",passed=True)
        self.assertEqual("DONE",self.a("accept",human=True,note="確認済")["state"])

if __name__=="__main__":unittest.main()
