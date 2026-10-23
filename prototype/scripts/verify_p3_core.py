"""Actual two-process computation, review and acknowledged synthetic receipt.

The 12-person and 8-person answers use separate realms/runtime/audience identities.
This is a core-flow receipt, not the complete P3 fault-matrix/G2 acceptance.
"""
import argparse
import json
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
from browser_support import BrowserLab
from rwe.bootstrap import start_stack,stop_stack
from rwe.database import database
from rwe.dependencies import project_code_digest
from rwe.fixtures import get_fixture
from rwe.ptds_node import now,digest

def main(scenario):
    runtime=ROOT/".runtime"/("SYN-P3-"+scenario+"-"+uuid.uuid4().hex[:8]);runtime.mkdir(parents=True)
    doc=json.loads((ROOT/"config.synthetic.json").read_text(encoding="utf-8"));doc.update(run_id=runtime.name,runtime_root=str(runtime))
    config=runtime/"config.json";config.write_text(json.dumps(doc,indent=2),encoding="utf-8")
    receipt={"core_flow":"FAIL","P3":"PARTIAL","scenario":scenario,"run_id":runtime.name,"generated_at":now(),
             "code_digest":project_code_digest(ROOT),"checks":[],"G2":"NOT_RUN","ui":"P4_NOT_RUN","real_ai":"NOT_RUN"}
    lab=None
    def check(name,condition):
        receipt["checks"].append({"id":name,"status":"PASS" if condition else "FAIL"})
        if not condition:raise AssertionError(name)
    try:
        print("P3 core: fresh realm, private node hosts, no existing data",flush=True)
        start_stack(config,"P3");lab=BrowserLab(runtime)
        for name in ["researcher","resource","reviewer","audience"]:lab.login(name)
        if scenario=='after':
            from rwe.node_client import NodeClient
            from rwe.node_api import RPCError
            old=json.loads((ROOT/'artifacts'/'p3-before-receipt.json').read_text(encoding='utf-8'))
            old_runtime=ROOT/'.runtime'/old['run_id']
            with database(old_runtime/'auth.sqlite') as conn:
                old_session=json.loads(conn.execute('SELECT payload FROM sessions LIMIT 1').fetchone()[0])
            try:NodeClient(doc,runtime).call(1,'/rwe/v1/node',{},old_session)
            except RPCError as error:check('old_realm_token_rejected',error.status==401)
            else:raise AssertionError('OLD_REALM_TOKEN_ALLOWED')
        for person in range(1,25):
            name=f"p{person:02}";lab.login(name);fixture=get_fixture(person)
            value=lab.call(name,"/lab/v1/imports",{"fixture_id":fixture["id"],"sha256":fixture["sha256"],"confirmed":True,"expected_revision":0},"import")
            check(f"native_import_{person:02}",value["native_count"]==6)
            if person%4==0:print(f"P3 core: {person}/24 actual owner sessions and native imports",flush=True)
        reviewer=lab.sessions["reviewer"]["principal"]["subject"];provider=lab.sessions["resource"]["principal"]["subject"]
        for person in range(1,5):
            lab.call(f"p{person:02}","/rwe/v1/rules",{"enabled":True,"materials":"SIMULATED_PUBLIC","reviewer_ref":reviewer,"expected_revision":0},"rule-on")
        question="固定合成 AST 主体均值："+scenario
        study=lab.call("researcher","/rwe/v1/protocols",{"question":question,"confirmed":True,"as_of":now(),
            "materials":"SIMULATED_PUBLIC","reviewer_ref":reviewer,"resource_ref":provider,"condition_known":True,"expected_revision":0},"protocol")
        sid=study["study_id"]
        resource_payload={"study_id":sid,"expected_revision":1,"agreement_hash":study["agreement_hash"]}
        lab.call("resource","/rwe/v1/resource-commitments",resource_payload,"resource-v1")
        waiting=lab.call("researcher","/rwe/v1/tasks",{"study_id":sid,"expected_revision":1,"people":list(range(1,25))},"no-consent-task")
        check("real_resource_without_consent_waits",waiting["state"]=="WAITING")
        lab.call("researcher","/rwe/v1/tasks/"+waiting["task_id"]+"/run",{"expected_revision":1},"no-consent-run",status=422)
        lab.call("researcher","/rwe/v1/tasks/"+waiting["task_id"]+"/cancel",{"expected_revision":1},"cancel-waiting")
        refs={};grants={}
        for person in range(1,25):
            refs[person]=lab.call("researcher","/rwe/v1/access-requests",{"study_id":sid,"person":person,"expected_revision":1},f"invite-{person}")
        decision={"decision":"APPROVE","expected_revision":1,"reason":None,"counter":None}
        for person in range(5,9):
            counter={**study["agreement"],"materials":"INTERNAL","audience_refs":["local-simulated-internal"]}
            lab.call(f"p{person:02}","/rwe/v1/requests/"+refs[person]["request_id"]+"/decisions",{**decision,"decision":"COUNTERPROPOSE","counter":counter},"counter")
        for person in [*range(9,13),*range(21,25)]:
            approved=lab.call(f"p{person:02}","/rwe/v1/requests/"+refs[person]["request_id"]+"/decisions",decision,"approve")
            grants[person]=approved["grant"]
        for person in range(13,17):
            lab.call(f"p{person:02}","/rwe/v1/requests/"+refs[person]["request_id"]+"/decisions",{**decision,"decision":"DECLINE"},"decline")
        people=[*range(1,5),*range(9,13),*range(21,25)]
        if scenario=="after":
            for person in range(21,25):
                revoked=lab.call(f"p{person:02}","/rwe/v1/grants/"+grants[person]["grant_id"]+"/revoke",{"expected_revision":1},"revoke")
                check(f"F_{person}_revoked_before_new_version",revoked["local_revoked"] and revoked["release_barrier_ack"])
            study=lab.call("researcher","/rwe/v1/protocols/"+sid+"/revisions",{"expected_revision":1,"confirmed":True,"question":question+"（撤回后的新版本）",
                "materials":"SIMULATED_PUBLIC","reviewer_ref":reviewer,"condition_known":True},"new-version")
            people=[*range(1,5),*range(9,13)]
            for person in people:
                request=lab.call("researcher","/rwe/v1/access-requests",{"study_id":sid,"person":person,"expected_revision":2},f"v2-invite-{person}")
                if person>=9:lab.call(f"p{person:02}","/rwe/v1/requests/"+request["request_id"]+"/decisions",decision,"v2-approve")
            lab.call("resource","/rwe/v1/resource-commitments",{"study_id":sid,"expected_revision":2,"agreement_hash":study["agreement_hash"]},"resource-v2")
        lab.call("researcher","/rwe/v1/tasks",{"study_id":sid,"expected_revision":study["revision"],"people":[5,6,7,8]},"small-cell",status=422)
        task=lab.call("researcher","/rwe/v1/tasks",{"study_id":sid,"expected_revision":study["revision"],"people":people},"task")
        task_id=task["task_id"];current=lab.call("researcher","/rwe/v1/tasks/"+task_id)
        check("all_node_authorities_freeze_ready",current["state"]=="READY")
        run=lab.call("researcher","/rwe/v1/tasks/"+task_id+"/run",{"expected_revision":current["revision"]},"run")
        check("repeat_run_same_receipt",lab.call("researcher","/rwe/v1/tasks/"+task_id+"/run",{"expected_revision":current["revision"]},"run")==run)
        print("P3 core: two domain tasks started; polling metadata only",flush=True)
        deadline=time.monotonic()+90
        while True:
            current=lab.call("researcher","/rwe/v1/tasks/"+task_id)
            if current["state"]!="RUNNING":break
            if time.monotonic()>deadline:raise AssertionError("TASK_METADATA_TIMEOUT")
            time.sleep(.3)
        check("actual_result_quarantined",current["state"]=="QUARANTINED")
        check("status_does_not_leak_aggregate",all(k not in current for k in ["artifact","payload","mean","subject_sum"]))
        lab.call("researcher","/rwe/v1/tasks/"+task_id+"/review-summary",status=403)
        lab.call("researcher","/rwe/v1/releases/prepare",{"task_id":task_id,"expected_revision":current["revision"]},"premature",status=422)
        lab.call("researcher","/quarantine.sqlite",status=404)
        review=lab.call("reviewer","/rwe/v1/tasks/"+task_id+"/review-summary")
        check("review_only_aggregate_no_detail",review["detail_permission"] is False and "rows" not in review["artifact"])
        lab.call("reviewer","/rwe/v1/reviews",{"task_id":task_id,"task_revision":review["task_revision"],"result_hash":review["result_hash"],"decision":"ACCEPT","expected_revision":0},"review")
        prepared=lab.call("researcher","/rwe/v1/releases/prepare",{"task_id":task_id,"expected_revision":current["revision"]},"prepare")
        check("prepared_response_has_no_private_result","artifact" not in prepared and "permits" not in prepared)
        lab.call("audience","/rwe/v1/deliveries/"+prepared["delivery_id"],status=403)
        committed=lab.call("researcher","/rwe/v1/releases/commit",{"release_id":prepared["release_id"],"expected_revision":prepared["revision"]},"commit")
        received=lab.call("audience","/rwe/v1/deliveries/"+committed["delivery_id"])
        check("receipt_not_claimed_before_ack",received["state"]=="ACCESS_COMMITTED_PENDING_ACK")
        inbox=runtime/"simulated-audience";inbox.mkdir()
        received_path=inbox/(received["delivery_id"]+".json")
        received_path.write_text(json.dumps(received,ensure_ascii=False,indent=2),encoding="utf-8")
        actual=json.loads(received_path.read_text(encoding="utf-8"))["artifact"]
        expected_count,expected_sum,expected_mean=(12,Decimal(1462),Decimal(731)/6) if scenario=="before" else (8,Decimal(548),Decimal("68.5"))
        check("independent_count_and_exact_decimal_sum",actual["subject_count"]==expected_count and Decimal(actual["subject_sum"])==expected_sum)
        check("independent_mean_error_le_1e9",abs(Decimal(actual["mean"])-expected_mean)<=Decimal("1e-9"))
        ack=lab.call("audience","/rwe/v1/deliveries/"+received["delivery_id"]+"/ack",{"result_hash":digest(actual),"materials_hash":received["materials_hash"]},"received-file")
        check("actual_received_content_matches_ledger",ack["state"]=="DELIVERED" and ack["result_hash"]==received["result_hash"])
        pids=[]
        for domain in ["odd","even"]:
            with database(runtime/"domain-private"/(domain+".sqlite")) as conn:
                record=json.loads(conn.execute("SELECT payload FROM events WHERE object_id=? ORDER BY revision DESC LIMIT 1",("EXEC-"+task_id,)).fetchone()[0])
            marker=json.loads((runtime/"processes"/(domain+".json")).read_text(encoding="utf-8"));pids.append(record["pid"])
            check("real_executor_pid_"+domain,record["pid"]==marker["service_pid"] and record["state"]=="COMPLETED")
        check("two_distinct_execution_processes",len(set(pids))==2)
        for person in range(1,25):
            audit=lab.call(f"p{person:02}","/rwe/v1/audit")
            check(f"minimal_research_reads_{person:02}",len(audit["usage"])==(1 if person in people else 0))
        if scenario=="before":
            revoked=lab.call("p21","/rwe/v1/grants/"+grants[21]["grant_id"]+"/revoke",{"expected_revision":1},"after-delivery-revoke")
            check("commit_precedes_later_barrier",committed["commit_seq"]<revoked["barrier_seq"])
            check("delivered_copy_not_falsely_recalled",lab.call("audience","/rwe/v1/deliveries/"+committed["delivery_id"])["state"]=="DELIVERED")
            retry=lab.call("researcher","/rwe/v1/releases/commit",{"release_id":prepared["release_id"],"expected_revision":prepared["revision"]},"commit")
            check("commit_retry_same_delivery",retry["delivery_id"]==committed["delivery_id"])
        check("browser_no_page_errors",not lab.errors)
        check("materials_received_with_result",received['materials']['protocol']['study_id']==sid and received['materials_hash']==digest(received['materials']) and ack['obligation_state']=='FULFILLED_SIMULATED')
        audience_subject=lab.sessions['audience']['principal']['subject'];browser_version=lab.browser.version
        # Restart the same persisted native nodes, grant stores and release ledger.
        lab.close();lab=None
        check('first_shutdown_confirmed',all(v=='STOPPED' for v in stop_stack(config).values()))
        start_stack(config,'P3');lab=BrowserLab(runtime)
        for name in ['audience','researcher','p01','p21']:lab.login(name)
        restored=lab.call('audience','/rwe/v1/deliveries/'+committed['delivery_id'])
        check('restart_preserves_ack_and_content',restored['state']=='DELIVERED' and restored['result_hash']==received['result_hash'] and restored['materials_hash']==received['materials_hash'])
        check('restart_preserves_local_revocation',any(g['state']=='REVOKED' for g in lab.call('p21','/rwe/v1/my-node')['grants']))
        check('restart_preserves_native_records',lab.call('p01','/rwe/v1/my-node')['native_count']==6)
        check('restart_reconciles_committed_task',lab.call('researcher','/rwe/v1/tasks/'+task_id)['state']=='COMPLETED')
        # Actual offline authorities; no policy or identity success cache.
        from rwe.lifecycle import stop
        check('owned_node_stop',stop('odd',runtime)=='STOPPED')
        lab.call('p01','/rwe/v1/my-node',status=503)
        check('owned_identity_stop',stop('keycloak',runtime)=='STOPPED')
        lab.call('researcher','/rwe/v1/me',status=401)
        check('offline_identity_and_node_fail_closed',True)
        receipt.update(core_flow="PASS",task_id=task_id,delivery_id=committed["delivery_id"],actual_received=actual,
            source_nodes=24,source_observations=144,execution_pids=pids,received_file=str(received_path.relative_to(ROOT)),
            isolated_audience_subject=audience_subject,browser_version=browser_version)
    except Exception as error:
        receipt["error_type"]=type(error).__name__
        if isinstance(error,AssertionError):receipt["failed_check"]=str(error)
    finally:
        if lab:lab.close()
        receipt["stop"]=stop_stack(config)
        if any(v=="UNKNOWN_STOP" for v in receipt["stop"].values()):receipt["core_flow"]="FAIL"
        receipt["completed_at"]=now()
        for path in [runtime/"p3-core-receipt.json",ROOT/"artifacts"/("p3-"+scenario+"-receipt.json")]:
            path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(receipt,ensure_ascii=False,indent=2));return 0 if receipt["core_flow"]=="PASS" else 1
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--scenario",choices=["before","after"],required=True);args=ap.parse_args();sys.exit(main(args.scenario))
