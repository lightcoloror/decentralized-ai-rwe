"""Coordinator for two fixed local domains. Private outputs never appear in status.

The coordinator stores grant references, asks each node afresh, and separates
quarantine storage from user-facing task and delivery projections.
"""
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from .contracts import algorithm_contract
from .database import database,transaction
from .fixed_algorithm import combine_results,guarded_call,validate_domain
from .ledger import Ledger,Conflict
from .node_api import RPCError
from .ptds_node import digest
from .release import ReleaseAuthority,ReleaseError
from .dependencies import project_code_digest
from .native import ROOT

class TaskError(ValueError):pass
ACTIVE_STATES={"WAITING","READY","RUNNING","QUARANTINED","UNKNOWN"}

class TaskService:
    def __init__(self,runtime,studies,nodes,principals):
        self.runtime=runtime;self.studies=studies;self.nodes=nodes;self.principals=principals
        self.ledger=studies.ledger;self.private=Ledger(runtime/"quarantine.sqlite")
        self.releases=ReleaseAuthority(runtime);self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="rwe-orchestrator")
        self.futures={}
        self.loaded_build=project_code_digest(ROOT)
    def close(self):self.pool.shutdown(wait=True,cancel_futures=True)
    def _task(self,actor,task_id):
        task=self.ledger.get(task_id)
        if not task or actor.get("subject") not in {task.get("requester_ref"),task.get("provider_ref"),task.get("reviewer_ref")}:
            raise TaskError("NOT_AUTHORIZED")
        return task
    def status(self,actor,task_id):
        task=self._task(actor,task_id)
        keys=["task_id","study_id","revision","state","reason_code","requester_ref","provider_ref","reviewer_ref","stop_state"]
        result={k:task[k] for k in keys if k in task}
        result.update(protocol_revision=task['protocol']['revision'],protocol_hash=task['protocol_hash'])
        release=self.releases.ledger.get("REL-"+uuid.uuid5(uuid.NAMESPACE_URL,task_id).hex)
        if release:result["release"]={k:release[k] for k in ["release_id","delivery_id","state","revision"]}
        if release and release["state"]=="COMMITTED":result["state"]="COMPLETED"
        elif task["state"]=="RUNNING" and task_id not in self.futures:result["state"]="UNKNOWN"
        review=self.ledger.get("REVIEW-"+task_id)
        result["review_state"]=review["decision"] if review else "NOT_REVIEWED"
        return result
    def _resource(self,task):
        if project_code_digest(ROOT)!=self.loaded_build:raise TaskError("LOADED_CODE_CHANGED")
        resource=self.ledger.get(task.get("resource_ref",""))
        if (not resource or resource["state"]!="ACTIVE" or time.time()>=resource["expires_at"] or
            resource["protocol_hash"]!=task["protocol_hash"] or resource["agreement_hash"]!=task["agreement_hash"] or
            digest(resource)!=task.get("resource_hash")):raise TaskError("RESOURCE_NOT_AVAILABLE")
        return resource
    def resource_check(self,manifest,domain):
        task=self.ledger.get(manifest["task_id"])
        if not task or task["state"] not in {"RUNNING","QUARANTINED"} or task.get("reason_code")=="REVOCATION_QUARANTINE":return False
        if digest(task["manifests"].get(domain))!=digest(manifest):return False
        try:self._resource(task);return True
        except TaskError:return False
    def _grant_check(self,task,session,purpose="compute"):
        for ref in task["grant_refs"]:
            self.nodes.call(ref["person"],"/rwe/v1/grants/check",{"grant_id":ref["grant_id"],"grant_revision":ref["grant_revision"],
                "protocol_hash":task["protocol_hash"],"agreement_hash":task["agreement_hash"],"purpose":purpose},session)
    def create(self,actor,session,study_id,expected_revision,people,key):
        study=self.studies.get(actor,study_id)
        if actor["subject"]!=study["owner_ref"]:raise TaskError("NOT_AUTHORIZED")
        if study["revision"]!=expected_revision:raise Conflict("REVISION_CONFLICT")
        if not isinstance(people,list) or any(type(p)!=int or not 1<=p<=24 for p in people):raise TaskError("SUBJECT_MAPPING_REJECTED")
        selected=sorted(set(people))
        if not all(sum(p%2==parity for p in selected)>=3 for parity in [0,1]):raise TaskError("CELL_NOT_RELEASABLE")
        if study["protocol"]["algorithm_digest"]!=algorithm_contract()["digest"] or algorithm_contract()["implementation_state"]!="REGISTERED":raise TaskError("ALGORITHM_VERSION_CHANGED")
        task_id="TASK-"+uuid.uuid5(uuid.NAMESPACE_URL,digest([study_id,expected_revision,selected])).hex
        payload={"study_id":study_id,"expected_revision":expected_revision,"people":people}
        created=[]
        def action(conn):
            existing=self.ledger.latest(conn,task_id)
            if existing:return existing
            rows=conn.execute("SELECT payload FROM events WHERE seq IN (SELECT MAX(seq) FROM events GROUP BY object_id) AND object_id LIKE 'TASK-%'")
            import json
            if any(json.loads(r[0])["state"] in ACTIVE_STATES for r in rows):raise TaskError("ONE_ACTIVE_STUDY_LIMIT")
            task={"task_id":task_id,"study_id":study_id,"requester_ref":actor["subject"],"provider_ref":study["resource_ref"],
                "reviewer_ref":study["reviewer_ref"],"protocol":study["protocol"],"protocol_hash":study["protocol_hash"],
                "agreement":study["agreement"],"agreement_hash":study["agreement_hash"],"people":selected,"state":"WAITING",
                "resource_ref":self.studies.resource_id(study),"reason_code":"AWAITING_AUTHORITY"}
            created.append(True)
            return self.ledger.append(conn,task_id,"TASK_REQUESTED",task,0)
        receipt=self.ledger.command(actor["subject"],"task-create",study_id,key,payload,action)
        if created:self._freeze(actor,session,task_id)
        return {k:receipt[k] for k in ["task_id","study_id","revision","state"]}
    def _freeze(self,actor,session,task_id):
        task=self._task(actor,task_id)
        if task["state"]!="WAITING":return
        resource=self.ledger.get(task["resource_ref"])
        if not resource or resource["state"]!="ACTIVE" or time.time()>=resource["expires_at"]:return
        refs=[]
        try:
            invitations=self.studies.request_refs(actor,task["study_id"])
            for person in task["people"]:
                matches=[r for r in invitations if r["person"]==person and r.get("protocol_hash")==task["protocol_hash"]]
                if not matches:return
                grants=[]
                for ref in matches:
                    response=self.nodes.call(person,"/rwe/v1/request-status",{"request_id":ref["request_id"]},session)
                    grant=response.get("grant_current")
                    if grant and grant["state"]=="ACTIVE" and grant["protocol_hash"]==task["protocol_hash"] and grant["agreement_hash"]==task["agreement_hash"]:
                        grants.append(grant)
                if not grants:return
                grant=grants[-1];refs.append({"person":person,"grant_id":grant["grant_id"],"grant_revision":grant["revision"]})
            task={**task,"grant_refs":refs,"resource_hash":digest(resource)}
            self._resource(task);self._grant_check(task,session)
        except (RPCError,TaskError):return
        manifests={}
        for domain,parity in [("odd",1),("even",0)]:
            manifests[domain]={"task_id":task_id,"attempt_id":"ATT-"+task_id+"-"+domain,"logical_run_key":digest([task_id,domain]),"domain":domain,
                "requester_ref":task["requester_ref"],"protocol":task["protocol"],"protocol_hash":task["protocol_hash"],
                "agreement":task["agreement"],"agreement_hash":task["agreement_hash"],"algorithm_digest":task["protocol"]["algorithm_digest"],
                "grant_refs":[r for r in refs if r["person"]%2==parity],"resource_ref":task["resource_ref"],"resource_hash":task["resource_hash"],"output_schema":"domain-mean/1"}
        with database(self.ledger.path) as conn,transaction(conn):
            current=self.ledger.latest(conn,task_id)
            if current["state"]!="WAITING":return
            self.ledger.append(conn,task_id,"EXECUTION_MANIFEST_FROZEN",{**task,"state":"READY","reason_code":"READY","manifests":manifests},current["revision"])
    def freeze(self,actor,session,task_id,expected,key):
        task=self._task(actor,task_id)
        if task["requester_ref"]!=actor["subject"]:raise TaskError("NOT_AUTHORIZED")
        # A retry reads the immutable command receipt. A new key retries authority.
        scope={"expected_revision":expected}
        prior=self.ledger.command_result(actor["subject"],"task-freeze",task_id,key,scope)
        if prior:return prior
        if task["revision"]!=expected and not (task["state"]=="READY" and task["revision"]==expected+1):raise Conflict("REVISION_CONFLICT")
        self._freeze(actor,session,task_id)
        return self.ledger.command(actor["subject"],"task-freeze",task_id,key,scope,lambda conn:self.status(actor,task_id))
    def accept_contribution(self,domain,envelope):
        if not isinstance(envelope,dict) or set(envelope)!={"task_id","attempt_id","logical_run_key","domain","manifest_hash","payload","gate_state","digest"}:
            raise TaskError("CONTRIBUTION_SCHEMA_REJECTED")
        task=self.ledger.get(envelope["task_id"])
        if not task or domain not in {"odd","even"} or domain not in task.get("manifests",{}):raise TaskError("CONTRIBUTION_REJECTED")
        manifest=task["manifests"][domain]
        if (envelope["attempt_id"]!=manifest["attempt_id"] or envelope["logical_run_key"]!=manifest["logical_run_key"] or
            envelope["domain"]!=domain or envelope["manifest_hash"]!=digest(manifest) or envelope["gate_state"]!="DOMAIN_CHECKED" or
            envelope["digest"]!=digest(envelope["payload"])):raise TaskError("CONTRIBUTION_REJECTED")
        validate_domain(envelope["payload"])
        if envelope["payload"]["subject_count"]!=len(manifest["grant_refs"]):raise TaskError("CONTRIBUTOR_COUNT_REJECTED")
        object_id="CONTRIB-"+task["task_id"]+"-"+domain
        def action(conn):
            if not self.resource_check(manifest,domain):raise TaskError("CONTRIBUTION_NOT_ACCEPTABLE")
            self.private.append(conn,object_id,"DOMAIN_CONTRIBUTION_QUARANTINED",{"envelope":envelope},0)
            return {"task_id":task["task_id"],"domain":domain,"logical_run_key":manifest["logical_run_key"],"state":"CONTRIBUTION_QUARANTINED"}
        return self.private.command(domain,"contribution",object_id,manifest["logical_run_key"],envelope,action)
    def start(self,actor,session,task_id,expected,key):
        task=self._task(actor,task_id)
        if actor["subject"]!=task["requester_ref"]:raise TaskError("NOT_AUTHORIZED")
        started=[]
        def action(conn):
            current=self.ledger.latest(conn,task_id)
            if current["revision"]!=expected:raise Conflict("REVISION_CONFLICT")
            if current["state"]!="READY":raise TaskError("TASK_NOT_READY")
            self._resource(current);self._grant_check(current,session)
            value=self.ledger.append(conn,task_id,"TASK_STARTED",{**current,"state":"RUNNING","reason_code":"RUNNING"},expected)
            started.append(value)
            return {"task_id":task_id,"revision":value["revision"],"state":"RUNNING"}
        receipt=self.ledger.command(actor["subject"],"task-start",task_id,key,{"expected_revision":expected},action)
        if started:self.futures[task_id]=self.pool.submit(self._execute,started[0],session)
        return receipt
    def cancel(self,actor,task_id,expected,key):
        task=self._task(actor,task_id)
        if actor["subject"]!=task["requester_ref"]:raise TaskError("NOT_AUTHORIZED")
        def action(conn):
            current=self.ledger.latest(conn,task_id)
            if current["revision"]!=expected:raise Conflict("REVISION_CONFLICT")
            if current["state"]=="COMPLETED":raise TaskError("DELIVERY_ALREADY_COMMITTED")
            stopped="STOPPED" if current["state"] in {"WAITING","READY"} else "UNKNOWN_STOP"
            changed=self.ledger.append(conn,task_id,"TASK_CANCEL_REQUESTED",{**current,"state":"CANCELLED","reason_code":"CANCEL_REQUESTED","stop_state":stopped},expected)
            return {k:changed[k] for k in ["task_id","revision","state","stop_state"]}
        return self.ledger.command(actor["subject"],"task-cancel",task_id,key,{"expected_revision":expected},action)
    def _execute(self,task,session):
        state="QUARANTINED";reason="AWAITING_REVIEW_AND_RELEASE"
        try:
            self._resource(task);self._grant_check(task,session)
            with ThreadPoolExecutor(max_workers=2,thread_name_prefix="rwe-domain-rpc") as executor:
                def domain_call(domain,manifest):
                    person=1 if domain=="odd" else 2
                    prepared=self.nodes.call(person,"/rwe/v1/views/prepare",{"manifest":manifest},session,manifest["logical_run_key"])
                    if set(prepared)!={"task_id","domain","manifest_hash","view_handles"} or prepared["manifest_hash"]!=digest(manifest):raise TaskError("VIEW_RECEIPT_REJECTED")
                    body={"manifest":manifest,"view_handles":prepared["view_handles"]}
                    try:return self.nodes.call(person,"/rwe/v1/executions",body,session,manifest["logical_run_key"])
                    except RPCError as error:
                        if error.status!=503:raise
                        # A lost ACK replays the same logical contribution, never a new task.
                        return self.nodes.call(person,"/rwe/v1/executions",body,session,manifest["logical_run_key"])
                futures={d:executor.submit(domain_call,d,m) for d,m in task["manifests"].items()}
                for domain,future in futures.items():
                    ack=future.result()
                    if ack.get("state")!="CONTRIBUTION_QUARANTINED" or ack.get("domain")!=domain:raise TaskError("CONTRIBUTION_ACK_UNKNOWN")
            envelopes={d:self.private.get("CONTRIB-"+task["task_id"]+"-"+d)["envelope"] for d in task["manifests"]}
            checked=[]
            for domain,envelope in envelopes.items():
                manifest=task["manifests"][domain]
                if set(envelope)!={"task_id","attempt_id","logical_run_key","domain","manifest_hash","payload","gate_state","digest"}:raise TaskError("CONTRIBUTION_SCHEMA_REJECTED")
                if (envelope["task_id"]!=task["task_id"] or envelope["attempt_id"]!=manifest["attempt_id"] or
                    envelope["logical_run_key"]!=manifest["logical_run_key"] or envelope["domain"]!=domain or
                    envelope["manifest_hash"]!=digest(manifest) or envelope["gate_state"]!="DOMAIN_CHECKED" or
                    envelope["digest"]!=digest(envelope["payload"])):raise TaskError("CONTRIBUTION_REJECTED")
                checked.append(validate_domain(envelope["payload"]))
                if envelope["payload"]["subject_count"]!=len(manifest["grant_refs"]):raise TaskError("CONTRIBUTOR_COUNT_REJECTED")
            artifact=guarded_call(combine_results,checked)
            self._resource(task);self._grant_check(task,session)
            with database(self.private.path) as conn,transaction(conn):
                previous=self.private.latest(conn,task["task_id"])
                if previous and previous["result_hash"]!=digest(artifact):raise TaskError("LOGICAL_CONTRIBUTION_CONFLICT")
                if not previous:self.private.append(conn,task["task_id"],"RESULT_QUARANTINED",{"artifact":artifact,"result_hash":digest(artifact),"envelopes":envelopes},0)
        except RPCError as error:
            state="UNKNOWN" if error.status==503 else "FAILED";reason="EXECUTION_NOT_RELEASABLE"
        except Exception:
            state="FAILED";reason="EXECUTION_NOT_RELEASABLE"
        finally:
            with database(self.ledger.path) as conn,transaction(conn):
                current=self.ledger.latest(conn,task["task_id"])
                if current["state"]=="RUNNING":self.ledger.append(conn,task["task_id"],"TASK_PHASE_FINISHED",{**current,"state":state,"reason_code":reason},current["revision"])
    def _result_task(self,actor,session,task_id,purpose):
        task=self._task(actor,task_id)
        if task["state"]!="QUARANTINED":raise TaskError("RESULT_NOT_READY")
        self._resource(task);self._grant_check(task,session,purpose)
        result=self.private.get(task_id)
        if not result or result["result_hash"]!=digest(result["artifact"]):raise TaskError("RESULT_NOT_READY")
        return task,result
    def review_summary(self,actor,session,task_id):
        task=self._task(actor,task_id)
        if actor.get("subject")!=task["reviewer_ref"]:raise TaskError("REVIEW_SCOPE_REQUIRED")
        task,result=self._result_task(actor,session,task_id,"review_summary")
        reviewed=self.releases.disclose_for_review(actor["subject"],task_id,result["artifact"],"review-summary")
        return {**reviewed,"task_revision":task["revision"],"review_revision":0,"detail_permission":False}
    def record_review(self,actor,session,task_id,task_revision,result_hash,decision,expected,key):
        task=self._task(actor,task_id)
        if actor["subject"]!=task["reviewer_ref"] or decision not in {"ACCEPT","REJECT"}:raise TaskError("REVIEW_SCOPE_REQUIRED")
        task,result=self._result_task(actor,session,task_id,"review_summary")
        if task["revision"]!=task_revision or result["result_hash"]!=result_hash or expected!=0:raise Conflict("REVIEW_VERSION_CONFLICT")
        payload={"task_id":task_id,"task_revision":task_revision,"result_hash":result_hash,"decision":decision,"expected_revision":expected}
        def action(conn):
            return self.ledger.append(conn,"REVIEW-"+task_id,"REVIEW_RECORDED",{**payload,"reviewer_ref":actor["subject"],"at":time.time(),"scope":"SUMMARY_ONLY"},0)
        return self.ledger.command(actor["subject"],"review","REVIEW-"+task_id,key,payload,action)
    def audience(self,task):
        if task["agreement"]["materials"]=="SIMULATED_PUBLIC":return sorted(p["subject"] for p in self.principals)
        return sorted({task["requester_ref"],next(p["subject"] for p in self.principals if p.get("name")=="audience")})
    def _review_ok(self,task,result):
        if task["reviewer_ref"] is None:return True
        review=self.ledger.get("REVIEW-"+task["task_id"])
        return bool(review and review["decision"]=="ACCEPT" and review["reviewer_ref"]==task["reviewer_ref"] and
                    review["task_revision"]==task["revision"] and review["result_hash"]==result["result_hash"])
    @staticmethod
    def release_projection(record):
        return {k:record[k] for k in ["release_id","delivery_id","revision","state","commit_seq"] if k in record}
    def prepare_release(self,actor,session,task_id,expected,key):
        task=self._task(actor,task_id)
        if actor["subject"]!=task["requester_ref"]:raise TaskError("NOT_AUTHORIZED")
        task,result=self._result_task(actor,session,task_id,"release_to_audience")
        if task["revision"]!=expected:raise Conflict("REVISION_CONFLICT")
        if not self._review_ok(task,result):raise TaskError("AGREED_REVIEW_NOT_COMPLETE")
        audience=self.audience(task);permits=[]
        for ref in task["grant_refs"]:
            permit=self.nodes.call(ref["person"],"/rwe/v1/releases/prepare",{"grant_id":ref["grant_id"],"grant_revision":ref["grant_revision"],
                "protocol_hash":task["protocol_hash"],"agreement_hash":task["agreement_hash"],"task_id":task_id,
                "result_hash":result["result_hash"],"audience":audience},session,key)
            permits.append(permit)
        materials={"protocol":task["protocol"],"agreement_hash":task["agreement_hash"]}
        prepared=self.releases.prepare(actor["subject"],task_id,result["artifact"],audience,permits,True,key,materials)
        return self.release_projection(prepared)
    def commit_release(self,actor,session,release_id,expected,key):
        prepared=self.releases.ledger.get(release_id)
        if not prepared or prepared["requester_ref"]!=actor["subject"]:raise TaskError("NOT_AUTHORIZED")
        task=self._task(actor,prepared["task_id"])
        if prepared["state"]!="COMMITTED":
            if prepared["revision"]!=expected:raise Conflict("REVISION_CONFLICT")
            task,result=self._result_task(actor,session,task["task_id"],"release_to_audience")
            if not self._review_ok(task,result):raise TaskError("AGREED_REVIEW_NOT_COMPLETE")
        people={f"PN-SYN-{r['person']:02}":r["person"] for r in task["grant_refs"]}
        def verify(permit):
            response=self.nodes.call(people[permit["node_id"]],"/rwe/v1/releases/validate",{"permit":permit},session)
            return response.get("valid") is True
        committed=self.releases.commit(actor["subject"],release_id,key,verify)
        with database(self.ledger.path) as conn,transaction(conn):
            current=self.ledger.latest(conn,task["task_id"])
            if current["state"]!="COMPLETED":self.ledger.append(conn,task["task_id"],"DELIVERY_ACCESS_COMMITTED",{**current,"state":"COMPLETED","reason_code":"ACCESS_COMMITTED"},current["revision"])
        return self.release_projection(committed)
    def revoke(self,actor,session,grant_id,expected,key):
        person=actor.get("person")
        if type(person)!=int:raise TaskError("NOT_AUTHORIZED")
        affected=[t for t in self.ledger.objects("TASK-") if any(r["person"]==person and r["grant_id"]==grant_id for r in t.get("grant_refs",[]))]
        local=None
        try:local=self.nodes.call(person,"/rwe/v1/revoke",{"grant_id":grant_id,"expected_revision":expected},session,key)
        except RPCError as error:
            if error.status!=503 or not affected:raise
        revision=local["revision"] if local else expected+1
        barrier=self.releases.barrier(grant_id,revision,key)
        for task in affected:
            with database(self.ledger.path) as conn,transaction(conn):
                current=self.ledger.latest(conn,task["task_id"])
                if current["state"] in {"READY","WAITING","RUNNING","QUARANTINED","UNKNOWN"}:
                    state="CANCELLED" if current["state"] in {"READY","WAITING"} else "QUARANTINED"
                    self.ledger.append(conn,task["task_id"],"REVOCATION_QUARANTINE",{**current,"state":state,"reason_code":"REVOCATION_QUARANTINE"},current["revision"])
        stop_state="UNKNOWN_STOP"
        if local:
            try:stop_state=self.nodes.call(person,"/rwe/v1/stop-status",{"grant_id":grant_id},session)["stop_state"]
            except RPCError:pass
        return {"grant_id":grant_id,"revision":revision,"local_revoked":local is not None,"release_barrier_ack":True,
                "barrier_seq":barrier["barrier_seq"],"stop_state":stop_state,"already_delivered_copies_recalled":False}
