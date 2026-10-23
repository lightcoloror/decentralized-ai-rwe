"""Somaloop 连续个人读数：原始记录追加保存，正式入库与采样规则保持。
既有 VISITOR 标记仅保留溯源，不再分段、清空或截断当前读数。
腕带桥仍只推实际收到的实时读数；不新增设备扫描或历史回填。
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

LABEL = "Somaloop"
KINDS = {"HR": ("心率", "bpm"), "SPO2": ("血氧", "%"), "HRV": ("心率变异性", "ms"), "SKIN_TEMP": ("皮肤温度", "°C"),
         "STEPS": ("步数", "步"), "BATTERY": ("电量", "%")}
# 字典 0.8 里有的四项 → 正式保存
CODES = {"HR": "SOMALOOP_HR", "SPO2": "SOMALOOP_SPO2", "HRV": "SOMALOOP_HRV", "SKIN_TEMP": "SOMALOOP_SKIN_TEMP"}
# 小尾巴固定四项（oss 09:21；09:23 只放最近读数，不画走势）
TAIL = ["HR", "SPO2", "SKIN_TEMP", "HRV"]
UNITS = {"bpm": "bpm", "次/分": "bpm", "count/min": "bpm", "beats/min": "bpm", "%": "%", "ms": "ms",
         "°C": "°C", "℃": "°C", "degC": "°C", "C": "°C", "celsius": "°C"}
# 腕带历史种类 → 读数种类（单位还要对得上才算）
HISTORY_KIND = {"heartRate": "HR", "singleHeartRate": "HR", "spo2": "SPO2", "hrv": "HRV", "temperature": "SKIN_TEMP"}
ALIVE_S = 90  # 桥接 App 一轮心率 40 秒 + 血氧 40 秒 + HRV，读数稀疏的段落 20 秒会误报“没在运行”
_SAFE = re.compile(r"[^0-9A-Za-z_.:-]")


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) < 1e12 else None


def _fmt(kind: str, v: float) -> str:
    return str(int(round(v))) if kind in ("HR", "SPO2", "STEPS", "BATTERY") else f"{v:.2f}".rstrip("0").rstrip(".")


class BandTrial:
    def __init__(self, root: Path, saver=None):
        """saver(items, batch_id) -> {"CREATED": n, ...}：星炬正式保存（server 提供，持全局写锁）；None 时只记原始记录。"""
        self.path = Path(root) / "startorch" / "band_trial.jsonl"
        self.hist_dir = Path(root) / "startorch" / "band_history"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.saver = saver
        self.rows = []
        if self.path.exists():
            for line in self.path.read_text("utf-8").splitlines():
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    continue
        self.seen, self.seen_ts = set(), set()
        self.hist_counts = {}
        if self.hist_dir.exists():
            for f in self.hist_dir.glob("*.jsonl"):
                n = 0
                for line in f.read_text("utf-8").splitlines():
                    try:
                        r = json.loads(line)
                        self.seen.add(r["id"])
                        if r.get("ts") is not None:
                            self.seen_ts.add(r["id"])
                        n += 1
                    except (ValueError, KeyError):
                        continue
                self.hist_counts[f.stem] = n
        self.status = {"connection": None, "device": None, "wear": None, "note": None, "at": None}
        self.sync_req = None      # 页面点“立即同步”的时间；桥接 App 每几秒来问一次
        self.history = {"at": None, "kinds": {}, "saved": {}, "error": None}
        self.bucket = {}          # 实时读数：每项当前这一分钟已存的
        self.pending = []
        self.saved = {"CREATED": 0, "REVISED": 0, "UNCHANGED": 0}
        self._cu_running = self._cu_again = False
        if self.saver is not None and self.hist_dir.exists():
            self.catch_up_later()  # 上次没存完的历史接着存

    # ---- 写
    def _append(self, row: dict):
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.rows.append(row)

    def _item(self, kind: str, value: float, at: float, ref: str):
        from startorch_outbox import ObservationInput  # noqa: PLC0415 — 只有正式保存时才要
        temporal = {"role": "INSTANT", "observed_at": _iso(at)}
        key = f"SOMALOOP|{CODES[kind]}|{temporal['observed_at']}"
        return ObservationInput(key, CODES[kind], _fmt(kind, value), None, KINDS[kind][1], temporal,
                                "DEVICE_SOMALOOP", ref[:200], "DEVICE_CONSUMER")

    def _save(self, items: list, batch_id: str) -> dict:
        if not items or self.saver is None:
            return {}
        got = self.saver(items, batch_id)
        for k, n in got.items():
            self.saved[k] = self.saved.get(k, 0) + n
        return got

    def _flush(self):
        items, self.pending = self.pending, []
        try:
            self._save(items, "SOMALOOP-LIVE")
        except Exception as exc:  # noqa: BLE001 — 原始记录已在；正式保存失败如实记下
            self.status["note"] = "正式保存没成功：" + type(exc).__name__

    def push(self, body: dict) -> dict:
        now = time.time()
        with self.lock:
            dev = str(body.get("device") or "")[-6:].upper() or None
            if body.get("type") == "status":
                for k in ("connection", "wear", "note"):
                    if k in body:
                        self.status[k] = str(body[k])[:60] if body[k] is not None else None
                if dev:
                    self.status["device"] = dev
                self.status["at"] = now
                return {"ok": True}
            kind = body.get("kind")
            if kind not in KINDS:
                raise ValueError("kind")
            v = _num(body.get("value"))
            at = _num(body.get("at")) or now
            row = {"at": at, "kind": kind, "value": v, "unit": KINDS[kind][1],
                   "quality": str(body.get("quality") or "")[:30], "device": dev, "label": LABEL}
            self._append(row)
            self.status["at"] = now
            if dev:
                self.status["device"] = dev
            if v is not None and kind in CODES:
                minute = int(at // 60)
                if self._stale_pending(minute):
                    self._flush()
                if self.bucket.get(kind) != minute:
                    self.bucket[kind] = minute
                    self.pending.append(self._item(kind, v, at, f"SOMALOOP:{dev or '-'}:live:{kind}:{int(at)}"))
                if len(self.pending) >= len(CODES):
                    self._flush()
            return {"ok": True}

    def _stale_pending(self, minute: int) -> bool:
        return any(int(datetime.fromisoformat(i.temporal["observed_at"]).timestamp() // 60) < minute for i in self.pending)

    def push_history(self, body: dict) -> dict:
        """桥接 App 把腕带里存的历史按批送来：{kind, device, samples:[{id, field, value, unit, ts, quality}], done?}。
        原始样本按编号去重后只追加；有代码、单位对得上、有时间的，走星炬正式保存。"""
        hk = _SAFE.sub("", str(body.get("kind") or ""))[:30]
        if not hk:
            raise ValueError("kind")
        dev = str(body.get("device") or "")[-6:].upper() or None
        samples = body.get("samples") or []
        if not isinstance(samples, list):
            raise ValueError("samples")
        with self.lock:
            fresh = []
            for s in samples[:5000]:
                if not isinstance(s, dict):
                    continue
                sid = _SAFE.sub("", str(s.get("id") or ""))[:120]
                v, ts = _num(s.get("value")), _num(s.get("ts"))
                # 同一样本再来一次：只有这次带上了时间（以前没有）才追加一行，旧行保留
                if not sid or (sid in self.seen and (ts is None or sid in self.seen_ts)):
                    continue
                unit = str(s.get("unit") or "")[:20]
                rec = {"id": sid, "kind": hk, "field": str(s.get("field") or "")[:40], "value": v, "unit": unit,
                       "ts": ts, "quality": str(s.get("quality") or "")[:30], "device": dev, "label": LABEL,
                       "received_at": time.time(),
                       "time_meaning": str(s.get("time_meaning") or "")[:20], "time_evidence": str(s.get("time_evidence") or "")[:120]}
                fresh.append(rec)
                self.seen.add(sid)
                if ts is not None:
                    self.seen_ts.add(sid)
            if fresh:
                self.hist_dir.mkdir(parents=True, exist_ok=True)
                with (self.hist_dir / f"{hk}.jsonl").open("a", encoding="utf-8") as f:
                    for rec in fresh:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                self.hist_counts[hk] = self.hist_counts.get(hk, 0) + len(fresh)
            k = self.history["kinds"].setdefault(hk, {"received": 0, "new": 0})
            k["received"] += len(samples)
            k["new"] += len(fresh)
            if body.get("note"):
                k["note"] = str(body["note"])[:80]
            self.history["at"] = time.time()
            self.status["at"] = time.time()
        self.catch_up_later()
        return {"ok": True, "new": len(fresh)}

    # ---- 历史 → 星炬正式保存：按原始文件逐行补，做到哪一行记在 band_history/formal.json，进程重启后接着做（同一读数再存是“未变”）
    def catch_up_later(self):
        with self.lock:
            if self._cu_running:
                self._cu_again = True
                return
            self._cu_running = True
        threading.Thread(target=self._catch_up_loop, daemon=True).start()

    def _catch_up_loop(self):
        while True:
            try:
                self.catch_up()
            except Exception as exc:  # noqa: BLE001 — 原始记录还在，下次再补
                self.history["error"] = type(exc).__name__
            with self.lock:
                if not self._cu_again:
                    self._cu_running = False
                    return
                self._cu_again = False

    def catch_up(self) -> dict:
        if self.saver is None or not self.hist_dir.exists():
            return {}
        mark = self.hist_dir / "formal.json"
        done = json.loads(mark.read_text("utf-8")) if mark.exists() else {}
        total = {"saved": 0, "no_time": 0, "unit": 0, "no_code": 0}
        for f in sorted(self.hist_dir.glob("*.jsonl")):
            hk = f.stem
            lines = f.read_text("utf-8").splitlines()
            start = done.get(hk, 0)
            kind = HISTORY_KIND.get(hk)
            while start < len(lines):
                chunk, items = lines[start:start + 2000], []
                for line in chunk:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if kind is None:
                        total["no_code"] += 1
                    elif r.get("value") is None or r.get("ts") is None:
                        total["no_time"] += 1
                    elif UNITS.get(r.get("unit") or "") != KINDS[kind][1]:
                        total["unit"] += 1
                    else:
                        items.append(self._item(kind, r["value"], r["ts"], f"SOMALOOP:{r.get('device') or '-'}:history:{hk}:{r['id']}"))
                got = self._save(items, "SOMALOOP-HISTORY")
                total["saved"] += got.get("CREATED", 0)
                start += len(chunk)
                done[hk] = start
                mark.write_text(json.dumps(done), "utf-8")
                k = self.history["kinds"].setdefault(hk, {"received": 0, "new": 0})
                k["saved"] = k.get("saved", 0) + got.get("CREATED", 0)
        self.history["formal"] = total
        return total

    def request_sync(self) -> dict:
        with self.lock:
            self.sync_req = time.time()
            return {"ok": True, "requested_at": self.sync_req}

    def cmd(self) -> dict:
        return {"sync": self.sync_req}

    def tail_snapshot(self) -> dict:
        """Pure display copy: never flush, save, sync, or initialise a store."""
        with self.lock:
            latest = {}
            for row in self.rows:
                kind = row.get("kind")
                if kind in TAIL and row.get("value") is not None and row["at"] >= latest.get(kind, {}).get("at", float("-inf")):
                    latest[kind] = {k: row[k] for k in ("value", "unit", "at")}
            status = {"connection": self.status.get("connection"),
                      "alive": bool(self.status.get("at") and time.time() - self.status["at"] < ALIVE_S)}
        return {"status": status, "tiles": [{"kind": k, "latest": latest.get(k)} for k in TAIL]}

    # ---- 读
    def view(self) -> dict:
        now = time.time()
        with self.lock:
            if self._stale_pending(int(now // 60)):
                self._flush()
        mine = [r for r in self.rows if r.get("kind") in KINDS]
        latest = {}
        for r in mine:
            if r["value"] is not None and r["at"] >= latest.get(r["kind"], {}).get("at", float("-inf")):
                latest[r["kind"]] = {"value": r["value"], "unit": r["unit"], "at": r["at"], "zh": KINDS[r["kind"]][0]}
        alive = bool(self.status["at"] and now - self.status["at"] < ALIVE_S)
        tiles = [{"kind": k, "zh": KINDS[k][0], "unit": KINDS[k][1], "code": CODES[k], "latest": latest.get(k)} for k in TAIL]
        return {"label": LABEL, "mode": "continuous_personal", "latest": latest, "tiles": tiles,
                "status": dict(self.status, alive=alive), "count": len(mine),
                "total": sum(1 for r in self.rows if r.get("kind") in KINDS),
                "history": dict(self.history, stored=dict(self.hist_counts)), "sync_requested_at": self.sync_req,
                "saved": dict(self.saved)}
