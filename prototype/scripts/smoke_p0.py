"""Temporary loopback component smoke test; always stop explicitly owned services.

No realm users, research grants, PTDS observations or clinical data are created.
The mutable Keycloak image is copied to this run's project-local directory.
"""
import argparse
import json
import shutil
import sys
import time
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.bootstrap import start_stack,stop_stack
from rwe.dependencies import sha256,project_code_digest
from rwe.isolation import validate_config,safe_path,ConfigError,canonical_listener
from rwe.lifecycle import launch

def wait_json(url,expect,seconds=90):
    import httpx
    deadline=time.monotonic()+seconds
    with httpx.Client(timeout=2,trust_env=False) as client:
        while time.monotonic()<deadline:
            try:
                response=client.get(url)
                if response.status_code==200 and expect(response.json()):return
            except (httpx.HTTPError,ValueError):pass
            time.sleep(.25)
    raise RuntimeError("COMPONENT_READINESS_TIMEOUT")

def main(config_path):
    doc=validate_config(json.loads(config_path.read_text(encoding="utf-8")),ROOT)
    runtime=safe_path(doc["runtime_root"],ROOT/".runtime")
    report={"generated_at":datetime.now(timezone.utc).isoformat(),"status":"FAIL",
            "scope":"P0 temporary process and component compatibility only","real_data_used":False,
            "research_flow_tested":False,"synthetic_only":True,"application_services_started":None}
    report["code_digest"]=project_code_digest(ROOT)
    report["config_digest"]=sha256(config_path)
    started=False
    try:
        report["stack"]=start_stack(config_path);started=True
        report["dependency_receipt_digest"]=sha256(ROOT/"artifacts"/"dependency-receipt.json")
        report["application_services_started"]=True
        print("P0: app/odd/even readiness bound to owned PIDs",flush=True)
        source=ROOT/".tools"/"keycloak-26.8.1"
        image=safe_path(runtime/"identity-image",runtime)
        marker=runtime/"identity-image.digest"
        digest=sha256(ROOT/"artifacts"/"binary-lock.json")
        if image.exists():
            if not marker.is_file() or marker.read_text()!=digest:raise RuntimeError("RUNTIME_IMAGE_NOT_OWNED")
        else:
            shutil.copytree(source,image)
            marker.write_text(digest,encoding="ascii")
        opa=launch("opa",[str(ROOT/".tools"/"opa.exe"),"run","--server","--addr",f"127.0.0.1:{doc['ports']['policy']}",
                          "--skip-version-check","--log-level","error","--history",str(runtime/"tmp"/"opa-history")],runtime)
        wait_json(f"http://127.0.0.1:{doc['ports']['policy']}/health",lambda value:isinstance(value,dict),15)
        print("P0: OPA local HTTP ready; version check disabled",flush=True)
        issuer=f"http://127.0.0.1:{doc['ports']['identity']}/realms/master"
        keycloak=launch("keycloak",[str(image/"bin"/"kc.bat"),"start-dev",
                            "--http-host=127.0.0.1",f"--http-port={doc['ports']['identity']}",
                            "--http-management-host=127.0.0.1",f"--http-management-port={doc['ports']['identity']}",
                            "--health-enabled=false","--metrics-enabled=false","--cache=local"],runtime)
        print("P0: waiting for Keycloak/JDK loopback startup",flush=True)
        wait_json(issuer+"/.well-known/openid-configuration",lambda value:value.get("issuer")==issuer)
        import psutil
        listeners=[]
        for name in ["app","odd","even","opa","keycloak"]:
            rec=json.loads((runtime/"processes"/(name+".json")).read_text())
            proc=psutil.Process(rec["pid"])
            if abs(proc.create_time()-rec["created"])>.01:raise RuntimeError("PROCESS_ID_CHANGED")
            for child in [proc,*proc.children(recursive=True)]:
                for conn in child.net_connections(kind="inet"):
                    if conn.status==psutil.CONN_LISTEN:
                        report["observed_listeners"]=listeners
                        listener={"role":name,"host":conn.laddr.ip,"port":conn.laddr.port}
                        listeners.append(listener)
                        port_key={"keycloak":"identity","opa":"policy"}.get(name,name)
                        listener["canonical_host"]=canonical_listener(conn.laddr.ip,conn.laddr.port,doc["ports"][port_key])
        if len(listeners)!=5:raise RuntimeError("EXPECTED_FIVE_LISTENERS")
        report["listeners"]=listeners
        report["keycloak_discovery"]={"issuer":issuer,"checked":True,"login_flow_tested":False}
        report["status"]="PASS"
    except Exception as e:
        report["error_type"]=type(e).__name__;report["reason"]=str(e)
        if not started and isinstance(e,ConfigError) and str(e) in {
                "P0_DEPENDENCIES_NOT_READY","COMPONENT_PROBES_NOT_RUN","COMPONENT_PROBES_NOT_PASSED","COMPONENT_PROBES_STALE"}:
            report["status"]="BLOCKED";report["application_services_started"]=False
    finally:
        if started:
            try:
                report["stop"]=stop_stack(config_path)
                if any(state not in {"STOPPED","NOT_STARTED"} for state in report["stop"].values()):report["status"]="FAIL"
            except Exception as e:
                report["status"]="FAIL";report["stop_error"]=str(e)
        report["completed_at"]=datetime.now(timezone.utc).isoformat()
        (ROOT/"artifacts"/"p0-service-receipt.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["status"]=="PASS" else 1
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--config",type=Path,required=True);args=ap.parse_args()
    sys.exit(main(args.config))
