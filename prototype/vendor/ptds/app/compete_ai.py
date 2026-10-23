"""竞争性解释的千问版本（R09 B1）：本机千问只根据结构化事实写人话，程序逐句核对，全部通过才替换程序版本。

- 事实来自 compete.explain() 的四列结果，每条事实记着出自哪一列；千问每句要写引用了哪些事实。
- 核对器（check）：说“缺/没有记录”的只能是缺数据的指标；说“未出现”的不能是缺数据的指标；
  提到某套方法时成立与否必须和它的结论一致；数字必须在事实里出现过；不能有诊断、病名、概率。
- 一次生成里有一句没过就重写一次；两次都没全过，就保留程序版本，并把没过的句子和原因摆出来。
- 只读：结果缓存在实例目录 lab/compete_ai.json（按事实指纹），不写星炬、星轨。
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

SYSTEM = ("你是一个帮家长看懂化验结果的助手。只能使用用户给出的事实，不能补充任何事实里没有的数字、指标、日期或医学判断；"
          "不写诊断，不写病名，不给总概率，不猜缺失项的值。输出 JSON："
          '{"sentences":[{"text":"一句中文","facts":["引用的事实编号，如 F3"]}],"summary":[{"text":"小结一句","facts":["F2"]}],"next":[{"id":"候选动作编号，如 A2","why":"一句理由"}],"ask":["带去问医生的一个问题"]}。'
          "sentences 4 到 6 句，每句不超过 60 个字；summary 1 到 2 句，根据“换算法再算”的事实说这个等级稳不稳、主要靠哪一套算法撑着，不重复数数，“稳”或“不稳”要和事实一致；"
          "next 从“候选动作”里挑最该先做的 1 到 3 个排好先后，why 用一句人话说为什么先做它，只能用候选里出现过的指标；"
          "ask 写 0 到 3 个带去问医生的问题，只能基于事实和候选，不写用药、治疗、剂量，不给时间承诺。"
          "事实编号只写在 facts 里，text 里不要出现 F1、F2 这类编号。"
          "内容：1) 几套方法分别得出什么；2) 它们为什么不一样（用到的指标不同、缺数据、看的是变化还是界值）；"
          "3) 和上一次比，哪些指标的变化值得关注；4) 还缺哪些数据才能让结论更确定。"
          "注意：前提满足不等于成立，每套方法成立与否只看它那条“结论”事实和“原因”事实；"
          "“缺数据”（没有记录）和“未出现”（记录了没有）是两回事，不能混用。")
SYSTEM_RETRO = ("你是一个帮家长看懂化验结果的助手。只能使用用户给出的事实，不能补充任何事实里没有的数字、指标、日期或医学判断；"
                "不写诊断，不写病名，不给总概率，不猜缺失项的值。事实说的是：同一段时间，换几种方法把每个时点重新算一遍，第一次提示落在哪天。输出 JSON："
                '{"sentences":[{"text":"一句中文","facts":["引用的事实编号，如 F3"]}],"summary":[{"text":"小结一句","facts":["F2"]}],"next":[{"id":"候选动作编号，如 A2","why":"一句理由"}],"ask":["带去问医生的一个问题"]}。'
                "sentences 3 到 5 句，每句不超过 60 个字：几种方法第一次提示分别在哪天、差几天、为什么（哪套规则先看到变化）、哪些一直算不了；"
                "说“早/晚几天”时，谁早谁晚必须和事实一致；summary 1 到 2 句，说这个提前量靠不靠得住、靠的是哪一套方法，不重复数数；"
                "next 从“候选动作”里挑最该先做的 1 到 3 个排好先后，why 用一句人话说为什么先做它；"
                "ask 写 0 到 3 个带去问医生的问题，只能基于事实和候选，不写用药、治疗、剂量，不给时间承诺。"
                "事实编号只写在 facts 里，text 里不要出现 F1、F2 这类编号。"
                "“缺数据”（没有记录）和“未出现”（记录了没有）是两回事，不能混用。")
REF = re.compile(r"[（(]?\s*(?:事实\s*)?F\d+(?:\s*[、,，和及/]\s*F\d+)*\s*[)）]?")  # 句子里夹带的事实编号
SALT = "5"  # 改了写法就换盐，旧缓存作废
CARE_WORDS = ("用药", "服用", "吃药", "停药", "加药", "减药", "剂量", "治疗", "激素", "输液", "住院", "手术")
PROMISE = re.compile(r"\d+\s*(天|小时|周|个月)(内|后|之内)|马上|立即|立刻|尽快")
BANNED = ("诊断", "确诊", "巨噬细胞活化综合征", "概率")
ATTEMPTS = 2
LOCK = threading.Lock()  # 千问一次只写一份
JOBS: dict = {}  # (实例根目录, 指纹) → 状态


def _flat(lines):
    for ln in lines:
        yield ln
        yield from _flat(ln.get("items") or [])


def short_name(col: dict) -> str:
    return re.sub(r"（.*?）", "", col["name"]).strip()


def facts_of(c: dict) -> tuple:
    """事实（文本, 列 id）+ 状态表（指标名 → 缺数据 / 未出现 / 有记录）+ 每套方法的结论。"""
    if c.get("kind") in ("retro", "page"):  # 回溯分叉、星灵页面解读：事实已经拼好
        return [tuple(f) for f in c["facts"]], dict(c.get("status_map") or {}), {}
    out, status = [], {}
    add = lambda text, cid: out.append((text, cid))  # noqa: E731
    for col in c["columns"]:
        name = short_name(col)
        add(f"{name} 的结论：{col['result_zh']}", col["id"])
        for g in col["groups"]:
            if col["id"] != "DYNAMIC" and g["zh"] not in ("前提", "必需"):
                add(f"{name} 的原因：{g['zh']}", col["id"])
        if col.get("missing"):
            add(f"{name} 缺数据（没有记录）：{'、'.join(col['missing'])}", col["id"])
        for m in col.get("missing") or []:
            status[m] = "缺数据"
        for g in col["groups"]:
            for ln in _flat(g["lines"]):
                ind = ln["need"].split(" ")[0].split("：")[0]
                if ind.startswith("以下"):
                    continue
                got = ln.get("got") or ""
                if got == "否" or got.startswith("未出现"):
                    status.setdefault(ind, "未出现")
                elif "没有" in got or ln["outcome"] in ("缺数据", "算不了"):
                    status.setdefault(ind, "缺数据")
                elif ln.get("code"):
                    status.setdefault(ind, "有记录")
                if (ln["outcome"] in ("满足", "超过变化阈值") and not ln["need"].endswith("：是")) or (col["id"] == "DYNAMIC" and got):
                    add(f"{name} · {ln['need']}：{got or '—'}（{ln['outcome']}）", col["id"])
    seen = [k for k, v in status.items() if v == "未出现"]
    if seen:
        add("记录了、但未出现的：" + "、".join(seen), None)
    for i, a in enumerate((c.get("next") or {}).get("actions") or []):
        add(f"候选动作 A{i + 1}：{a['title']}。{a['text']}" + ("问题：" + "；".join(a["ask"]) if a.get("ask") else ""), (a.get("cols") or [None])[0])
    sb = c.get("stability")
    if sb:
        add(f"换算法再算：共 {sb['alt']} 种，其中 {sb['changed']} 种的综合等级不再是“{c['level_zh']}”，"
            + ("这个等级不稳" if not sb["stable"] else "变的只是缺数据算不了，没有相反的结论，这个等级基本稳" if sb["changed"] else "这个等级比较稳"), None)
        for r in sb["rows"]:
            add(f"换算法再算 · {r['zh']}：{r['level_zh']}" + ("（变了）" if r["changed"] else "（没变）"), None)
    return out, status, {short_name(col): col["result"] for col in c["columns"]}


def check(text: str, facts: str, status: dict, results: dict) -> list:
    bad = []
    for clause in re.split(r"[；。;，,]", text):  # 说"缺"的子句里提到的指标，必须真是缺数据
        if re.search(r"缺|没有记录|无记录|无法计算|没记录|没有数据", clause):
            for name, st in status.items():
                if name in clause and st != "缺数据":
                    bad.append(f"把{name}（{st}）说成缺数据")
        if re.search(r"未出现|没有出现|没出现", clause):
            for name, st in status.items():
                if name in clause and st == "缺数据":
                    bad.append(f"把{name}（缺数据）说成未出现")
    names = sorted(results, key=lambda n: text.find(n) if n in text else 1e9)
    for i, n in enumerate(names):  # 提到某套方法时，说的成立与否要和它的结论一致
        if n not in text:
            continue
        start = text.find(n) + len(n)
        nxt = [text.find(m) for m in names[i + 1:] if m in text and text.find(m) > start]
        seg = text[start:min(nxt) if nxt else len(text)]
        r = results[n]
        if r == "NOT_MET" and (re.search(r"(?<!不)(?<!无法判定是否)成立", seg) or re.search(r"(均|都|全部).{0,4}满足", seg)):
            bad.append(f"{n} 实际未达到")
        if r == "MET" and "不成立" in seg:
            bad.append(f"{n} 实际成立")
        if r == "INDETERMINATE" and re.search(r"(?<!无法判定是否)(不?成立)", seg) and "无法" not in seg:
            bad.append(f"{n} 实际算不了")
    known = {x.lstrip("+-") for x in re.findall(r"[-+]?\d+(?:\.\d+)?", facts)}
    for n in re.findall(r"[-+]?\d+(?:\.\d+)?", text):  # 整个数要在事实里出现过（18 不能借 180 的光）
        if n.lstrip("+-") not in known:
            bad.append("数字 " + n + " 不在事实里")
    for w in BANNED:
        if w in text:
            bad.append("用了不该用的词：" + w)
    return bad


DAYS = re.compile(r"(早|晚|提前|推迟|迟)\s*(?:了\s*)?(\d+)\s*天")


def check_retro(text: str, facts: str, status: dict, c: dict) -> list:
    """回溯分叉另加：说“早/晚 N 天”时，N 要是程序算出的天数，谁早谁晚要和它对上；一直算不了的方法不能说成提示了。"""
    bad = check(text, facts, status, {})
    days = {x["verdict"].get("days") for x in c["lanes"] if x["verdict"].get("days")}
    for _, n in DAYS.findall(text):
        if int(n) not in days:
            bad.append(f"差 {n} 天和程序算的不一致")
    names = {}
    for x in c["lanes"]:
        for nm in {x["zh"], x["zh"].replace("只按 ", "")}:
            if len(nm) >= 3:
                names[nm] = x
    hits, raw = [], sorted(((text.find(n), n) for n in names if n in text), key=lambda t: (t[0], -len(t[1])))
    for pos, n in raw:  # “只按 HLH-2004 标准”里的“HLH-2004 标准”不再算一次
        if not hits or pos >= hits[-1][0] + len(hits[-1][1]):
            hits.append((pos, n))
    for i, (pos, n) in enumerate(hits):
        end = next((q for q, m in hits[i + 1:] if q > pos and m not in n), len(text))
        seg, v = text[pos + len(n):end], names[n]["verdict"]["state"]
        mine = re.split(r"[；。]|而|但", seg)[0]
        early = re.search(r"比(现在|正式)[^，。；]{0,6}(早|提前)", mine) or (
            re.search(r"早\s*\d+\s*天|提前", mine) and not re.search(r"(现在的方法|正式结果|正式线|变化规则|变化)[^，。；比]{0,4}(早|提前)", mine))
        if v == "LATE" and early:
            bad.append(f"{n} 实际比现在的方法晚")
        if v == "EARLY" and re.search(r"晚\s*\d+\s*天|推迟", mine):
            bad.append(f"{n} 实际比现在的方法早")
        if v == "NA" and re.search(r"提示|关注", mine) and not re.search(r"算不了|无法|缺", mine):
            bad.append(f"{n} 实际一直算不了")
    return bad


def check_retro_summary(text: str, facts: str, status: dict, c: dict) -> list:
    """回溯小结另加：阈值还是演示占位值时，不能说它已经验证过、靠得住。"""
    bad = check_retro(text, facts, status, c)
    if c.get("placeholder") and re.search(r"(?<![没未])(?<!没有)(?<!还没)(经过|已经|已)验证|靠得住|可靠", text) and not re.search(r"没有经过验证|未经验证|还没验证|没验证|不一定靠得住|不可靠|靠不住", text):
        bad.append("变化阈值还是演示占位值，句子却说它可靠")
    return bad


def check_summary(text: str, facts: str, status: dict, results: dict, stable: bool) -> list:
    """小结另加一条：不能和程序算出的稳不稳相反。"""
    bad = check(text, facts, status, results)
    unsure = re.search(r"不稳|不太稳|不确定|不牢靠|不可靠", text)
    if stable and unsure:
        bad.append("程序算出这个等级比较稳，句子却说不稳")
    if not stable and not unsure and re.search(r"稳|可靠|确定", text):
        bad.append("程序算出这个等级不稳，句子却说稳")
    return bad


def check_next(text: str, facts: str, status: dict, results: dict, allowed: str) -> list:
    """下一步另加三条：只能用候选里出现过的指标；不写用药治疗；不给时间承诺。"""
    bad = check(text, facts, status, results)
    for name in status:
        if len(name) >= 2 and name in text and name not in allowed:
            bad.append(f"{name} 不在候选动作里")
    for w in CARE_WORDS:
        if w in text:
            bad.append("写了用药或治疗：" + w)
    if PROMISE.search(text):
        bad.append("给了时间承诺")
    return bad


def fingerprint(c: dict) -> str:
    facts, _, _ = facts_of(c)
    return hashlib.sha256(json.dumps([SALT, c["tp"], c["level_zh"], facts], ensure_ascii=False).encode()).hexdigest()[:16]


def write(llm, c: dict) -> dict:
    """同步：让千问写，逐句核对。返回 {state: ok|rejected|error, sentences, rejected, seconds, by}。"""
    if c.get("kind") == "page":
        import starling_page  # noqa: PLC0415
        return starling_page.write(llm, c)
    facts, status, results = facts_of(c)
    numbered = "\n".join(f"F{i + 1} {t}" for i, (t, _) in enumerate(facts))
    cols = {f"F{i + 1}": cid for i, (_, cid) in enumerate(facts)}
    t0, tried = time.time(), []
    retro = c.get("kind") == "retro"
    sent_ok = (lambda t: check_retro(t, numbered, status, c)) if retro else (lambda t: check(t, numbered, status, results))
    head = f"时间段 {c.get('span')}，换几种方法回头再算。事实：\n" if retro else f"时点 {c['tp']}，综合关注等级：{c['level_zh']}。事实：\n"
    for n in range(1, ATTEMPTS + 1):
        try:
            raw = llm.chat(SYSTEM_RETRO if retro else SYSTEM, head + numbered)
            m = re.search(r"\{.*\}", raw, re.S)
            sents = json.loads(m.group(0))["sentences"] if m else []
            sents = [s for s in sents if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip()]
        except Exception as e:  # noqa: BLE001
            tried.append({"text": "千问没有返回可以读的结果（" + type(e).__name__ + "）", "bad": ["格式不对"]})
            continue
        rows = []
        for s in sents:
            refs = [f for f in (s.get("facts") or []) if isinstance(f, str)]
            ids = []
            for f in refs:
                if cols.get(f) and cols[f] not in ids:
                    ids.append(cols[f])
            text = re.sub(r"\s+([，。；])", r"\1", REF.sub("", s["text"])).strip()
            rows.append({"text": text, "cols": ids[:3], "bad": sent_ok(text)})
        if len(rows) >= 3 and not any(r["bad"] for r in rows):
            summ, sb = [], c.get("stability") or {}
            try:
                for s in (json.loads(m.group(0)).get("summary") or [])[:2]:
                    if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip():
                        t = re.sub(r"\s+([，。；])", r"\1", REF.sub("", s["text"])).strip()
                        summ.append({"text": t, "bad": check_retro_summary(t, numbered, status, c) if retro
                                     else check_summary(t, numbered, status, results, bool(sb.get("stable")))})
            except (ValueError, AttributeError):
                summ = []
            ok_summary = [{"text": x["text"]} for x in summ] if summ and not any(x["bad"] for x in summ) else []
            tried += [{"text": x["text"], "bad": x["bad"]} for x in summ if x["bad"]]
            acts = (c.get("next") or {}).get("actions") or []
            allowed = " ".join(a["title"] + a["text"] + "".join(a.get("ask") or []) for a in acts)
            nxt, asks = [], []
            try:
                doc = json.loads(m.group(0))
                for x in (doc.get("next") or [])[:3]:
                    if not isinstance(x, dict) or not isinstance(x.get("why"), str):
                        continue
                    k = re.sub(r"\D", "", str(x.get("id") or ""))
                    if not k or not (1 <= int(k) <= len(acts)) or any(y["id"] == acts[int(k) - 1]["id"] for y in nxt):
                        tried.append({"text": str(x.get("id")), "bad": ["不是候选里的动作"]})
                        continue
                    t = re.sub(r"\s+([，。；])", r"\1", REF.sub("", x["why"])).strip()
                    b = check_next(t, numbered, status, results, allowed) + (check_retro(t, numbered, status, c) if retro else [])
                    if b:
                        tried.append({"text": t, "bad": sorted(set(b))})
                    else:
                        nxt.append({"id": acts[int(k) - 1]["id"], "why": t})
                for q in (doc.get("ask") or [])[:3]:
                    if isinstance(q, str) and q.strip():
                        t = re.sub(r"\s+([，。；？])", r"\1", REF.sub("", q)).strip()
                        b = check_next(t, numbered, status, results, allowed) + (check_retro(t, numbered, status, c) if retro else [])
                        if b:
                            tried.append({"text": t, "bad": sorted(set(b))})
                        else:
                            asks.append(t)
            except (ValueError, AttributeError):
                pass
            return {"state": "ok", "summary": ok_summary, "next": nxt, "ask": asks, "sentences": [{"text": r["text"], "cols": r["cols"]} for r in rows],
                    "rejected": tried, "checked": len(rows), "seconds": round(time.time() - t0),
                    "by": _sign(llm), "attempts": n}
        tried += [{"text": r["text"], "bad": r["bad"]} for r in rows if r["bad"]] or [{"text": "只写了 %d 句" % len(rows), "bad": ["句子太少"]}]
    return {"state": "rejected", "sentences": [], "rejected": tried, "seconds": round(time.time() - t0),
            "by": _sign(llm), "attempts": ATTEMPTS}


def _sign(llm) -> str:
    import starling_page  # noqa: PLC0415
    return starling_page.sign(llm)


def _cache_path(root: Path) -> Path:
    return Path(root) / "lab" / "compete_ai.json"


def _load(root: Path) -> dict:
    try:
        return json.loads(_cache_path(root).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _save(root: Path, fp: str, res: dict) -> None:
    p = _cache_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc = _load(root)
    doc[fp] = res
    doc = dict(list(doc.items())[-40:])  # 只留最近 40 份
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False), "utf-8")
    tmp.replace(p)


def status(llm, root: Path, c: dict, start: bool = True) -> dict:
    """查（必要时在后台开始）这一时点的千问版本。事实没变就用缓存。"""
    fp = fingerprint(c)
    hit = _load(root).get(fp)
    if hit and (hit.get("state") != "rejected" or not start):  # 没通过核对的不当定论：再点一次就重新写（oss 2026-10-15 演示前排查）
        return dict(hit, fp=fp)
    key = (str(root), fp)
    job = JOBS.get(key)
    if job:
        if job["state"] != "running":
            JOBS.pop(key, None)  # 出错或千问没起来：告诉一次，下次再试
        return dict(job, fp=fp)
    if llm is None or not llm.cfg.get("model"):
        return {"state": "no_llm", "fp": fp}
    if not start:
        return {"state": "idle", "fp": fp}
    JOBS[key] = {"state": "running", "since": time.time()}

    def run():
        try:
            with LOCK:
                if not llm.ensure():
                    JOBS[key] = {"state": "no_llm"}
                    return
                res = write(llm, c)
            _save(root, fp, res)
            JOBS.pop(key, None)
        except Exception as e:  # noqa: BLE001
            JOBS[key] = {"state": "error", "why": type(e).__name__}

    threading.Thread(target=run, daemon=True).start()
    return {"state": "running", "fp": fp}
