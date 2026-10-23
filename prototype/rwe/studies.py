"""Immutable protocol versions, invitation references and resource commitments.

This store contains no observation values and is NOT a grant authority.
"""
import time
import uuid
from datetime import datetime,timezone
from .contracts import algorithm_contract,DEFINITION
from .grants import OPS
from .ledger import Ledger,Conflict
from .ptds_node import digest,instant

class StudyError(ValueError):pass

class StudyService:
    def __init__(self,runtime,principals,clock=time.time):
        self.ledger=Ledger(runtime/"collaboration.sqlite",clock);self.clock=clock
        self.principals={p["subject"]:p for p in principals}
    def create(self,actor,payload,key):
        fields={"question","confirmed","as_of","materials","reviewer_ref","resource_ref","condition_known","expected_revision"}
        if "RESEARCHER" not in actor["roles"]:raise StudyError("NOT_AUTHORIZED")
        if set(payload)!=fields or payload["confirmed"] is not True or payload["expected_revision"]!=0:raise StudyError("FIXED_TEMPLATE_CONFIRMATION_REQUIRED")
        if not isinstance(payload["question"],str) or not 1<=len(payload["question"].strip())<=1000:raise StudyError("QUESTION_INVALID")
        if type(payload["condition_known"])!=bool:raise StudyError("CONDITION_INVALID")
        if payload["materials"] not in {"SIMULATED_PUBLIC","INTERNAL"}:raise StudyError("MATERIALS_UNSUPPORTED")
        try:
            if instant(payload["as_of"]).timestamp()>self.clock():raise ValueError()
        except ValueError as error:raise StudyError("FREEZE_TIME_INVALID") from error
        reviewer=payload["reviewer_ref"];provider=payload["resource_ref"]
        if reviewer is not None and "REVIEWER" not in self.principals.get(reviewer,{}).get("roles",[]):raise StudyError("REVIEWER_UNVERIFIED")
        if "RESOURCE" not in self.principals.get(provider,{}).get("roles",[]):raise StudyError("RESOURCE_PARTY_UNVERIFIED")
        def action(conn):
            study_id="S-"+uuid.uuid4().hex;algorithm=algorithm_contract()
            protocol={"study_id":study_id,"revision":1,"owner_ref":actor["subject"],"question":payload["question"],
                      "analysis_kind":"DESCRIPTIVE_SYNTHETIC","population_rule":"EXPLICIT_CONSENTED_SYNTHETIC_PERSONS",
                      "fields":["AST"],"unit":"U/L","time_window":["2026-10-01","2026-10-07"],
                      "as_of":payload["as_of"],"temporal_mode":"AS_KNOWN","algorithm_id":algorithm["id"],
                      "algorithm_digest":algorithm["digest"],"algorithm_implementation_state":algorithm["implementation_state"],
                      "output_schema":"subject-mean-result/1","missing_rule":"REJECT_INCOMPLETE_SUBJECT",
                      "confirmed_at":self.clock(),"question_is_description_not_free_program":True}
            agreement={"materials":payload["materials"],"reviewer_ref":reviewer,"resource_ref":provider,
                       "condition_known":payload["condition_known"],"operations":OPS,
                       "audience_refs":["local-simulated-public" if payload["materials"]=="SIMULATED_PUBLIC" else "local-simulated-internal"],
                       "valid_until":self.clock()+3600,
                       "obligations":{"responsible_ref":actor["subject"],"materials":["protocol","released_summary"],
                           "deadline_seconds_after_commit":60,"mode":"SIMULATED_ONLY","failure":"RECORD_UNFULFILLED_NO_AUTO_DISCLOSURE"}}
            study={"study_id":study_id,"owner_ref":actor["subject"],"resource_ref":provider,"reviewer_ref":reviewer,
                   "protocol":protocol,"protocol_hash":digest(protocol),"agreement":agreement,"agreement_hash":digest(agreement),"state":"CONFIRMED"}
            return self.ledger.append(conn,study_id,"PROTOCOL_CONFIRMED",study,0)
        return self.ledger.command(actor["subject"],"create-protocol","new",key,payload,action)
    def get(self,actor,study_id):
        study=self.ledger.get(study_id)
        if not study or actor["subject"] not in {study.get("owner_ref"),study.get("resource_ref"),study.get("reviewer_ref")}:
            raise StudyError("NOT_AUTHORIZED")
        return study
    def list(self,actor):
        return [s for s in self.ledger.objects("S-") if actor["subject"] in {s.get("owner_ref"),s.get("resource_ref"),s.get("reviewer_ref")}]
    @staticmethod
    def resource_id(study):return "RC-"+study["study_id"]+"-v"+str(study["revision"])
    def revise(self,actor,study_id,payload,key):
        fields={"expected_revision","confirmed","question","materials","reviewer_ref","condition_known"}
        if set(payload)!=fields or payload["confirmed"] is not True:raise StudyError("REVISION_CONFIRMATION_REQUIRED")
        if payload["materials"] not in {"SIMULATED_PUBLIC","INTERNAL"} or type(payload["condition_known"])!=bool:raise StudyError("TERMS_UNSUPPORTED")
        if not isinstance(payload["question"],str) or not 1<=len(payload["question"].strip())<=1000:raise StudyError("QUESTION_INVALID")
        reviewer=payload["reviewer_ref"]
        if reviewer is not None and "REVIEWER" not in self.principals.get(reviewer,{}).get("roles",[]):raise StudyError("REVIEWER_UNVERIFIED")
        def action(conn):
            study=self.ledger.latest(conn,study_id)
            if not study or study["owner_ref"]!=actor["subject"]:raise StudyError("NOT_AUTHORIZED")
            if study["revision"]!=payload["expected_revision"]:raise Conflict("REVISION_CONFLICT")
            if self.clock()>=study["agreement"]["valid_until"]:raise StudyError("AGREEMENT_EXPIRED")
            protocol={**study["protocol"],"question":payload["question"],"revision":study["revision"]+1,
                      "confirmed_at":self.clock(),"supersedes_protocol_hash":study["protocol_hash"]}
            agreement={**study["agreement"],"reviewer_ref":reviewer,"materials":payload["materials"],
                       "condition_known":payload["condition_known"],
                       "audience_refs":["local-simulated-public" if payload["materials"]=="SIMULATED_PUBLIC" else "local-simulated-internal"]}
            return self.ledger.append(conn,study_id,"PROTOCOL_RECONFIRMED",{**study,"protocol":protocol,"agreement":agreement,
                "protocol_hash":digest(protocol),"agreement_hash":digest(agreement),"reviewer_ref":reviewer},study["revision"])
        return self.ledger.command(actor["subject"],"revise",study_id,key,payload,action)
    def accept_resource(self,actor,study_id,expected_revision,agreement_hash,key):
        study=self.get(actor,study_id)
        if actor["subject"]!=study["resource_ref"] or "RESOURCE" not in actor["roles"]:raise StudyError("NOT_AUTHORIZED")
        if expected_revision!=study["revision"] or agreement_hash!=study["agreement_hash"]:raise Conflict("RESOURCE_TERMS_CHANGED")
        if self.clock()>=study["agreement"]["valid_until"]:raise StudyError("AGREEMENT_EXPIRED")
        resource_id=self.resource_id(study)
        payload={"study_id":study_id,"expected_revision":expected_revision,"agreement_hash":agreement_hash}
        def action(conn):
            return self.ledger.append(conn,resource_id,"RESOURCE_ACCEPTED",{"commitment_id":resource_id,"study_id":study_id,
                "provider_ref":actor["subject"],"protocol_hash":study["protocol_hash"],"agreement_hash":agreement_hash,
                "algorithm_digest":study["protocol"]["algorithm_digest"],"executor_refs":["odd","even"],
                "quota":{"max_tasks":2,"max_seconds_per_task":30,"gpu":False},"expires_at":study["agreement"]["valid_until"],"state":"ACTIVE"},0)
        return self.ledger.command(actor["subject"],"resource",resource_id,key,payload,action)
    def invite(self,actor,study_id,person,expected_revision,key,node_client,session):
        study=self.get(actor,study_id)
        if actor["subject"]!=study["owner_ref"] or type(person)!=int or not 1<=person<=24:raise StudyError("NOT_AUTHORIZED")
        if study["revision"]!=expected_revision:raise Conflict("REVISION_CONFLICT")
        request_id="RQ-"+uuid.uuid5(uuid.NAMESPACE_URL,study_id+":"+str(person)+":"+key).hex
        payload={"study_id":study_id,"person":person,"expected_revision":expected_revision}
        def action(conn):
            response=node_client.call(person,"/rwe/v1/access-requests",{"request_id":request_id,"protocol":study["protocol"],
                "agreement":study["agreement"],"deadline":study["agreement"]["valid_until"]},session,key)
            reference={"request_id":request_id,"study_id":study_id,"person":person,"owner_ref":actor["subject"],
                       "authority_ref":f"PN-SYN-{person:02}","state_at_creation":response["state"],"not_grant_authority":True,
                       "protocol_hash":study["protocol_hash"],"agreement_hash":study["agreement_hash"]}
            return self.ledger.append(conn,request_id,"REQUEST_REFERENCE",reference,0)
        return self.ledger.command(actor["subject"],"invite",study_id,key,payload,action)
    def request_refs(self,actor,study_id):
        study=self.get(actor,study_id)
        if actor["subject"]!=study["owner_ref"]:raise StudyError("NOT_AUTHORIZED")
        return [r for r in self.ledger.objects("RQ-") if r["study_id"]==study_id]
