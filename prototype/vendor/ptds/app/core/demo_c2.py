"""End-to-end rehearsal of the C2 story in a throw-away DEMO instance (no network, no real data).

    python3 demo_c2.py            # uses a temp dir
    python3 demo_c2.py --keep DIR # keeps the instance under DIR for inspection

Story: t1 -> NONE; t2 -> ALERT from the trend (before any static rule is met); t3 -> R1 and R3 met,
no second alert; C7 correction -> t3 STALE, explicit recompute -> still ALERT (R3), no alert.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cards import RecordingNotifier, card_state, load_card, open_startrack, recompute, sync
from h1_common import DictionaryRegistry, init_instance, load_dictionary
from startorch_outbox import export_pending, open_startorch, save_batch
from startorch_table import parse_table

REF = Path(__file__).resolve().parent


def now(tz: str) -> str:
    return datetime.now(ZoneInfo(tz)).isoformat(timespec="seconds")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", type=Path, help="instances root to keep the demo instance in")
    args = parser.parse_args()
    root = args.keep or Path(tempfile.mkdtemp()) / "PTDS-instances"
    registry = DictionaryRegistry([load_dictionary(REF / "h1-dictionary-0.1.json")])
    ctx = init_instance(root, "demo-sjia-c2", "DEMO", "Asia/Shanghai", "演示实例 · 合成病例 C2", now("Asia/Shanghai"))
    torch, track = open_startorch(ctx), open_startrack(ctx)
    rulepack = json.loads((REF / "sjia-rulepack-0.1.json").read_text("utf-8"))
    dynamic = json.loads((REF / "dynamic-config-0.1.json").read_text("utf-8"))
    card = load_card(registry, ctx, rulepack, dynamic, dynamic["default_sensitivity"])
    notifier = RecordingNotifier()

    def step(csv_name: str) -> dict:
        batch_id, items = parse_table((REF / "cases" / csv_name).read_bytes(), ctx)       # 星炬: 核对
        save_batch(torch, ctx, registry, items, batch_id=batch_id, request_id=csv_name,   # 星炬: 保存 + outbox
                   saved_at=now(ctx.tz))
        export_pending(torch, ctx, exported_at=now(ctx.tz))                                # 星炬: 导出文件
        return sync(track, ctx, registry, card, now=now(ctx.tz), notifiers=[notifier])     # 星轨: 同步

    for name in ("C2_t1.csv", "C2_t2.csv", "C2_t3.csv"):
        result = step(name)
        state = card_state(track, ctx, card)
        print(f"{name}: 新时点 {result['evaluated']} -> 当前 {state['current']['tp']} "
              f"{state['current']['level_zh']}；提醒：{result['alert']['body'] if result['alert'] else '无'}")
    result = step("C7_fix.csv")
    print(f"C7 更正后：来源已更新的时点 {result['stale']}（不自动重算）")
    result = recompute(track, ctx, card, now=now(ctx.tz), notifiers=[notifier])
    t3 = next(t for t in card_state(track, ctx, card)["timepoints"] if t["tp"] == "2026-10-06")["result"]
    print(f"显式重算 {result['evaluated']}：R1 {t3['rules']['R1']['result']}，MS {t3['rules']['R3']['score']}，"
          f"动态 {t3['dynamic']['level']}，综合 {t3['level']}；新提醒：{'有' if result['alert'] else '无'}")
    print(f"提醒总数 {len(notifier.sent)}；实例目录 {root / ctx.instance_id}")


if __name__ == "__main__":
    main()
