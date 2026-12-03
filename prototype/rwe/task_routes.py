"""P3 narrow workflow routes. No file server or generic computation endpoint."""
import hmac
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from .node_api import RPCError
from .release import ReleaseError
from .routes import read_body,error_envelope
from .tasks import TaskService,TaskError
from .owner_audit import owner_revocation_status

def register_task_routes(app,doc,runtime):
    tasks=TaskService(runtime,app.state.studies,app.state.nodes,app.state.identity.settings["principals"])
    app.state.tasks=tasks
    @app.exception_handler(TaskError)
    def task_error(request,error):return error_envelope(403 if str(error) in {"NOT_AUTHORIZED","REVIEW_SCOPE_REQUIRED"} else 422,"TASK_NOT_AUTHORIZED_OR_NOT_READY")
    @app.exception_handler(ReleaseError)
    def release_error(request,error):return error_envelope(403,"RELEASE_NOT_AUTHORIZED_OR_NOT_READY")
    async def write(request,fields,operation):
        actor,session=await run_in_threadpool(app.state.mutation,request);payload=await read_body(request)
        if set(payload)!=fields:raise RPCError("FIELDS_INVALID",400)
        return await run_in_threadpool(operation,actor,session,payload,request.headers.get("Idempotency-Key",""))
    @app.post("/internal/resource/check")
    async def resource_check(request:Request):
        if request.headers.get("Origin") or request.headers.get("Sec-Fetch-Site"):raise RPCError("INTERNAL_ONLY")
        payload=await read_body(request)
        if set(payload)!={"domain","manifest"} or payload["domain"] not in {"odd","even"}:raise RPCError("NOT_AUTHORIZED")
        expected=app.state.nodes.tokens[payload["domain"]]
        if not hmac.compare_digest(request.headers.get("X-RWE-Service","").encode("utf-8"),expected.encode("ascii")):raise RPCError("NOT_AUTHORIZED")
        return {"allowed":await run_in_threadpool(tasks.resource_check,payload["manifest"],payload["domain"])}
    @app.post("/rwe/v1/contributions")
    async def contribution(request:Request):
        if request.headers.get("Origin") or request.headers.get("Sec-Fetch-Site"):raise RPCError("INTERNAL_ONLY")
        payload=await read_body(request)
        if set(payload)!={"domain","envelope"} or payload["domain"] not in {"odd","even"}:raise RPCError("NOT_AUTHORIZED")
        expected=app.state.nodes.tokens[payload["domain"]]
        if not hmac.compare_digest(request.headers.get("X-RWE-Service","").encode("utf-8"),expected.encode("ascii")):raise RPCError("NOT_AUTHORIZED")
        return await run_in_threadpool(tasks.accept_contribution,payload["domain"],payload["envelope"])
    @app.post("/rwe/v1/tasks")
    async def create(request:Request):
        return await write(request,{"study_id","expected_revision","people"},
            lambda a,s,p,k:tasks.create(a,s,p["study_id"],p["expected_revision"],p["people"],k))
    @app.get("/rwe/v1/tasks/{task_id}")
    def status(task_id:str,request:Request):
        actor,session=app.state.current(request);return tasks.status(actor,task_id)
    @app.get("/rwe/v1/tasks")
    def list_tasks(request:Request):
        actor,session=app.state.current(request)
        records=[r for r in tasks.ledger.objects("TASK-") if actor["subject"] in {r.get("requester_ref"),r.get("provider_ref"),r.get("reviewer_ref")}]
        return {"tasks":[tasks.status(actor,r["task_id"]) for r in records]}
    @app.post("/rwe/v1/tasks/{task_id}/run")
    async def start(task_id:str,request:Request):
        return await write(request,{"expected_revision"},lambda a,s,p,k:tasks.start(a,s,task_id,p["expected_revision"],k))
    @app.post("/rwe/v1/tasks/{task_id}/freeze")
    async def freeze(task_id:str,request:Request):
        return await write(request,{"expected_revision"},lambda a,s,p,k:tasks.freeze(a,s,task_id,p["expected_revision"],k))
    @app.post("/rwe/v1/tasks/{task_id}/cancel")
    async def cancel(task_id:str,request:Request):
        return await write(request,{"expected_revision"},lambda a,s,p,k:tasks.cancel(a,task_id,p["expected_revision"],k))
    @app.get("/rwe/v1/tasks/{task_id}/review-summary")
    def summary(task_id:str,request:Request):
        actor,session=app.state.current(request);return tasks.review_summary(actor,session,task_id)
    @app.post("/rwe/v1/reviews")
    async def review(request:Request):
        return await write(request,{"task_id","task_revision","result_hash","decision","expected_revision"},
            lambda a,s,p,k:tasks.record_review(a,s,p["task_id"],p["task_revision"],p["result_hash"],p["decision"],p["expected_revision"],k))
    @app.post("/rwe/v1/releases/prepare")
    async def prepare(request:Request):
        return await write(request,{"task_id","expected_revision"},lambda a,s,p,k:tasks.prepare_release(a,s,p["task_id"],p["expected_revision"],k))
    @app.post("/rwe/v1/releases/commit")
    async def commit(request:Request):
        return await write(request,{"release_id","expected_revision"},lambda a,s,p,k:tasks.commit_release(a,s,p["release_id"],p["expected_revision"],k))
    @app.get("/rwe/v1/deliveries/{delivery_id}")
    def delivery(delivery_id:str,request:Request):
        actor,session=app.state.current(request);return tasks.releases.delivery(actor["subject"],delivery_id)
    @app.post("/rwe/v1/deliveries/{delivery_id}/ack")
    async def acknowledge(delivery_id:str,request:Request):
        return await write(request,{"result_hash","materials_hash"},lambda a,s,p,k:tasks.releases.acknowledge(a["subject"],delivery_id,p["result_hash"],k,p["materials_hash"]))
    @app.get("/rwe/v1/deliveries")
    def deliveries(request:Request):
        actor,session=app.state.current(request)
        return {"deliveries":[tasks.release_projection(r) for r in tasks.releases.ledger.objects("REL-") if r["state"]=="COMMITTED" and actor["subject"] in r["audience"]]}
    @app.get("/rwe/v1/audit")
    def audit(request:Request):
        actor,session=app.state.current(request)
        if request.query_params and dict(request.query_params)!={"scope":"mine"}:raise RPCError("SCOPE_NOT_ALLOWED")
        if actor.get("person") is not None:
            owned=app.state.nodes.call(actor["person"],"/rwe/v1/owner",{},session)
            return {"scope":"SELF_ONLY","grants":owned["grants"],"usage":owned.get("usage",[]),
                    "revocations":owner_revocation_status(actor,owned,app.state.nodes,session,tasks.releases)}
        visible=app.state.studies.list(actor)
        return {"scope":"ASSIGNED_STUDIES_ONLY","studies":[{"study_id":r["study_id"],"revision":r["revision"],"protocol_hash":r["protocol_hash"]} for r in visible]}
