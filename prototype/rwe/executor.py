"""One trusted execution domain. Only native, individually permitted views enter
the fixed algorithm; only checked aggregate envelopes leave the process.
"""
import os
import re
import threading
import time
import uuid
import psutil
from .contracts import algorithm_contract
from .database import database,transaction
from .fixed_algorithm import domain_result,guarded_call,validate_domain
from .grants import GrantAuthority
from .ledger import Ledger,Conflict
from .ptds_node import PersonalNode,digest
from .dependencies import project_code_digest
from .native import ROOT

class ExecutionError(ValueError):pass
FIELDS={"task_id","attempt_id","logical_run_key","domain","requester_ref","protocol","protocol_hash","agreement","agreement_hash",
        "algorithm_digest","grant_refs","resource_ref","resource_hash","output_schema"}

class DomainExecutor:
    def __init__(self,runtime,domain,owners,policy,resource_check,clock=time.time):
        self.runtime=runtime;self.domain=domain;self.owners=owners;self.policy=policy;self.resource_check=resource_check;self.clock=clock
        self.ledger=Ledger(runtime/"domain-private"/(domain+".sqlite"),clock)
        self.lock=threading.RLock();self.epoch=uuid.uuid4().hex;self.hook=lambda stage:None
        self.views={}
        self.loaded_build=project_code_digest(ROOT)
    def _validate(self,manifest,actor):
        if project_code_digest(ROOT)!=self.loaded_build:raise ExecutionError("LOADED_CODE_CHANGED")
        if not isinstance(manifest,dict) or set(manifest)!=FIELDS:raise ExecutionError("MANIFEST_REJECTED")
        if manifest["domain"]!=self.domain or actor.get("subject")!=manifest["requester_ref"] or "RESEARCHER" not in actor.get("roles",[]):raise ExecutionError("EXECUTOR_NOT_AUTHORIZED")
        for field in ["task_id","attempt_id","logical_run_key"]:
            if not isinstance(manifest[field],str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",manifest[field]):raise ExecutionError("MANIFEST_REJECTED")
        if (manifest["algorithm_digest"]!=algorithm_contract()["digest"] or manifest["protocol"]["algorithm_digest"]!=manifest["algorithm_digest"] or
            manifest["protocol_hash"]!=digest(manifest["protocol"]) or manifest["agreement_hash"]!=digest(manifest["agreement"]) or
            manifest["output_schema"]!="domain-mean/1" or manifest["protocol"].get("owner_ref")!=actor["subject"]):raise ExecutionError("MANIFEST_REJECTED")
        refs=manifest["grant_refs"]
        if not isinstance(refs,list) or not 3<=len(refs)<=12:raise ExecutionError("CELL_NOT_RELEASABLE")
        people=set();grants=set()
        for ref in refs:
            if not isinstance(ref,dict) or set(ref)!={"person","grant_id","grant_revision"}:raise ExecutionError("MANIFEST_REJECTED")
            person=ref["person"]
            if type(person)!=int or person not in self.owners or (person%2==1)!=(self.domain=="odd") or person in people or ref["grant_id"] in grants:
                raise ExecutionError("SUBJECT_MAPPING_REJECTED")
            people.add(person);grants.add(ref["grant_id"])
    def _authorize(self,manifest,ref,operation):
        person=ref["person"];node=PersonalNode(self.runtime,person)
        authority=GrantAuthority(node,self.owners[person],self.policy,self.clock)
        authority.check(ref["grant_id"],ref["grant_revision"],manifest["requester_ref"],self.domain,
                        manifest["protocol_hash"],manifest["agreement_hash"],operation)
        return node,authority
    def _boundary(self,manifest,started):
        if time.monotonic()-started>=30:raise ExecutionError("EXECUTION_TIMEOUT")
        if self.resource_check(manifest) is not True:raise ExecutionError("RESOURCE_UNAVAILABLE")
        for ref in manifest["grant_refs"]:self._authorize(manifest,ref,"compute")
    def prepare(self,manifest,actor):
        """I-09: native rows stay in this trusted process; callers get opaque handles."""
        self._validate(manifest,actor)
        if not self.lock.acquire(blocking=False):raise ExecutionError("DOMAIN_BUSY")
        prep_id='PREP-'+manifest['task_id'];finished=False
        try:
            with database(self.ledger.path) as conn,transaction(conn):
                previous=self.ledger.latest(conn,prep_id)
                self.ledger.append(conn,prep_id,'VIEW_PREPARATION_STARTED',{'manifest':manifest,'state':'PREPARING',
                    'epoch':self.epoch,'pid':os.getpid(),'pid_created':psutil.Process().create_time()},previous['revision'] if previous else 0)
            started=time.monotonic();self._boundary(manifest,started);handles=[]
            for ref in manifest["grant_refs"]:
                node,authority=self._authorize(manifest,ref,"project_to_executor")
                handle="VIEW-"+digest([manifest,node.node_id,self.epoch])
                if handle not in self.views:
                    view=node.snapshot(manifest["protocol"]["as_of"])
                    usage_id="USE-"+manifest["task_id"]
                    def usage(conn):
                        return authority.ledger.append(conn,usage_id,"RESEARCH_VIEW_READ",{"task_id":manifest["task_id"],"grant_id":ref["grant_id"],
                            "grant_revision":ref["grant_revision"],"snapshot_digest":view["digest"],"as_of":view["as_of"],
                            "mapping_version":"fixed-AST-U-L/1","temporal_mode":"AS_KNOWN","availability_basis":"adapter-observed-complete-import",
                            "input_refs":[{k:r[k] for k in ["observation_id","revision","source_ref","source_sha256","available_at"]} for r in view["rows"]]},0)
                    authority.ledger.command(self.domain,"record-read",usage_id,manifest["logical_run_key"],{"view_digest":view["digest"]},usage)
                    if view["status"]!="READY":raise ExecutionError("RESEARCH_VIEW_INCOMPLETE")
                    self.views[handle]={"manifest_hash":digest(manifest),"person":ref["person"],
                        "view":{"subject_ref":node.node_id,"rows":[{k:r[k] for k in ["observation_id","value","unit"]} for r in view["rows"]]}}
                handles.append(handle)
            self._boundary(manifest,started)
            finished=True
            return {"task_id":manifest["task_id"],"domain":self.domain,"manifest_hash":digest(manifest),"view_handles":handles}
        except Exception:raise ExecutionError("VIEW_NOT_PREPARED") from None
        finally:
            try:
                with database(self.ledger.path) as conn,transaction(conn):
                    current=self.ledger.latest(conn,prep_id)
                    if current and current['epoch']==self.epoch and current['state']=='PREPARING':
                        self.ledger.append(conn,prep_id,'VIEW_PREPARATION_FINISHED',{**current,'state':'READY' if finished else 'QUARANTINED'},current['revision'])
            finally:self.lock.release()
    def execute(self,manifest,actor,view_handles=None):
        self._validate(manifest,actor)
        if view_handles is None:view_handles=self.prepare(manifest,actor)["view_handles"]
        expected=["VIEW-"+digest([manifest,PersonalNode(self.runtime,r["person"]).node_id,self.epoch]) for r in manifest["grant_refs"]]
        if view_handles!=expected or any(h not in self.views for h in expected):raise ExecutionError("PREPARED_VIEW_REQUIRED")
        if not self.lock.acquire(blocking=False):raise ExecutionError("DOMAIN_BUSY")
        object_id="EXEC-"+manifest["task_id"];manifest_hash=digest(manifest);started=time.monotonic()
        try:
            previous=self.ledger.get(object_id)
            if previous:
                if previous["manifest_hash"]!=manifest_hash:raise ExecutionError("MANIFEST_CONFLICT")
                if previous["state"]=="COMPLETED":
                    self._boundary(manifest,started)
                    return self.ledger.get("CONTRIBUTION-"+manifest["task_id"])["envelope"]
                raise ExecutionError("PREVIOUS_ATTEMPT_NOT_REPLAYABLE")
            # Validate the entire permitted set before the first observation read.
            self._boundary(manifest,started)
            with database(self.ledger.path) as conn,transaction(conn):
                self.ledger.append(conn,object_id,"EXECUTION_STARTED",{"task_id":manifest["task_id"],"attempt_id":manifest["attempt_id"],
                    "manifest_hash":manifest_hash,"manifest":manifest,"state":"RUNNING","epoch":self.epoch,"pid":os.getpid(),
                    "pid_created":psutil.Process(os.getpid()).create_time()},0)
            views=[self.views[h]["view"] for h in view_handles]
            self.hook("AFTER_VIEWS")
            self._boundary(manifest,started)
            result=guarded_call(domain_result,views,self.domain);validate_domain(result)
            self.hook("BEFORE_EXIT")
            self._boundary(manifest,started)
            envelope={"task_id":manifest["task_id"],"attempt_id":manifest["attempt_id"],"logical_run_key":manifest["logical_run_key"],
                      "domain":self.domain,"manifest_hash":manifest_hash,"payload":result,"gate_state":"DOMAIN_CHECKED","digest":digest(result)}
            with database(self.ledger.path) as conn,transaction(conn):
                self.ledger.append(conn,"CONTRIBUTION-"+manifest["task_id"],"DOMAIN_RESULT_QUARANTINED",{"envelope":envelope},0)
                current=self.ledger.latest(conn,object_id)
                self.ledger.append(conn,object_id,"EXECUTION_FINISHED",{**current,"state":"COMPLETED"},current["revision"])
            return envelope
        except Exception:
            current=self.ledger.get(object_id)
            if current and current["state"]=="RUNNING" and current["epoch"]==self.epoch:
                with database(self.ledger.path) as conn,transaction(conn):
                    current=self.ledger.latest(conn,object_id)
                    self.ledger.append(conn,object_id,"EXECUTION_NOT_RELEASABLE",{**current,"state":"QUARANTINED","reason_code":"EXECUTION_NOT_RELEASABLE"},current["revision"])
            raise ExecutionError("EXECUTION_NOT_RELEASABLE") from None
        finally:self.lock.release()
    def status(self,task_id,actor):
        record=self.ledger.get("EXEC-"+task_id) or self.ledger.get('PREP-'+task_id)
        if not record or record["manifest"]["requester_ref"]!=actor.get("subject"):raise ExecutionError("NOT_AUTHORIZED")
        state=record["state"]
        if state in {"RUNNING","PREPARING"} and record["epoch"]!=self.epoch:state="INTERRUPTED_PROCESS_RESTART"
        return {"task_id":task_id,"domain":self.domain,"state":state,"pid":record["pid"]}
    def stop_status(self,grant_id):
        for record in self.ledger.objects("EXEC-")+self.ledger.objects('PREP-'):
            if not any(ref["grant_id"]==grant_id for ref in record["manifest"]["grant_refs"]):continue
            if record["state"] in {"RUNNING","PREPARING"}:
                try:
                    process=psutil.Process(record["pid"])
                    if abs(process.create_time()-record.get("pid_created",0))<.01:return "UNKNOWN_STOP"
                except psutil.NoSuchProcess:pass
        return "STOPPED"
