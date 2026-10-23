"""Verified-user RPC operations on one of the two trusted personal-node hosts."""
from .grants import GrantAuthority,GrantError,OPAPolicy
from .identity import Identity
from .ledger import Conflict
from .native import verify_source
from .ptds_node import PersonalNode,now,digest
import time
import uuid
import httpx

class RPCError(ValueError):
    def __init__(self,code,status=403):super().__init__(code);self.code=code;self.status=status

class NodeAPI:
    def __init__(self,runtime,role,policy_port,*,enable_execution=False,app_port=None,service_token=None):
        self.runtime=runtime;self.role=role;self.identity=Identity(runtime);self.policy=OPAPolicy(policy_port)
        self.owners={p["person"]:p["subject"] for p in self.identity.settings["principals"] if p["person"] is not None}
        self.stage="P3" if enable_execution else "P2";self.executor=None
        self.client=httpx.Client(trust_env=False,timeout=3)
        self.app_url=f"http://127.0.0.1:{app_port}";self.service_token=service_token
        if enable_execution:
            from .executor import DomainExecutor
            def resource_check(manifest):
                try:
                    response=self.client.post(self.app_url+"/internal/resource/check",json={"domain":role,"manifest":manifest},
                        headers={"X-RWE-Service":service_token})
                    return response.status_code==200 and response.json().get("allowed") is True
                except Exception:return False
            self.executor=DomainExecutor(runtime,role,self.owners,self.policy,resource_check)
    def allowed_audience(self,grant):
        if grant["audience_refs"]==["local-simulated-public"]:
            return sorted(p["subject"] for p in self.identity.settings["principals"])
        if grant["audience_refs"]==["local-simulated-internal"]:
            audience=next(p["subject"] for p in self.identity.settings["principals"] if p["name"]=="audience")
            return sorted({grant["requester_ref"],audience})
        raise RPCError("AUDIENCE_REJECTED")
    def handle(self,path,payload,authorization,key):
        if not authorization.startswith("Bearer "):raise RPCError("AUTHENTICATION_REQUIRED",401)
        actor=self.identity.verify_access(authorization.removeprefix("Bearer "))
        person=payload.get("person")
        if type(person)!=int or person not in self.owners or (person%2==1)!=(self.role=="odd"):
            raise RPCError("NOT_AUTHORIZED")
        if path in {"/rwe/v1/executions","/rwe/v1/execution-status","/rwe/v1/views/prepare"}:
            if self.executor is None:raise RPCError("EXECUTION_NOT_ENABLED",404)
            from .executor import ExecutionError
            try:
                if path=="/rwe/v1/executions":
                    if set(payload)!={"person","manifest","view_handles"}:raise RPCError("FIELDS_INVALID",400)
                    envelope=self.executor.execute(payload["manifest"],actor,payload["view_handles"])
                    try:
                        response=self.client.post(self.app_url+"/rwe/v1/contributions",json={"domain":self.role,"envelope":envelope},
                            headers={"X-RWE-Service":self.service_token})
                        if response.status_code!=200:raise ValueError()
                        return response.json()
                    except Exception:raise RPCError("CONTRIBUTION_ACK_UNKNOWN",503) from None
                if path=="/rwe/v1/views/prepare":
                    if set(payload)!={"person","manifest"}:raise RPCError("FIELDS_INVALID",400)
                    return self.executor.prepare(payload["manifest"],actor)
                if set(payload)!={"person","task_id"}:raise RPCError("FIELDS_INVALID",400)
                return self.executor.status(payload["task_id"],actor)
            except ExecutionError:raise RPCError("EXECUTION_NOT_RELEASABLE",422) from None
        node=PersonalNode(self.runtime,person);owner=self.owners[person]
        owner_routes={"/rwe/v1/node","/lab/v1/imports","/rwe/v1/rules","/rwe/v1/decisions","/rwe/v1/revoke","/rwe/v1/owner","/rwe/v1/stop-status","/rwe/v1/own-observations"}
        if path in owner_routes and actor["subject"]!=owner:raise RPCError("NOT_AUTHORIZED")
        if path=="/rwe/v1/owner" and not node.root.exists():
            if set(payload)!={"person"}:raise RPCError("FIELDS_INVALID",400)
            return {"node_id":node.node_id,"native_count":0,"rule":None,"requests":[],"grants":[]}
        if path=="/rwe/v1/node":
            if set(payload)!={"person"}:raise RPCError("FIELDS_INVALID",400)
            from .dependencies import project_code_digest
            from .native import ROOT
            return {"node_id":node.node_id,"protocol_version":"rwe-lab/0.2","synthetic_only":True,
                    "ptds_commit":verify_source(),"build_digest":project_code_digest(ROOT),"adapter_version":"rwe-win/0.1",
                    "capabilities":["csv","provenance","research"],"authority_ref":node.node_id}
        if path=="/rwe/v1/own-observations":
            if set(payload)!={"person"}:raise RPCError("FIELDS_INVALID",400)
            if not node.root.exists():return {"rows":[],"excluded":[],"status":"EMPTY"}
            return node.snapshot(now())
        if path=="/lab/v1/imports":
            if set(payload)!={"person","fixture_id","sha256","confirmed","expected_revision"} or payload["confirmed"] is not True or payload["expected_revision"]!=0:
                raise RPCError("IMPORT_CONFIRMATION_REQUIRED",400)
            node.context(create=True);authority=GrantAuthority(node,owner,self.policy)
            return authority.ledger.command(actor["subject"],"fixture-import",node.node_id,key,payload,
                lambda conn:node.import_fixture(payload["fixture_id"],payload["sha256"],nature="SYNTHETIC"))
        # Owner rule setup and invitations create an EMPTY synthetic node only.
        # Invitation permission is the explicit closed synthetic directory; no
        # health criteria or pre-consent observation access is available.
        if path in {"/rwe/v1/rules","/rwe/v1/access-requests"}:node.context(create=True)
        authority=GrantAuthority(node,owner,self.policy)
        if path=="/rwe/v1/stop-status":
            if self.executor is None or set(payload)!={"person","grant_id"}:raise RPCError("FIELDS_INVALID",400)
            grant=authority.ledger.get(payload["grant_id"])
            if not grant or grant["owner_ref"]!=actor["subject"]:raise RPCError("NOT_AUTHORIZED")
            return {"grant_id":grant["grant_id"],"stop_state":self.executor.stop_status(grant["grant_id"])}
        if path=="/rwe/v1/grants/check":
            if self.executor is None:raise RPCError("EXECUTION_NOT_ENABLED",404)
            if set(payload)!={"person","grant_id","grant_revision","protocol_hash","agreement_hash","purpose"}:raise RPCError("FIELDS_INVALID",400)
            grant=authority.ledger.get(payload["grant_id"])
            if not grant:raise RPCError("NOT_AUTHORIZED")
            purpose=payload["purpose"]
            if purpose=="review_summary":
                if actor["subject"]!=grant.get("reviewer_ref"):raise RPCError("REVIEW_SCOPE_REQUIRED")
                operation="compute"
            elif purpose in {"compute","release_to_audience"}:
                if actor["subject"]!=grant["requester_ref"]:raise RPCError("NOT_AUTHORIZED")
                operation=purpose
            else:raise RPCError("OPERATION_NOT_ALLOWED")
            checked=authority.check(payload["grant_id"],payload["grant_revision"],grant["requester_ref"],self.role,
                payload["protocol_hash"],payload["agreement_hash"],operation)
            return {"allowed":True,"grant_id":checked["grant_id"],"revision":checked["revision"],"state":checked["state"]}
        if path=="/rwe/v1/releases/prepare":
            if self.executor is None:raise RPCError("EXECUTION_NOT_ENABLED",404)
            if set(payload)!={"person","grant_id","grant_revision","protocol_hash","agreement_hash","task_id","result_hash","audience"}:raise RPCError("FIELDS_INVALID",400)
            grant=authority.check(payload["grant_id"],payload["grant_revision"],actor["subject"],self.role,
                payload["protocol_hash"],payload["agreement_hash"],"release_to_audience")
            if payload["audience"]!=self.allowed_audience(grant):raise RPCError("AUDIENCE_REJECTED")
            execution=self.executor.ledger.get("EXEC-"+payload["task_id"])
            if not execution or execution["state"]!="COMPLETED" or not any(r["grant_id"]==grant["grant_id"] for r in execution["manifest"]["grant_refs"]):raise RPCError("CONTRIBUTION_NOT_COMPLETE")
            if not isinstance(payload["result_hash"],str) or len(payload["result_hash"])!=64:raise RPCError("RESULT_HASH_REJECTED")
            permit_id="RP-"+uuid.uuid5(uuid.NAMESPACE_URL,digest([grant["grant_id"],payload["task_id"],payload["result_hash"],key])).hex
            def issue(conn):
                permit={"permit_id":permit_id,"node_id":node.node_id,"grant_id":grant["grant_id"],"grant_revision":grant["revision"],
                    "task_id":payload["task_id"],"result_hash":payload["result_hash"],"audience_hash":digest(payload["audience"]),
                    "expires_at":min(time.time()+60,grant["expires_at"]),"single_use":True}
                authority.ledger.append(conn,permit_id,"RELEASE_PERMIT_PREPARED",{"permit":permit},0)
                return permit
            return authority.ledger.command(actor["subject"],"release-permit",grant["grant_id"],key,payload,issue)
        if path=="/rwe/v1/releases/validate":
            if self.executor is None or set(payload)!={"person","permit"}:raise RPCError("FIELDS_INVALID",400)
            permit=payload["permit"];record=authority.ledger.get(permit.get("permit_id",""))
            if not record or record["permit"]!=permit or time.time()>=permit["expires_at"]:raise RPCError("PERMIT_REJECTED")
            grant=authority.ledger.get(permit["grant_id"])
            if not grant:raise RPCError("PERMIT_REJECTED")
            authority.check(grant["grant_id"],permit["grant_revision"],actor["subject"],self.role,grant["protocol_hash"],grant["agreement_hash"],"release_to_audience")
            return {"valid":True,"permit_id":permit["permit_id"]}
        if path=="/rwe/v1/rules":
            if set(payload)!={"person","enabled","materials","reviewer_ref","expected_revision"}:raise RPCError("FIELDS_INVALID",400)
            return authority.set_rule(actor["subject"],payload["enabled"],payload["materials"],payload["reviewer_ref"],payload["expected_revision"],key)
        if path=="/rwe/v1/access-requests":
            if "RESEARCHER" not in actor["roles"] or set(payload)!={"person","request_id","protocol","agreement","deadline"}:
                raise RPCError("NOT_AUTHORIZED")
            return authority.request(actor["subject"],payload["request_id"],payload["protocol"],payload["agreement"],payload["deadline"],key)
        if path=="/rwe/v1/request-status":
            if set(payload)!={"person","request_id"}:raise RPCError("FIELDS_INVALID",400)
            return authority.request_status(actor["subject"],payload["request_id"])
        if path=="/rwe/v1/decisions":
            if set(payload)!={"person","request_id","decision","expected_revision","reason","counter"}:raise RPCError("FIELDS_INVALID",400)
            return authority.decide(actor["subject"],payload["request_id"],payload["decision"],payload["expected_revision"],key,payload["reason"],payload["counter"])
        if path=="/rwe/v1/revoke":
            if set(payload)!={"person","grant_id","expected_revision"}:raise RPCError("FIELDS_INVALID",400)
            return authority.revoke(actor["subject"],payload["grant_id"],payload["expected_revision"],key)
        if path=="/rwe/v1/owner":
            if set(payload)!={"person"}:raise RPCError("FIELDS_INVALID",400)
            return {"node_id":node.node_id,"native_count":node.native_count(),"rule":authority.ledger.get("RULE"),
                    "requests":[authority.request_status(actor["subject"],r["request_id"]) for r in authority.ledger.objects("RQ-")],
                    "grants":[{**g,"state":"EXPIRED" if g["state"]=="ACTIVE" and time.time()>=g["expires_at"] else g["state"]} for g in authority.ledger.objects("RG-")],"usage":authority.ledger.objects("USE-")}
        raise RPCError("NOT_FOUND",404)
