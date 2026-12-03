"""Test runner only: gate an actual executor at its existing AFTER_VIEWS hook.

No public endpoint, injected result, policy bypass, or production launch change.
The controller supplies one task id inside this fresh synthetic runtime. The
gate always times out; the runner also releases it in a finally block.
"""
import json
import os
import runpy
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rwe.node_api import NodeAPI

original_init = NodeAPI.__init__


def gated_init(self, runtime, role, *args, **kwargs):
    original_init(self, runtime, role, *args, **kwargs)
    if role != "odd" or self.executor is None:
        return

    def hook(stage):
        control = runtime / "fault-control.json"
        if stage != "AFTER_VIEWS" or not control.exists():
            return
        spec = json.loads(control.read_text(encoding="utf-8"))
        if set(spec) != {"task_id", "domain", "stage"} or spec["domain"] != role or spec["stage"] != stage:
            raise RuntimeError("TEST_GATE_SPEC_INVALID")
        record = self.executor.ledger.get("EXEC-" + spec["task_id"])
        if not record or record.get("state") != "RUNNING" or record.get("pid") != os.getpid():
            raise RuntimeError("TEST_GATE_EXECUTION_MISMATCH")
        marker = runtime / "fault-entered.json"
        temp = runtime / "fault-entered.tmp"
        temp.write_text(json.dumps({"task_id": spec["task_id"], "stage": stage, "pid": os.getpid(), "at": time.time()}), encoding="utf-8")
        temp.replace(marker)
        deadline = time.monotonic() + 20
        while not (runtime / "fault-release").exists():
            if time.monotonic() >= deadline:
                raise RuntimeError("TEST_GATE_TIMEOUT")
            time.sleep(.05)

    self.executor.hook = hook


if __name__ == "__main__":
    NodeAPI.__init__ = gated_init
    runpy.run_path(str(ROOT / "scripts" / "serve.py"), run_name="__main__")
