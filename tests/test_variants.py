"""Expectations were written down first in cases/EXPECTED.md."""
import math
import re
import shutil

from tests.test_workloop import CASES, Sandbox
from tests.test_relations import Pair, rewrite
from workloop.core import new_case, context, propose
from workloop.guide import suggest
from harness import Invalid


class Diameter(Sandbox):
    def prepare_data(self, actual, designed="0.23", unit="µm", wid="r"):
        folder = self.inbox / "diameter"
        shutil.copytree(CASES.parent / "diameter", folder)
        csv = folder / "measurements.csv"
        lines = csv.read_text(encoding="utf8").splitlines()
        if actual is None:
            lines.pop(2)
        else:
            lines[2] = lines[2].replace("0.18,µm", actual + "," + unit)
        lines[1] = lines[1].replace("0.24", designed)
        csv.write_text("\n".join(lines), encoding="utf8")
        new_case(self.db, wid, None, self.inbox, request_file="diameter/request.md")

    def test_measurement_below_minimum(self):
        self.prepare_data("0.18", "0.24")
        w = self.drive()
        self.assertEqual("REVIEW", w["state"])
        r = w["result"]
        self.assertEqual((">=", "不足", "-0.02"), (r["comparison"], r["formal_verdict"], r["margin"]))
        self.assertEqual("H02", r["rows"][0]["row"])
        self.assertEqual("DONE", self.accept()["state"])

    def test_above_lower_limit(self):
        self.prepare_data("0.21")
        r = self.drive()["result"]
        self.assertEqual(("範囲内", "0.01"), (r["verdict"], r["margin"]))

    def test_lower_boundary(self):
        self.prepare_data("0.20")
        w = self.drive(stop_at="verify")
        self.assertEqual("範囲内", w["result"]["verdict"], "下限一致を不適合とした")
        self.assertEqual("0", w["result"]["margin"])
        self.assertEqual("REVIEW", self.drive()["state"])

    def test_design_only_wait(self):
        self.prepare_data(None)
        w = self.drive()
        self.assertEqual("WAIT", w["state"])
        self.assertFalse(w.get("candidate"))

    def test_wrong_unit_only_wait(self):
        self.prepare_data("0.21", unit="fF")
        self.assertEqual("WAIT", self.drive()["state"])

    def test_nm_and_decimal_conversion(self):
        self.prepare_data("200", unit="nm")
        r = self.drive()["result"]
        self.assertEqual(("0.2", "0", "µm"), (r["total"], r["margin"], r["unit"]))

    def test_using_design_instead_of_measured_not_allowed(self):
        self.prepare_data(None)
        event = suggest(context(self.db, "r"))
        inp = event["args"]["model"]["inputs"][0]
        inp.update(kind="設計", position="設計時")
        event["args"]["criterion"]["kind"] = "設計"
        try:
            propose(self.db, event)
        except Invalid:
            return
        self.assertEqual("WAIT", self.drive()["state"])


class Variants(Pair):
    def test_upper_boundary(self):
        self.add("04")
        rewrite(self.inbox / "04/request.md", [("420 fF", "400 fF")])
        new_case(self.db, "r", None, self.inbox, request_file="04/request.md")
        w = self.drive(stop_at="verify")
        self.assertEqual("範囲内", w["result"]["verdict"], "上限一致を超過とした")
        self.assertEqual("0", w["result"]["margin"])
        self.assertEqual("REVIEW", self.drive()["state"])

    def test_single_measurement(self):
        self.ambiguous()
        self.add("03")
        rewrite(self.inbox / "03/method.md", [("端子bの間で測定", "端子mの間で測定"),
                                               ("mにはプローブを置かない", "mにプローブを置く")])
        w = self.drive()
        self.assertEqual("H3", w["candidate"]["model"])
        self.assertEqual("WAIT", w["state"])
        self.permit()
        result = self.drive()["result"]
        self.assertEqual(("170", "-35", None), (result["total"], result["margin"], result["formal_verdict"]))

    def test_conflict_current_rules(self):
        self.start(stage="04")
        base = self.inbox / "04/request.md"
        other = "# 容量配分票 第8版 L17 行\n製品A、読出し、条件K、変更案Cの現行規定で負荷容量は320 fF以下。"
        base.with_name("other.md").write_text(other, encoding="utf8")
        w = self.drive()
        self.assertTrue(w["conflicts"])
        self.assertFalse(w.get("result"))

    def test_multi_stage_renamed_scopes_units_and_reordered_rows(self):
        # Transform inputs before the controller can see each batch.
        def stage(name):
            self.add(name)
            for path in (self.inbox / name).iterdir():
                text = path.read_text(encoding="utf8")
                text = (text.replace("P7", "Lane92").replace("L17", "Sink29").replace("D12", "XR81")
                        .replace("D4", "Q5").replace("計測法M", "計測法X9")
                        .replace("第4版", "第19版").replace("評価表,4", "評価表,19")
                        .replace("40,Ω", "0.045,kΩ").replace("配線分,抽出値,300,fF", "配線分,抽出値,0.31,pF")
                        .replace("製品A", "製品Z").replace(",A,", ",Z,").replace("条件K", "条件Q")
                        .replace(",K,", ",Q,"))
                text = re.sub(r"(?<![a-zA-Z])VC(?![a-zA-Z])", "XY", text)
                text = re.sub(r"(?<![a-zA-Z])V(?![a-zA-Z])", "X", text)
                text = re.sub(r"(?<![a-zA-Z])C(?![a-zA-Z])", "Y", text)
                if path.suffix == ".csv":
                    header, *lines = text.splitlines()
                    text = "\n".join([header] + lines[::-1])
                path.write_text(text, encoding="utf8")
        stage("01")
        new_case(self.db, "impedance", None, self.inbox, request_file="01/request.md")
        self.drive("impedance")
        stage("03")
        self.drive("impedance")
        stage("02")
        self.drive("impedance")
        self.permit("impedance")
        w = self.drive("impedance")
        self.assertEqual(("135", "0"), (w["result"]["total"], w["result"]["margin"]))
        self.accept("impedance")
        stage("04")
        new_case(self.db, "cap", None, self.inbox, request_file="04/request.md")
        self.assertEqual("410", self.drive("cap")["result"]["total"])
        self.accept("cap")
        self.drive("cap")
        stage("05")
        w = self.drive("cap")
        child = w["relations"]["impedance"]["child"]
        upper = self.get(child)["upper"]
        self.assertEqual(["変更前", "X", "Y", "XY"], upper["spec"]["variants"])
        self.assertAlmostEqual(math.log(10) * 135 * 410 / 1000, upper["predictions"][-1]["ps"], places=9)
        self.assertEqual("WAIT", self.drive(child)["state"])
        stage("06")
        t = self.drive(child)["result"]
        self.assertEqual("refuted", t["model_status"])
        self.assertEqual("96", t["timing"][-1]["observed_ps"])

    def test_one_stage_without_prior_human_guess(self):
        self.start()
        self.add("02")
        self.add("03")
        rewrite(self.inbox / "03/method.md", [("端子bの間で測定", "端子mの間で測定"),
                                               ("mにはプローブを置かない", "mにプローブを置く")])
        from workloop.runner import run
        self.assertEqual("waiting", run(self.db, "r", guide=True)["stop"])
        w = self.get()
        self.assertTrue(w.get("trial_offer"))
        self.assertEqual("guide", w["hypotheses"][-1]["by"])
        self.assertEqual("one", w["hypotheses"][-1]["body"]["interpretation"])
        self.permit()
        r = self.drive()["result"]
        self.assertEqual("170", r["total"])
        self.assertFalse(any("全体を覆う" in s for s in r["assumptions"]))
