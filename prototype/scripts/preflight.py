"""Read-only readiness report: no application imports or socket connections."""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rwe.isolation import validate_config,port_available
from rwe.dependencies import verify_wheel_lock,verify_binary_lock
from rwe.build_lock import verify_code_lock
from rwe.local_environment import load_java
def check(config_path):
    doc=validate_config(json.loads(config_path.read_text(encoding="utf-8")),ROOT)
    receipt=ROOT/"artifacts"/"source-receipt.json"
    source_ok=False
    if receipt.exists():
        files=json.loads(receipt.read_text(encoding="utf-8"))["verified"]
        source_ok=len(files)==114 and all(hashlib.sha256((ROOT/"vendor"/"ptds"/r["path"]).read_bytes()).hexdigest()==r["sha256"] for r in files)
    integrity={}
    for name,check_fn in [("wheel_integrity",verify_wheel_lock),("binary_integrity",verify_binary_lock)]:
        try:integrity[name]={"verified":check_fn(ROOT),"ok":True}
        except Exception as e:integrity[name]={"ok":False,"reason":str(e)}
    try:load_java(ROOT);integrity['java_selection']={'ok':True}
    except Exception as e:integrity['java_selection']={'ok':False,'reason':str(e)}
    checks={"source_verified":source_ok,"private_python":(ROOT/".venv"/"Scripts"/"python.exe").exists(),
            "python_lock":(ROOT/"python-wheels.lock.json").exists(),
            "keycloak":(ROOT/".tools"/"keycloak-26.8.1"/"bin"/"kc.bat").exists(),
            "opa":(ROOT/".tools"/"opa.exe").exists(),
            "java":integrity['java_selection']['ok'],
            "disk_headroom":shutil.disk_usage(ROOT).free>5*1024**3,
            **{name:entry["ok"] for name,entry in integrity.items()}}
    try:verify_code_lock(ROOT);checks['build_integrity']=True
    except Exception:checks['build_integrity']=False
    ports={str(p):port_available(p) for p in doc["ports"].values()}
    return {"status":"PASS" if all(checks.values()) and all(ports.values()) else "BLOCKED",
            "checks":checks,"integrity":integrity,"ports_available":ports,"synthetic_only":True,"runtime_acceptance":False}
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--config",type=Path,required=True);args=ap.parse_args()
    try:result=check(args.config)
    except Exception as e:result={"status":"BLOCKED","error":type(e).__name__,"reason":str(e)}
    print(json.dumps(result,indent=2));sys.exit(0 if result["status"]=="PASS" else 1)

