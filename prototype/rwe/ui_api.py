"""Closed synthetic directory, fixed AI fixture and explicit same-origin UI assets."""
import uuid
from fastapi import Request
from fastapi.responses import HTMLResponse,Response
from .native import ROOT
from .contracts import DEFINITION
from .fixtures import get_fixture
from .ptds_node import now
from .routes import read_body
from .node_api import RPCError
from starlette.concurrency import run_in_threadpool

def draft_question(question,template_id):
    if template_id!="subject-mean/1":raise ValueError("TEMPLATE_UNSUPPORTED")
    if not isinstance(question,str) or not 1<=len(question.strip())<=1000:raise ValueError("QUESTION_INVALID")
    return {"ai_backend":"fixture","original_question":question,"template_id":template_id,"confirmed":False,"tools_called":[],
        "suggestion":"固定模板只计算：每人六次合成 AST 记录先取均值，再对获准主体取总体均值。问题文字不会改变算法。",
        "limitation":"不支持因果分析、因素筛选或医学结论；不调用真实模型、不获取任何观测。"}

def register_ui(app,runtime):
    @app.get("/",response_class=HTMLResponse)
    def index():return (ROOT/"ui"/"index.html").read_text(encoding="utf-8")
    @app.get("/assets/app.js")
    def script():return Response((ROOT/"ui"/"app.js").read_text(encoding="utf-8"),media_type="text/javascript")
    @app.get("/assets/app.css")
    def style():return Response((ROOT/"ui"/"app.css").read_text(encoding="utf-8"),media_type="text/css")
    @app.get("/favicon.ico")
    def favicon():return Response(status_code=204)
    @app.get("/rwe/v1/directory")
    def directory(request:Request):
        app.state.current(request)
        if request.query_params:raise RPCError('DISCOVERY_FILTER_NOT_ALLOWED')
        return {"scope":"CLOSED_SYNTHETIC_INVITATION_DIRECTORY","principals":app.state.identity.settings["principals"],"server_time":now()}
    @app.get("/lab/v1/fixtures")
    def fixtures(request:Request):
        actor,session=app.state.current(request)
        if actor.get("person") is None:raise RPCError("OWNER_REQUIRED")
        return {"fixtures":[{k:f[k] for k in ["id","sha256"]} for f in [get_fixture(actor["person"],v) for v in ["baseline","correct-first","missing-last","fill-last"]]]}
    @app.get("/rwe/v1/my-observations")
    def own_observations(request:Request):
        actor,session=app.state.current(request)
        if actor.get("person") is None:raise RPCError("OWNER_REQUIRED")
        return app.state.nodes.call(actor["person"],"/rwe/v1/own-observations",{},session)
    @app.get("/rwe/v1/knowledge")
    def knowledge(request:Request):
        app.state.current(request)
        if request.query_params:raise RPCError('KNOWLEDGE_SCOPE_NOT_ALLOWED')
        return {"scope":"PUBLIC_FIXED_TEMPLATE_ONLY","definition":DEFINITION,"clinical_evidence":False,"contains_observations":False}
    @app.post("/rwe/v1/ai/drafts")
    async def draft(request:Request):
        actor,session=await run_in_threadpool(app.state.mutation,request);payload=await read_body(request)
        if "RESEARCHER" not in actor["roles"]:raise RPCError("RESEARCHER_REQUIRED")
        if set(payload)!={"question","template_id"}:raise RPCError("FIELDS_INVALID",400)
        try:value=draft_question(**payload)
        except ValueError:raise RPCError("TEMPLATE_UNSUPPORTED_OR_QUESTION_INVALID",422) from None
        def action(conn):
            return app.state.studies.ledger.append(conn,"DRAFT-"+uuid.uuid4().hex,"AI_FIXTURE_DRAFT",{**value,"owner_ref":actor["subject"]},0)
        return await run_in_threadpool(app.state.studies.ledger.command,actor["subject"],"ai-draft","draft",request.headers.get("Idempotency-Key",""),payload,action)
