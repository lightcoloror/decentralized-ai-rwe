"""G1 acceptance using real HTTP processes and native PTDS, never a fake store."""
import io
import json
import sys
import unittest
import uuid
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import httpx
from rwe.bootstrap import start_stack,stop_stack
from rwe.dependencies import project_code_digest
from rwe.fixtures import get_fixture
from rwe.native import verify_source
from rwe.ptds_node import now

def main():
    stream=io.StringIO();suite=unittest.TestSuite()
    for name in ["test_ptds_node.py","test_gateway.py"]:
        suite.addTests(unittest.defaultTestLoader.discover(str(ROOT/"tests"),pattern=name))
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    run_id="SYN-G1-"+uuid.uuid4().hex[:12];runtime=ROOT/".runtime"/run_id
    runtime.mkdir(parents=True)
    config=json.loads((ROOT/"config.synthetic.json").read_text(encoding="utf-8"))
    config.update(run_id=run_id,runtime_root=str(runtime));path=runtime/"config.json"
    path.write_text(json.dumps(config,indent=2),encoding="utf-8")
    receipt={"stage":"P1","G1":"NOT_RUN","generated_at":now(),"code_digest":project_code_digest(ROOT),
             "run_id":run_id,"synthetic_only":True,"ptds_commit":verify_source(),"tests_run":result.testsRun,
             "unit_status":"PASS" if result.wasSuccessful() else "FAIL","unit_output":stream.getvalue(),
             "research_authorization":"NOT_IMPLEMENTED_P1_LAB_ONLY","checks":[]}
    tokens={};client=httpx.Client(trust_env=False,timeout=15)
    def call(person,action,**data):
        role="odd" if person%2 else "even"
        response=client.post(f"http://127.0.0.1:{config['ports'][role]}/lab/v1/node/{action}",
                             json={"person":person,**data},headers={"X-RWE-Service":tokens[role]})
        response.raise_for_status();return response.json()
    def check(name,condition):
        receipt["checks"].append({"id":name,"status":"PASS" if condition else "FAIL"})
        if not condition:raise AssertionError(name)
    try:
        if not result.wasSuccessful():raise AssertionError("UNIT_TEST_FAILED")
        start_stack(path,"P1")
        tokens=json.loads((runtime/"lab-service-secrets.json").read_text())
        check("fresh_nodes_empty",all(call(i,"status")["native_count"]==0 for i in range(1,25)))
        for i in range(1,25):
            fixture=get_fixture(i)
            check(f"native_import_{i:02}",call(i,"import",fixture_id=fixture["id"],sha256=fixture["sha256"],nature="SYNTHETIC")["native_count"]==6)
        cutoff=now();before={}
        for i in range(1,25):
            view=call(i,"view",as_of=cutoff,mode="AS_KNOWN")
            # Independent formula, not an expected array copied from importer.
            check(f"native_values_{i:02}",view["status"]=="READY" and
                  [Decimal(r["value"]) for r in view["rows"]]==[Decimal(10*i+t) for t in range(1,7)])
            check(f"availability_provenance_{i:02}",all(r["available_at"]<=cutoff and r["source_ref"].startswith("TABLE:") for r in view["rows"]))
            before[i]=view["digest"]
        check("144_native_observations",sum(call(i,"status")["native_count"] for i in range(1,25))==144)
        old_tokens=dict(tokens)
        first_stop=stop_stack(path)
        check("first_actual_stop",all(first_stop[n]=="STOPPED" for n in ["app","odd","even"]))
        start_stack(path,"P1");tokens=json.loads((runtime/"lab-service-secrets.json").read_text())
        check("old_boot_credentials_rejected",client.post(f"http://127.0.0.1:{config['ports']['odd']}/lab/v1/node/status",json={"person":1},
              headers={"X-RWE-Service":old_tokens["odd"]}).status_code==401)
        for i in range(1,25):
            fixture=get_fixture(i)
            check(f"restart_and_retry_{i:02}",call(i,"import",fixture_id=fixture["id"],sha256=fixture["sha256"],nature="SYNTHETIC")["native_count"]==6 and
                  call(i,"view",as_of=cutoff,mode="AS_KNOWN")["digest"]==before[i])
        receipt.update(G1="PASS",as_known_cutoff=cutoff,node_count=24,native_observation_count=144,
                       actual_domain_processes=2,actual_service_restart=True,view_digests=before)
    except Exception as error:
        receipt.update(G1="FAIL",error_type=type(error).__name__) # No body, SQL or raw data in errors.
    finally:
        client.close();receipt["stop"]=stop_stack(path)
        if any(v=="UNKNOWN_STOP" for v in receipt["stop"].values()):receipt["G1"]="FAIL"
        receipt["completed_at"]=now()
        for target in [runtime/"p1-receipt.json",ROOT/"artifacts"/"p1-receipt.json"]:
            target.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:receipt[k] for k in ["G1","run_id","tests_run","stop"]},indent=2))
    return 0 if receipt["G1"]=="PASS" else 1
if __name__=="__main__":sys.exit(main())
