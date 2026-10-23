"""Same business APIs for manual UI and automated browser demonstrations."""
import asyncio
import uuid
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from .native import load_core
from .node_api import RPCError
from .node_client import NodeClient
from .studies import StudyService,StudyError
from .ledger import Conflict

def error_envelope(status,code):
    return JSONResponse({"schema_version":"rwe-lab/0.2","request_id":uuid.uuid4().hex,
        "decision":"DENY","reason_code":code,"retryable":status==503},status_code=status)

async def read_body(request):
    guard=load_core()["input_guard"]
    if request.headers.get("content-type","").split(";")[0]!="application/json":raise RPCError("JSON_REQUIRED",415)
    lengths=request.headers.getlist("content-length")
    if request.headers.get("transfer-encoding") or len(lengths)!=1 or not lengths[0].isdigit():raise RPCError("BODY_LENGTH_INVALID",400)
    if int(lengths[0])>32768:raise RPCError("BODY_TOO_LARGE",413)
    chunks=[];size=0
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                size+=len(chunk)
                if size>32768:raise RPCError("BODY_TOO_LARGE",413)
                chunks.append(chunk)
        if size!=int(lengths[0]):raise RPCError("BODY_LENGTH_INVALID",400)
        return guard.json_object(b"".join(chunks))
    except (guard.RequestError,TimeoutError) as error:raise RPCError("BODY_INVALID_OR_TIMEOUT",400) from error

def register_routes(app,doc,runtime):
    identity=app.state.identity;nodes=NodeClient(doc,runtime);studies=StudyService(runtime,identity.settings["principals"])
    app.state.nodes=nodes;app.state.studies=studies
    @app.exception_handler(RPCError)
    def rpc_error(request,error):return error_envelope(error.status,error.code)
    @app.exception_handler(StudyError)
    def study_error(request,error):return error_envelope(403,"STUDY_REJECTED")
    @app.exception_handler(Conflict)
    def conflict(request,error):return error_envelope(409,"REVISION_OR_IDEMPOTENCY_CONFLICT")
    def self_person(actor):
        if actor.get("person") is None:raise RPCError("NOT_AUTHORIZED")
        return actor["person"]
    async def write(request,allowed,operation):
        actor,session=await run_in_threadpool(app.state.mutation,request)
        payload=await read_body(request)
        if allowed is not None and set(payload)!=allowed:raise RPCError("FIELDS_INVALID",400)
        key=request.headers.get("Idempotency-Key","")
        return await run_in_threadpool(operation,actor,session,payload,key)
    @app.get("/rwe/v1/my-node")
    def my_node(request:Request):
        actor,session=app.state.current(request)
        return nodes.call(self_person(actor),"/rwe/v1/owner",{},session)
    @app.get("/rwe/v1/node")
    def descriptor(request:Request):
        actor,session=app.state.current(request)
        return nodes.call(self_person(actor),"/rwe/v1/node",{},session)
    @app.post("/lab/v1/imports")
    async def import_fixture(request:Request):
        return await write(request,{"fixture_id","sha256","confirmed","expected_revision"},
            lambda a,s,p,k:nodes.call(self_person(a),"/lab/v1/imports",p,s,k))
    @app.post("/rwe/v1/rules")
    async def rule(request:Request):
        return await write(request,{"enabled","materials","reviewer_ref","expected_revision"},
            lambda a,s,p,k:nodes.call(self_person(a),"/rwe/v1/rules",p,s,k))
    @app.post("/rwe/v1/protocols")
    async def protocol(request:Request):
        return await write(request,None,lambda a,s,p,k:studies.create(a,p,k))
    @app.get("/rwe/v1/studies")
    def list_studies(request:Request):
        actor,session=app.state.current(request);return {"studies":studies.list(actor)}
    @app.get("/rwe/v1/studies/{study_id}")
    def study_detail(study_id:str,request:Request):
        actor,session=app.state.current(request);study=studies.get(actor,study_id)
        response={"study":study,"resource":studies.ledger.get(studies.resource_id(study))}
        if actor["subject"]==study["owner_ref"]:
            requests=[]
            for ref in studies.request_refs(actor,study_id):
                try:
                    status=nodes.call(ref["person"],"/rwe/v1/request-status",{"request_id":ref["request_id"]},session)
                    item={"request_id":ref["request_id"],"person":ref["person"],"revision":status["revision"],"state":status["state"]}
                    if "counter" in status:item["counter"]=status["counter"]
                    if status.get("grant_current"):
                        item["grant_ref"]={k:status["grant_current"][k] for k in ["grant_id","node_id","revision","state"]}
                    requests.append(item)
                except RPCError:requests.append({"request_id":ref["request_id"],"person":ref["person"],"state":"AUTHORITY_UNKNOWN"})
            response["requests"]=requests
        return response
    @app.post("/rwe/v1/protocols/{study_id}/revisions")
    async def revise(study_id:str,request:Request):
        return await write(request,None,lambda a,s,p,k:studies.revise(a,study_id,p,k))
    @app.post("/rwe/v1/access-requests")
    async def invite(request:Request):
        return await write(request,{"study_id","person","expected_revision"},
            lambda a,s,p,k:studies.invite(a,p["study_id"],p["person"],p["expected_revision"],k,nodes,s))
    @app.post("/rwe/v1/requests/{request_id}/decisions")
    async def decide(request_id:str,request:Request):
        return await write(request,{"decision","expected_revision","reason","counter"},
            lambda a,s,p,k:nodes.call(self_person(a),"/rwe/v1/decisions",{**p,"request_id":request_id},s,k))
    @app.post("/rwe/v1/grants/{grant_id}/revoke")
    async def revoke(grant_id:str,request:Request):
        return await write(request,{"expected_revision"},
            lambda a,s,p,k:app.state.tasks.revoke(a,s,grant_id,p["expected_revision"],k) if hasattr(app.state,"tasks") else
                nodes.call(self_person(a),"/rwe/v1/revoke",{**p,"grant_id":grant_id},s,k))
    @app.post("/rwe/v1/resource-commitments")
    async def resource(request:Request):
        return await write(request,{"study_id","expected_revision","agreement_hash"},
            lambda a,s,p,k:studies.accept_resource(a,p["study_id"],p["expected_revision"],p["agreement_hash"],k))
