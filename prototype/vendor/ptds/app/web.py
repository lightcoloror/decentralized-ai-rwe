"""把 UX v2.6 原型变成产品页：视图层原样保留，数据换成本机进程的实时快照，模拟层方法换成真实接口。

原型里所有页面读 DATA.snapshots[...]（形状就是 card_state()）。这里在送出页面时：
1. 用实时快照替换 <script id="data"> 里的快照与字典；
2. 在原型闭包末尾挂一个钩子，把 MockTorch 等对象交给 ptds_live.js，由它把方法换成同步请求本机接口。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
HOOK_AT = "window.__ptds = {"
HOOK = ("window.__ptds_core = { MockTorch: MockTorch, SNAPS: SNAPS, DATA: DATA, st: st, S: S, render: render, "
        "FULL: FULL, DICT: DICT, LV: LV, isLive: isLive, isReplay: isReplay, toast: toast, renderMainOnly: renderMainOnly, renderAppbar: renderAppbar, closeDrawer: closeDrawer, ic: ic, esc: esc, tzTime: tzTime, setSeg: setSeg, "
        "MockCluster: MockCluster, MockBridge: MockBridge, PKEY: PKEY, renderApple: renderApple, levelSvg: levelSvg, pgh: pgh, mtag: mtag, openTorchDetail: openTorchDetail, goTrack: goTrack, goTorch: goTorch, torchRows: torchRows, recentSources: recentSources, graphEvents: graphEvents, ago: ago, srcText: srcText, "
        "PROD: PROD, newEntry: newEntry, stepsHtml: stepsHtml, modeSwitch: modeSwitch, instId: instId, setKeys: function (k) { KEYS = k; } };\n"
        "if (window.PTDS_LIVE) window.PTDS_LIVE.install(window.__ptds_core);\n")
ENTRY_FAMILIES = ("LAB", "VITAL", "FLAG")



# oss 2026-10-15 r59：导航改名、星簇导航收拢。只在送出页面时改内存里的副本，product_config.json 不动
NAV_RENAME = {"星炬导航": "数据导航", "状态轨迹": "我的状态"}  # r60（oss 2026-10-15 10:39）：状态追踪 → 我的状态


def nav_r59(product: dict) -> dict:
    p = json.loads(json.dumps(product, ensure_ascii=False))
    for m in p["modules"]:
        for n in m["nav"]:
            n["zh"] = NAV_RENAME.get(n["zh"], n["zh"])
        if m["id"] == "torch":                       # r62：证据图谱升为一级「星痕」（侧栏单独一项，页面还是原来的 torch/graph）
            m["nav"] = [n for n in m["nav"] if n["id"] != "graph"]
        if m["id"] == "track":                       # r60：状态工程不再占导航，从「我的状态」页右上角的「增加我的状态」进
            m["nav"] = [n for n in m["nav"] if n["id"] != "eng"]
        if m["id"] == "cluster":                     # 授权协作放第一个、去掉“规划中”；授权总览、授权记录并进我的授权，入口去掉
            space = [dict(n, zh="授权协作", maturity="ready") for n in m["nav"] if n["id"] == "space"]
            m["nav"] = space + [n for n in m["nav"] if n["id"] not in ("space", "overview", "records")]
    order = {"track": 0, "torch": 1, "cluster": 2}  # r64（oss 2026-10-15 13:49）：星轨放第一，患者一进来先看到「我的状态」
    p["modules"].sort(key=lambda m: order.get(m["id"], 9))
    sp = p.get("onepagers", {}).get("space")
    if isinstance(sp, dict) and isinstance(sp.get("relation"), str):
        sp["relation"] = sp["relation"].replace("星簇协作", "授权协作")
    return p

def page(app) -> bytes:
    html = (WEB / "product.html").read_text("utf-8")
    m = re.search(r'(<script id="data" type="application/json">)(.*?)(</script>)', html, re.S)
    data = json.loads(m.group(2))
    snaps = {key: inst.snapshot() for key, inst in app.instances.items()}
    data["snapshots"] = snaps
    d = app.dict_json()["full"]
    labels, full = {}, {}
    for code, c in d.items():
        labels[code] = {"zh": c["zh"], "src": "字典 " + app.registry.current.version}
        if c["family"] in ENTRY_FAMILIES:
            full[code] = c
    # E1：实例启用哪些卡来自本机配置（回放实例保留原型的"在状态工程里新建"流程）
    for inst in app.instances.values():
        if not inst.spec.get("replay"):
            data["product"]["instance_cards"][inst.ctx.instance_id] = inst.setup().state()["cards"]
    # 产品配置（成熟度标签、卡片事件含 Δ2"设备断开"……）以本机 product_config.json 为准：产品负责人改配置即生效
    data["product"] = nav_r59(dict(app.product_config, instance_cards=data["product"]["instance_cards"]))
    data["dict"] = {"_note": "实时字典（本机进程）", "labels": labels, "full": full}
    # 原型启动时会把 SNAPS.LIVE / LIVE_REAL 换成示意快照（SNAPS 与 DATA.snapshots 是同一个对象），另存一份供 shim 还原
    data["ptds_live"] = {"keys": list(snaps), "dict_version": app.registry.current.version,
                         "snapshots": {k: snaps[k] for k in ("LIVE", "LIVE_REAL") if k in snaps}}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = html[:m.start(2)] + blob + html[m.end(2):]
    assert html.count(HOOK_AT) == 1
    shim = (WEB / "body_front.js").read_text("utf-8") + "\n" + (WEB / "ptds_live.js").read_text("utf-8")  # 人体轮廓（整体基线洞察）先装
    # 钩子要在闭包里才能拿到 MockTorch 等变量；shim 先于原型脚本定义 window.PTDS_LIVE
    html = html.replace(HOOK_AT, HOOK + HOOK_AT, 1)
    shim = (WEB / "state_push.js").read_text("utf-8") + "\n" + shim
    html = html.replace("</head>", "<style>" + (WEB / "state_push.css").read_text("utf-8") + "</style></head>", 1)
    first_script = html.index("<script>")
    html = html[:first_script] + "<script>" + shim + "</script>\n" + html[first_script:]
    return html.encode("utf-8")
