"""Explicit P0 component probes. No application listener or user-data access.

This executes pinned binaries after verifying hashes. It is not the read-only preflight.
"""
import json
import subprocess
import os
import sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.dependencies import verify_wheel_lock,verify_binary_lock,sha256
from rwe.lifecycle import child_environment,KEYCLOAK_PID_OPTION
from rwe.native import verify_source

def probe(command,env):
    result=subprocess.run(command,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                          capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=45,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode:raise RuntimeError("COMPONENT_PROBE_FAILED:"+Path(command[0]).name+":"+result.stderr[-1500:])
    return result.stdout.strip()

def main():
    out=ROOT/"artifacts"/"dependency-receipt.json"
    report={"generated_at":datetime.now(timezone.utc).isoformat(),"scope":"P0 component execution, not identity workflow",
            "status":"BLOCKED","application_services_started":False}
    try:
        report["ptds_commit"]=verify_source()
        report["wheel_files"]=verify_wheel_lock(ROOT)
        report["binary_files"]=verify_binary_lock(ROOT)
        env=child_environment(ROOT/".runtime"/"SYN-component-probe")
        py=ROOT/".venv"/"Scripts"/"python.exe"
        code=("import importlib.metadata as m,json,sys; "
              "print(json.dumps({'prefix':sys.prefix,'python':sys.version.split()[0],"
              "'packages':{x:m.version(x) for x in ['fastapi','uvicorn','pydantic','httpx','Authlib','pytest','playwright','tzdata','psutil']}}))")
        python=json.loads(probe([str(py),"-I","-B","-c",code],env))
        if Path(python["prefix"]).resolve()!=py.parents[1].resolve():raise RuntimeError("NOT_PRIVATE_PYTHON")
        if not python["python"].startswith("3.13."):raise RuntimeError("PYTHON_VERSION_MISMATCH")
        requirements=[line.strip().split("==") for line in (ROOT/"requirements.txt").read_text().splitlines() if line.strip() and not line.startswith("#")]
        for name,version in requirements:
            if python["packages"][name]!=version:raise RuntimeError("PACKAGE_VERSION_MISMATCH:"+name)
        probe([str(py),"-I","-B","-m","pip","check"],env)
        report["python"]=python
        opa=ROOT/".tools"/"opa.exe"
        version=probe([str(opa),"version"],env)
        if "Version: 1.21.3" not in version:raise RuntimeError("OPA_VERSION_MISMATCH")
        result=json.loads(probe([str(opa),"eval","--format=json","true"],env))
        if result["result"][0]["expressions"][0]["value"] is not True:raise RuntimeError("OPA_EVALUATION_FAILED")
        report["opa"]={"version":version,"actual_eval":True}
        java=probe([str(Path(env["JAVA_HOME"])/"bin"/"java.exe"),"--version"],env)
        if "21.0.8" not in java:raise RuntimeError("EXPECTED_EXISTING_JDK_CHANGED")
        report["java"]={"version":java,"executable_sha256":sha256(Path(env["JAVA_HOME"])/"bin"/"java.exe")}
        report['java_selection_sha256']=sha256(ROOT/'.tools/java-runtime.json')
        lib=ROOT/".tools"/"keycloak-26.8.1"/"lib"/"lib"
        classpath=os.pathsep.join(str(lib/part/"*") for part in ["main","boot"])
        pid_probe=probe([str(Path(env["JAVA_HOME"])/"bin"/"java.exe"),KEYCLOAK_PID_OPTION,
                         "--class-path",classpath,str(ROOT/"tests"/"fixtures"/"NarayanaPidProbe.java")],env)
        report["narayana_pid_probe"]={"result":pid_probe,"jvm_option":KEYCLOAK_PID_OPTION}
        kc=ROOT/".tools"/"keycloak-26.8.1"/"bin"/"kc.bat"
        version=probe([str(kc),"--version"],env)
        if "26.8.1" not in version:raise RuntimeError("KEYCLOAK_VERSION_MISMATCH")
        report["keycloak"]={"version":version,"java_home":env["JAVA_HOME"],"oidc_flow_tested":False}
        report["locks"]={p.name:sha256(p) for p in [ROOT/"ptds-source.lock.json",ROOT/"python-wheels.lock.json",ROOT/"artifacts"/"binary-lock.json"]}
        report["status"]="PASS"
    except Exception as e:
        report["error_type"]=type(e).__name__;report["reason"]=str(e)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["status"]=="PASS" else 1
if __name__=="__main__":sys.exit(main())
