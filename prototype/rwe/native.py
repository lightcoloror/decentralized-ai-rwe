"""Load only the pinned PTDS core. Never import server.py or optional devices."""
import functools
import hashlib
import importlib
import json
import sys
from pathlib import Path
from .isolation import ConfigError
ROOT=Path(__file__).resolve().parents[1]
CAPABILITIES=frozenset(("csv","provenance","research"))
CORE_MODULES=("h1_common","sqlite_util","startorch_table","startorch_outbox","startrack_import",
              "startrack_server","input_guard","obs_time")
def require_capability(name):
    if name not in CAPABILITIES:raise ConfigError("CAPABILITY_DISABLED")
def verify_source():
    lock=json.loads((ROOT/"ptds-source.lock.json").read_text(encoding="utf-8"))
    if lock.get("commit")!="822f94a70b3a406b6754d63cd6c7a132d9a44e10" or len(lock.get("entries",[]))!=114:
        raise ConfigError("PINNED_SOURCE_MANIFEST_INVALID")
    for entry in lock["entries"]:
        path=ROOT/"vendor"/"ptds"/entry["path"].removeprefix("solutions/ptds/")
        data=path.read_bytes()
        if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=entry["sha"]:
            raise ConfigError("PINNED_SOURCE_CHANGED")
    return lock["commit"]
@functools.lru_cache(maxsize=1)
def load_core():
    verify_source()
    app=ROOT/"vendor"/"ptds"/"app"
    sys.path[:0]=[str(app/"core"),str(app)]
    modules={name:importlib.import_module(name) for name in CORE_MODULES}
    for name,module in modules.items():
        if not Path(module.__file__).resolve().is_relative_to(app.resolve()):
            raise ConfigError("NATIVE_MODULE_SHADOWED")
    return modules

