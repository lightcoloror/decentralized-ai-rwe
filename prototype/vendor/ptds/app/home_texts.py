"""首页文字（oss 2026-10-15 r65/r66）：大标题和每张实例卡（标签、卡名、说明、卡点 / 目标 / 行动 / 结果）可以用齿轮改。

默认文字写在这里；改动只追加到 <实例根目录>/home_texts.jsonl（每行一条：改标题、改某张卡、恢复默认），最新一条为准，旧版本都留着。
卡片标签同时是页面右上角显示的实例名；卡名只在首页卡片上。不改程序文件，不改 product_config.json，不碰任何实例数据。
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

LOCK = threading.Lock()
TITLE = "从关注一个状态，到关注人的一生"
ROWS = ("卡点", "目标", "行动", "结果")
MAX = {"tag": 30, "name": 20, "note": 120, "row": 300, "title": 40}

DEFAULTS = {
    "sJIA 演示病例": {"tag": "罕见病 · sJIA 预警检测平台", "name": "我的孩子",
                   "note": "欢迎患者和患者家属试用，相关数据会在赛后完全清除，保障隐私安全。",
                   "rows": ["sJIA（全身型幼年特发性关节炎）是儿童罕见自身炎症性疾病，少数并发巨噬细胞活化综合征（MAS），进展快；早期信号散在体温、心率、化验多处，单项常在正常范围，趋势易漏看。",
                            "把分散的个人数据放到一处，尽早看出状态变化。",
                            "统一纳管可穿戴设备、病历化验、手工录入与基因数据；多状态矩阵实时检测，用回溯式重计算和竞争性解释给出依据。",
                            "每一次状态变化都能追溯到原始数据；AI 贯穿采集、清洗、纳管到分析解释的全过程。"]},
    "LIVE_REAL": {"tag": "个人可信数据基座", "name": "我的状态",
                  "note": "个人数据的处理加工分析都在本机完成，原始数据未经授权绝不出域。",
                  "rows": ["人们对健康、长寿和自身状态越来越关注，而个人健康数据散落在设备、报告和各类 App 里，自己难以掌握，也难以被可信地使用。",
                           "让个人掌握自己的数据：提供一个完全本地化的选项，从归集、清洗、加工到分析解释都在本机完成，用于关注自身状态。",
                           "纳管作者本人完全真实的部分生理数据，包括可穿戴设备、基因测序数据、体检报告等；数据的来源、版本和授权全程留痕。",
                           "在个人端实现生理与健康数据的“大一统”，形成可用于长寿、恢复、睡眠、运动、炎症等状态参考的专项状态矩阵与解释分析。"]},
    "ELDER": {"tag": "个人健康数据", "name": "我的老人",
              "note": "个人数据的处理加工分析都在本机完成，原始数据未经授权绝不出域。",
              "rows": ["老人的慢病、用药和身体机能变化分散在多家医院、体检和家用设备里；变化往往很慢，单次检查常在正常范围，子女不在身边时更难察觉。",
                       "把老人分散的健康数据放到一处，看清长期趋势，尽早发现机能下滑和用药风险。",
                       "纳管可穿戴设备、体检报告、化验和用药记录；按状态规则持续计算，每个结论都能追溯到原始数据；授权给家人或医生时全程留痕。",
                       "形成老人自己的长期状态基线，覆盖睡眠、活动、心血管、代谢等方面；出现变化时提醒家人，带着依据去问医生。"]},
}


class HomeError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


def _path(root: Path) -> Path:
    return Path(root) / "home_texts.jsonl"


def _rows(root: Path) -> list:
    p = _path(root)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]


def view(root: Path, keys) -> dict:
    """{title, cards: {key: {tag, name, note, rows:[[label, text]...], edited}}, edited_title}；只给传入的实例 key。"""
    title, cards = None, {}
    for r in _rows(root):
        if r.get("target") == "title":
            title = None if r.get("reset") else r.get("text")
        elif r.get("target") in DEFAULTS:
            cards[r["target"]] = None if r.get("reset") else r.get("fields")
    out = {}
    for k in keys:
        if k not in DEFAULTS:
            continue
        d = dict(DEFAULTS[k], **(cards.get(k) or {}))
        out[k] = {"tag": d["tag"], "name": d["name"], "note": d["note"], "rows": [[ROWS[i], d["rows"][i]] for i in range(4)],
                  "edited": bool(cards.get(k))}
    return {"title": title or TITLE, "edited_title": bool(title), "cards": out}


def _clean(v, limit: int, field: str) -> str:
    s = " ".join(str(v or "").split())
    if not s or len(s) > limit:
        raise HomeError("FIELD_INVALID", f"{field}：1～{limit} 个字")
    return s


def save(root: Path, body: dict, now: str) -> None:
    target = str(body.get("target") or "")
    if target != "title" and target not in DEFAULTS:
        raise HomeError("TARGET_UNKNOWN", target)
    rec = {"at": now, "target": target}
    if body.get("reset"):
        rec["reset"] = True
    elif target == "title":
        rec["text"] = _clean(body.get("text"), MAX["title"], "大标题")
    else:
        f = body.get("fields") or {}
        rows = f.get("rows") or []
        if len(rows) != 4:
            raise HomeError("FIELD_INVALID", "卡点、目标、行动、结果四行都要有")
        rec["fields"] = {"tag": _clean(f.get("tag"), MAX["tag"], "标签"), "name": _clean(f.get("name"), MAX["name"], "卡名"),
                         "note": _clean(f.get("note"), MAX["note"], "说明"),
                         "rows": [_clean(x, MAX["row"], ROWS[i]) for i, x in enumerate(rows)]}
    with LOCK:
        p = _path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
