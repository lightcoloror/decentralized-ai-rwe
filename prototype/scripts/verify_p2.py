"""P2 real identity + OPA + node authority integration; not G2 computation/UI."""
import io
import json
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from browser_support import BrowserLab
from rwe.bootstrap import start_stack,stop_stack
from rwe.dependencies import project_code_digest
from rwe.fixtures import get_fixture
from rwe.lifecycle import stop
from rwe.ptds_node import now

def main():
    stream=io.StringIO();suite=unittest.TestSuite()
    for name in ["identity","grants","node_api","studies"]:
        suite.addTests(unittest.defaultTestLoader.discover(str(ROOT/"tests"),pattern="test_"+name+".py"))
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    opa=subprocess.run([str(ROOT/".tools"/"opa.exe"),"test",str(ROOT/"policies")],capture_output=True,text=True,encoding="utf-8",timeout=15)
    runtime=ROOT/".runtime"/("SYN-P2-"+uuid.uuid4().hex[:10]);runtime.mkdir(parents=True)
    doc=json.loads((ROOT/"config.synthetic.json").read_text(encoding="utf-8"));doc.update(run_id=runtime.name,runtime_root=str(runtime))
    config=runtime/"config.json";config.write_text(json.dumps(doc,indent=2),encoding="utf-8")
    receipt={"P2":"FAIL","generated_at":now(),"run_id":runtime.name,"code_digest":project_code_digest(ROOT),
             "unit_tests_run":result.testsRun,"unit_output":stream.getvalue(),"opa_tests":opa.stdout.strip(),
             "checks":[],"G2":"NOT_RUN","real_ai":"NOT_RUN","browser_route":"Browser plugin not available; locked Playwright/installed Edge"}
    lab=None
    def check(name,condition):
        receipt["checks"].append({"id":name,"status":"PASS" if condition else "FAIL"})
        if not condition:raise AssertionError(name)
    try:
        check("unit_tests",result.wasSuccessful());check("opa_unit_tests",opa.returncode==0)
        print("P2: starting fresh synthetic realm, OPA and two node hosts",flush=True)
        start_stack(config,"P2");lab=BrowserLab(runtime)
        for name in ["researcher","resource","reviewer","p01","p05","p09","p13","p17","p21"]:lab.login(name)
        check("nine_real_independent_logins",len({s["principal"]["subject"] for s in lab.sessions.values()})==9)
        reviewer=lab.sessions["reviewer"]["principal"]["subject"];provider=lab.sessions["resource"]["principal"]["subject"]
        for person in [1,5,9,13,17,21]:
            fixture=get_fixture(person)
            response=lab.call(f"p{person:02}","/lab/v1/imports",{"fixture_id":fixture["id"],"sha256":fixture["sha256"],"confirmed":True,"expected_revision":0},"import")
            check(f"owner_native_import_{person:02}",response["native_count"]==6)
        lab.call("p01","/rwe/v1/rules",{"enabled":True,"materials":"SIMULATED_PUBLIC","reviewer_ref":reviewer,"expected_revision":0},"rule-on")
        study=lab.call("researcher","/rwe/v1/protocols",{"question":"P2 合成授权流程验证，不执行统计", "confirmed":True,"as_of":now(),
            "materials":"SIMULATED_PUBLIC","reviewer_ref":reviewer,"resource_ref":provider,"condition_known":True,"expected_revision":0},"protocol")
        sid=study["study_id"]
        lab.call("p01","/rwe/v1/studies/"+sid,status=403)
        resource_payload={"study_id":sid,"expected_revision":1,"agreement_hash":study["agreement_hash"]}
        lab.call("researcher","/rwe/v1/resource-commitments",resource_payload,"resource-wrong",status=403)
        resource=lab.call("resource","/rwe/v1/resource-commitments",resource_payload,"resource-ok")
        check("resource_not_data_permission",resource["state"]=="ACTIVE" and lab.call("researcher","/rwe/v1/studies/"+sid)["requests"]==[])
        refs={}
        for person in [1,5,9,13,17,21]:
            refs[person]=lab.call("researcher","/rwe/v1/access-requests",{"study_id":sid,"person":person,"expected_revision":1},"invite-"+str(person))
        first=lab.call("p01","/rwe/v1/my-node")
        check("real_opa_automatic_grant",first["requests"][0]["state"]=="APPROVED" and len(first["grants"])==1)
        grant_a=first["grants"][0]
        lab.call("p01","/rwe/v1/rules",{"enabled":False,"materials":"SIMULATED_PUBLIC","reviewer_ref":reviewer,"expected_revision":1},"rule-off")
        check("rule_disable_preserves_existing_grant",lab.call("p01","/rwe/v1/my-node")["grants"][0]["state"]=="ACTIVE")
        base={"decision":"APPROVE","expected_revision":1,"reason":None,"counter":None}
        lab.call("p05","/rwe/v1/requests/"+refs[9]["request_id"]+"/decisions",base,"cross-owner",status=403)
        approved=lab.call("p09","/rwe/v1/requests/"+refs[9]["request_id"]+"/decisions",base,"approve")
        check("designated_review_bound_in_grant",approved["grant"]["reviewer_ref"]==reviewer)
        decline=lab.call("p13","/rwe/v1/requests/"+refs[13]["request_id"]+"/decisions",{**base,"decision":"DECLINE"},"decline")
        check("refusal_reason_optional",decline["state"]=="DECLINED" and decline["reason"] is None)
        unanswered=lab.call("p17","/rwe/v1/my-node")["requests"][0]
        check("unanswered_not_declined",unanswered["state"]=="PENDING" and "grant" not in unanswered)
        internal={**study["agreement"],"materials":"INTERNAL","audience_refs":["local-simulated-internal"]}
        counter=lab.call("p05","/rwe/v1/requests/"+refs[5]["request_id"]+"/decisions",{**base,"decision":"COUNTERPROPOSE","counter":internal},"counter")
        check("counter_does_not_issue_grant",counter["state"]=="COUNTERPROPOSED" and "grant" not in counter)
        approved_f=lab.call("p21","/rwe/v1/requests/"+refs[21]["request_id"]+"/decisions",base,"approve")
        revoked=lab.call("p21","/rwe/v1/grants/"+approved_f["grant"]["grant_id"]+"/revoke",{"expected_revision":1},"revoke")
        check("local_revoke_truthful_barrier_pending",revoked["state"]=="REVOKED" and revoked["release_barrier"]=="PENDING")
        retry=lab.call("p21","/rwe/v1/grants/"+approved_f["grant"]["grant_id"]+"/revoke",{"expected_revision":1},"revoke")
        check("idempotent_revoke",retry==revoked)
        lab.call("p21","/rwe/v1/grants/"+approved_f["grant"]["grant_id"]+"/revoke",{"expected_revision":2},"revoke",status=409)
        check("no_p1_lab_view_bypass",lab.call("researcher","/lab/v1/node/view",{"person":1},"bypass",status=None)["status"]==404)
        # A newly confirmed version does not inherit old grants or resource terms.
        updated=lab.call("researcher","/rwe/v1/protocols/"+sid+"/revisions",{"expected_revision":1,"confirmed":True,
            "question":"接受内部条款；新的明确确认版本","materials":"INTERNAL","reviewer_ref":reviewer,"condition_known":True},"revise")
        check("counter_terms_new_version",updated["revision"]==2 and updated["agreement_hash"]!=study["agreement_hash"])
        check("old_resource_not_inherited",lab.call("researcher","/rwe/v1/studies/"+sid)["resource"] is None)
        new_ref=lab.call("researcher","/rwe/v1/access-requests",{"study_id":sid,"person":5,"expected_revision":2},"invite-new-5")
        renewed=lab.call("p05","/rwe/v1/requests/"+new_ref["request_id"]+"/decisions",base,"new-approve")
        check("new_explicit_consent_for_counter",renewed["grant"]["agreement_hash"]==updated["agreement_hash"])
        # Actual OPA outage; no cached allow or fallback to manual approval.
        pending=lab.call("researcher","/rwe/v1/access-requests",{"study_id":sid,"person":17,"expected_revision":2},"invite-new-17")
        check("opa_owned_stop",stop("opa",runtime)=="STOPPED")
        lab.call("p17","/rwe/v1/requests/"+pending["request_id"]+"/decisions",base,"opa-offline",status=503)
        check("opa_outage_no_grant",not lab.call("p17","/rwe/v1/my-node")["grants"])
        check("no_browser_page_errors",not lab.errors)
        receipt.update(P2="PASS",browser_version=lab.browser.version,grant_expiry_test_mode="injected_clock_unit_test",
            computation="NOT_IMPLEMENTED_THIS_GATE",release_barrier="P3_PENDING",realms_created=1)
    except Exception as error:
        receipt["error_type"]=type(error).__name__
        if isinstance(error,AssertionError):receipt["failed_check"]=str(error)
    finally:
        if lab:
            receipt["browser_errors"]=lab.errors;receipt["blocked_browser_requests"]=lab.blocked_network;lab.close()
        receipt["stop"]=stop_stack(config)
        if any(v=="UNKNOWN_STOP" for v in receipt["stop"].values()):receipt["P2"]="FAIL"
        receipt["completed_at"]=now()
        for path in [runtime/"p2-receipt.json",ROOT/"artifacts"/"p2-receipt.json"]:
            path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(receipt,ensure_ascii=False,indent=2));return 0 if receipt["P2"]=="PASS" else 1
if __name__=="__main__":sys.exit(main())
