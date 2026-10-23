"""PTDS 本机进程（10-17 演示版）：星炬、星轨、星簇三个模块在一个进程里，各写各的库。

    python3 app/server.py                 # 默认 127.0.0.1:8780，实例根目录 ~/PTDS-instances
    python3 app/server.py --port 8780 --root ~/PTDS-instances

星炬保存（正式库 + 同事务 outbox）→ 立即导出 H1 文件 → 星轨导入并计算（新时点与更正过的时点都算）。
启动时先补导出、补导入、补计算，"保存了但没算"的时点不会丢。只监听 127.0.0.1。
"""
from __future__ import annotations

import argparse
import base64
import socket
import hashlib
import json
import os
import re
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent / "core"))
import tzcompat  # noqa: E402 — 要在任何模块导入 zoneinfo 之前：Windows 缺时区库时 Asia/Shanghai 用固定东八区兜底

TZ_FALLBACK = tzcompat.install()
from zoneinfo import ZoneInfo  # noqa: E402

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP / "core"))

from cards import (ALERT_SUFFIX, BannerNotifier, MacOSNotifier, _obs_json, ack_alert, card_state, current_sensitivity, deliver_pending,  # noqa: E402
                   load_card, open_startrack, recompute, set_sensitivity, sync, take_snapshot)
from h1_common import (DictionaryRegistry, H1Error, canonical_bytes, init_instance, load_dictionary, load_instance,  # noqa: E402
                       strict_loads, time_key)
from startorch_outbox import (ObservationInput, export_pending, export_status, open_startorch,  # noqa: E402
                              repair_exports, retract_observation, save_batch)
from startorch_table import parse_table, unique_key_for_lab  # noqa: E402
from startrack_import import h1_status, import_pending  # noqa: E402
from vitals import vitals_state  # noqa: E402
import compete  # noqa: E402
import compete_ai  # noqa: E402
import card_thresholds
import custom_cards  # noqa: E402
import sleep_card  # noqa: E402
import bioage  # noqa: E402
import engines  # noqa: E402
import rule_registry  # noqa: E402
import device_watch  # noqa: E402
import evidence_graph  # noqa: E402
import evidence_pack  # noqa: E402
import gene_db  # noqa: E402
import gene_profile  # noqa: E402
import recognize  # noqa: E402
import retro  # noqa: E402
import mas_board  # noqa: E402
import starling  # noqa: E402
import starling_page  # noqa: E402
import meds  # noqa: E402
import gene_targets  # noqa: E402
import starling_ask  # noqa: E402
import starling_history  # noqa: E402
import rule_notice  # noqa: E402
import share  # noqa: E402
import starling_memory  # noqa: E402
from bridge import Bridge  # noqa: E402
from cluster import ClusterStore  # noqa: E402
import oura  # noqa: E402
import guest_band  # noqa: E402
import desktop_tail  # noqa: E402
import pillbox
import phone_tail  # noqa: E402
import band_cards
import obs_time
import input_guard
import home_texts
import vitals_ledger  # noqa: E402
import starling_baseline
import starling_weekly
import state_reports
import report_phone
import baseline_view  # noqa: E402
import deid  # noqa: E402
from sqlite_util import transaction  # noqa: E402
import batch  # noqa: E402
import muse_sessions  # noqa: E402

CORE = APP / "core"
DEFAULT_INSTANCES = [
    # oss 2026-10-14 09:18：体验腕带（Somaloop）读数进 sJIA 演示的时间线和状态计算，性质如实为 REAL，所以演示病例两种性质都收；
    # 10-15 起（oss）：演示今后用真实脱敏数据，自己录入、识别、批量导入默认“真实”；原有的合成病例数据仍标合成
    {"key": "sJIA 演示病例", "id": "demo-sjia", "kind": "DEMO", "tz": "Asia/Shanghai", "name": "sJIA 演示病例",
     "accept": ["SYNTHETIC", "REAL"], "default_nature": "REAL", "cards": ["SJIA_FOCUS"], "replay": False},
    {"key": "LIVE_REAL", "id": "live-real", "kind": "REAL", "tz": "Asia/Shanghai", "name": "我的真实数据",
     "accept": ["SYNTHETIC", "REAL"], "cards": ["SJIA_FOCUS", "VITALS"], "replay": False},
    # oss 2026-10-15 r66：第三个实例「我的老人」，独立的数据目录和数据库；只收真实数据，只带「我的体征」卡，设备都不默认接
    {"key": "ELDER", "id": "elder", "kind": "REAL", "tz": "Asia/Shanghai", "name": "个人健康数据",
     "accept": ["REAL"], "cards": ["VITALS"], "replay": False},
    {"key": "LIVE", "id": "live-replay", "kind": "REAL", "tz": "Asia/Shanghai", "name": "现场回放",
     "accept": ["SYNTHETIC"], "cards": ["VITALS"], "replay": True},
]
METHOD_SOURCE = {"manual": "MANUAL", "table": "TABLE", "ocr": "OCR_LLM"}


def sync_policy(root: Path, accept: list, app) -> None:
    """Existing instance policy is authoritative; startup must not rewrite it."""
    doc = strict_loads((root / "instance.json").read_bytes().decode("utf-8"))
    old = (doc.get("data_policy") or {}).get("accept")
    if old != list(accept):
        app.log("data_policy_config_mismatch", doc["instance_id"], "existing_policy_retained")


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def all_observations(track, ctx, registry) -> list:
    """没有启用关注卡的实例（我的真实数据）：星轨里每条当前有效观测，形状同关注卡快照的 timeline。"""
    labels = {code: c.label_zh for code, c in registry.current.codes.items()}
    snap = take_snapshot(track, ctx, SimpleNamespace(codes=set(), labels=labels))
    order = lambda o: (o.day or "~", o.instant.astimezone(timezone.utc).isoformat() if o.instant else "", o.code)  # noqa: E731
    return [_obs_json(o, SimpleNamespace(labels=labels)) for o in sorted(snap.observations, key=order)]



# 设备小尾巴能选的读数：只要动态读数，不要厂商评分（oss 2026-10-14）
TAIL_CODES = {"oura": ("OURA_HR", "OURA_STEPS", "OURA_CAL_TOTAL", "OURA_CAL_ACTIVE", "OURA_SPO2", "OURA_HRV", "OURA_LOWEST_HR",
                       "OURA_RESP_RATE", "OURA_TEMP_DEV", "OURA_TOTAL_SLEEP", "OURA_WORKOUT_MIN")}

def page_ctx(app, inst, snap, pg, card="sjia-mas", tp="", dk=""):
    """星灵三页和来龙去脉浮窗的记录事实（只用记录、不含健康数值）。卡被隐藏或时点没有结果 → None；未知页面 → KeyError。"""
    hidden = evidence_graph.hidden_cards(inst)
    if pg == "graph":
        records = [r for r in inst.cluster.records(snap) if not r.get("hidden")]  # 测试时记、已隐藏的授权不交给星灵（对象写的是“11 / 111”，会被当成数值挡下）
        cards = ([{"card_id": "sjia-mas", "name": "sJIA 关注卡"}] if inst.sjia and "sjia-mas" not in hidden else []) + \
            [{"card_id": c["card_id"], "name": c["name"]} for c in snap.get("custom_cards") or []] + evidence_graph.engine_cards(inst)
        return starling_page.graph_page(inst, evidence_graph.traceable(inst, hidden), snap, records, cards)
    if pg == "trace":
        if card in hidden:
            return None
        t = evidence_graph.trace(inst, tp, [r for r in inst.cluster.records(snap) if not r.get("hidden")], inst.cluster.list(inst.now()), card_id=card)
        if not t.get("found"):
            return None
        t["verify"] = evidence_pack.verify_one(inst, t["card_id"], t["tp"], t["run"]["run_id"])
        return starling_page.trace(inst, t)
    if pg == "data":
        labels = {o["code"]: o.get("label_zh") or o["code"] for o in snap.get("timeline") or []}
        return starling_page.data_page(inst, snap, datetime.now(ZoneInfo(inst.ctx.tz)), labels)
    if pg == "sources":
        try:
            br = app.bridge(inst).state()
        except Exception:  # noqa: BLE001
            br = None
        return starling_page.sources_page(inst, snap, Sources(inst).read(), br, len(GeneStore(inst).list()))
    if pg == "alert":  # 规则提醒小卡上的“星灵讲讲”：为什么触发（只给规则名、各路结论、变化方向、发提醒的规矩）
        c = rule_notice.why_ctx(inst, snap, dk)
        if c is not None:
            starling.check_context([f for f, _ in c["facts"]], c.pop("literals"))
        return c
    raise KeyError(pg)


def ask_facts(app, inst, snap, page):
    """问星灵：按块拼记录事实（只用记录、不含健康数值），先拼好，问模型时不再碰实例。→ facts_for(area)。"""
    hidden = evidence_graph.hidden_cards(inst)
    out = {}
    lits = set(evidence_graph.SRC_ZH.values())
    def safe(x):  # 某一页的记录里混进了数值就不用那一页，问星灵照样能答，不再整条请求断掉（oss 2026-10-15 演示前排查）
        try:
            return page_ctx(app, inst, snap, x) or {"facts": []}
        except starling.RawValueInContext:
            app.log("starling_ask_page_blocked", x)
            return {"facts": []}
    t, d, s_ = (safe(x) for x in ("graph", "data", "sources"))
    tf = [f for f, _ in d["facts"]] + [f for f, _ in s_["facts"]] + \
        [f for f, _ in t["facts"] if f.startswith(("状态结论", "星炬里的正式数据", "追不全"))]
    lits |= {x for x in (snap.get("timeline") and {o.get("label_zh") for o in snap["timeline"]} or set()) if x} | {"最近 7 天", "Oura", "Somaloop", "Qkeer"}
    out["torch"] = (tf, lits)
    cards = ([("sjia-mas", "sJIA 关注卡")] if inst.sjia and "sjia-mas" not in hidden else []) + \
        [(c["card_id"], c["name"]) for c in snap.get("custom_cards") or []] + [(c["card_id"], c["name"]) for c in evidence_graph.engine_cards(inst)]
    kf = [f"我绑定的状态卡有 {len(cards)} 张" + ("：" + "、".join(n for _, n in cards[:8]) if cards else "")]
    kf += [f for f, _ in t["facts"] if f.startswith(("星轨一共算过", "星轨发过", "参与计算"))]
    if inst.sjia and "sjia-mas" not in hidden:
        tps = snap.get("timepoints") or []
        if tps:
            kf.append("sJIA 关注卡各时点的综合关注等级：" + "；".join(f"{x['tp']} {x.get('level_zh') or evidence_graph.LEVEL_ZH.get(x['level'], x['level'])}" for x in tps))
        al = snap.get("alerts") or []
        if al:
            kf.append("提醒：" + "；".join(f"{a['tp']} {evidence_graph.LEVEL_ZH.get(a['level'], a['level'])}" for a in al[-5:]))
    kf.append("状态实验室里有竞争性解释和回溯式重计算，结果只用于测试，不是结论")
    kf.append("状态规则库列出每个算法的出处、版本和原文链接")
    out["track"] = (kf, lits | {n for _, n in cards} | {"规则包 0.1", "规则包 0.2"})
    cl = starling.build(inst, {"page": "cluster"}, snap, inst.cluster.records(snap), inst.cluster.list(inst.now()), [])
    out["cluster"] = ([f for f in cl["facts"] if not f.startswith("数据性质")] + [f for f, _ in t["facts"] if f.startswith("数据离开本机")], cl["literals"] | lits)
    if page.get("page"):
        pc = starling.build(inst, page, snap, inst.cluster.records(snap), inst.cluster.list(inst.now()), GeneStore(inst).list())
        pf = [f"当前页面：{pc['page_zh']}", f"页面说明：{pc['what']}"] + pc["facts"]
        if "sjia-mas" in hidden:
            pf = [f for f in pf if "sJIA" not in f]  # 隐藏的卡不能漏到别的页面
        out["page"] = (pf, pc["literals"] | lits)
    else:
        out["page"] = ([], set())
    return lambda area: out[area]


MEM_STORES: dict = {}


def mem_store(app, inst):
    """星灵记忆（独立 SQLite）。开关关着 → None。"""
    if not starling_memory.enabled(app.config):
        return None
    root = str(inst.ctx.root)
    if root not in MEM_STORES:
        cfg = dict({"server": app.config.get("llm", {}).get("server", "llama-server"),
                    "embed_model": "~/Models/bge-m3/bge-m3-Q8_0.gguf"}, **(app.config.get("starling_memory") or {}))
        MEM_STORES[root] = starling_memory.Store(inst.ctx.root, cfg)
    return MEM_STORES[root]


class NextStepMacNotifier(MacOSNotifier):
    """Mac 通知：关注卡的提醒在固定结尾前带上“带去问医生”（只改发出去的文字，提醒记录本身不动）。"""

    def __init__(self, app):
        self.app = app

    def send(self, title: str, body: str, level: str) -> None:
        super().send(title, self.app.with_next(body), level)


class Instance:
    def __init__(self, app: "App", spec: dict):
        self.app, self.spec = app, spec
        root = app.root / spec["id"]
        if not (root / "instance.json").exists():
            init_instance(app.root, spec["id"], spec["kind"], spec["tz"], spec["name"],
                          datetime.now(ZoneInfo(spec["tz"])).isoformat(timespec="seconds"),
                          {"accept": spec["accept"]})
        else:
            sync_policy(root, spec["accept"], app)
        self.ctx = load_instance(root)
        # 本实例自己录入、导入、分享时默认的数据性质（以前从“只收合成”推断；演示病例放开 REAL 后仍是合成）
        self.nature = input_guard.nature(spec.get("default_nature", input_guard.MISSING),
                                         default="SYNTHETIC" if self.ctx.accept == ("SYNTHETIC",) else "REAL")
        self.last_sync = None
        self.sjia = "SJIA_FOCUS" in spec["cards"]
        # sJIA MAS 预警引擎模板只在演示病例这一份数据里提供（个人基座隐藏 sJIA 关注卡，oss 2026-10-14）
        self.mas_ok = self.sjia and self.ctx.kind != "REAL"
        self.cluster = ClusterStore(self.ctx.root, app.product_config, tz=self.ctx.tz)  # 星簇：授权与出域记录
        self._ask_cache = {}

    def now(self) -> str:
        return datetime.now(ZoneInfo(self.ctx.tz)).isoformat(timespec="seconds")

    def next_ask(self, tp: str) -> list:
        """竞争性解释里“带去问医生”的问题：千问写的核对通过就用它的，否则用程序列的。算不了就不带。"""
        try:
            c = compete.explain(self, tp)
            if not c.get("found"):
                return []
            ai = compete_ai.status(self.app.llm, self.ctx.root, c, start=False)
            return (ai.get("ask") if ai.get("state") == "ok" and ai.get("ask") else c["next"]["ask"])[:3]
        except Exception as exc:  # noqa: BLE001 - 问题列表出不来不能挡住提醒本身
            self.app.log("next_ask_failed", self.ctx.instance_id, type(exc).__name__)
            return []

    def setup(self) -> "device_watch.CardSetup":
        return device_watch.CardSetup(self.ctx.root, self.spec["cards"])

    def watch_devices(self) -> list:
        """"设备断开"检查：读星轨的我的体征读模型 + 星炬的 Oura 接入状态，有变化才记事件、发通知。"""
        if self.spec.get("replay"):
            return []
        track = open_startrack(self.ctx)
        try:
            vit = vitals_state(track, self.ctx, self.app.registry)
        finally:
            track.close()
        status = (Sources(self).read().get("oura") or {}).get("status")
        out = device_watch.check(self, vit, status, notifiers=self.app.notifiers,
                                 offline_hours=float(self.app.config.get("device_offline_hours", 36)))
        for ev in out:
            self.app.log("device_event", self.ctx.instance_id, ev["kind"], ev["source"],
                         ",".join(d["channel"] + ":" + d["outcome"] for d in ev["deliveries"]) or "-")
        return out

    def card(self, track):
        sens = current_sensitivity(track, "sjia-mas", self.app.dynamic["default_sensitivity"])
        dyn = mas_board.effective(self.app.dynamic, mas_board.overrides(track))  # 预警设置（R09 A1）：发布配置 + 我的设置
        return load_card(self.app.registry, self.ctx, self.app.rulepack, dyn, sens)

    # ---- 星炬 → H1 → 星轨
    def export(self, repair: bool = False) -> list:
        torch = open_startorch(self.ctx)
        try:
            if repair:
                repair_exports(torch, self.ctx, exported_at=self.now())
            return export_pending(torch, self.ctx, exported_at=self.now())
        finally:
            torch.close()

    def vitals_view(self, track, setup: dict) -> tuple:
        """“我的体征”卡上实际显示的读数：解绑的来源从卡上消失（已有记录保留在星炬与星轨）。返回 (vitals, 见过的设备来源)。"""
        vit = vitals_state(track, self.ctx, self.app.registry)
        known = sorted({i.get("family") for i in vit.get("items") or []} & set(device_watch.SOURCES))
        if setup["vitals_sources"] is not None:
            vit["items"] = [i for i in vit.get("items") or [] if setup["vitals_sources"].get(i.get("family"), False)
                            or i.get("family") not in device_watch.SOURCES]
        return vit, known

    def sync_track(self, trigger: str) -> dict:
        """Import every pending H1 package and compute. A failure is recorded and shown, never hidden (N8)."""
        track = open_startrack(self.ctx)
        at = self.now()
        try:
            if self.sjia:
                result = sync(track, self.ctx, self.app.registry, self.card(track), now=at,
                              notifiers=self.app.notifiers)
                imported = result["import"]
                summary = {"new": result["new"], "updated": result["updated"], "run_id": result["run_id"],
                           "alert": result["alert"]}
            else:
                imported = import_pending(track, self.ctx, self.app.registry, imported_at=at)
                summary = {"new": [], "updated": [], "run_id": None, "alert": None}
            self.last_sync = {"at": at, "trigger": trigger, "ok": imported.error is None,
                              "inserted": imported.inserted, "pending_commits": imported.pending_commits,
                              "error": imported.error, **summary}
            if not self.spec.get("replay"):  # 自定义状态卡：同一份星轨数据，各卡按自己的定义算
                try:
                    self.last_sync["custom"] = custom_cards.sync_all(track, self.ctx, now=at, notifiers=self.app.notifiers)
                    self.last_sync["engines"] = engines.sync_all(track, self.ctx, self.ctx.root, now=at, notifiers=self.app.notifiers,
                                                                 groups=custom_cards.by_code(track, self.ctx))
                    self.last_sync["thresholds"] = card_thresholds.evaluate_all(track, self.ctx, at)
                    deliver_pending(track, self.app.notifiers, at)
                    # 体验腕带三张卡：结果进星轨账本（输入变了才记；没有 Somaloop 读数的实例什么都不写）
                    self.last_sync["band_cards"] = band_cards.record(track, self.ctx, now=at, since=None)
                    # 我的体征：卡上显示的那组读数进账本（r63，输入变了才记），星痕「状态记录」里能看到每次计算
                    setup = self.setup().state()
                    if "VITALS" in setup["cards"] and not self.spec.get("replay"):
                        self.last_sync["vitals_run"] = vitals_ledger.record(track, self.ctx, self.vitals_view(track, setup)[0]["items"],
                                                                            day=at[:10], now=at)
                except Exception as exc:  # noqa: BLE001 - 自定义卡算不了不影响关注卡，如实记下
                    self.last_sync["custom_error"] = {"code": getattr(exc, "code", type(exc).__name__), "detail": str(exc)[:200]}
                    self.app.log("custom_sync_failed", self.ctx.instance_id, type(exc).__name__)
        except Exception as exc:  # shown as 失败 + 再试一次
            code = exc.code if isinstance(exc, H1Error) else type(exc).__name__
            self.last_sync = {"at": at, "trigger": trigger, "ok": False,
                              "error": {"code": code, "detail": str(exc)[:300]}}
            self.app.log("sync_failed", self.ctx.instance_id, code)
        finally:
            track.close()
        return self.last_sync

    def after_save(self) -> dict:
        self.export()
        return self.sync_track("SAVE")

    def startup(self) -> dict:
        self.export(repair=True)
        return self.sync_track("STARTUP")

    # ---- 状态快照（界面只渲染）
    def snapshot(self) -> dict:
        track = open_startrack(self.ctx)
        torch = open_startorch(self.ctx)
        try:
            if self.sjia:
                snap = card_state(track, self.ctx, self.card(track), self.last_sync)
            else:
                snap = {"instance": {}, "disclaimer": "关注信号，不构成诊断或治疗建议", "card": None,
                        "h1": dict(h1_status(track, self.ctx), last_sync=self.last_sync),
                        "timeline": all_observations(track, self.ctx, self.app.registry),
                        "unknown_time": [], "timepoints": [], "current": None, "stale_count": 0,
                        "level_history": [], "alerts": [], "banner": None}
            snap["instance"] = {"instance_id": self.ctx.instance_id, "kind": self.ctx.kind,
                                "display_name": self.ctx.display_name, "tz": self.ctx.tz,
                                "replay": self.spec.get("replay", False), "accept": list(self.ctx.accept),
                                "default_nature": self.nature,
                                "cards": self.spec["cards"]}
            setup = self.setup().state()
            snap["instance"]["cards"] = setup["cards"]
            vit, known = self.vitals_view(track, setup)
            snap["known_sources"] = known
            snap["vitals"] = vit
            # 体验腕带的三张卡（oss 10:51）：只有存了 Somaloop 读数的实例才有（个人基座没有，返回空）
            snap["band_cards"] = band_cards.build(track, self.ctx, since=None)
            snap["card_setup"] = setup
            snap["device_events"] = device_watch.DeviceEvents(self.ctx.root).list()[-20:]
            snap["torch"] = export_status(torch)
            snap["torch"]["formal_rows"] = torch.execute("SELECT count(*) FROM formal_observation").fetchone()[0]
            snap["runs"] = [dict(zip(("run_id", "trigger", "started_at"), r)) for r in track.execute(
                "SELECT r.run_id, r.trigger, r.started_at FROM run r JOIN card_def c USING (card_def_id) "
                "WHERE c.card_id = 'sjia-mas' ORDER BY r.run_id DESC LIMIT 50")] if self.sjia else []
            # A3：每个时点的历次计算（星轨 run_tp 原样取出，最近 3 次），界面拿来做新旧并排，不再拼接
            by_tp = {}
            if self.sjia:
                for rid, trig, at, tp, status, level, result in track.execute(
                        "SELECT r.run_id, r.trigger, r.started_at, t.tp_date, t.status, t.level, t.result "
                        "FROM run_tp t JOIN run r USING (run_id) JOIN card_def c ON c.card_def_id = r.card_def_id "
                        "WHERE c.card_id = 'sjia-mas' ORDER BY t.tp_date, r.run_id"):
                    by_tp.setdefault(tp, []).append({"run_id": rid, "trigger": trig, "started_at": at, "status": status,
                                                     "level": level, "result": json.loads(result)})
            snap["runs_by_tp"] = {tp: runs[-3:] for tp, runs in by_tp.items()}
            snap["card_thresholds"] = card_thresholds.configs(track)
            existing_alerts = {a["dedupe_key"] for a in snap.get("alerts", [])}
            snap["alerts"].extend(a for a in card_thresholds.alerts(track) if a["dedupe_key"] not in existing_alerts)
            owner = dict(track.execute("SELECT dedupe_key, card_id FROM alert_log"))
            # 我的状态墙：钉到「我的关注」、从轨迹隐藏（oss 2026-10-15）。card_setting 只追加，每张卡取最新一条
            prefs = {"pin": {}, "hide": {}}
            for cid, key, value, at in track.execute("SELECT card_id, key, value, set_at FROM card_setting "
                                                    "WHERE key IN ('wall_pin', 'wall_hide') ORDER BY id"):
                v = json.loads(value)
                bucket = prefs["pin" if key == "wall_pin" else "hide"]
                if v.get("on"):
                    bucket.setdefault(cid, {"at": at, "name": v.get("name") or cid})
                else:
                    bucket.pop(cid, None)
            snap["wall_prefs"] = {"pins": [c for c, _ in sorted(prefs["pin"].items(), key=lambda kv: kv[1]["at"])],
                                  "hidden": [{"card": c, "name": v["name"], "at": v["at"]} for c, v in prefs["hide"].items()]}
            # 从历史列表隐藏（oss 2026-10-15）：card_setting 里追加 alert_hidden 一行，提醒原记录不动
            hidden = {v for (v,) in track.execute("SELECT value FROM card_setting WHERE key = 'alert_hidden'")}
            snap["alerts"] = [a for a in snap.get("alerts") or [] if a["dedupe_key"] not in hidden]
            if snap.get("banner") and snap["banner"].get("dedupe_key") in hidden:
                snap["banner"] = None
            for a in snap.get("alerts") or []:
                a["card_id"] = owner.get(a["dedupe_key"])
            if snap.get("banner") and owner.get(snap["banner"]["dedupe_key"]) != "sjia-mas":  # 横幅只放关注卡的（点开去它的时点）
                snap["banner"] = next((a for a in reversed(snap["alerts"]) if not a["acked"] and a["card_id"] == "sjia-mas"), None)
            if self.mas_ok:  # 提醒带上“带去问医生”（oss 2026-10-14：下一步放进预警通知）；按最新一次计算缓存
                last = max([r["run_id"] for runs in by_tp.values() for r in runs] or [0])
                if self._ask_cache.get("_last") != last:
                    self._ask_cache = {"_last": last}
                mas = [a for a in snap.get("alerts") or [] if a.get("card_id") == "sjia-mas"][-5:]
                for a in mas + ([snap["banner"]] if snap.get("banner") else []):
                    tp = a.get("tp") or a.get("tp_date")
                    if tp and tp not in self._ask_cache:
                        self._ask_cache[tp] = self.next_ask(tp)
                    a["next_ask"] = self._ask_cache.get(tp) or []
            if self.spec.get("replay"):
                snap["custom_cards"], snap["sleep"], snap["bioage"], snap["series"], snap["engines"] = [], None, None, {}, None
            else:  # 自定义状态卡、睡眠卡：同一次读星轨（按代码、时点分好组）
                groups = custom_cards.by_code(track, self.ctx)
                snap["custom_cards"] = custom_cards.state(track, self.ctx, groups=groups)
                snap["sleep"] = sleep_card.state(groups, self.app.registry, setup["vitals_sources"])
                snap["bioage"] = bioage.state(groups, self.ctx.root)
                snap["engines"] = engines.state(track, self.ctx.root, groups, sjia=self.mas_ok)
                # 卡片缩略图：每个数值代码按天取当天最新一条，最近 30 天
                snap["series"] = {code: [{"tp": d, "v": format(max(days[d], key=lambda o: (o.instant.isoformat() if o.instant else "", o.observation_id)).value, "f")}
                                         for d in sorted(days)[-30:]] for code, days in groups.items()}
            # 规则触发，星灵转告（oss 2026-10-14）：最新一条没读过的观察 / 关注提醒
            snap["notice"] = rule_notice.notice(snap, evidence_graph.hidden_cards(self), bool(self.spec.get("replay")))
            if snap["notice"]:
                snap["notice"]["sign"] = starling_page.sign(self.app.llm) if getattr(self.app, "llm", None) else "星灵"
            return snap
        finally:
            track.close()
            torch.close()

    # ---- 星炬保存
    def temporal(self, body: dict) -> dict:
        mode = body.get("tpMode", "INSTANT")
        if mode == "INSTANT":
            date, time = body.get("date") or "", body.get("time") or ""
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or not re.fullmatch(r"\d{2}:\d{2}(:\d{2})?", time):
                raise H1Error("TIME_INVALID", "请填日期和时刻")
            local = datetime.fromisoformat(f"{date}T{time}" + (":00" if len(time) == 5 else ""))
            return {"role": "INSTANT",
                    "observed_at": local.replace(tzinfo=ZoneInfo(self.ctx.tz)).isoformat(timespec="seconds")}
        if mode == "DAY":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", body.get("date") or ""):
                raise H1Error("TIME_INVALID", "请填日期")
            return {"role": "DAY", "observed_date": body["date"], "tz": self.ctx.tz}
        return {"role": "UNKNOWN"}

    def save_rows(self, body: dict) -> dict:
        input_guard.require_writable(self)
        request_id = body.get("request_id") or "R-" + uuid.uuid4().hex[:16]
        method = body.get("method", "manual")
        synthetic = input_guard.nature(body.get("nature", input_guard.MISSING), default=self.nature) == "SYNTHETIC"
        temporal = self.temporal(body)
        if obs_time.is_future(temporal, self.ctx.tz):  # 手工录入、化验单识别：观测时间不能晚于现在（oss 2026-10-15）
            raise H1Error("TIME_FUTURE", obs_time.FUTURE_ZH)
        items = []
        for n, row in enumerate(body.get("rows", []), start=1):
            code = row["code"]
            cdef = self.app.registry.current.codes.get(code)
            source_ref = f"{METHOD_SOURCE.get(method, 'MANUAL')}:{request_id}#row{n}"
            if row.get("source_ref"):
                source_ref = row["source_ref"]
            kind = "SYNTHETIC" if synthetic else METHOD_SOURCE.get(method, "MANUAL")
            trust = "SYNTHETIC" if synthetic else ("SELF_REPORT" if cdef and cdef.family == "FLAG" else "CLINICAL_LAB")
            items.append(ObservationInput(unique_key_for_lab(code, temporal, source_ref), code, str(row["value"]),
                                          row.get("cmp") or row.get("comparator") or None, row.get("unit") or None,
                                          temporal, kind, source_ref, trust))
        return self.save_items(items, batch_id=body.get("batch_id") or "B-" + request_id[-8:],
                               request_id=request_id)

    def save_items(self, items, *, batch_id: str, request_id: str) -> dict:
        input_guard.require_writable(self)
        torch = open_startorch(self.ctx)
        try:
            results = save_batch(torch, self.ctx, self.app.registry, items, batch_id=batch_id,
                                 request_id=request_id, saved_at=self.now())
        finally:
            torch.close()
        sync_result = self.after_save()
        return {"request_id": request_id, "batch_id": batch_id,
                "results": [{"outcome": r.outcome, "observation_id": r.observation_id, "revision": r.revision}
                            for r in results],
                "export": "WRITTEN", "sync": sync_result}

    def save_table(self, data: bytes, synthetic, request_id=None) -> dict:
        input_guard.require_writable(self)
        if synthetic is None:
            synthetic = input_guard.nature(default=self.nature) == "SYNTHETIC"
        elif type(synthetic) is not bool:
            raise H1Error("NATURE_INVALID", "")
        if request_id is not None and not re.fullmatch(r"CSV-[a-f0-9-]{36}", request_id):
            raise H1Error("REQUEST_INVALID", "invalid CSV confirmation identifier")
        request_id = request_id or "T-" + hashlib.sha256(data).hexdigest()[:24]
        batch_id, items = parse_table(data, self.ctx, synthetic=synthetic)
        items, rejected = obs_time.split(items, self.ctx.tz)  # 表格里日期在今天之后的行不收，其余照常导入，逐行报出来
        if not items:
            if rejected:
                raise H1Error("TIME_FUTURE", obs_time.FUTURE_ZH + "（" + "、".join(sorted({f"第 {r['row']} 行" for r in rejected if r["row"]})) + "）")
            return self.save_items(items, batch_id=batch_id, request_id=request_id)
        res = self.save_items(items, batch_id=batch_id, request_id=request_id)
        res["rejected"] = rejected
        return res

    def correct(self, observation_id: str, value: str) -> dict:
        """更正 = 同一观测的新版本（同一 unique_key），旧版本保留；星轨随后自动更新受影响的时点。"""
        input_guard.require_writable(self)
        torch = open_startorch(self.ctx)
        try:
            row = torch.execute("SELECT unique_key, payload FROM formal_observation WHERE observation_id = ? "
                                "ORDER BY revision DESC LIMIT 1", (observation_id,)).fetchone()
        finally:
            torch.close()
        if row is None:
            raise H1Error("OBSERVATION_UNKNOWN", observation_id)
        p = json.loads(row[1])
        item = ObservationInput(row[0], p["code"], str(value), p["comparator"], p["unit_raw"], p["temporal"],
                                p["source_kind"], p["source_ref"], p["trust_tier"])
        return self.save_items([item], batch_id="CORRECT", request_id="C-" + uuid.uuid4().hex[:16])

    def retract(self, observation_id: str) -> dict:
        input_guard.require_writable(self)
        torch = open_startorch(self.ctx)
        try:
            r = retract_observation(torch, self.ctx, self.app.registry, observation_id, batch_id="RETRACT",
                                    request_id="X-" + observation_id + "-" + uuid.uuid4().hex[:6],
                                    saved_at=self.now())
        finally:
            torch.close()
        return {"outcome": r.outcome, "sync": self.after_save()}

    # ---- 星轨动作
    def track_action(self, name: str, body: dict) -> dict:
        track = open_startrack(self.ctx)
        try:
            if name == "recompute":
                r = recompute(track, self.ctx, self.card(track), now=self.now(), notifiers=self.app.notifiers)
                return {"evaluated": r["evaluated"], "run_id": r["run_id"]}
            if name == "sensitivity":
                set_sensitivity(track, "sjia-mas", body["value"], set_at=self.now())
            if name == "ack":
                ack_alert(track, str(body["dedupe_key"]), acked_at=self.now())
                return {"ok": True}
        finally:
            track.close()
        return self.sync_track(name.upper())


class Sources:
    """星炬的来源登记与接入许可（连接、获取、保存分开记）。不含令牌。"""

    def __init__(self, inst: Instance):
        self.path = inst.ctx.root / "startorch" / "sources.json"

    def read(self) -> dict:
        return json.loads(self.path.read_text("utf-8")) if self.path.exists() else {}

    def update(self, name: str, **fields) -> dict:
        doc = self.read()
        doc[name] = dict(doc.get(name, {}), **fields)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, self.path)
        return doc[name]


def oura_client(inst: Instance) -> "oura.OuraClient":
    cfg = dict(inst.app.config.get("oura", {}))
    cfg.setdefault("redirect_uri", f"http://127.0.0.1:{inst.app.port}/oauth/oura/callback")
    if not cfg.get("redirect_uri"):
        cfg["redirect_uri"] = f"http://127.0.0.1:{inst.app.port}/oauth/oura/callback"
    return oura.OuraClient(cfg, oura.SecretStore(), inst.ctx.instance_id)


def oura_pull(inst: Instance, lock=None) -> dict:
    """一次拉取：上次之后（往前多取 2 天）到今天；首次取最近 30 天。保存走星炬正式保存，随后自动交给星轨。
    lock = 全局写锁：联网取数据时不占锁（断网时重试要好几秒，不能让整个页面卡住），只在记状态、保存时占锁。"""
    import contextlib  # noqa: PLC0415
    held = lock if lock is not None else contextlib.nullcontext()
    src = Sources(inst)
    with held:
        state = src.read().get("oura", {})
    client = oura_client(inst)
    today = datetime.now(ZoneInfo(inst.ctx.tz)).date()
    last = state.get("last_pull_day")
    since = (datetime.fromisoformat(last).date() - timedelta(days=2)) if last else today - timedelta(days=oura.HISTORY_DAYS)
    if state.get("fields", 1) < oura.FIELDS_VERSION:  # 字典 0.5 新增的 Oura 字段：补拉一次近 60 天（已有的读数保存结果为“未变”）
        since = min(since, today - timedelta(days=oura.BACKFILL_DAYS))
    try:
        got = oura.pull(client, inst.ctx.tz, since=since, until=today)
    except Exception as exc:  # noqa: BLE001 — 断网等也如实记下（代码），不当成要重新授权
        code = exc.code if isinstance(exc, H1Error) else "OURA_UNREACHABLE"
        with held:
            src.update("oura", last_error={"code": code, "at": inst.now()},
                       status="NEEDS_REAUTH" if code in ("OURA_UNAUTHORIZED", "OURA_NOT_CONNECTED") else src.read().get("oura", {}).get("status"))
            inst.app.log("oura_pull_failed", inst.ctx.instance_id, code)
        if isinstance(exc, H1Error):
            raise
        raise H1Error(code, type(exc).__name__) from None
    with held:
        if src.read().get("oura", {}).get("status") != "CONNECTED":  # 取数据期间已断开：不保存
            return {"state": src.read().get("oura", {}), "sync": None}
        return _oura_save(inst, src, got, today)


def _oura_save(inst: Instance, src, got: dict, today) -> dict:
    saved = {"CREATED": 0, "REVISED": 0, "UNCHANGED": 0}
    sync_result = None
    if got["items"]:
        res = inst.save_items(got["items"], batch_id="OURA-" + today.isoformat(),
                              request_id=oura.batch_request_id(got["items"]) + "-" + uuid.uuid4().hex[:8])
        for r in res["results"]:
            saved[r["outcome"]] = saved.get(r["outcome"], 0) + 1
        sync_result = res["sync"]
    state = src.update("oura", last_pull_at=inst.now(), last_pull_day=today.isoformat(), last_error=None,
                       last_pull={"collections": got["collections"], "saved": saved}, fields=oura.FIELDS_VERSION)
    inst.app.log("oura_pulled", inst.ctx.instance_id, sum(got["collections"].values()), saved["CREATED"])
    return {"state": state, "sync": sync_result}


def evidence_hooks() -> SimpleNamespace:
    """证据包要读的来源登记、基因纳管、Oura 客户端（只拿来计数和自检，不出值）。"""
    return SimpleNamespace(sources=lambda inst: Sources(inst).read(), gene=GeneStore, oura_client=oura_client)


def gene_catch_up(app) -> None:
    for inst in list(app.instances.values()):
        try:
            n = GeneStore(inst).catch_up()
            if n:
                app.log("gene_catch_up", inst.ctx.instance_id, n)
        except Exception as exc:  # noqa: BLE001
            app.log("gene_catch_up_failed", inst.ctx.instance_id, type(exc).__name__)


def code_stamp() -> str:
    """程序文件的指纹（改动时间+大小）：页面据此提示"程序已更新、需要重启"，免得新页面配旧进程。"""
    files = sorted(list(APP.glob("*.py")) + list((APP / "core").glob("*.py")))
    return hashlib.sha256("|".join(f"{f.name}:{f.stat().st_mtime_ns}:{f.stat().st_size}" for f in files).encode()).hexdigest()


STARTED_CODE = code_stamp()


class GeneStore:
    """基因纳管写入器：原样存进实例目录，记 SHA-256、大小、时间、来源和文件的资产属性（格式、行数、位点数……），
    给回执。边收边写边算指纹，大文件不整份进内存。不解读、不使用、不进星轨。"""

    def __init__(self, inst: Instance):
        self.dir = inst.ctx.root / "startorch" / "gene"
        self.ledger = self.dir / "receipts.jsonl"
        self.inst = inst

    def write(self, name: str, data: bytes) -> dict:
        import io
        return self.write_stream(name, io.BytesIO(data), len(data))

    def write_stream(self, name: str, stream, length: int) -> dict:
        input_guard.require_writable(self.inst)
        if length > input_guard.limit(self.inst.app.config, "gene_bytes"):
            raise H1Error("FILE_TOO_LARGE", "")
        if length <= 0:
            raise H1Error("FILE_EMPTY", "")
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f".incoming-{uuid.uuid4().hex}"
        digest, got = hashlib.sha256(), 0
        try:
            with open(tmp, "xb") as handle:
                while got < length:
                    chunk = stream.read(min(1 << 20, length - got))
                    if not chunk:
                        break
                    digest.update(chunk)
                    handle.write(chunk)
                    got += len(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            if got != length:
                raise H1Error("UPLOAD_INCOMPLETE", f"{got}/{length}")
            sha = digest.hexdigest()
            safe = "".join(c for c in Path(name).name if c.isalnum() or c in "._-")[:80] or "file"
            target = self.dir / f"{sha[:16]}_{safe}"
            duplicate = target.exists()
            if duplicate:
                tmp.unlink()
            else:
                os.link(tmp, target)  # 只新建不覆盖
                tmp.unlink()
        except BaseException:
            if tmp.exists():
                tmp.unlink()
            raise
        try:
            prof = gene_profile.profile(target)
        except Exception as exc:  # noqa: BLE001 — 认不出也照样纳管，如实写"未能读取属性"
            prof = {"version": gene_profile.VERSION, "format": "未能读取属性", "format_code": "PROFILE_FAILED",
                    "error": type(exc).__name__}
        receipt = {"receipt_id": "G-" + uuid.uuid4().hex[:12], "file_name": name, "stored_as": target.name,
                   "sha256": sha, "bytes": got, "received_at": self.inst.now(),
                   "outcome": "DUPLICATE" if duplicate else "STORED", "profile": prof}
        receipt["db"] = self.load(receipt)
        with open(self.ledger, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(receipt, ensure_ascii=False) + "\n")
        self.inst.app.log("gene_stored", self.inst.ctx.instance_id, sha[:16], got, prof.get("format_code"),
                          receipt["db"]["status"], receipt["db"]["rows"])
        return receipt

    @property
    def db_path(self) -> Path:
        return self.dir / "genotypes.db"

    def load(self, receipt: dict) -> dict:
        """写进统一的位点库（同一指纹只写一次）；失败不影响纳管本身，如实记在回执里。"""
        try:
            return gene_db.load(self.db_path, self.dir / receipt["stored_as"], receipt, self.inst.now())
        except Exception as exc:  # noqa: BLE001
            return {"status": "LOAD_FAILED", "rows": 0, "why": type(exc).__name__}

    def catch_up(self) -> int:
        """补齐旧回执：没记属性的补算属性（另存一份 .profile.json，回执原文不改），没进位点库的补写进去。
        上传到一半进程被结束留下的临时文件（没有回执，一小时以上没动）删掉。"""
        done, seen = 0, set()
        for tmp in self.dir.glob(".incoming-*") if self.dir.exists() else []:
            if time.time() - tmp.stat().st_mtime > 3600:
                tmp.unlink()
        for rec in self.list():
            if rec["sha256"] in seen or not (self.dir / rec["stored_as"]).exists():
                continue
            seen.add(rec["sha256"])
            if not rec.get("profile"):
                rec["profile"] = gene_profile.profile(self.dir / rec["stored_as"])
                (self.dir / (rec["stored_as"] + ".profile.json")).write_text(
                    json.dumps(rec["profile"], ensure_ascii=False), "utf-8")
                done += 1
            if self.load(rec)["status"] == "LOADED":
                done += 1
        return done

    def list(self) -> list:
        if not self.ledger.exists():
            return []
        out = [json.loads(line) for line in self.ledger.read_text("utf-8").splitlines() if line.strip()]
        loaded = {f["file_sha"]: f for f in gene_db.stats(self.db_path).get("by_file", [])}
        for rec in out:
            side = self.dir / (rec["stored_as"] + ".profile.json")
            if not rec.get("profile") and side.exists():
                rec["profile"], rec["profile_added_later"] = json.loads(side.read_text("utf-8")), True
            f = loaded.get(rec["sha256"])
            rec["db_now"] = {"status": "LOADED", "rows": f["rows"], "loaded_at": f["loaded_at"]} if f else None
        return out


class App:
    def __init__(self, root: Path, config: dict):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.config = config
        self.registry = DictionaryRegistry([load_dictionary(CORE / "h1-dictionary-0.1.json"),
                                            load_dictionary(CORE / "h1-dictionary-0.2.json"), load_dictionary(CORE / "h1-dictionary-0.3.json"),
                                            load_dictionary(CORE / "h1-dictionary-0.4.json"), load_dictionary(CORE / "h1-dictionary-0.5.json"), load_dictionary(CORE / "h1-dictionary-0.6.json"),
                                            load_dictionary(CORE / "h1-dictionary-0.7.json"),
                                            load_dictionary(CORE / "h1-dictionary-0.8.json")])
        self.rulepack = json.loads((CORE / "sjia-rulepack-0.1.json").read_text("utf-8"))
        self.dynamic = json.loads((CORE / "dynamic-config-0.2.json").read_text("utf-8"))
        self.notifiers = [BannerNotifier()]
        if config.get("macos_notify") and sys.platform == "darwin":
            self.notifiers.append(NextStepMacNotifier(self))
        self.lock = threading.RLock()  # one writer at a time across all three modules
        self.pack_lock = threading.Lock()  # 证据包一次只生成一个
        self.logfile = root / "ptds-app.log"
        # 星灵开关（oss 2026-10-15 分发测试版）：config 里 starling.enabled=false 时不连、不启动本机千问，星灵入口如实显示“本机未启用星灵”
        self.starling_on = bool((config.get("starling") or {}).get("enabled", True))
        self.llm = recognize.LocalLLM(config.get("llm", {}) if self.starling_on else {})
        if not self.starling_on:
            self.llm.healthy = lambda: False
            self.llm.ensure = lambda: False
        self.port = config.get("port", 8780)
        self.oauth_states = {}
        self.product_config = json.loads((APP / "web" / "product_config.json").read_text("utf-8"))
        self.bridges = {}
        self.instances = {spec["key"]: Instance(self, spec) for spec in config.get("instances", DEFAULT_INSTANCES)}
        for inst in self.instances.values():
            inst.startup()
        self.pillbox = pillbox.Manager(root)
        self.desktop_panels = desktop_tail.Panels(self)
        self.phone_tail = phone_tail.Manager(self)
        self.state_reports = state_reports.Manager(self)
        self.report_phone = report_phone.Manager(self)
        self.state_reports.on_report = lambda key, doc: self.report_phone.notify(doc, key)
        self.batches = {}
        self.batch_worker = batch.Worker(self)

    def band(self) -> "guest_band.BandTrial":
        """沿用既有接收实例；按连续个人读数保存，不切换体验者、不迁移旧数据。"""
        if getattr(self, "_band", None) is None:
            target = self.config.get("band_instance_key")
            demo = self.inst(target) if target else [i for i in self.instances.values() if i.spec.get("kind") == "DEMO"][0]

            def saver(items, batch_id):  # 星炬正式保存（持全局写锁），随后自动交给星轨
                with self.lock:
                    res = demo.save_items(items, batch_id=batch_id, request_id=batch_id + "-" + uuid.uuid4().hex[:12])
                out = {}
                for r in res["results"]:
                    out[r["outcome"]] = out.get(r["outcome"], 0) + 1
                self.log("band_saved", demo.ctx.instance_id, batch_id, out.get("CREATED", 0))
                return out
            self._band = guest_band.BandTrial(demo.ctx.root, saver)
        return self._band

    def batch(self, inst) -> "batch.Batch":
        """批量入库队列（R20）。重启后没做完的接着做：识别 / 读取中断的重新排队，保存中断的照保存计划接着存。"""
        key = str(inst.ctx.root)
        if key not in self.batches:
            b = batch.Batch(self, inst)
            if not inst.spec.get("replay"):
                for it in b.items():
                    if it["status"] == "working":
                        b.update(it["id"], status="queued", note="")
                b.reread_notlab()
            self.batches[key] = b
        return self.batches[key]

    def batch_wake(self) -> None:
        self.batch_worker.wake.set()

    def recognize(self, key: str, name: str, data: bytes) -> dict:
        """原件留存在实例目录（只新建不覆盖）→ 本机识别 → 待本人逐项确认的候选。不写正式库。"""
        inst = self.inst(key)
        input_guard.require_writable(inst)
        if len(data) > input_guard.limit(self.config, "recognize_bytes"):
            raise H1Error("FILE_TOO_LARGE", "")
        if not data:
            raise H1Error("FILE_EMPTY", "")
        sha = hashlib.sha256(data).hexdigest()
        ext = Path(name).suffix.lower() if Path(name).suffix.lower() in (".png", ".jpg", ".jpeg", ".heic", ".pdf",
                                                                       ".tif", ".tiff", ".webp") else ".bin"
        folder = inst.ctx.root / "startorch" / "originals"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{sha[:16]}{ext}"
        if not target.exists():
            with open(target, "xb") as handle:
                handle.write(data)
        result = recognize.recognize_file(target, sha, self.registry, self.llm)
        result.update({"name": name, "original": target.name, "sha256": sha,
                       "nature": inst.nature})
        if inst.spec.get("kind") == "DEMO":  # oss 2026-10-15：演示用真实脱敏数据——识别结果先去掉个人信息再存，原件旁记一份脱敏记录
            removed = deid.scrub(result)
            (folder / f"{sha[:16]}.deid.json").write_text(json.dumps(
                {"original": target.name, "nature": inst.nature, "deidentified": True, "removed": removed, "checked_at": inst.now(),
                 "checked": "识别结果里的姓名、证件号、电话、病历号一类的行不存；原图未改"}, ensure_ascii=False), "utf-8")
        # 识别记录（候选、参考范围、总结、原文行）和原件放在一起，留作寻源依据；不进正式库
        record = dict(result, recognized_at=inst.now())
        (folder / f"{sha[:16]}.recognition.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), "utf-8")
        result.pop("source_lines", None)
        self.log("recognized", inst.ctx.instance_id, sha[:16], len(result["rows"]), result["engine"]["model"],
                 result["summary"]["rejected"] or "-")
        return result

    def engine(self) -> dict:
        return {"ocr": "macOS Vision（本机）" if sys.platform == "darwin" else "不可用（需要 macOS）",
                "model": starling_page.sign(self.llm) if self.llm.cfg.get("model") else "同义词对照",
                "version": "ptds-local-0.1", "local": True}

    def with_next(self, body: str) -> str:
        m = re.match(r"(\d{4}-\d{2}-\d{2}) 综合关注等级", body or "")
        inst = next((i for i in getattr(self, "instances", {}).values() if getattr(i, "mas_ok", False)), None)
        if not m or inst is None or not body.endswith(ALERT_SUFFIX):
            return body
        ask = inst.next_ask(m.group(1))
        if not ask:
            return body
        return body[:-len(ALERT_SUFFIX)] + "带去问医生：" + " ".join(f"{i + 1}. {q}" for i, q in enumerate(ask)) + ALERT_SUFFIX

    def log(self, event: str, *fields) -> None:  # HR-31: codes and ids only, never values or tokens
        with open(self.logfile, "a", encoding="utf-8") as handle:
            handle.write("\t".join(input_guard.log_field(v) for v in [utcnow(), event, *fields]) + "\n")

    def oura_callback_path(self) -> str:
        return urlparse(self.config.get("oura", {}).get("redirect_uri") or "").path or "/oauth/oura/callback"

    def bridge(self, inst) -> Bridge:  # 苹果健康局域网接收端：每个实例一个，按需创建；进程重启后默认关闭
        key = inst.spec["key"]
        if key not in self.bridges:
            self.bridges[key] = Bridge(inst, port=int(self.config.get("bridge_port", 8787)))
        return self.bridges[key]

    def inst(self, key) -> Instance:
        if key in self.instances:
            return self.instances[key]
        for inst in self.instances.values():
            if inst.ctx.instance_id == key:
                return inst
        raise H1Error("INSTANCE_UNKNOWN", str(key))

    def dict_json(self) -> dict:
        full = {}
        for code, c in self.registry.current.codes.items():
            full[code] = {"zh": c.label_zh, "family": c.family, "type": c.value_type, "canon": c.unit_canonical,
                          "cmp": c.comparators_allowed, "rules": dict(c.units),
                          "units": [{"lit": u, "rule": r} for u, r in c.units]}
        return {"version": self.registry.current.version, "full": full}


def make_handler(app: App):
    from web import page  # noqa: E402  (app/web.py)

    class Handler(BaseHTTPRequestHandler):
        server_version = "PTDS/0.3-local"

        def log_message(self, fmt, *args):
            pass

        def _send(self, status: int, body: bytes, kind: str = "application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, obj):
            self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _redirect(self, location: str):
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _muse_store(self, key):
            # Session assets stay in StarTorch; no H1 observation or device operation.
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            host, origin = self.headers.get("Host", ""), self.headers.get("Origin")
            if host not in hosts or (origin and origin != "http://" + host):
                raise muse_sessions.MuseError("ORIGIN_REJECTED", "请从本机 PTDS 页面操作")
            if not isinstance(key, str) or not key:
                raise muse_sessions.MuseError("INSTANCE_REQUIRED", "请选择实例")
            return muse_sessions.Store(app.inst(key))

        def _muse_error(self, exc):
            if isinstance(exc, (muse_sessions.MuseError, H1Error)):
                code, detail = exc.code, exc.detail
            else:
                code, detail = "BODY_INVALID", "请求格式不正确"
            return self._json(409 if "CONFLICT" in code else 400, {"error": code, "detail": detail})

        def _muse_get(self, path, q):
            try:
                store = self._muse_store(q.get("key"))
                if path == "/api/muse/status":
                    return self._json(200, {"status": store.status(), "sessions": store.list()})
                if path == "/api/muse/review":
                    return self._json(200, {"review": store.review(q.get("review_id"))})
                if path == "/api/muse/session":
                    return self._json(200, {"session": store.detail(q.get("asset_id"))})
                if path == "/api/muse/request":
                    return self._json(200, {"result": store.request(q.get("request_id"))})
                if path == "/api/muse/replay":
                    return self._json(200, {"replay": store.replay(q.get("asset_id"), q.get("stream"),
                                                                 int(q.get("offset", "0")), int(q.get("limit", "20")))})
                return self._json(404, {"error": "NOT_FOUND"})
            except (muse_sessions.MuseError, H1Error, ValueError, TypeError, KeyError) as exc:
                return self._muse_error(exc)

        def _muse_post(self, path):
            # Bound memory before reading JSON/base64; never accept arbitrary local paths.
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if size <= 0 or size > 48 * 1024 * 1024:
                    self.close_connection = True
                    return self._json(413, {"error": "UPLOAD_TOO_LARGE", "detail": "会话文件总量不得超过32 MiB"})
                body = strict_loads(self.rfile.read(size).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError("BODY_INVALID")
                store = self._muse_store(body.get("key"))
                if path == "/api/muse/prepare":
                    files, total = {}, 0
                    incoming = body.get("files")
                    if not isinstance(incoming, list) or not 1 <= len(incoming) <= 32:
                        raise ValueError("BODY_INVALID")
                    for item in incoming:
                        if not isinstance(item, dict) or set(item) != {"name", "base64"}:
                            raise ValueError("BODY_INVALID")
                        name = item["name"]
                        if not isinstance(name, str) or name in files or not isinstance(item["base64"], str):
                            raise ValueError("BODY_INVALID")
                        data = base64.b64decode(item["base64"], validate=True)
                        total += len(data)
                        if total > 32 * 1024 * 1024:
                            raise muse_sessions.MuseError("UPLOAD_TOO_LARGE", "会话文件总量不得超过32 MiB")
                        files[name] = data
                    return self._json(200, {"review": store.prepare(files)})
                if path == "/api/muse/save":
                    # This explicit endpoint is the user Save action; no background admission.
                    receipt = store.save(body.get("review_id"), body.get("request_id"), body.get("review_sha256"))
                    return self._json(200, {"receipt": receipt})
                if path == "/api/muse/cancel":
                    return self._json(200, {"review": store.cancel(body.get("review_id"))})
                return self._json(404, {"error": "NOT_FOUND"})
            except (muse_sessions.MuseError, H1Error, ValueError, TypeError, KeyError) as exc:
                return self._muse_error(exc)

        def starling_off(self, path: str):
            """星灵没启用时，所有要用千问的接口统一如实回答，不连千问、不用规则拼一个答案冒充。"""
            if app.starling_on:
                return None
            if path == "/api/starling/state":
                return {"llm": False, "starting": False, "model": None, "disabled": True, "why": STARLING_OFF}
            if path in STARLING_PATHS:
                return {"state": "off", "why": STARLING_OFF}
            return None

        def _state_push(self, method, path, query):
            if not phone_tail.local_control_allowed(self):
                return self._json(403, {"error": "LOCAL_ONLY"})
            try:
                if method == "POST":
                    size = input_guard.content_length(self.headers, 8192)
                    if not size:
                        raise ValueError()
                    body = input_guard.json_object(self.rfile.read(size))
                else:
                    body = query
                key = body.get("key")
                if not isinstance(key, str) or key not in app.instances:
                    return self._json(400, {"error": "INSTANCE_UNKNOWN", "detail": "请选择有效实例"})
                route = path.removeprefix("/api/state-push/")
                if method == "GET":
                    if route == "status":
                        result = app.state_reports.status(key)
                    elif route == "report" and set(body) <= {"key", "id"}:
                        result = app.state_reports.report(key, body.get("id"))
                    elif route == "phone/status":
                        result = app.report_phone.status(key)
                    else:
                        return self._json(404, {"error": "NOT_FOUND"})
                elif route in ("save", "preview"):
                    if set(body) - {"key", "card_ids", "period_days", "time", "local_notification", "enabled"}:
                        raise ValueError()
                    params = {k: v for k, v in body.items() if k != "key"}
                    result = getattr(app.state_reports, route)(key, params)
                elif route == "pause" and set(body) == {"key", "paused"} and type(body["paused"]) is bool:
                    result = app.state_reports.pause(key, body["paused"])
                elif route == "phone/start" and set(body) == {"key"}:
                    result = app.report_phone.start(key)
                elif route == "phone/approve" and set(body) == {"key", "device_id"}:
                    result = app.report_phone.approve(key, body["device_id"])
                elif route == "phone/revoke" and set(body) == {"key", "grant_id"}:
                    result = app.report_phone.revoke(key, body["grant_id"])
                else:
                    return self._json(400, {"error": "BODY_INVALID", "detail": "请检查提交的内容"})
                return self._json(200, result)
            except (report_phone.ReportPhoneError, phone_tail.ViewerError) as exc:
                return self._json(400, {"error": "REPORT_PHONE_UNAVAILABLE", "detail": str(exc)})
            except (state_reports.ReportError, H1Error) as exc:
                return self._json(400, {"error": exc.code, "detail": exc.detail})
            except (ValueError, TypeError, KeyError) as exc:
                return self._json(400, {"error": getattr(exc, "code", "BODY_INVALID"),
                                        "detail": getattr(exc, "detail", "操作未完成，请检查配置与当前授权")})

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path.startswith('/api/state-push/'):
                return self._state_push('GET', url.path, q)
            if pillbox.handle_http(self, app, 'GET', url.path, q): return
            if url.path.startswith("/api/muse/"):
                return self._muse_get(url.path, q)
            off = self.starling_off(url.path)
            if off is not None:
                return self._json(200, off)
            if url.path in ("/api/batch/list", "/api/batch/item", "/api/batch/page"):  # 批量入库：队列、按类型确认、逐页识别结果（只读，不占全局锁）
                try:
                    inst = app.inst(q.get("key"))
                    b = app.batch(inst)
                    if url.path == "/api/batch/list":
                        return self._json(200, b.view())
                    if url.path == "/api/batch/item":
                        return self._json(200, b.detail(q["id"]))
                    return self._json(200, b.page(q["id"], int(q.get("page", "1"))))
                except H1Error as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
                except (KeyError, ValueError) as exc:
                    return self._json(400, {"error": "BAD_REQUEST", "detail": str(exc)[:100]})
            if url.path == "/api/home":  # 首页文字：大标题和每张实例卡（默认 + 本机追加的改动）
                return self._json(200, home_texts.view(app.root, list(app.instances)))
            if url.path == "/api/phone-tail/status":
                if not phone_tail.local_control_allowed(self):
                    return self._json(403, {"error": "LOCAL_ONLY"})
                return self._json(200, app.phone_tail.status())
            if url.path == "/api/desktop-tail/data":
                if self.client_address[0] not in ("127.0.0.1", "::1"):
                    return self._json(403, {"error": "LOCAL_ONLY"})
                try:
                    return self._json(200, app.desktop_panels.data(q.get("panel")))
                except desktop_tail.PanelError as exc:
                    return self._json(404, {"error": "PANEL_CLOSED", "detail": str(exc)})
            if url.path == "/api/band":  # Somaloop 连续个人读数及连接状态
                return self._json(200, dict(app.band().view(), bridge=bool(app.config.get("band_bridge", True))))  # 队友测试版不带腕带桥：如实说
            if url.path == "/api/band/cmd":  # 桥接 App 每几秒来问：页面有没有点“立即同步”
                return self._json(200, app.band().cmd())
            if url.path == "/oauth/oura/start":  # 本人在 Oura 官方页面登录并同意
                inst = app.inst(q.get("key", "LIVE_REAL"))
                client = oura_client(inst)
                if not client.configured():
                    return self._send(400, ("Oura 应用还没配置，缺：" + "、".join(client.missing()) +
                                            "（client_id 写在 app/config.json；client_secret 存钥匙串：服务 ptds-oura，账户 client-secret）").encode(),
                                      "text/plain; charset=utf-8")
                state, verifier = oura.new_state(), oura.new_verifier()
                app.oauth_states[state] = (inst.spec["key"], verifier)
                variant = q.get("variant", app.config.get("oura", {}).get("authorize_variant", ""))
                app.log("oura_authorize", inst.ctx.instance_id, variant or "default")
                return self._redirect(client.authorize_link(state, verifier, variant))
            if url.path in ("/oauth/oura/callback", app.oura_callback_path()):
                key, verifier = app.oauth_states.pop(q.get("state", ""), (None, None))
                if key is None or "code" not in q:
                    return self._send(400, ("接入没有完成：" + q.get("error", "state 不匹配")).encode(),
                                      "text/plain; charset=utf-8")
                back = "/" if self.server.server_address[1] == app.port else f"http://127.0.0.1:{app.port}/"
                try:
                    with app.lock:
                        inst = app.inst(key)
                        oura_client(inst).exchange(q["code"], verifier)
                        Sources(inst).update("oura", status="CONNECTED", connected_at=inst.now(), last_error=None)
                        app.log("oura_connected", inst.ctx.instance_id)
                except Exception as exc:  # noqa: BLE001
                    code = exc.code if isinstance(exc, H1Error) else type(exc).__name__
                    app.log("oura_connect_failed", code)
                    return self._send(400, f"接入没有完成：{code}".encode(), "text/plain; charset=utf-8")
                try:  # 已接入；首次拉取失败不算接入失败，"接入设备"页显示失败原因，可以点立即同步再试
                    oura_pull(inst, lock=app.lock)
                    return self._redirect(back + "?oura=connected")
                except Exception as exc:  # noqa: BLE001
                    code = exc.code if isinstance(exc, H1Error) else type(exc).__name__
                    return self._redirect(back + "?oura=connected&pull=" + code)
            try:
                with app.lock:
                    if url.path == "/favicon.ico":
                        return self._send(204, b"", "image/x-icon")
                    if url.path in ("/", "/index.html"):
                        return self._send(200, page(app), "text/html; charset=utf-8")
                    if url.path == "/api/state":
                        if "key" in q:
                            return self._json(200, app.inst(q["key"]).snapshot())
                        return self._json(200, {k: i.snapshot() for k, i in app.instances.items()})
                    if url.path == "/api/dict":
                        return self._json(200, app.dict_json())
                    if url.path == "/api/gene":
                        return self._json(200, GeneStore(app.inst(q["key"])).list())
                    if url.path == "/api/starling/state":  # 本机千问在不在；不在就在后台试着启动一次（不等它）
                        up = app.llm.healthy()
                        if not up and app.llm.cfg.get("model") and not getattr(app, "_llm_starting", None):
                            app._llm_starting = threading.Thread(target=app.llm.ensure, daemon=True)
                            app._llm_starting.start()
                        starting = bool(getattr(app, "_llm_starting", None) and app._llm_starting.is_alive())
                        return self._json(200, {"llm": up, "starting": starting and not up,
                                                "model": app.llm.model_name if app.llm.cfg.get("model") else None})
                    if url.path == "/api/gene/coverage":  # 基因数据覆盖（G00）：只在本机核对目标位点有没有、分型成功没有；不解读、不出风险分
                        with app.lock:
                            inst = app.inst(q["key"])
                            store = GeneStore(inst)
                            profiles = {r["sha256"]: r.get("profile") or {} for r in store.list()}
                            res = gene_targets.assess(store.db_path, profiles)
                            res["runs"] = gene_targets.record_runs(store.dir / "coverage_runs.jsonl", res, inst.now())
                        return self._json(200, res)
                    if url.path == "/api/gene/db":
                        return self._json(200, gene_db.stats(GeneStore(app.inst(q["key"])).db_path))
                    if url.path == "/api/gene/lookup":  # 按 rs 号或"染色体:位置"调取位点（只给文件里写着的内容）
                        store = GeneStore(app.inst(q["key"]))
                        term = q.get("q", "").strip()
                        m = re.fullmatch(r"(?:chr)?([0-9]{1,2}|[XYxy]|MT|mt|M)\s*[:：]\s*(\d+)", term)
                        rows = gene_db.lookup(store.db_path, chrom=m.group(1), pos=int(m.group(2))) if m else \
                            gene_db.lookup(store.db_path, rsid=term) if re.fullmatch(r"(?i)(rs|i)\d+", term) else None
                        if rows is None:
                            return self._json(400, {"error": "QUERY_FORMAT", "detail": "rs 号（如 rs4988235）或 染色体:位置（如 2:136608646）"})
                        return self._json(200, {"q": term, "rows": rows})
                    if url.path == "/api/sources":
                        inst = app.inst(q["key"])
                        missing = oura_client(inst).missing()
                        return self._json(200, dict(Sources(inst).read(), oura_configured=not missing, oura_missing=missing))
                    if url.path == "/api/torch/original":  # 识别录入回看原件（只读，只认实例目录里的原件名）
                        inst = app.inst(q["key"])
                        name = q.get("name", "")
                        target = inst.ctx.root / "startorch" / "originals" / name
                        if not re.fullmatch(r"[0-9a-f]{16}\.(png|jpg|jpeg|heic|pdf|tif|tiff|webp|bin)", name) or not target.exists():
                            return self._json(404, {"error": "ORIGINAL_NOT_FOUND"})
                        if "preview_page" in q:
                            try:
                                preview = recognize.preview_pdf(target, int(q["preview_page"]))
                            except (ValueError, RuntimeError, OSError):
                                return self._json(422, {"error": "ORIGINAL_PREVIEW_UNAVAILABLE"})
                            return self._send(200, preview, "image/png")
                        kinds = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "pdf": "application/pdf",
                                 "heic": "image/heic", "tif": "image/tiff", "tiff": "image/tiff", "webp": "image/webp"}
                        return self._send(200, target.read_bytes(), kinds.get(name.rsplit(".", 1)[1], "application/octet-stream"))
                    if url.path == "/api/torch/engine":
                        return self._json(200, app.engine())
                    if url.path == "/api/cluster/list":
                        inst = app.inst(q["key"])
                        return self._json(200, inst.cluster.list(inst.now()))
                    if url.path == "/api/cluster/find":
                        inst = app.inst(q["key"])
                        grant = inst.cluster.find(q.get("id", ""), inst.now())
                        return self._json(200, grant) if grant else self._json(404, {"error": "CLUSTER_GRANT_UNKNOWN"})
                    if url.path == "/api/torch/versions":
                        return self._json(200, {"versions": evidence_graph.versions(app.inst(q["key"]), q.get("oid", ""))})
                    if url.path == "/api/track/thresholds":
                        inst = app.inst(q["key"])
                        track = open_startrack(inst.ctx)
                        try:
                            return self._json(200, {"configs": card_thresholds.configs(track), "available": custom_cards.available(track, inst.ctx, app.registry), "mac_available": any(n.channel == "MACOS" for n in app.notifiers)})
                        finally:
                            track.close()
                    if url.path == "/api/track/custom":  # 自定义状态卡：可选的指标 + 每张卡的定义、时点、提醒
                        inst = app.inst(q["key"])
                        track = open_startrack(inst.ctx)
                        try:
                            return self._json(200, {"cards": custom_cards.state(track, inst.ctx, include_off=True),
                                                    "available": custom_cards.available(track, inst.ctx, app.registry),
                                                    "methods": custom_cards.METHODS, "levels": custom_cards.LEVELS})
                        finally:
                            track.close()
                    if url.path == "/api/track/baseline":  # 状态实验室 · 整体基线洞察（只读，只在 sJIA 演示里）
                        inst = app.inst(q["key"])
                        return self._json(200, baseline_view.view(inst, lambda day: meds.on_day(inst.ctx.root, day)))
                    if url.path == "/api/track/mas":  # sJIA MAS 预警引擎页：预警设置、13 项看板、评估路径、提前量、需求书对照（只读）
                        inst = app.inst(q["key"])
                        if not inst.sjia:
                            return self._json(200, {"found": False, "why": "NO_SJIA_CARD"})
                        return self._json(200, mas_board.view(inst))
                    if url.path == "/api/track/retro":  # 回溯式重计算：历次计算并排（只读）
                        inst = app.inst(q["key"])
                        if not inst.sjia:
                            return self._json(200, {"tps": [], "why": "NO_SJIA_CARD"})
                        return self._json(200, retro.history(inst))
                    if url.path == "/api/track/compete":  # 竞争性解释：内存里按不同规则 / 假设各算一遍，不写星轨
                        inst = app.inst(q["key"])
                        if not inst.sjia:
                            return self._json(200, {"found": False, "tps": [], "why": "NO_SJIA_CARD"})
                        tp = q.get("tp") or (compete.tps_of(inst) or [""])[-1]
                        return self._json(200, compete.explain(inst, tp))
                    if url.path == "/api/starling/page":  # 星灵解读：只在我点了按钮后写（start=1）；只用记录，不含健康数值
                        inst = app.inst(q["key"])
                        pg, snap = q.get("page", ""), inst.snapshot()
                        try:
                            c = page_ctx(app, inst, snap, pg, q.get("card") or "sjia-mas", q.get("tp", ""), q.get("dk", ""))
                            if c is None:
                                return self._json(200, {"state": "none"})
                        except KeyError:
                            return self._json(400, {"error": "PAGE_UNKNOWN"})
                        except starling.RawValueInContext:
                            app.log("starling_page_blocked", pg)
                            return self._json(200, {"state": "blocked", "why": "记录里混进了健康数值，这次不交给星灵"})
                        return self._json(200, dict(compete_ai.status(app.llm, inst.ctx.root, c, q.get("start") == "1"), page=pg, facts=[f for f, _ in c["facts"]],
                                                    sign=starling_page.sign(app.llm) if app.llm else "星灵"))
                    if url.path in ("/api/track/retro_branches", "/api/track/retro_ai"):  # 回溯式重计算的时间分叉（内存里算，不写库）+ 千问版本
                        inst = app.inst(q["key"])
                        if not inst.sjia:
                            return self._json(200, {"found": False, "why": "NO_SJIA_CARD", "state": "none"})
                        b = retro.branches(inst)
                        if url.path == "/api/track/retro_branches" or not b.get("found"):
                            return self._json(200, b if url.path == "/api/track/retro_branches" else {"state": "none"})
                        return self._json(200, dict(compete_ai.status(app.llm, inst.ctx.root, b, q.get("start") != "0"), tp="RETRO"))
                    if url.path == "/api/track/compete_ai":  # 竞争性解释的千问版本：后台写、逐句核对，只读
                        inst = app.inst(q["key"])
                        if not inst.sjia:
                            return self._json(200, {"state": "none"})
                        tp = q.get("tp") or (compete.tps_of(inst) or [""])[-1]
                        c = compete.explain(inst, tp)
                        if not c.get("found"):
                            return self._json(200, {"state": "none"})
                        return self._json(200, dict(compete_ai.status(app.llm, inst.ctx.root, c, q.get("start") != "0"), tp=tp))
                    if url.path in ("/api/graph", "/api/graph/trace", "/api/graph/kg"):  # 证据图谱：只读拼接各账本已有的记录
                        inst = app.inst(q["key"])
                        snap = inst.snapshot()
                        records = inst.cluster.records(snap)
                        grants = inst.cluster.list(inst.now())
                        if url.path == "/api/graph/kg":
                            return self._json(200, evidence_graph.hide_kg(evidence_graph.knowledge(
                                inst, snap, records, grants, GeneStore(inst).list(), inst.cluster.objects), evidence_graph.hidden_cards(inst)))
                        if url.path == "/api/graph/trace":
                            if (q.get("card") or "sjia-mas") in evidence_graph.hidden_cards(inst):
                                return self._json(200, {"tp": q.get("tp", ""), "found": False})
                            tr = evidence_graph.trace(inst, q.get("tp", ""), records, grants, card_id=q.get("card") or "sjia-mas")
                            if tr.get("found"):  # 这个数可信吗：现场按同一版定义再算一遍，和存下的比（不写库）
                                try:
                                    tr["verify"] = evidence_pack.verify_one(inst, tr["card_id"], tr["tp"], tr["run"]["run_id"])
                                except Exception as exc:  # noqa: BLE001
                                    app.log("verify_failed", type(exc).__name__)
                                    tr["verify"] = {"state": "NONE"}
                            return self._json(200, tr)
                        try:
                            receipts = app.bridge(inst).receipts()
                        except Exception:  # noqa: BLE001
                            receipts = []
                        hidden = evidence_graph.hidden_cards(inst)
                        return self._json(200, {
                            "metric": evidence_graph.traceable(inst, hidden),
                            "timepoints": [{"tp": t["tp"], "level": t["level"], "level_zh": t.get("level_zh"),
                                            "status": t["status"]} for t in snap.get("timepoints") or []],
                            "cards": ([{"card_id": "sjia-mas", "name": "sJIA 关注卡",
                                        "timepoints": [{"tp": t["tp"], "level": t["level"], "level_zh": t.get("level_zh"),
                                                        "status": t["status"]} for t in snap.get("timepoints") or []]}]
                                      if inst.sjia and "sjia-mas" not in hidden else []) +
                                     [{"card_id": c["card_id"], "name": c["name"],
                                       "timepoints": [{"tp": t["tp"], "level": t["level"], "level_zh": t["level_zh"], "status": t["status"]}
                                                      for t in reversed(c["timepoints"]) if t["level"]]}
                                      for c in snap.get("custom_cards") or []] +
                                     evidence_graph.engine_cards(inst),
                            "events": [e for e in evidence_graph.events(inst, records, GeneStore(inst).list(), receipts,
                                                                        snap.get("device_events") or [], Sources(inst).read())
                                       if (e.get("ref") or {}).get("card") not in hidden]})
                    if url.path == "/api/starling/memory":  # 我的记忆：当前主体下保存的记忆和删除凭证
                        inst = app.inst(q["key"])
                        ms = None if inst.spec.get("replay") else mem_store(app, inst)
                        if ms is None:
                            return self._json(200, {"enabled": False, "items": [], "deleted": []})
                        try:
                            out = ms.list(q.get("subject") or "default")
                        except starling_memory.MemoryError_ as exc:
                            return self._json(400, {"error": exc.code, "detail": exc.detail})
                        return self._json(200, dict(out, enabled=True, embed_ready=ms.emb.available(),
                                                    embed_model=Path(ms.emb.model).name if ms.emb.model else ""))
                    if url.path == "/api/cluster/shares":  # 授权图片：能选什么 + 记过的授权
                        inst = app.inst(q["key"])
                        snap = inst.snapshot()
                        hidden = evidence_graph.hidden_cards(inst)
                        tps = compete.tps_of(inst) if inst.sjia and "sjia-mas" not in hidden else []
                        return self._json(200, dict(share.listing(inst.ctx.root), options=share.options(snap, tps, hidden),
                                                    replay=bool(inst.spec.get("replay"))))
                    if url.path == "/api/cluster/records":
                        inst = app.inst(q["key"])
                        return self._json(200, inst.cluster.records(None if q.get("lifecycle") == "1" else inst.snapshot(), egress_only=q.get("egress") == "1"))
                    if url.path == "/api/bridge/state":
                        return self._json(200, app.bridge(app.inst(q["key"])).state())
                    if url.path == "/api/evidence/last":  # 系统自检：最近一次的结果（证据包留在后台，不在界面下载）
                        return self._json(200, {"last": evidence_pack.last_check(app.root)})
                    if url.path == "/api/evidence/list":
                        return self._json(200, {"packs": evidence_pack.list_packs(app.root), "folder": str(app.root / "evidence")})
                    if url.path == "/api/evidence/file":  # 下载证据包（只认证据包目录里规范命名的文件）
                        name = q.get("name", "")
                        target = app.root / "evidence" / name
                        if not evidence_pack.NAME_RE.fullmatch(name) or not target.exists():
                            return self._json(404, {"error": "PACK_NOT_FOUND"})
                        data = target.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/zip")
                        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
                        self.send_header("Content-Length", str(len(data)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    if url.path == "/api/profile":
                        return self._json(200, bioage.load_profile(app.inst(q.get("key")).ctx.root))
                    if url.path == "/api/meds":  # 用药记录（只读）：疗程、事件、用药区间、指纹链核对
                        with app.lock:
                            return self._json(200, meds.courses(app.inst(q.get("key")).ctx.root))
                    if url.path in ("/api/rules", "/api/track/engines/check"):  # 状态规则库（只读）/ 状态工程“绑数据”一键检查
                        inst = app.inst(q.get("key"))
                        track = open_startrack(inst.ctx)
                        try:
                            if url.path == "/api/rules":
                                custom = custom_cards.cards(track)
                                for c in custom:
                                    c["rule_zh"] = custom_cards.rule_zh(c["definition"])
                                return self._json(200, {"sets": rule_registry.SETS, "rules": rule_registry.rows(
                                    app.registry, engines.used_by(track, inst.mas_ok), custom)})
                            try:
                                return self._json(200, engines.check(custom_cards.by_code(track, inst.ctx), app.registry,
                                                                     inst.ctx.root, q.get("tpl", ""), sjia=inst.mas_ok))
                            except engines.EngineError as exc:
                                return self._json(400, {"error": exc.code, "detail": exc.detail})
                        finally:
                            track.close()
                    if url.path == "/api/notes":
                        import ui_notes
                        if q.get("format") == "md":
                            data = ui_notes.markdown(app.root).encode("utf-8")
                            self.send_response(200)
                            self.send_header("Content-Type", "text/markdown; charset=utf-8")
                            self.send_header("Content-Disposition", 'attachment; filename="ptds-ui-notes.md"')
                            self.send_header("Content-Length", str(len(data)))
                            self.end_headers()
                            self.wfile.write(data)
                            return
                        return self._json(200, {"notes": ui_notes.list_notes(app.root), "file": str(ui_notes.path(app.root))})
                    if url.path == "/api/health":
                        return self._json(200, {"ok": True, "pid": os.getpid(), "instances": list(app.instances),
                                                "code_changed": code_stamp() != STARTED_CODE})
            except H1Error as exc:
                return self._json(400, {"error": exc.code, "detail": exc.detail})
            return self._json(404, {"error": "NOT_FOUND"})

        def do_POST(self):
            try:
                with input_guard.request_body(self, urlparse(self.path).path, app.config):
                    return self._post()
            except input_guard.RequestError as exc:
                self.close_connection = True
                return self._json(exc.status, {"error": exc.code})
            except H1Error as exc:
                self.close_connection = True
                return self._json(400, {"error": exc.code, "detail": exc.detail})

        def _post(self):
            if self.headers.get("X-PTDS") != "1":
                return self._json(403, {"error": "MISSING_X_PTDS_HEADER"})
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
            if url.path.startswith('/api/state-push/'):
                return self._state_push('POST', url.path, q)
            if pillbox.handle_http(self, app, 'POST', url.path, q): return
            if url.path.startswith("/api/phone-tail/"):
                if not phone_tail.local_control_allowed(self):
                    return self._json(403, {"error": "LOCAL_ONLY"})
                try:
                    size = int(self.headers.get("Content-Length") or 0)
                    if not 1 <= size <= 8192 or self.headers.get("Transfer-Encoding"):
                        return self._json(413, {"error": "BODY_TOO_LARGE"})
                    body = input_guard.json_object(self.rfile.read(size))
                    if not isinstance(body, dict):
                        raise ValueError()
                    if url.path == "/api/phone-tail/start":
                        result = app.phone_tail.start(body)
                    elif url.path == "/api/phone-tail/approve":
                        with app.lock:
                            app.phone_tail.require_control(body)
                            result = app.phone_tail.approve(body.get("confirmation"))
                    elif url.path == "/api/phone-tail/remove-device":
                        with app.lock:
                            app.phone_tail.require_control(body)
                            result = app.phone_tail.remove_device(body.get("device_id"))
                    elif url.path == "/api/phone-tail/invite":
                        with app.lock:
                            app.phone_tail.require_control(body)
                            result = app.phone_tail.invite()
                    elif url.path == "/api/phone-tail/stop":
                        with app.lock:
                            app.phone_tail.require_control(body)
                            result = app.phone_tail.end_share()
                    else:
                        return self._json(404, {"error": "NOT_FOUND"})
                    return self._json(200, result)
                except (phone_tail.ViewerError, desktop_tail.PanelError, H1Error) as exc:
                    return self._json(400, {"error": "PHONE_VIEW_UNAVAILABLE", "detail": str(exc)})
                except (ValueError, TypeError, KeyError):
                    return self._json(400, {"error": "BODY_INVALID", "detail": "请求格式不正确"})
            if url.path.startswith("/api/muse/"):
                return self._muse_post(url.path)
            off = self.starling_off(url.path)
            if off is not None:
                return self._json(200, off)
            length = int(self.headers.get("Content-Length") or 0)
            if url.path == "/api/desktop-tail/open":
                origin = self.headers.get("Origin")
                allowed = (f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}")
                if self.client_address[0] not in ("127.0.0.1", "::1") or (origin and origin not in allowed):
                    return self._json(403, {"error": "LOCAL_ONLY"})
                if length < 1 or length > 8192:
                    return self._json(413, {"error": "BODY_TOO_LARGE"})
                try:
                    body = input_guard.json_object(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise desktop_tail.PanelError("请求需要一个对象")
                    if body.get("device") == "pillbox" and not phone_tail.local_control_allowed(self):
                        return self._json(403, {"error": "LOCAL_ONLY"})
                    return self._json(200, app.desktop_panels.open(body, self.server.server_port))
                except (desktop_tail.PanelError, ValueError, TypeError, OSError) as exc:
                    return self._json(400, {"error": "PANEL_UNAVAILABLE", "detail": str(exc)[:160]})
            if url.path == "/api/starling/weekly-focus":
                if not phone_tail.local_control_allowed(self):
                    return self._json(403, {"state":"error", "why":"仅允许本机页面请求"})
                if length > 4096:
                    return self._json(413, {"state":"error", "why":"请求过大"})
                try:
                    body = input_guard.json_object(self.rfile.read(length))
                    if set(body) != {"key"} or not isinstance(body["key"], str):
                        raise ValueError("BODY_INVALID")
                    with app.lock:
                        inst = app.inst(body["key"])
                        report = starling_weekly.build(inst.snapshot(), inst.now(), inst.ctx.tz)
                except (ValueError, KeyError, TypeError):
                    return self._json(400, {"state":"error", "why":"当前关注或实例不可用，请刷新后重试"})
                return self._json(200, starling_weekly.summarize(app.llm, report))
            if url.path == "/api/starling/baseline":
                if length > 32768:
                    return self._json(413, {"error": "SELECTION_TOO_LARGE"})
                try:
                    body = input_guard.json_object(self.rfile.read(length))
                    inst = app.inst(body["key"])
                    b = baseline_view.view(inst)
                    facts = starling_baseline.context(b, body["rows"])
                except (ValueError, KeyError, TypeError, StopIteration):
                    return self._json(400, {"error": "SELECTION_STALE", "why": "当前选择已变化或不可用，请刷新后重新总结"})
                return self._json(200, starling_baseline.summarize(app.llm, facts))
            if url.path == "/api/home":  # 首页齿轮：改大标题 / 改一张卡 / 恢复默认（只追加）
                try:
                    body = input_guard.json_object(self.rfile.read(length))
                    home_texts.save(app.root, body, datetime.now(timezone.utc).isoformat(timespec="seconds"))
                    app.log("home_text", str(body.get("target"))[:40], "reset" if body.get("reset") else "edit")
                    return self._json(200, home_texts.view(app.root, list(app.instances)))
                except home_texts.HomeError as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
                except ValueError:
                    return self._json(400, {"error": "BODY_INVALID"})
            if url.path == "/api/gene":  # 基因原始数据可能很大：边收边写，不整份读进内存，也不占全局锁
                from urllib.parse import unquote
                try:
                    name = unquote(self.headers.get("X-File-Name", "upload.bin"))
                    return self._json(200, GeneStore(app.inst(q["key"])).write_stream(name, self.rfile, length))
                except H1Error as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
            if url.path == "/api/batch/add":  # 批量入库：边收边写，几百 MB 的导出也不整份读进内存；不占全局锁
                from urllib.parse import unquote
                try:
                    inst = app.inst(q.get("key"))
                    input_guard.require_writable(inst)
                    b = app.batch(inst)
                    it = b.add_stream(unquote(self.headers.get("X-File-Name", "file")), unquote(self.headers.get("X-File-Rel", "")),
                                      self.rfile, length)
                    return self._json(200, {"item": it})
                except H1Error as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
            raw = self.rfile.read(length) if length else b""
            if url.path in ("/api/band/push", "/api/band/next", "/api/band/history", "/api/band/sync"):
                # 连续个人读数：旧切换入口明确停用，不清空、不增加分段
                try:
                    if app.config.get("band_bridge", True) is False and url.path != "/api/band/next":
                        return self._json(409, {"error": "BAND_BRIDGE_DISABLED", "detail": "当前演示已关闭腕带数据接入"})
                    if url.path == "/api/band/next":
                        return self._json(410, {"error": "CONTINUOUS_PERSONAL", "detail": "已改为连续个人读数，不再切换体验者"})
                    if url.path == "/api/band/sync":
                        return self._json(200, app.band().request_sync())
                    if url.path == "/api/band/history":
                        return self._json(200, app.band().push_history(input_guard.json_object(raw)))
                    return self._json(200, app.band().push(input_guard.json_object(raw)))
                except (ValueError, TypeError) as exc:
                    return self._json(400, {"error": "BAD_REQUEST", "detail": str(exc)[:100]})
            if url.path.startswith("/api/batch/"):  # 批量入库：确认、配列、暂停（只改队列，保存在后台按计划做）
                body = input_guard.json_object(raw)
                try:
                    inst = app.inst(body.get("key") or q.get("key"))
                    input_guard.require_writable(inst)
                    b = app.batch(inst)
                    if url.path == "/api/batch/confirm":
                        return self._json(200, {"item": b.confirm(body["id"], body.get("decisions") or {}, body.get("conflicts") or {})})
                    if url.path == "/api/batch/mapping":
                        return self._json(200, {"item": b.set_mapping(body["id"], body.get("columns") or [])})
                    if url.path == "/api/batch/page_saved":
                        return self._json(200, {"item": b.mark_page(body["id"], int(body["page"]), body.get("counts") or {})})
                    if url.path == "/api/batch/skip":
                        return self._json(200, {"item": b.skip(body["id"])})
                    if url.path == "/api/batch/retry":
                        return self._json(200, {"item": b.retry(body["id"])})
                    if url.path == "/api/batch/pause":
                        return self._json(200, b.set_paused(bool(body.get("on"))))
                    return self._json(404, {"error": "NOT_FOUND"})
                except H1Error as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
                except (KeyError, ValueError) as exc:
                    return self._json(400, {"error": "BAD_REQUEST", "detail": str(exc)[:100]})
            if url.path == "/api/profile":  # 个人信息（出生日期、性别）：生物年龄引擎用，实例目录旁路文件，只追加
                body = input_guard.json_object(raw)
                try:
                    with app.lock:
                        inst = app.inst(body.get("key"))
                        input_guard.require_writable(inst)
                        row = bioage.save_profile(inst.ctx.root, body)
                        if not inst.spec.get("replay"):  # 个人信息变了 = 用到它的规则定义变了，按新定义重算（旧结果保留）
                            inst.sync_track("PROFILE")
                        return self._json(200, {"profile": row, "snapshot": inst.snapshot()})
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
            if url.path in ("/api/meds", "/api/meds/amend"):  # 用药记录：只追加；不交给星灵，不进任何阈值（oss 2026-10-14）
                try:
                    body = input_guard.json_object(raw)
                    if not isinstance(body, dict):
                        raise meds.MedError("BODY_INVALID", "内容格式不对")
                    with app.lock:
                        inst = app.inst(body.get("key"))
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_INSTANCE"})
                        nature = inst.nature
                        now = inst.now()
                        fn = meds.record if url.path == "/api/meds" else meds.amend
                        return self._json(200, fn(inst.ctx.root, body, now=now, today=now[:10], nature=nature))
                except meds.MedError as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
                except H1Error as exc:
                    return self._json(400, {"error": exc.code})
                except ValueError:
                    return self._json(400, {"error": "BODY_INVALID"})
            if url.path == "/api/alerts/calendar":  # 规则提醒 → 加到日历：Mac 上用“日历”打开，我点“添加”才加（不写数值）
                try:
                    body = input_guard.json_object(raw)
                    if not isinstance(body, dict):
                        raise ValueError("BODY_INVALID")
                    with app.lock:
                        inst = app.inst(body.get("key"))
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_INSTANCE"})
                        dk = str(body.get("dedupe_key") or "")
                        if not any(a["dedupe_key"] == dk for a in inst.snapshot().get("alerts") or []):  # 提醒列表里有就行（卡组新结果的提醒等级是 NONE，原来会被拒，oss 2026-10-15 报错）
                            return self._json(400, {"error": "ALERT_UNKNOWN"})
                        now = datetime.now(ZoneInfo(inst.ctx.tz))
                        res = rule_notice.calendar(inst.ctx.root, dk, str(body.get("date") or ""), str(body.get("time") or ""),
                                                   now.date(), now, inst.ctx.tz)
                    opened = False
                    if sys.platform == "darwin" and not body.get("download"):
                        import subprocess  # noqa: PLC0415
                        opened = subprocess.run(["open", res["path"]], check=False, timeout=10).returncode == 0
                    app.log("calendar_ics", inst.ctx.instance_id, res["day"], "opened" if opened else "download")
                    return self._json(200, {"opened": opened, "day": res["day"], "time": res["time"], "file": res["file"],
                                            "ics": None if opened else res["ics"]})
                except H1Error as exc:
                    return self._json(400, {"error": exc.code})
                except ValueError as exc:
                    return self._json(400, {"error": str(exc) if str(exc) in ("DATE_RANGE", "BODY_INVALID") else "BODY_INVALID"})
            if url.path in ("/api/cluster/share", "/api/cluster/share/revoke"):  # 授权图片：记一条授权（只追加）；回放实例不记
                try:
                    body = input_guard.json_object(raw)
                    if not isinstance(body, dict):
                        raise share.ShareError("BODY_INVALID", "")
                    with app.lock:
                        inst = app.inst(body.get("key"))
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_INSTANCE"})
                        now = inst.now()
                        if url.path.endswith("/revoke"):
                            return self._json(200, share.revoke(inst.ctx.root, str(body.get("share_id") or ""), now))
                        snap = inst.snapshot()
                        hidden = evidence_graph.hidden_cards(inst)
                        ok_x = inst.sjia and "sjia-mas" not in hidden
                        content = share.payload(snap, body.get("items") or [], bool(body.get("with_change")),
                                                lambda tp: compete.explain(inst, tp) if ok_x else None, hidden)
                        nature = inst.nature
                        res = share.create(inst.ctx.root, body, content, now, nature)
                        app.log("share_image", inst.ctx.instance_id, res["share"]["share_id"])
                        return self._json(200, res)
                except share.ShareError as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
                except H1Error as exc:
                    return self._json(400, {"error": exc.code})
                except ValueError:
                    return self._json(400, {"error": "BODY_INVALID"})
            if url.path == "/api/starling/memory":  # 星灵记忆：记住 / 更正 / 忘记 / 核对删除（只写独立的 memory.db）
                try:
                    body = input_guard.json_object(raw)
                    if not isinstance(body, dict):
                        raise starling_memory.MemoryError_("BODY_INVALID")
                    inst = app.inst(body.get("key"))
                    ms = None if inst.spec.get("replay") else mem_store(app, inst)
                    if ms is None:
                        return self._json(400, {"error": "FEATURE_OFF" if not inst.spec.get("replay") else "REPLAY_INSTANCE"})
                    op, subj, now = body.get("op"), body.get("subject") or "default", inst.now()
                    if op == "remember":
                        if body.get("confirmed") is not True:  # 只有我明确点了“确认记住”才写
                            return self._json(400, {"error": "NOT_CONFIRMED"})
                        out = ms.remember(subj, body.get("text"), body.get("source") or "星灵浮窗 · 用户确认", now)
                    elif op == "correct":
                        if body.get("confirmed") is not True:
                            return self._json(400, {"error": "NOT_CONFIRMED"})
                        out = ms.correct(subj, str(body.get("chain_id") or ""), body.get("text"), body.get("source") or "我的记忆 · 用户更正", now)
                    elif op == "forget":
                        out = ms.forget(subj, str(body.get("chain_id") or ""), now)
                    elif op == "verify":
                        out = ms.verify_deleted(ms._subject(subj), str(body.get("chain_id") or ""))
                    else:
                        return self._json(400, {"error": "OP_UNKNOWN"})
                    app.log("starling_memory", inst.ctx.instance_id, op)
                    return self._json(200, dict(ms.list(subj), result=out))
                except starling_memory.MemoryError_ as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
                except H1Error as exc:
                    return self._json(400, {"error": exc.code})
                except ValueError:
                    return self._json(400, {"error": "BODY_INVALID"})
            if url.path == "/api/notes":  # 界面批注：不碰任何实例数据
                import ui_notes
                body = input_guard.json_object(raw)
                try:
                    if body.get("op") == "delete":
                        ui_notes.delete(app.root, body.get("id"))
                    elif body.get("op") == "clear":
                        ui_notes.clear(app.root)
                    else:
                        return self._json(200, {"note": ui_notes.add(app.root, body)})
                    return self._json(200, {"ok": True})
                except ValueError as exc:
                    return self._json(400, {"error": str(exc)})
            if url.path == "/api/starling/ask":  # 问星灵（右下角浮窗）：拼记录事实时占锁一下，问本机千问时不占锁；一次只答一个
                body = input_guard.json_object(raw)
                try:
                    page = body.get("page") or {}
                    question = str(body.get("question") or "")[:300]
                    if starling_ask.route(question, {})["kind"] == "history":
                        with app.lock:
                            inst = app.inst(body.get("key"))
                            labels = {c: getattr(r, "label_zh", "") for c, r in app.registry.current.codes.items()}
                            res = starling_ask.ask(None, question, labels, {"instance": {"tz": inst.ctx.tz}},
                                lambda _: ([], set()), "", now=inst.now(),
                                history_query=lambda start, end: starling_history.read(inst, start, end, labels))
                        res["id"] = starling_ask.log(inst.ctx.root, inst.now(), page, res)
                        app.log("starling_ask", inst.ctx.instance_id, res["state"], "saved_records", res["query_status"])
                        res["nav"] = {g: starling_ask.NAV[g] for g in res["go"]}
                        return self._json(200, res)
                    with app.lock:
                        inst = app.inst(body.get("key"))
                        snap = inst.snapshot()
                        facts = ask_facts(app, inst, snap, page)
                    labels = {c: getattr(r, "label_zh", "") for c, r in (inst.app.registry.current.codes or {}).items()}  # 没有记录的指标也认得，好照实说“没有记录”
                    labels.update({o["code"]: o.get("label_zh") or o["code"] for o in snap.get("timeline") or []})
                    sign = starling_page.sign(app.llm) if app.llm else "星灵"
                    ms = None if inst.spec.get("replay") else mem_store(app, inst)
                    memory = ms.recall(body.get("subject") or "default", str(body.get("question") or "")) if ms else None
                    res = starling_ask.ask(app.llm, str(body.get("question") or ""), labels, snap, facts, sign, memory)
                    if memory:
                        res["memory_method"] = memory.get("method")
                    res["id"] = starling_ask.log(inst.ctx.root, inst.now(), page, res)
                    app.log("starling_ask", inst.ctx.instance_id, res["state"], res.get("area") or "-")
                    res["nav"] = {g: starling_ask.NAV[g] for g in res["go"]}
                    return self._json(200, res)
                except H1Error as exc:
                    return self._json(400, {"error": exc.code, "detail": exc.detail})
            if url.path == "/api/evidence/pack":  # 证据包：先跑测试（不占全局锁），再占锁读计数、出包
                body = input_guard.json_object(raw)
                if not app.pack_lock.acquire(blocking=False):
                    return self._json(409, {"error": "PACK_BUSY", "detail": "上一个证据包还在生成"})
                try:
                    tests = evidence_pack.run_tests() if body.get("tests", True) else None
                    with app.lock:
                        res = evidence_pack.build(app, tests=tests, now=datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                                                  hooks=evidence_hooks())
                    app.log("evidence_pack", res.get("name") or "-", "ok" if res["ok"] else res.get("error"),
                            "tests:" + ("-" if tests is None else f"{tests.get('passed')}/{tests.get('total')}"))
                    return self._json(200 if res["ok"] else 500, res)
                except Exception as exc:  # noqa: BLE001
                    app.log("evidence_pack_failed", type(exc).__name__)
                    traceback.print_exc()
                    return self._json(500, {"ok": False, "error": type(exc).__name__, "detail": str(exc)[:300]})
                finally:
                    app.pack_lock.release()
            if url.path == "/api/torch/recognize":  # 识别不写库，不占全局锁
                try:
                    return self._json(200, app.recognize(q["key"], q.get("name", "化验单"), raw))
                except Exception as exc:  # noqa: BLE001
                    code = exc.code if isinstance(exc, H1Error) else (str(exc) if str(exc).isupper() else type(exc).__name__)
                    app.log("recognize_failed", code)
                    return self._json(400, {"error": code, "detail": str(exc)[:200]})
            try:
                with app.lock:
                    if url.path == "/api/torch/table":
                        inst = app.inst(q["key"])
                        syn = input_guard.nature(q.get("nature", input_guard.MISSING), default=inst.nature)
                        return self._json(200, inst.save_table(raw, syn == "SYNTHETIC", q.get("request_id")))
                    body = input_guard.json_object(raw)
                    inst = app.inst(body.get("key") or q.get("key"))
                    if url.path == "/api/torch/save":
                        result = inst.save_rows(body)
                        result["snapshot"] = inst.snapshot()
                        return self._json(200, result)
                    if url.path == "/api/torch/retract":
                        result = inst.retract(body["observation_id"])
                        result["snapshot"] = inst.snapshot()
                        return self._json(200, result)
                    if url.path == "/api/torch/correct":
                        result = inst.correct(body["observation_id"], body["value"])
                        result["snapshot"] = inst.snapshot()
                        return self._json(200, result)
                    if url.path == "/api/sources/tail":  # 设备小尾巴显示哪四项（oss 2026-10-14）：只存选择，不动数据
                        dev, codes = str(body.get("device") or ""), body.get("codes")
                        if dev not in ("oura",) or not isinstance(codes, list) or len(codes) != 4 or len(set(codes)) != 4 \
                                or not all(isinstance(c, str) and c in TAIL_CODES[dev] for c in codes):
                            return self._json(400, {"error": "TAIL_CODES", "detail": "要选 4 项不同的动态读数"})
                        return self._json(200, {"tail": Sources(inst).update(dev, tail=codes)["tail"]})
                    if url.path == "/api/oura/sync":  # 联网部分不占锁（见 oura_pull）
                        app.lock.release()
                        try:
                            res = oura_pull(inst, lock=app.lock)
                        finally:
                            app.lock.acquire()
                        return self._json(200, res)
                    if url.path == "/api/oura/disconnect":  # 断开即停止获取；已保存的数据保留
                        oura_client(inst).disconnect()
                        app.log("oura_disconnected", inst.ctx.instance_id)
                        res = Sources(inst).update("oura", status="DISCONNECTED", disconnected_at=inst.now())
                        inst.watch_devices()
                        return self._json(200, res)
                    if url.path == "/api/track/card":  # 状态工程"创建"：卡、绑定的数据、配通知写回本机（N15）
                        if body.get("card") != "VITALS":
                            return self._json(400, {"error": "TEMPLATE_NOT_READY"})
                        st = inst.setup().create_card("VITALS", body.get("sources") or {}, body.get("notify") or {},
                                                      inst.now())
                        app.log("card_created", inst.ctx.instance_id, "VITALS",
                                ",".join(k for k, v in (st["vitals_sources"] or {}).items() if v))
                        inst.watch_devices()
                        return self._json(200, {"setup": st, "snapshot": inst.snapshot()})
                    if url.path == "/api/track/thresholds":
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_INSTANCE"})
                        track = open_startrack(inst.ctx)
                        try:
                            definition = card_thresholds.save(track, inst.ctx, app.registry, body, inst.now())
                        except ValueError as exc:
                            return self._json(400, {"error": "THRESHOLD_INVALID", "detail": str(exc)})
                        finally:
                            track.close()
                        return self._json(200, {"definition": definition, "snapshot": inst.snapshot()})
                    if url.path == "/api/track/custom":  # 自定义状态卡：新建 / 改规则（新定义，旧结果保留）/ 停用
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_INSTANCE"})
                        track = open_startrack(inst.ctx)
                        try:
                            if body.get("action") == "stop":
                                custom_cards.stop(track, str(body.get("card_id")), at=inst.now())
                                app.log("custom_card_stopped", inst.ctx.instance_id, body.get("card_id"))
                                return self._json(200, {"card_id": body.get("card_id"), "snapshot": inst.snapshot()})
                            edit = bool(body.get("card_id"))
                            card = custom_cards.save(track, app.registry, inst.ctx, body, at=inst.now())
                            res = custom_cards.sync_all(track, inst.ctx, now=inst.now(), notifiers=app.notifiers,
                                                        only=card["card_id"], trigger="RECOMPUTE" if edit else "SYNC")
                            deliver_pending(track, app.notifiers, inst.now())
                        except custom_cards.CustomError as exc:
                            return self._json(400, {"error": exc.code, "detail": exc.detail})
                        finally:
                            track.close()
                        app.log("custom_card_saved", inst.ctx.instance_id, card["card_id"], card["card_def_id"][:12])
                        return self._json(200, {"card_id": card["card_id"], "result": res, "snapshot": inst.snapshot()})
                    if url.path == "/api/track/engines":  # 状态工程：引擎模板 创建 / 停用 / 看过（只追加）
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_INSTANCE"})
                        track = open_startrack(inst.ctx)
                        tpl, act = str(body.get("tpl") or ""), body.get("action") or "create"
                        try:
                            if act == "seen":
                                engines.mark_seen(track, tpl, at=inst.now())
                                return self._json(200, {"ok": True})
                            if act == "stop":
                                engines.stop(track, tpl, at=inst.now())
                            else:
                                if engines.TEMPLATES.get(tpl, {}).get("notify") == "required" and not body.get("notify_self"):
                                    return self._json(400, {"error": "NOTIFY_REQUIRED", "detail": "预警引擎必须配置通知"})
                                conf = engines.create(track, tpl, body, at=inst.now(), sjia=inst.mas_ok)
                                app.log("engine_created", inst.ctx.instance_id, tpl, ",".join(conf["refs"]))
                        except engines.EngineError as exc:
                            return self._json(400, {"error": exc.code, "detail": exc.detail})
                        finally:
                            track.close()
                        res = inst.sync_track("ENGINE")
                        return self._json(200, {"tpl": tpl, "sync": res.get("engines"), "snapshot": inst.snapshot()})
                    if url.path == "/api/track/bind":  # 星炬里绑定 / 解绑一个来源（N3）
                        try:
                            st = inst.setup().bind(str(body.get("source")), bool(body.get("bound")), inst.now())
                        except ValueError as exc:
                            return self._json(400, {"error": str(exc)})
                        app.log("source_bound" if body.get("bound") else "source_unbound", inst.ctx.instance_id,
                                body.get("source"))
                        inst.watch_devices()
                        return self._json(200, {"setup": st, "snapshot": inst.snapshot()})
                    if url.path == "/api/cluster/create":
                        if body["form"].get("card") == phone_tail.auth.RESOURCE or body["form"].get("object") == "phone_browser":
                            if not phone_tail.local_control_allowed(self):
                                return self._json(403, {"error": "LOCAL_ONLY"})
                            try:
                                grant = app.phone_tail.create_grant(body["key"], body["form"])
                            except phone_tail.ViewerError as exc:
                                return self._json(400, {"error": "PHONE_VIEW_UNAVAILABLE", "detail": str(exc)})
                        else:
                            grant = inst.cluster.create(body["form"], inst.now())
                        app.log("cluster_create", inst.ctx.instance_id, grant["id"], grant["status"])
                        return self._json(200, grant)
                    if url.path == "/api/cluster/revoke":
                        grant = inst.cluster.revoke(body["id"], inst.now())
                        if grant["card"] == phone_tail.auth.RESOURCE:
                            app.phone_tail.revoked(body["key"], grant["id"])
                        elif grant["card"] == report_phone.RESOURCE:
                            app.report_phone.revoked(body["key"], grant["id"])
                        app.log("cluster_revoke", inst.ctx.instance_id, grant["id"])
                        return self._json(200, grant)
                    if url.path == "/api/cluster/read":  # 本机 MCP 与界面"让智能体读取"共用；拒绝也是 200 + 留痕
                        res = inst.cluster.read(body["grant_id"], inst.snapshot(), inst.now(), via="LOCAL_API",
                                                rsids=body.get("rsids"), gene_path=GeneStore(inst).db_path)
                        app.log("cluster_read", inst.ctx.instance_id, body["grant_id"], res["outcome"])
                        return self._json(200, res)
                    if url.path == "/api/bridge/enable":
                        return self._json(200, app.bridge(inst).enable())
                    if url.path == "/api/bridge/code":  # 显示配对码 = 打开接收
                        bridge = app.bridge(inst)
                        bridge.enable()
                        return self._json(200, dict(bridge.code(), state=bridge.state()))
                    if url.path == "/api/bridge/disable":
                        return self._json(200, app.bridge(inst).disable())
                    if url.path == "/api/bridge/unpair":
                        bridge = app.bridge(inst)
                        return self._json(200, dict(bridge.unpair(body["phone_id"]), state=bridge.state()))
                    if url.path == "/api/track/retro":  # 回溯式重计算：按现在的方法重算全部过去时点，或换灵敏度后重算
                        if not inst.sjia:
                            return self._json(400, {"error": "NO_SJIA_CARD"})
                        want = body.get("sensitivity")
                        cur = retro.history(inst)["sensitivity"]
                        if want and want != cur:
                            if want not in [x["id"] for x in retro.history(inst)["sensitivities"]]:
                                return self._json(400, {"error": "SENSITIVITY_UNKNOWN"})
                            track = open_startrack(inst.ctx)
                            try:
                                set_sensitivity(track, "sjia-mas", want, set_at=inst.now())
                            finally:
                                track.close()
                            result = retro.rerun(inst)  # 换回以前用过的灵敏度也要重算（旧定义的结果虽在，但不是最新一次）
                        else:
                            result = retro.rerun(inst)
                        app.log("retro", inst.ctx.instance_id, want or cur, result.get("run_id"))
                        return self._json(200, {"result": result, "history": retro.history(inst), "snapshot": inst.snapshot()})
                    if url.path == "/api/track/wall":  # 我的状态墙：钉 / 取消钉、隐藏 / 恢复（只追加，不动卡片本身）
                        card = str(body.get("card") or "")[:80]
                        if not card or ("pin" in body) == ("hide" in body):
                            return self._json(400, {"error": "BAD_REQUEST"})
                        key, on = ("wall_pin", bool(body["pin"])) if "pin" in body else ("wall_hide", bool(body["hide"]))
                        track = open_startrack(inst.ctx)
                        try:
                            with transaction(track):
                                track.execute("INSERT INTO card_setting (card_id, key, value, set_at) VALUES (?, ?, ?, ?)",
                                              (card, key, json.dumps({"on": on, "name": str(body.get("name") or "")[:40]}, ensure_ascii=False), inst.now()))
                        finally:
                            track.close()
                        return self._json(200, {"snapshot": inst.snapshot()})
                    if url.path == "/api/track/alert_hide":  # 从提醒历史列表隐藏一条（只追加隐藏记录，提醒原记录、送达记录都不动）
                        dk = str(body.get("dedupe_key") or "")
                        track = open_startrack(inst.ctx)
                        try:
                            row = track.execute("SELECT card_id FROM alert_log WHERE dedupe_key = ?", (dk,)).fetchone()
                            if row is None:
                                return self._json(400, {"error": "ALERT_UNKNOWN"})
                            with transaction(track):
                                track.execute("INSERT INTO card_setting (card_id, key, value, set_at) VALUES (?, 'alert_hidden', ?, ?)",
                                              (row[0], dk, inst.now()))
                        finally:
                            track.close()
                        app.log("alert_hidden", inst.ctx.instance_id, dk)
                        return self._json(200, {"hidden": dk, "snapshot": inst.snapshot()})
                    if url.path == "/api/track/baseline/rule":  # 整体基线洞察：本人自定“偏离大”（只在这一页，只追加，不动发布规则）
                        if inst.spec.get("kind") != "DEMO" or not inst.sjia:
                            return self._json(400, {"error": "DEMO_ONLY"})
                        try:
                            out = baseline_view.save_rule(inst, str(body.get("clue") or ""), body.get("thresholds") or {}, reset=bool(body.get("reset")))
                        except (ValueError, TypeError) as exc:
                            return self._json(400, {"error": "BAD_REQUEST", "detail": str(exc)[:80]})
                        app.log("patient_rule", inst.ctx.instance_id, body.get("clue"), out["saved"])
                        return self._json(200, dict(out, view=baseline_view.view(inst, lambda day: meds.on_day(inst.ctx.root, day))))
                    if url.path == "/api/track/alertconf":  # 预警设置：保存成新的卡定义，全部过去时点按新设置重算（旧结果保留）
                        if not inst.sjia:
                            return self._json(400, {"error": "NO_SJIA_CARD"})
                        if inst.spec.get("replay"):
                            return self._json(400, {"error": "REPLAY_READ_ONLY"})
                        out = mas_board.apply(inst, body)
                        app.log("alertconf", inst.ctx.instance_id, out["mas"]["conf"]["version"], len(out["changes"]))
                        return self._json(200, out)
                    if url.path == "/api/track/sync":
                        inst.export()
                        return self._json(200, inst.sync_track("MANUAL"))
                    if url.path in ("/api/track/recompute", "/api/track/sensitivity", "/api/track/ack"):
                        return self._json(200, inst.track_action(url.path.rsplit("/", 1)[1], body))
            except H1Error as exc:
                app.log("rejected", url.path, exc.code)
                return self._json(400, {"error": exc.code, "detail": exc.detail})
            except input_guard.RequestError:
                raise
            except Exception as exc:  # noqa: BLE001
                app.log("error", url.path, type(exc).__name__)
                traceback.print_exc()
                return self._json(500, {"error": type(exc).__name__, "detail": str(exc)[:300]})
            return self._json(404, {"error": "NOT_FOUND"})

    return Handler


def poll_devices(app: App) -> None:
    """持续保存（DC-16）：已接入的 Oura 按间隔拉取；断开的不碰。失败记在来源状态里，界面可见。"""
    interval = int(app.config.get("oura", {}).get("poll_seconds", 300))
    while True:
        time.sleep(interval)
        for inst in app.instances.values():
            if Sources(inst).read().get("oura", {}).get("status") != "CONNECTED":
                continue
            try:
                oura_pull(inst, lock=app.lock)  # 联网时不占全局锁，保存时才占
            except Exception:  # noqa: BLE001  — recorded by oura_pull / log
                pass


def watch_devices(app: App) -> None:
    interval = int(app.config.get("device_watch_seconds", 60))
    while True:
        time.sleep(interval)
        for inst in list(app.instances.values()):
            try:
                inst.watch_devices()
            except Exception as exc:  # noqa: BLE001
                app.log("device_watch_failed", inst.ctx.instance_id, type(exc).__name__)


STARLING_OFF = "本机未启用星灵（这个版本没有装千问）"
STARLING_PATHS = {"/api/starling/weekly-focus", "/api/starling/baseline", "/api/starling/page", "/api/starling/ask", "/api/starling/memory", "/api/track/compete_ai", "/api/track/retro_ai"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(os.environ.get("PTDS_INSTANCES", "~/PTDS-instances")))
    parser.add_argument("--port", type=int, default=8780)
    parser.add_argument("--config", type=Path, default=Path(os.environ.get("PTDS_CONFIG") or APP / "config.json"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text("utf-8")) if args.config.exists() else {}
    config.setdefault("port", args.port)
    config["port"] = args.port
    app = App(args.root.expanduser(), config)
    threading.Thread(target=poll_devices, args=(app,), daemon=True).start()
    threading.Thread(target=gene_catch_up, args=(app,), daemon=True).start()
    threading.Thread(target=watch_devices, args=(app,), daemon=True).start()
    app.batch_worker.start()
    app.state_reports.start()
    # Report gateway stays closed unless explicitly configured; product survives setup errors.
    if (config.get("state_report_phone") or {}).get("enabled"):
        try:
            app.report_phone.start_gateway()
        except (report_phone.ReportPhoneError, phone_tail.ViewerError, OSError):
            app.log("report_phone_setup_required")
    app.log("started", os.getpid())
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(app))
    # Oura 回调地址登记在别的本机端口（例如 localhost:8773）时，在那个端口另开监听接住回调（只听本机）
    cb = urlparse(config.get("oura", {}).get("redirect_uri") or "")
    if cb.hostname in ("localhost", "127.0.0.1", "::1") and cb.port and cb.port != args.port:
        for host, family in (("127.0.0.1", socket.AF_INET), ("::1", socket.AF_INET6)):
            try:
                extra = type("S", (ThreadingHTTPServer,), {"address_family": family})((host, cb.port), make_handler(app))
            except OSError as exc:
                print(f"Oura 回调端口 {host}:{cb.port} 没能打开：{exc}", flush=True)
                continue
            threading.Thread(target=extra.serve_forever, daemon=True).start()
    print(f"PTDS 本机进程 pid={os.getpid()} http://127.0.0.1:{args.port}/  实例目录 {app.root}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:  # 终端里按 Ctrl+C：正常停止
        app.log("stopped", os.getpid())
    finally:
        app.state_reports.stop()
        app.report_phone.stop()
        app.phone_tail.stop()
        app.pillbox.close()
        server.server_close()


if __name__ == "__main__":
    main()
