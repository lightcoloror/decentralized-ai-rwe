"""One local release authority: append-only barrier/commit ordering, not consensus.

The demo intentionally permits only one distinct aggregate disclosure per isolated
run, including review disclosure. This conservative gate covers the local visible
query history; it is NOT a general anonymization or anti-collusion guarantee.
"""
import time
import uuid
from decimal import Decimal,localcontext
from .database import database
from .fixed_algorithm import number
from .ledger import Ledger,Conflict
from .ptds_node import digest

class ReleaseError(ValueError):pass

def validate_artifact(artifact):
    fields={"schema_id","subject_count","subject_sum","mean","unit"}
    if not isinstance(artifact,dict) or set(artifact)!=fields or artifact["schema_id"]!="subject-mean-result/1" or artifact["unit"]!="U/L":raise ReleaseError("RESULT_SCHEMA_REJECTED")
    count=artifact["subject_count"]
    if type(count)!=int or not 6<=count<=24:raise ReleaseError("RESULT_CELL_REJECTED")
    try:
        with localcontext() as context:
            context.prec=50
            if abs(number(artifact["mean"])-number(artifact["subject_sum"])/Decimal(count))>Decimal("1e-9"):raise ValueError()
    except ValueError:raise ReleaseError("RESULT_NUMERIC_REJECTED") from None

class ReleaseAuthority:
    def __init__(self,runtime,clock=time.time):self.ledger=Ledger(runtime/"release.sqlite",clock);self.clock=clock
    def _budget(self,conn,result_hash,claim=False):
        budget=self.ledger.latest(conn,"DISCLOSURE-BUDGET")
        if budget and budget["result_hash"]!=result_hash:raise ReleaseError("QUERY_COMBINATION_BLOCKED")
        if claim and not budget:budget=self.ledger.append(conn,"DISCLOSURE-BUDGET","DISCLOSURE_CLAIMED",{"result_hash":result_hash},0)
        return budget["revision"] if budget else 0
    def disclose_for_review(self,reviewer,task_id,artifact,key):
        validate_artifact(artifact);result_hash=digest(artifact)
        def action(conn):
            self._budget(conn,result_hash,True)
            return {"task_id":task_id,"reviewer_ref":reviewer,"result_hash":result_hash,"artifact":artifact,"scope":"REVIEW_SUMMARY_ONLY"}
        return self.ledger.command(reviewer,"review-disclosure",task_id,key,{"result_hash":result_hash},action)
    def prepare(self,requester,task_id,artifact,audience,permits,review_ok,key,materials=None):
        validate_artifact(artifact)
        if not review_ok:raise ReleaseError("AGREED_REVIEW_NOT_COMPLETE")
        if not isinstance(audience,list) or not audience or requester not in audience or len(set(audience))!=len(audience):raise ReleaseError("AUDIENCE_REJECTED")
        result_hash=digest(artifact);audience_hash=digest(audience)
        release_id="REL-"+uuid.uuid5(uuid.NAMESPACE_URL,task_id).hex
        delivery_id="DEL-"+uuid.uuid5(uuid.NAMESPACE_URL,release_id).hex
        if materials is not None and (not isinstance(materials,dict) or set(materials)!={"protocol","agreement_hash"}):raise ReleaseError("MATERIALS_REJECTED")
        materials_hash=digest(materials)
        payload={"task_id":task_id,"result_hash":result_hash,"audience":audience,"permits":permits,"review_ok":review_ok,"materials_hash":materials_hash}
        def action(conn):
            previous=self.ledger.latest(conn,release_id)
            if previous:
                if previous["result_hash"]!=result_hash or previous["audience_hash"]!=audience_hash or previous["requester_ref"]!=requester:
                    raise ReleaseError("PREPARED_CONTENT_CHANGED")
                if previous.get('materials_hash')!=materials_hash:raise ReleaseError('PREPARED_MATERIALS_CHANGED')
                if previous["state"]=="COMMITTED":return previous
            if len(permits)!=artifact["subject_count"] or len({p.get("node_id") for p in permits})!=len(permits) or len({p.get("grant_id") for p in permits})!=len(permits):
                raise ReleaseError("CONTRIBUTOR_PERMITS_INCOMPLETE")
            for permit in permits:
                fields={"permit_id","node_id","grant_id","grant_revision","task_id","result_hash","audience_hash","expires_at","single_use"}
                if (set(permit)!=fields or permit["task_id"]!=task_id or permit["result_hash"]!=result_hash or permit["audience_hash"]!=audience_hash or
                    permit["single_use"] is not True or type(permit["grant_revision"])!=int or self.clock()>=permit["expires_at"]):raise ReleaseError("PERMIT_REJECTED")
                if self.ledger.latest(conn,"USED-"+permit["permit_id"]):raise ReleaseError("PERMIT_ALREADY_CONSUMED")
                barrier=self.ledger.latest(conn,"BARRIER-"+permit["grant_id"])
                if barrier and barrier["grant_revision"]>permit["grant_revision"]:raise ReleaseError("REVOCATION_BARRIER")
            version=self._budget(conn,result_hash)
            if previous and previous["permits"]==permits and previous["query_version"]==version:return previous
            prepared={"release_id":release_id,"delivery_id":delivery_id,"task_id":task_id,"requester_ref":requester,
                "artifact":artifact,"result_hash":result_hash,"audience":audience,"audience_hash":audience_hash,
                "permits":permits,"query_version":version,"state":"PREPARED","prepared_at":self.clock()}
            prepared.update(materials=materials,materials_hash=materials_hash)
            return self.ledger.append(conn,release_id,"RELEASE_PREPARED",prepared,previous["revision"] if previous else 0)
        return self.ledger.command(requester,"prepare-release",release_id,key,payload,action)
    def barrier(self,grant_id,grant_revision,key):
        if not grant_id.startswith("RG-") or type(grant_revision)!=int or grant_revision<2:raise ReleaseError("BARRIER_REJECTED")
        object_id="BARRIER-"+grant_id
        def action(conn):
            previous=self.ledger.latest(conn,object_id)
            if previous and previous["grant_revision"]>=grant_revision:return previous
            seq=conn.execute("SELECT COALESCE(MAX(seq),0)+1 FROM events").fetchone()[0]
            return self.ledger.append(conn,object_id,"REVOCATION_BARRIER_COMMITTED",{"grant_id":grant_id,"grant_revision":grant_revision,
                "barrier_seq":seq,"release_barrier_ack":True,"at":self.clock()},previous["revision"] if previous else 0)
        return self.ledger.command("node-authority","barrier",object_id,key,{"grant_revision":grant_revision},action)
    def commit(self,requester,release_id,key,verify_permit):
        initial=self.ledger.get(release_id)
        if not initial or initial["requester_ref"]!=requester:raise ReleaseError("NOT_AUTHORIZED")
        # An already committed delivery remains a historical fact after revocation.
        # Retry returns its fixed ID without renewing permissions or consuming again.
        if initial["state"]=="COMMITTED":return initial
        for permit in initial["permits"]:
            try:valid=verify_permit(permit)
            except Exception:raise ReleaseError("PERMIT_AUTHORITY_UNAVAILABLE") from None
            if valid is not True:raise ReleaseError("PERMIT_AUTHORITY_REJECTED")
        def action(conn):
            prepared=self.ledger.latest(conn,release_id)
            if prepared["state"]=="COMMITTED":return prepared
            if prepared["revision"]!=initial["revision"] or prepared["result_hash"]!=digest(prepared["artifact"]):raise ReleaseError("PREPARE_CHANGED")
            version=self._budget(conn,prepared["result_hash"])
            if prepared["query_version"]!=version:raise ReleaseError("QUERY_LEDGER_CHANGED")
            for permit in prepared["permits"]:
                if self.clock()>=permit["expires_at"]:raise ReleaseError("PERMIT_EXPIRED")
                barrier=self.ledger.latest(conn,"BARRIER-"+permit["grant_id"])
                if barrier and barrier["grant_revision"]>permit["grant_revision"]:raise ReleaseError("REVOCATION_BARRIER")
                if self.ledger.latest(conn,"USED-"+permit["permit_id"]):raise ReleaseError("PERMIT_ALREADY_CONSUMED")
            self._budget(conn,prepared["result_hash"],True)
            for permit in prepared["permits"]:
                self.ledger.append(conn,"USED-"+permit["permit_id"],"PERMIT_CONSUMED",{"release_id":release_id},0)
            seq=conn.execute("SELECT COALESCE(MAX(seq),0)+1 FROM events").fetchone()[0]
            committed=self.ledger.append(conn,release_id,"RELEASE_COMMITTED",{**prepared,"state":"COMMITTED","commit_seq":seq,
                "committed_at":self.clock(),"delivery_state":"ACCESS_COMMITTED"},prepared["revision"])
            self.ledger.append(conn,prepared["delivery_id"],"DELIVERY_ACCESS_COMMITTED",{"release_id":release_id,"delivery_id":prepared["delivery_id"]},0)
            return committed
        return self.ledger.command(requester,"commit-release",release_id,key,{"release_id":release_id},action)
    def delivery(self,actor,delivery_id):
        reference=self.ledger.get(delivery_id)
        if not reference:raise ReleaseError("NOT_AUTHORIZED_OR_NOT_COMMITTED")
        committed=self.ledger.get(reference["release_id"])
        if not committed or committed["state"]!="COMMITTED" or actor not in committed["audience"]:raise ReleaseError("NOT_AUTHORIZED_OR_NOT_COMMITTED")
        ack=self.ledger.get("ACK-"+digest([actor,delivery_id]))
        return {"delivery_id":delivery_id,"release_commit_seq":committed["commit_seq"],"result_hash":committed["result_hash"],
                "artifact":committed["artifact"],"state":"DELIVERED" if ack else "ACCESS_COMMITTED_PENDING_ACK",
                "materials":committed.get("materials"),"materials_hash":committed.get("materials_hash"),
                "obligation_state":ack.get("obligation_state") if ack else ("UNFULFILLED_SIMULATED" if self.clock()>committed["committed_at"]+60 else "AWAITING_SIMULATED_RECEIPT"),
                "scope":"LOCAL_SIMULATED","delivered_at":ack["acknowledged_at"] if ack else None}
    def acknowledge(self,actor,delivery_id,result_hash,key,materials_hash=None):
        delivered=self.delivery(actor,delivery_id)
        if delivered["result_hash"]!=result_hash:raise ReleaseError("RECEIVED_CONTENT_MISMATCH")
        if delivered['materials'] is not None and materials_hash!=delivered['materials_hash']:raise ReleaseError('RECEIVED_MATERIALS_MISMATCH')
        object_id="ACK-"+digest([actor,delivery_id])
        def action(conn):
            existing=self.ledger.latest(conn,object_id)
            if existing:return existing
            return self.ledger.append(conn,object_id,"RECIPIENT_ACKNOWLEDGED",{"delivery_id":delivery_id,"recipient_ref":actor,
                "result_hash":result_hash,"materials_hash":materials_hash,"state":"DELIVERED","acknowledged_at":self.clock(),
                "obligation_state":"FULFILLED_SIMULATED" if delivered['materials'] is not None else "NO_MATERIALS_REQUIRED",
                "deadline_met":delivered['obligation_state']!='UNFULFILLED_SIMULATED'},0)
        return self.ledger.command(actor,"acknowledge",delivery_id,key,{"result_hash":result_hash,"materials_hash":materials_hash},action)
