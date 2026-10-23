"""星轨 · sJIA MAS 预警引擎页面要的几样东西（R09 A 组，只在演示病例实例里）：

- 预警设置：灵敏度、每项指标的核心 / 一般 / 不看、权重、变化阈值、一般指标合计门槛。
  存成 card_setting 的追加行（不改表结构）；生效的变化配置 = 发布的配置 + 我的设置，版本号带上设置指纹，
  所以一改就是一张新的卡定义，星轨把全部过去时点按新定义重算，旧结果保留（同时就是一次回溯重算）。
- 13 项指标看板：需求书 4.5 节的 13 项，每项最新值、和上次比、哪套标准用到、动态里算不算。缺的写“缺数据”，不显示成正常。
- 评估路径：只有 1 次化验 → 只做静态评分；三套标准都没达到界值 → 静态评估到此结束；缺数据算不了的不当作未达到。
- 提前量：动态提示第一次出现的时点，和静态标准第一次达到界值的时点，差几天。
- 需求书逐条对照：31 条，每条在哪儿能看到。13 项指标那几行由当前配置和看板生成，不手写。
全部阈值、权重仍是研发举例，未经临床验证。
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import date
from decimal import Decimal, InvalidOperation

import retro
from cards import latest_results, open_startrack, take_snapshot, values_at
from dynamic import BOOL_MEASURES, SENSITIVITIES, DynamicConfig, change_word
from h1_common import H1Error, canonical_decimal

CARD = "sjia-mas"
KEY = "dynamic_conf"
ROLES = ("CORE", "GENERAL", "OFF")
ROLE_ZH = {"CORE": "核心", "GENERAL": "一般", "OFF": "不看"}
SENS_ZH = {"LOW": "低", "MEDIUM": "中", "HIGH": "高"}
LEVEL_ZH = {"ALERT": "关注", "WATCH": "观察", "NONE": "无", "NOT_EVALUABLE": "算不了", "UNDETERMINED": "无法判定"}
RESULT_ZH = {"MET": "达到界值", "NOT_MET": "未达到", "INDETERMINATE": "缺数据算不了", "NOT_APPLICABLE": "不适用"}
NOTE = "阈值和权重都是研发举例，未经临床验证。"
# 需求书 4.5 节（2023 EULAR/PReS 推荐）的 13 项，和字典代码的对应
INDICATORS = [
    ("持续发热", "临床表现", ["FEVER", "TEMP"]),
    ("脾大", "临床表现", ["SPLENOMEGALY"]),
    ("铁蛋白升高或上升", "炎症", ["FERRITIN"]),
    ("血细胞计数异常降低", "血常规", ["HB", "ANC", "WBC"]),
    ("血小板计数", "血常规", ["PLT"]),
    ("天门冬氨酸氨基转移酶（AST）", "肝功能", ["AST"]),
    ("血管内凝血激活", "凝血", ["DDIMER", "FDP"]),
    ("纤维蛋白原", "凝血", ["FIB"]),
    ("血清甘油三酯", "代谢", ["TG"]),
    ("乳酸脱氢酶（LDH）", "组织损伤", ["LDH"]),
    ("中枢神经系统受累", "临床表现", ["CNS_INVOLVEMENT"]),
    ("出血现象", "临床表现", ["HEMORRHAGE"]),
    ("关节炎", "临床表现", ["ARTHRITIS"]),
]


# ----------------------------------------------------------------------------- 预警设置

def overrides(conn) -> dict:
    row = conn.execute("SELECT value FROM card_setting WHERE card_id = ? AND key = ? ORDER BY id DESC LIMIT 1",
                       (CARD, KEY)).fetchone()
    return json.loads(row[0]) if row else {}


def effective(base: dict, ov: dict) -> dict:
    """发布的配置 + 我的设置。没有设置时原样返回（卡定义不变）。"""
    if not ov:
        return base
    doc = copy.deepcopy(base)
    inds = []
    for ind in doc["indicators"]:
        o = (ov.get("indicators") or {}).get(ind["code"]) or {}
        role = o.get("role", ind["role"])
        if role == "OFF":
            continue
        inds.append(dict(ind, role=role, weight=o.get("weight", ind["weight"]),
                         threshold=o.get("threshold", ind["threshold"])))
    doc["indicators"] = inds
    if "general_sum_threshold" in ov:
        doc["general_sum_threshold"] = ov["general_sum_threshold"]
    tag = hashlib.sha256(json.dumps(ov, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:6]
    doc["version"] = f"{base['version']}+我的设置-{tag}"
    doc["overrides"] = ov
    return doc


def _dec(v, what: str, lo: Decimal, hi: Decimal) -> str:
    try:
        d = Decimal(str(v).strip())
    except (InvalidOperation, ValueError):
        raise H1Error("CONFIG_INVALID", f"{what}：不是数字") from None
    if not d.is_finite() or d <= lo or d > hi:
        raise H1Error("CONFIG_INVALID", f"{what}：要在 {lo} 到 {hi} 之间")
    return canonical_decimal(d)


def normalize(base: dict, body: dict, registry) -> dict:
    """界面提交的设置 → 只记和发布配置不同的部分。检查不过就整个拒绝，不改一半。"""
    by_code = {i["code"]: i for i in base["indicators"]}
    out_inds = {}
    for code, o in (body.get("indicators") or {}).items():
        ind = by_code.get(code)
        if ind is None or not isinstance(o, dict):
            raise H1Error("CONFIG_INVALID", f"{code}：不在变化配置里")
        diff = {}
        role = o.get("role", ind["role"])
        if role not in ROLES:
            raise H1Error("CONFIG_INVALID", f"{code}：角色只能是核心 / 一般 / 不看")
        if role != ind["role"]:
            diff["role"] = role
        if "weight" in o:
            w = _dec(o["weight"], f"{code} 权重", Decimal(0), Decimal(10))
            if w != canonical_decimal(Decimal(ind["weight"])):
                diff["weight"] = w
        if "threshold" in o and ind["measure"] not in BOOL_MEASURES and o["threshold"] not in (None, ""):
            t = _dec(o["threshold"], f"{code} 变化阈值", Decimal(0), Decimal(10))
            if ind["threshold"] is None or t != canonical_decimal(Decimal(ind["threshold"])):
                diff["threshold"] = t
        if diff:
            out_inds[code] = diff
    ov = {}
    if out_inds:
        ov["indicators"] = dict(sorted(out_inds.items()))
    if body.get("general_sum_threshold") not in (None, ""):
        g = _dec(body["general_sum_threshold"], "一般指标合计门槛", Decimal(0), Decimal(50))
        if g != canonical_decimal(Decimal(base["general_sum_threshold"])):
            ov["general_sum_threshold"] = g
    doc = effective(base, ov)
    if not doc["indicators"]:
        raise H1Error("CONFIG_INVALID", "至少留一项指标参与变化监测")
    DynamicConfig(doc, registry, base["default_sensitivity"])  # 和正式计算同一套检查
    return ov


def _ind_view(base_ind: dict, eff: dict | None, label: str, unit: str | None) -> dict:
    cur = eff or base_ind
    boolean = base_ind["measure"] in BOOL_MEASURES
    word = change_word(base_ind["bad_direction"], base_ind["measure"])
    return {"code": base_ind["code"], "label": label, "unit": unit, "measure": base_ind["measure"], "boolean": boolean,
            "rule_zh": (f"{word}即算" if boolean else f"比上一次{word}超过"),
            "role": eff["role"] if eff else "OFF", "base_role": base_ind["role"],
            "weight": cur["weight"], "base_weight": base_ind["weight"],
            "threshold": None if boolean else cur["threshold"], "base_threshold": base_ind["threshold"],
            "pct": base_ind["measure"] in ("PCT", "PCT_PER_DAY")}


def conf_view(base: dict, ov: dict, sensitivity: str, registry) -> dict:
    eff = effective(base, ov)
    by_code = {i["code"]: i for i in eff["indicators"]}
    codes = registry.current.codes
    return {"version": eff["version"], "base_version": base["version"], "custom": bool(ov),
            "sensitivity": sensitivity, "sensitivities": [{"id": s, "zh": SENS_ZH[s], "x": base["sensitivity_multipliers"][s]}
                                                          for s in SENSITIVITIES],
            "general_sum_threshold": eff["general_sum_threshold"], "base_general_sum_threshold": base["general_sum_threshold"],
            "indicators": [_ind_view(i, by_code.get(i["code"]), codes[i["code"]].label_zh, codes[i["code"]].unit_canonical)
                           for i in base["indicators"]],
            "logic_zh": "任一核心指标超过阈值 → 关注；没有核心指标触发、但触发的一般指标权重合计达到门槛 → 观察。"
                        "灵敏度只缩放变化阈值：低 ×1.5、中 ×1、高 ×0.5。",
            "note": NOTE + "保存后，全部过去时点按新设置重算，旧结果保留，可在状态实验室的回溯重算里并排看。"}


# ----------------------------------------------------------------------------- 结果、看板、路径、提前量

def _results(track, card) -> list:
    out = []
    for tp, item in sorted(latest_results(track, card.card_def_id).items()):
        if item["status"] == "EVALUATED":
            out.append((tp, json.loads(item["result"])))
    return out


def _uses(rulepack: dict) -> dict:
    """代码 → 用到它的规则（R1 / R2 / R3）。"""
    uses = {}

    def walk(x, rid):
        if isinstance(x, dict):
            for k in ("code", "flag"):
                if isinstance(x.get(k), str):
                    uses.setdefault(x[k], set()).add(rid)
            for v in x.values():
                walk(v, rid)
        elif isinstance(x, list):
            for v in x:
                walk(v, rid)
    for rid, rule in rulepack["rules"].items():
        walk({k: v for k, v in rule.items() if k not in ("name_zh", "short_zh", "source", "note_zh", "fidelity_zh")}, rid)
    return {k: sorted(v) for k, v in uses.items()}


def _fmt(v) -> str | None:
    if v.value is None:
        return None
    if v.kind == "BOOLEAN":
        return "有" if v.value else "无"
    return (v.comparator or "") + format(v.value, "f")


def board(snap, card, results: list, rulepack: dict, registry, eff_doc: dict) -> list:
    days = {}
    for o in snap.observations:
        if o.day is not None:
            days.setdefault(o.day, []).append(o)
    vals = {d: values_at(card, obs) for d, obs in sorted(days.items())}
    uses = _uses(rulepack)
    dyn = {i["code"]: i for i in eff_doc["indicators"]}
    last_dyn = {i["code"]: i for i in (results[-1][1]["dynamic"]["indicators"] if results else [])}
    labels = {k: c.label_zh for k, c in registry.current.codes.items()}
    rows = []
    for n, (zh, cat, codes) in enumerate(INDICATORS, 1):
        items = []
        for code in codes:
            hist = [(d, v[code]) for d, v in vals.items() if code in v and v[code].value is not None]
            item = {"code": code, "label": labels.get(code, code), "unit": registry.current.codes[code].unit_canonical,
                    "static": uses.get(code, []), "dynamic": None, "value": None, "tp": None, "prev": None, "change": None}
            if code in dyn:
                d = dyn[code]
                item["dynamic"] = {"role": d["role"], "role_zh": ROLE_ZH[d["role"]],
                                   "rule_zh": change_word(d["bad_direction"], d["measure"])}
            if hist:
                item["value"], item["tp"] = _fmt(hist[-1][1]), hist[-1][0]
                if len(hist) > 1:
                    item["prev"] = {"value": _fmt(hist[-2][1]), "tp": hist[-2][0]}
                ld = last_dyn.get(code)
                if ld and ld.get("change") and ld.get("base_tp"):
                    item["change"] = {"text": ld["change"], "triggered": ld["status"] == "TRIGGERED", "base_tp": ld["base_tp"]}
            items.append(item)
        have = [i for i in items if i["value"] is not None]
        rows.append({"n": n, "zh": zh, "cat": cat, "items": items,
                     "state": "有数据" if len(have) == len(items) else ("部分有数据" if have else "缺数据")})
    return rows


def paths(results: list, rulepack: dict) -> dict:
    n = len(results)
    if n == 0:
        return {"n": 0, "mode": "none", "zh": "还没有化验数据。录入第 1 次化验后先做静态评分，第 2 次起加上动态监测。", "static": None}
    tp, res = results[-1]
    names = {rid: r["short_zh"] for rid, r in rulepack["rules"].items()}
    rs = {rid: res["rules"][rid]["result"] for rid in sorted(res["rules"])}
    met = [names[r] for r, x in rs.items() if x == "MET"]
    undet = [names[r] for r, x in rs.items() if x == "INDETERMINATE"]
    notmet = [names[r] for r, x in rs.items() if x == "NOT_MET"]
    if met:
        st = {"kind": "met", "zh": "达到界值：" + "、".join(met) + "。"}
    elif undet:
        st = {"kind": "undetermined", "zh": ("、".join(notmet) + " 未达到；" if notmet else "") +
              "、".join(undet) + " 缺数据算不了，不当作未达到，补齐后再判断。"}
    else:
        st = {"kind": "end", "zh": "三套标准都未达到 MAS 界值，静态评估到此结束。"}
    st["tp"] = tp
    st["rules"] = [{"rule": r, "name": names[r], "result": x, "result_zh": RESULT_ZH.get(x, x)} for r, x in rs.items()]
    if n == 1:
        return {"n": 1, "mode": "static_only", "zh": "只有 1 次化验：只做静态评分（三套标准各算各的），动态监测从第 2 次化验开始。",
                "static": st}
    dl = res["dynamic"]["level"]
    return {"n": n, "mode": "static_dynamic", "static": st, "dynamic_level": dl, "dynamic_zh": LEVEL_ZH.get(dl, dl),
            "zh": f"已有 {n} 次化验：静态评分和动态监测都做，各出各的结果，再合成关注等级。"}


def lead(results: list) -> dict | None:
    first_dyn = next((tp for tp, r in results if r["dynamic"]["level"] in ("WATCH", "ALERT")), None)
    first_static = next((tp for tp, r in results if any(x["result"] == "MET" for x in r["rules"].values())), None)
    if not first_dyn:
        return None
    if not first_static:
        return {"days": None, "dynamic_tp": first_dyn, "static_tp": None,
                "zh": f"动态监测 {first_dyn} 已提示，三套静态标准至今都还没达到界值。"}
    days = (date.fromisoformat(first_static) - date.fromisoformat(first_dyn)).days
    if days <= 0:
        return {"days": 0, "dynamic_tp": first_dyn, "static_tp": first_static,
                "zh": f"动态提示（{first_dyn}）没有早于静态标准（{first_static}）。"}
    return {"days": days, "dynamic_tp": first_dyn, "static_tp": first_static,
            "zh": f"动态提示比静态标准早 {days} 天：{first_dyn} 指标变化已提示，{first_static} 才有标准达到界值。"}


# ----------------------------------------------------------------------------- 需求书逐条对照

def checklist(rows: list, conf: dict) -> list:
    S, D, X, N, F = "静态监测", "动态监测", "综合预警", "13 项指标", "非功能"
    items = [
        (S, "输入单次指标数值，给出评分", "三套标准各出各的结果，MS 评分给出分值；综合关注卡合成关注等级（不合成概率）。", "card"),
        (S, "依据 2016 PRINTO/ACR/EULAR 标准", "“2016 分类标准”卡：发热 + 铁蛋白 >684，另需两项。", "rule:R1"),
        (S, "依据 2004 HLH 诊断标准", "“HLH-2004 标准”卡：八项满足五项，缺的项写明。", "rule:R2"),
        (S, "依据 MS 评分表（cutoff ≥ -2.1）", "“MS 评分”卡：7 个变量线性评分，不低于 -2.1 为达到。", "rule:R3"),
        (S, "未达 MAS 阈值则结束", "本页“评估路径”：三套都未达到时写“静态评估到此结束”；缺数据算不了的不当作未达到。", "mas-path"),
        (D, "输入多次指标数值", "化验单拍照识别 / 表格导入，确认后入库；每个日期成为一个时点。", "mas-board"),
        (D, "监测指标动态变化趋势", "“指标变化”卡，和本页看板的“和上次比”一列。", "mas-board"),
        (D, "可设置预警灵敏度", "本页“预警设置”：低 / 中 / 高，保存后全部历史重算。", "mas-conf"),
        (D, "可为指标设置权重", "本页“预警设置”：每项指标的权重，和一般指标合计门槛。", "mas-conf"),
        (D, "报警逻辑可设核心指标与一般指标", "本页“预警设置”：每项指标选核心 / 一般 / 不看。", "mas-conf"),
        (X, "仅输入 1 次指标 → 静态监测", "本页“评估路径”：只有 1 次化验时写明只做静态评分。", "mas-path"),
        (X, "输入 ≥2 次指标 → 静态 + 动态监测", "本页“评估路径”：两路各出结果，再合成关注等级。", "mas-path"),
    ]
    dyn_on = {i["code"] for i in conf["indicators"] if i["role"] != "OFF"}
    for r in rows:
        parts = []
        for it in r["items"]:
            how = []
            if it["static"]:
                how.append("静态 " + "/".join(it["static"]))
            if it["code"] in dyn_on:
                how.append("动态")
            parts.append(it["label"] + ("（" + "，".join(how) + "）" if how else "（只记录）"))
        items.append((N, r["zh"], "看板第 " + str(r["n"]) + " 行：" + "；".join(parts) + "。当前" + r["state"] + "。", "mas-board"))
    items += [
        (F, "动态性：观察指标动态变化", "“指标变化”卡和看板；每次新化验和上一次比。", "mas-board"),
        (F, "连续预警：连续多次输入的累积预警", "每次新化验自动重算全部受影响的时点，最新时点等级升高就推送状态通知。", "notify"),
        (F, "可配置：灵敏度、权重、核心/一般", "本页“预警设置”，保存成新版本，旧结果保留。", "mas-conf"),
        (F, "可用性：面向家属与地方医生", "化验单拍照识别、确认后入库；每张卡一个主结论 + 一句人话，细节点开看。", "card"),
        (F, "时效性：尽早发现", "本页“提前量”：动态提示比静态标准早几天。", "mas-lead"),
        (F, "定位边界：辅助预警，不替代诊疗", "每页底部写明“关注信号，不构成诊断或治疗建议”；无法计算不显示为低风险。", "card"),
    ]
    return [{"no": i + 1, "module": m, "req": r, "how": h, "go": g, "level": "M3"} for i, (m, r, h, g) in enumerate(items)]


# ----------------------------------------------------------------------------- 接口

# 体验腕带（oss 2026-10-14 09:18）：皮肤温度、心率只放在“持续发热”旁边作背景参考。皮温不是体温，不写 TEMP / FEVER，不进任何标准和动态。
CONTEXT_CODES = (("SOMALOOP_SKIN_TEMP", "皮肤温度", "°C"), ("SOMALOOP_HR", "心率", "bpm"))


def fever_context(inst) -> list:
    from types import SimpleNamespace  # noqa: PLC0415
    track = open_startrack(inst.ctx)
    try:
        snap = take_snapshot(track, inst.ctx, SimpleNamespace(codes=set(), labels={}))
    finally:
        track.close()
    out = []
    for code, zh, unit in CONTEXT_CODES:
        obs = sorted((o for o in snap.observations if o.code == code and o.instant is not None), key=lambda o: o.instant)
        if not obs:
            continue
        last = obs[-1]
        day = [o for o in obs if o.day == last.day]
        top = max(day, key=lambda o: float(o.payload["value_canonical"]))
        out.append({"code": code, "zh": zh + "（Somaloop 体验设备）", "unit": unit, "value": last.payload["value_raw"],
                    "at": last.instant.isoformat(), "day": last.day, "day_max": top.payload["value_raw"], "n_day": len(day)})
    return out


def view(inst) -> dict:
    track = open_startrack(inst.ctx)
    try:
        card = inst.card(track)
        ov = overrides(track)
        snap = take_snapshot(track, inst.ctx, card)
        res = _results(track, card)
    finally:
        track.close()
    eff = effective(inst.app.dynamic, ov)
    conf = conf_view(inst.app.dynamic, ov, card.dynamic.sensitivity, inst.app.registry)
    rows = board(snap, card, res, inst.app.rulepack, inst.app.registry, eff)
    rows[0]["context"] = fever_context(inst)
    return {"found": True, "conf": conf, "board": rows, "path": paths(res, inst.app.rulepack), "lead": lead(res),
            "checklist": checklist(rows, conf),
            "checklist_note": "证据等级 M3 = 在合成演示病例上跑通、界面可查；换成真实病例数据后再升级。"}


def apply(inst, body: dict) -> dict:
    """保存预警设置（灵敏度 + 指标设置）并按新定义重算全部过去时点。返回每个时点等级的前后对比。"""
    reg = inst.app.registry
    track = open_startrack(inst.ctx)
    try:
        card = inst.card(track)
        before = {tp: r["level"] for tp, r in _results(track, card)}
        before_ov, before_sens = overrides(track), card.dynamic.sensitivity
        ov = {} if body.get("reset") else normalize(inst.app.dynamic, body, reg)
        sens = inst.app.dynamic["default_sensitivity"] if body.get("reset") else body.get("sensitivity", before_sens)
        if sens not in SENSITIVITIES:
            raise H1Error("CONFIG_INVALID", "sensitivity")
        if ov == before_ov and sens == before_sens:
            return {"unchanged": True, "changes": [], "mas": view(inst)}
        at = inst.now()
        if sens != before_sens:
            track.execute("INSERT INTO card_setting (card_id, key, value, set_at) VALUES (?, 'sensitivity', ?, ?)",
                          (CARD, sens, at))
        if ov != before_ov:
            track.execute("INSERT INTO card_setting (card_id, key, value, set_at) VALUES (?, ?, ?, ?)",
                          (CARD, KEY, json.dumps(ov, sort_keys=True, ensure_ascii=False), at))
        track.commit()
    finally:
        track.close()
    result = retro.rerun(inst)  # 全部过去时点按现在的设置重算一遍（改回旧设置也重算，最新一次计算总是当前设置）
    track = open_startrack(inst.ctx)
    try:
        after = {tp: r["level"] for tp, r in _results(track, inst.card(track))}
    finally:
        track.close()
    changes = [{"tp": tp, "before": before.get(tp), "after": after.get(tp),
                "before_zh": LEVEL_ZH.get(before.get(tp), "—"), "after_zh": LEVEL_ZH.get(after.get(tp), "—")}
               for tp in sorted(set(before) | set(after)) if before.get(tp) != after.get(tp)]
    return {"unchanged": False, "changes": changes, "recomputed": result["evaluated"], "run_id": result["run_id"],
            "mas": view(inst)}
