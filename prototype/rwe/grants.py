"""Personal-node ResearchGrant authority, independent of OPA and coordination.

All changes are append-only and transactional in this node's research.sqlite.
Caller identity must be verified by the transport before invoking these methods.
"""
import re
import time
import uuid
import httpx
from .ledger import Ledger,Conflict
from .ptds_node import digest
from .isolation import safe_path

OPS=["compute","project_to_executor","release_to_audience","view_summary"]
class GrantError(ValueError):pass

class OPAPolicy:
    def __init__(self,port):
        self.url=f"http://127.0.0.1:{port}/v1/data/rwe/decision"
        self.client=httpx.Client(trust_env=False,timeout=3)
    def __call__(self,facts):
        try:
            response=self.client.post(self.url,json={"input":facts});response.raise_for_status()
            decision=response.json().get("result")
            if decision not in {"ALLOW","DENY","PENDING"}:raise ValueError()
            return decision
        except Exception as error:raise GrantError("POLICY_UNAVAILABLE") from error

def scope_supported(protocol,agreement):
    try:
        return (protocol["algorithm_id"]=="subject-mean/1" and bool(re.fullmatch(r"[0-9a-f]{64}",protocol["algorithm_digest"])) and
                protocol["fields"]==["AST"] and protocol["temporal_mode"]=="AS_KNOWN" and
                protocol["time_window"]==["2026-10-01","2026-10-07"] and agreement["operations"]==OPS and
                agreement["materials"] in {"SIMULATED_PUBLIC","INTERNAL"} and
                agreement["audience_refs"] in [["local-simulated-public"],["local-simulated-internal"]] and
                (agreement["materials"]=="SIMULATED_PUBLIC")== (agreement["audience_refs"]==["local-simulated-public"]) and
                type(agreement["condition_known"])==bool and type(agreement["valid_until"]) in {int,float})
    except (KeyError,TypeError):return False

class GrantAuthority:
    def __init__(self,node,owner_ref,policy,clock=time.time):
        self.node=node;self.owner=owner_ref;self.policy=policy;self.clock=clock
        node.context() # Verify SYNTHETIC config only; does not read observations.
        self.ledger=Ledger(safe_path(node.root/"research.sqlite",node.root),clock)
    def owner_only(self,actor):
        if actor!=self.owner:raise GrantError("NOT_AUTHORIZED")
    def set_rule(self,actor,enabled,materials,reviewer,expected,key):
        self.owner_only(actor)
        if type(enabled)!=bool or materials not in {"SIMULATED_PUBLIC","INTERNAL"}:raise GrantError("RULE_INVALID")
        payload={"enabled":enabled,"materials":materials,"reviewer_ref":reviewer,"expected_revision":expected}
        return self.ledger.command(actor,"rule","RULE",key,payload,
            lambda conn:self.ledger.append(conn,"RULE","RULE_CHANGED",{k:v for k,v in payload.items() if k!="expected_revision"},expected))
    def _policy(self,request,*,enabled=True,materials=None):
        agreement=request["agreement"];protocol=request["protocol"]
        facts={"synthetic":True,"identity_verified":True,"scope_supported":scope_supported(protocol,agreement),
               "condition_known":agreement.get("condition_known",False),"materials":agreement.get("materials"),
               "required_materials":materials or agreement.get("materials"),"auto_enabled":enabled}
        try:return self.policy(facts)
        except Exception as error:raise GrantError("POLICY_UNAVAILABLE") from error
    def request(self,actor,request_id,protocol,agreement,deadline,key):
        if not re.fullmatch(r"RQ-[A-Za-z0-9_-]{1,80}",request_id) or actor!=protocol.get("owner_ref"):raise GrantError("REQUEST_REJECTED")
        payload={"request_id":request_id,"requester_ref":actor,"owner_ref":self.owner,"node_id":self.node.node_id,
                 "protocol":protocol,"agreement":agreement,"deadline":deadline,"state":"PENDING","delivery":"SENT"}
        def action(conn):
            if not self.clock()<deadline<=agreement.get("valid_until",0):raise GrantError("REQUEST_EXPIRED")
            request=self.ledger.append(conn,request_id,"REQUESTED",payload,0)
            rule=self.ledger.latest(conn,"RULE")
            if rule and rule["enabled"] and rule["reviewer_ref"]==agreement.get("reviewer_ref"):
                decision=self._policy(request,materials=rule["materials"])
                if decision=="ALLOW":return self._issue(conn,request,automatic=True)
                # A policy conflict or unknown fact does not become consent.
            return request
        return self.ledger.command(actor,"request",request_id,key,payload,action)
    def _issue(self,conn,request,automatic=False):
        agreement=request["agreement"];protocol=request["protocol"]
        if self.clock()>=min(request["deadline"],agreement["valid_until"]):raise GrantError("REQUEST_EXPIRED")
        grant_id="RG-"+uuid.uuid5(uuid.NAMESPACE_URL,self.node.node_id+":"+request["request_id"]).hex
        grant={"grant_id":grant_id,"node_id":self.node.node_id,"owner_ref":self.owner,"requester_ref":request["requester_ref"],
               "executor_ref":"odd" if self.node.person%2 else "even","protocol_hash":digest(protocol),"agreement_hash":digest(agreement),
               "operations":agreement["operations"],"fields":protocol["fields"],"as_of":protocol["as_of"],
               "time_window":protocol["time_window"],"temporal_mode":protocol["temporal_mode"],
               "algorithm_digest":protocol["algorithm_digest"],"issued_at":self.clock(),"expires_at":agreement["valid_until"],
               "state":"ACTIVE","request_id":request["request_id"],"reviewer_ref":agreement.get("reviewer_ref"),
               "audience_refs":agreement["audience_refs"],"automatic":automatic}
        grant=self.ledger.append(conn,grant_id,"GRANT_ISSUED",grant,0)
        return self.ledger.append(conn,request["request_id"],"REQUEST_APPROVED",{**request,"state":"APPROVED","grant":grant},request["revision"])
    def request_status(self,actor,request_id):
        record=self.ledger.get(request_id)
        if not record or actor not in {self.owner,record.get("requester_ref")}:raise GrantError("NOT_AUTHORIZED")
        if record["state"]=="PENDING" and self.clock()>=record["deadline"]:
            return {**record,"state":"EXPIRED_NO_RESPONSE"}
        if "grant" in record:
            grant=self.ledger.get(record["grant"]["grant_id"])
            if grant and grant["state"]=="ACTIVE" and self.clock()>=grant["expires_at"]:grant={**grant,"state":"EXPIRED"}
            return {**record,"grant_current":grant}
        return record
    def decide(self,actor,request_id,decision,expected,key,reason=None,counter=None):
        self.owner_only(actor)
        if decision not in {"APPROVE","DECLINE","COUNTERPROPOSE"}:raise GrantError("DECISION_INVALID")
        if reason is not None and (not isinstance(reason,str) or len(reason)>300):raise GrantError("REASON_INVALID")
        payload={"decision":decision,"expected_revision":expected,"reason":reason,"counter":counter}
        def action(conn):
            request=self.ledger.latest(conn,request_id)
            if not request or request["state"]!="PENDING" or self.clock()>=request["deadline"]:raise GrantError("REQUEST_NOT_PENDING")
            if request["revision"]!=expected:raise Conflict("REVISION_CONFLICT")
            if decision=="APPROVE":
                verdict=self._policy(request)
                if verdict=="ALLOW":return self._issue(conn,request)
                return self.ledger.append(conn,request_id,"CONDITION_UNSATISFIED",{**request,"state":"PENDING","policy_decision":verdict},expected)
            if decision=="COUNTERPROPOSE":
                if not isinstance(counter,dict):raise GrantError("COUNTER_REQUIRED")
                updated={**request,"state":"COUNTERPROPOSED","counter":counter}
            else:updated={**request,"state":"DECLINED","reason":reason}
            return self.ledger.append(conn,request_id,"REQUEST_DECIDED",updated,expected)
        return self.ledger.command(actor,"decision",request_id,key,payload,action)
    def check(self,grant_id,revision,requester,executor,protocol_hash,agreement_hash,operation):
        if not isinstance(grant_id,str) or not grant_id.startswith("RG-"):raise GrantError("RESEARCH_GRANT_REQUIRED")
        grant=self.ledger.get(grant_id)
        if (not grant or grant.get("state")!="ACTIVE" or self.clock()>=grant["expires_at"] or
                grant["revision"]!=revision or grant["requester_ref"]!=requester or grant["executor_ref"]!=executor or
                grant["protocol_hash"]!=protocol_hash or grant["agreement_hash"]!=agreement_hash or
                operation not in grant["operations"] or grant["owner_ref"]!=self.owner or grant["node_id"]!=self.node.node_id):
            raise GrantError("RESEARCH_GRANT_REJECTED")
        # OPA is required at every computation/release boundary; no cached allow.
        request=self.ledger.get(grant["request_id"])
        if not request or self._policy(request)!="ALLOW":raise GrantError("POLICY_NOT_ALLOWED")
        return grant
    def revoke(self,actor,grant_id,expected,key):
        self.owner_only(actor)
        def action(conn):
            grant=self.ledger.latest(conn,grant_id)
            if not grant or grant.get("owner_ref")!=actor:raise GrantError("NOT_AUTHORIZED")
            if grant["revision"]!=expected:raise Conflict("REVISION_CONFLICT")
            return self.ledger.append(conn,grant_id,"GRANT_REVOKED",{**grant,"state":"REVOKED","local_revoked":True,
                     "revoked_at":self.clock(),"release_barrier":"PENDING","stop_state":"REQUESTED"},expected)
        return self.ledger.command(actor,"revoke",grant_id,key,{"expected_revision":expected},action)
