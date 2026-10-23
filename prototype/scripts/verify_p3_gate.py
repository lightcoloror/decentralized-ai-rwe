"""Join actual two-process runs and explicitly labeled deterministic fault tests."""
import json,subprocess,sys,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.ptds_node import now
from rwe.dependencies import sha256,project_code_digest

def main():
    paths=[ROOT/"artifacts"/f"p3-{s}-receipt.json" for s in ["before","after"]]
    runs=[json.loads(p.read_text(encoding="utf-8")) for p in paths]
    xml=ROOT/"artifacts"/"p3-component-tests.xml"
    completed=subprocess.run([sys.executable,"-I","-B","-m","pytest",*['tests/test_'+x+'.py' for x in ["algorithm","executor","release","tasks","p3_faults"]],
        "-q","-p","no:cacheprovider","--junitxml",str(xml)],cwd=ROOT,capture_output=True,text=True,encoding="utf-8")
    (ROOT/"artifacts"/"p3-component-tests.log").write_text(completed.stdout+completed.stderr,encoding="utf-8")
    passed=(completed.returncode==0 and all(r["core_flow"]=="PASS" and all(c["status"]=="PASS" for c in r["checks"]) and
        all(s=="STOPPED" for s in r["stop"].values()) for r in runs) and
        runs[0]["isolated_audience_subject"]!=runs[1]["isolated_audience_subject"] and runs[0]["run_id"]!=runs[1]["run_id"])
    receipt={"P3":"PASS" if passed else "FAIL","generated_at":now(),"code_digest":project_code_digest(ROOT),
        "actual_flow_receipts":[{"path":p.name,"sha256":sha256(p),"runtime":r["run_id"],"code_digest":r["code_digest"]} for p,r in zip(paths,runs)],
        "fault_test_mode":"deterministic component tests with injected clocks, resource/permission outage doubles and real native storage; not all are live fault injection",
        "component_tests":str(xml.relative_to(ROOT)),"component_exit_code":completed.returncode,"G2":"NOT_RUN","P4":"NOT_RUN","P5":"NOT_RUN"}
    (ROOT/"artifacts"/"p3-receipt.json").write_text(json.dumps(receipt,indent=2),encoding="utf-8")
    print(json.dumps(receipt,indent=2));return 0 if passed else 1
if __name__=="__main__":sys.exit(main())
