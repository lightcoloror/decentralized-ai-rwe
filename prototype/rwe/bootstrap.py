"""Explicit isolated P0 process skeleton. No data is seeded by startup."""
import importlib.util
import json
import secrets
import time
from pathlib import Path
from .dependencies import sha256
from .isolation import ConfigError,validate_config,safe_path
from .lifecycle import launch,stop,is_owned_process
ROOT=Path(__file__).resolve().parents[1]

def readiness(config_path):
    spec=importlib.util.spec_from_file_location("rwe_preflight",ROOT/"scripts"/"preflight.py")
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.check(config_path)

def start_stack(config_path,stage="P0"):
    if stage not in {"P0","P1","P2","P3","P4"}:raise ConfigError("UNACCEPTED_STAGE")
    config_path=Path(config_path)
    doc=validate_config(json.loads(config_path.read_text(encoding="utf-8")),ROOT)
    if stage in {"P3","P4"}:
        from .build_lock import verify_build
        verify_build(ROOT)
    if readiness(config_path)["status"]!="PASS":raise ConfigError("P0_DEPENDENCIES_NOT_READY")
    receipt=ROOT/"artifacts"/"dependency-receipt.json"
    if not receipt.is_file():raise ConfigError("COMPONENT_PROBES_NOT_RUN")
    proof=json.loads(receipt.read_text(encoding="utf-8"))
    if proof.get("status")!="PASS":raise ConfigError("COMPONENT_PROBES_NOT_PASSED")
    if proof.get('java_selection_sha256')!=sha256(ROOT/'.tools/java-runtime.json'):
        raise ConfigError('JAVA_COMPONENT_PROBE_STALE')
    for path in [ROOT/"ptds-source.lock.json",ROOT/"python-wheels.lock.json",ROOT/"artifacts"/"binary-lock.json"]:
        if proof.get("locks",{}).get(path.name)!=sha256(path):raise ConfigError("COMPONENT_PROBES_STALE")
    runtime=safe_path(doc["runtime_root"],ROOT/".runtime");runtime.mkdir(parents=True,exist_ok=True)
    normalized=runtime/"launch-config.json"
    normalized.write_text(json.dumps(doc,indent=2),encoding="utf-8")
    py=ROOT/".venv"/"Scripts"/"python.exe"
    tokens={}
    if stage in {"P1","P2","P3","P4"}:
        # Fresh per-boot lab credentials; host account is explicitly trusted.
        # Not user identities, not research permissions, not written to logs.
        tokens={name:secrets.token_urlsafe(48) for name in ["odd","even"]}
        (runtime/"lab-service-secrets.json").write_text(json.dumps(tokens),encoding="utf-8")
    launched=[]
    try:
        import httpx
        if stage in {"P2","P3","P4"}:
            from .components import start_components
            start_components(doc);launched.extend(["opa","keycloak"])
        for name in ["app","odd","even"]:
            nonce=secrets.token_urlsafe(32)
            env={"RWE_BOOT_TOKEN":nonce}
            if name in tokens:env["RWE_LAB_TOKEN"]=tokens[name]
            rec=launch(name,[str(py),"-I","-B",str(ROOT/"scripts"/"serve.py"),"--config",str(normalized),"--role",name,"--stage",stage],
                       runtime,env)
            launched.append(name)
            deadline=time.monotonic()+15
            with httpx.Client(trust_env=False,timeout=1) as client:
                while True:
                    payload=None
                    try:
                        response=client.get(f"http://127.0.0.1:{doc['ports'][name]}/health",headers={"X-RWE-Boot":nonce})
                        if response.status_code==200:payload=response.json()
                    except (httpx.HTTPError,ValueError):pass
                    if isinstance(payload,dict):
                        expected={"stage":stage,"run_id":doc["run_id"],"role":name,"pid":payload.get("pid"),"synthetic_only":True}
                        if payload==expected and is_owned_process(rec,payload["pid"]):
                            rec["service_pid"]=payload["pid"]
                            (runtime/"processes"/(name+".json")).write_text(json.dumps(rec,indent=2),encoding="utf-8")
                            break
                    if time.monotonic()>=deadline:raise ConfigError("OWNED_PROCESS_START_FAILED:"+name)
                    time.sleep(.15)
        return {"status":"STARTED","stage":stage,"roles":launched,"run_id":doc["run_id"],"data_seeded":False}
    except BaseException:
        for name in reversed(launched):stop(name,runtime)
        raise

def stop_stack(config_path):
    doc=validate_config(json.loads(Path(config_path).read_text(encoding="utf-8")),ROOT)
    return {name:stop(name,Path(doc["runtime_root"])) for name in ["even","odd","app","opa","keycloak"]}
