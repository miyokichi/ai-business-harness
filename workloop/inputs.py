"""Conservative source adapters for versioned Japanese measurements and limits."""
from decimal import Decimal, localcontext
import re

from harness import Invalid, require
from .planning import DIMENSIONS

NUMBER = r"[0-9]+(?:\.[0-9]+)?"
UNIT = r"[a-zA-ZΩμµ%]+"
SCALES = {
    "Ω": ("Ω", "1"), "kΩ": ("Ω", "1000"), "mΩ": ("Ω", "0.001"),
    "fF": ("fF", "1"), "pF": ("fF", "1000"), "nF": ("fF", "1000000"),
    "nm": ("µm", ".001"), "µm": ("µm", "1"), "μm": ("µm", "1"),
    "um": ("µm", "1"), "mm": ("µm", "1000"),
    "ps": ("ps", "1"), "ns": ("ps", "1000"), "mV": ("mV", "1"), "V": ("mV", "1000"),
    "°C": ("°C", "1"), "A": ("A", "1"), "mA": ("A", ".001"),
}


def number(raw):
    require(isinstance(raw, str) and len(raw) <= 24 and re.fullmatch(NUMBER, raw),
            "非負の有限な十進数が必要です")
    return Decimal(raw)


def fmt(value):
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def convert(raw, unit, dest):
    value = number(raw)
    require(unit in SCALES and dest in SCALES and SCALES[unit][0] == SCALES[dest][0],
            "単位または物理量の不一致")
    with localcontext() as ctx:
        ctx.prec = 80
        return fmt(value * Decimal(SCALES[unit][1]) / Decimal(SCALES[dest][1]))


def token(s):
    return re.escape(s) + r"(?![a-zA-Z0-9_.-])"


def target(s):
    return r"(?<![a-zA-Z0-9_.-])" + token(s)


def mentions_scope(body, scope, change=False):
    keys = ["product", "mode", "condition"] + (["change"] if change else [])
    if any(not scope.get(k) for k in keys):
        return False
    return bool(re.search(r"製品\s*" + token(scope["product"]), body)
                and re.search(r"(?:^|[の、，。\s])" + token(scope["mode"]) + r"(?:モード)?[、，の\s]", body)
                and re.search(r"条件\s*" + token(scope["condition"]), body)
                and (not change or re.search(r"変更案\s*" + token(scope["change"]), body)))


def csv_scope(cols, scope, change=None):
    if not all(scope.get(k) for k in DIMENSIONS):
        return False
    return all(cols.get(k) == v for k, v in
               (("製品", scope["product"]), (scope["axis"], scope["target"]),
                ("モード", scope["mode"]), ("条件", scope["condition"]),
                ("変更", change or scope["change"])))


def location(o, column):
    return {**{k: o[k] for k in ("ref", "doc", "version", "path", "row", "line")}, "column": column}


def reading(o, value, unit, dest, kind, position, column, **fields):
    return dict(**location(o, column), raw=value, raw_unit=unit, value=convert(value, unit, dest),
                unit=dest, kind=kind, position=position, **fields)


def measurement(o, inp, scope, criterion):
    cols = o["columns"]
    if not (o["doc"] and o["version"] and cols.get("行ID")):
        return None, "資料名・版・行IDが未確認"
    if not csv_scope(cols, scope):
        return None, "製品・対象・モード・条件・変更の不一致"
    if cols.get("値種別") != inp["kind"]:
        return None, "値種別が異なる"
    label = cols.get("項目") or cols.get("ラベル")
    if label not in inp["labels"]:
        return None, "対象項目が異なる"
    if stage_count(o) and inp["coverage"] != "series":
        return None, "直列測定は端子と段数の確認が必要"
    if cols.get("測定位置") and cols["測定位置"] != inp["position"]:
        return None, "測定位置が異なる"
    try:
        item = reading(o, cols.get("値"), cols.get("単位"), criterion["unit"], inp["kind"],
                       cols.get("測定位置") or cols.get("備考") or label, "値", label=label, multiplier=1)
    except Invalid as exc:
        return None, str(exc)
    return item, "対象範囲、項目、値種別と単位が一致"


def limit(o, w):
    scope, cond = w["scope"], w["plan"]["criterion"]
    if o["columns"] or not o["version"] or not all(scope.values()) or not cond["quantity"]:
        return None
    text, heading = o["text"], o["heading"]
    if "実測" in text and cond["kind"] != "実測":
        return None
    # A sub-document inside a request may explicitly inherit that request's scope.
    inherited = ("上記対象" in text and w.get("request_source") and
                 w["request_source"]["path"] == o["path"] and w["request_source"]["sha256"] == o["sha256"])
    applies = o["preamble"] if inherited else text
    if not (re.search(target(scope["target"]), heading) and mentions_scope(applies, scope)):
        return None
    if not inherited and not re.search(r"変更案\s*" + token(scope["change"]), applies):
        return None
    direction = {"<=": "以下", ">=": "以上"}.get(cond["comparison"])
    if not direction:
        return None
    # A proposer may surround a Latin term with spaces in Japanese text.
    # Keep the actual wording and the original numeric columns intact.
    words = re.split(r"[ \t　]+", cond["quantity"].strip())
    quantity = r"[ \t　]*".join(map(re.escape, words))
    pattern = quantity + r"\s*(?:を|は|が|の上限は|の下限は)\s*(" + NUMBER + \
        r")\s*(" + UNIT + r")\s*" + direction
    matches = re.findall(pattern, text)
    if len(matches) != 1:
        return None
    if re.search(r"(?:旧版|失効|廃止|参考|試算|仮上限|草案)", text):
        if not ("旧版" in text and "参考" in text and "許可" in text and
                re.search(r"使用できる|使用可|利用できる", text) and not re.search(r"参考(?:比較)?も不可", text)):
            return None
        kind = "reference"
    elif (("現行" in text and re.search(r"正式|規定|規格|配分|適用", text)) or
          (inherited and "現行" in applies and "配分" in heading)) and not re.search(
              r"未承認|非適用|使用不可|適用しない|未発効|適用外|使用禁止|認められない|無効|非公式|案段階|未確定", text):
        # An exclusion or a comparison with another change elsewhere is not a grant.
        basis = applies if inherited else text[:re.search(pattern, text).start()]
        changes = set(re.findall(r"変更案\s*([a-zA-Z0-9_.-]+)", basis))
        if (changes != {scope["change"]} or not mentions_scope(basis, scope) or
                re.search(r"対象外|併用のみ|除く|適用不可|不適用", basis)):
            return None
        kind = "limit"
    else:
        return None
    try:
        return reading(o, *matches[0], cond["unit"], kind, cond["position"], "本文",
                       comparison=cond["comparison"])
    except Invalid:
        return None


def stage_count(o):
    note = o["columns"].get("備考", "")
    m = re.search(r"同一仕様[^。]*?(\d+)段直列", note)
    if m and 1 < int(m[1]) <= 100:
        return int(m[1])
    return None


def coverage(o, row, count):
    """Resolve the measured span from the two probe nodes and contiguous stage edges."""
    if o["columns"] or not o["version"] or not count:
        return None
    text = o["text"]
    procedure = extract_method(row)
    if not procedure or o["doc"] != procedure or not re.search(
        re.escape(row["doc"]) + r"\s*第" + re.escape(row["version"]) + r"版(?:の|\s)*" +
            token(row["row"]) + r"に適用する", text):
        return None
    node = r"([A-Za-z0-9_-]+)"
    edges = re.findall(r"第(\d+)段は(?:端子)?" + node + r"から(?:端子)?" + node, text)
    probes = re.findall(r"端子" + node + r"と端子" + node + r"の間で測定した抵抗", text)
    if len(probes) != 1 or len(edges) != count:
        return None
    order = sorted((int(i), a, b) for i, a, b in edges)
    if [i for i, _, _ in order] != list(range(1, count + 1)):
        return None
    path = [order[0][1]] + [b for i, a, b in order]
    if path[:-1] != [a for i, a, b in order] or len(set(path)) != len(path):
        return None
    a, b = probes[0]
    if a not in path or b not in path:
        return None
    span = abs(path.index(a) - path.index(b))
    if span not in (1, count) or (span == 1 and re.search(r"中間点(?:" + re.escape(a) +
                                                         "|" + re.escape(b) + ")にはプローブを置かない", text)):
        return None
    return dict(**location(o, "本文"), stages=count, measured=span, multiplier=count // span,
                position=f"端子{a}〜端子{b}", interpretation="all" if span == count else "one",
                reason=f"端子{a}〜端子{b}は連続した{span}段。全{count}段に対する倍率は{count // span}")


def extract_method(row):
    m = re.search(r"計測法[A-Za-z0-9_-]+", row["columns"].get("備考", ""))
    return m[0] if m else None


def correction(row, item, method, documents, scope):
    """An amendment can substitute one value only, never a different measurement span."""
    proposals = []
    for o in documents:
        if o["columns"] or o["doc"] != row["doc"] or not o["version"] or "訂正" not in o["heading"]:
            continue
        text = o["text"]
        if not re.search(target(row["row"]), o["row"]) or not mentions_scope(text, scope, change=True):
            continue
        old = re.escape(row["version"])
        new = re.escape(o["version"])
        identity = re.escape(row["doc"]) + r"\s*第" + old + r"版\s*" + token(row["row"])
        if not re.search(identity, text):
            continue
        pattern = (r"第" + new + r"版\s*" + token(row["row"]) + r"の正しい" +
                   re.escape(item["kind"]) + r"(?:値)?は\s*(" + NUMBER + r")\s*(" + UNIT + r")")
        m = re.search(pattern, text)
        valid = (row["version"].isdigit() and int(o["version"]) > int(row["version"]) and m
                 and re.search(r"第" + old + r"版の当該欄を置き換える", text) and "製品実体の変更はない" in text)
        if method:
            figure = re.match(r"図\d+", method["row"])
            valid = (valid and figure and re.search(
                r"測定範囲と" + re.escape(method["doc"]) + r"\s*第" + re.escape(method["version"]) +
                r"版\s*" + re.escape(figure[0]) + r"の適用は変わらない", text))
        if not valid:
            return None, "訂正の対象版・測定範囲・適用根拠を再確認"
        try:
            replacement = reading(o, *m.groups(), item["unit"], item["kind"], item["position"], "本文",
                                  multiplier=item["multiplier"], label=item["label"], replaces=row["ref"],
                                  original_row=row["row"])
        except Invalid:
            return None, "訂正値と単位を再確認"
        proposals.append(replacement)
    if len(proposals) > 1:
        return None, "同じ値に複数の訂正通知が競合"
    return (proposals[0] if proposals else None), None
