"""P2 authenticated collaboration entry point. UI and research flow grow here."""
import hmac
from urllib.parse import urlsplit
from fastapi import Request
from fastapi.responses import JSONResponse,RedirectResponse
from .health import make_app as health_app
from .identity import Identity,IdentityError
from .native import ROOT
from .isolation import safe_path

def make_app(doc,token,stage="P2"):
    runtime=safe_path(doc["runtime_root"],ROOT/".runtime");identity=Identity(runtime)
    app=health_app(doc["run_id"],"app",token,stage)
    origin=identity.settings["origin"];netloc=urlsplit(origin).netloc
    app.state.identity=identity
    @app.middleware("http")
    async def boundary(request,call_next):
        if request.headers.get("host")!=netloc:
            return JSONResponse({"reason_code":"HOST_REJECTED"},status_code=403)
        try:response=await call_next(request)
        except Exception:
            # ServerErrorMiddleware otherwise re-raises after its handler, which
            # can put exception details into Uvicorn stderr. Fail closed here.
            response=JSONResponse({"reason_code":"OPERATION_FAILED"},status_code=503)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]="default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
        return response
    @app.exception_handler(IdentityError)
    def identity_error(request,error):return JSONResponse({"reason_code":"AUTHENTICATION_REQUIRED_OR_UNAVAILABLE"},status_code=401)
    @app.exception_handler(Exception)
    def other_error(request,error):return JSONResponse({"reason_code":"OPERATION_FAILED"},status_code=503)
    if stage!="P4":
        @app.get("/")
        def index():return {"stage":stage,"synthetic_only":True,"login":"/auth/login","ui":"P4_NOT_ENABLED"}
    @app.get("/auth/login")
    def login():
        url,cookie=identity.begin();response=RedirectResponse(url,status_code=302)
        response.set_cookie("rwe-flow",cookie,httponly=True,samesite="lax",path="/auth/callback",max_age=300)
        return response
    @app.get("/auth/callback")
    def callback(request:Request,state:str="",code:str=""):
        cookie=identity.finish(request.cookies.get("rwe-flow",""),state,code)
        response=RedirectResponse("/",status_code=302)
        response.delete_cookie("rwe-flow",path="/auth/callback")
        response.set_cookie("rwe-session",cookie,httponly=True,samesite="strict",path="/",max_age=900)
        return response
    def current(request):return identity.current(request.cookies.get("rwe-session",""))
    def mutation(request):
        actor,session=current(request)
        if (request.headers.get("Origin")!=origin or not hmac.compare_digest(
                request.headers.get("X-CSRF-Token","").encode("utf-8"),session["csrf"].encode("ascii"))):
            raise IdentityError("CSRF_REJECTED")
        return actor,session
    app.state.current=current;app.state.mutation=mutation
    @app.get("/rwe/v1/me")
    def me(request:Request):
        actor,session=current(request)
        return {"principal":actor,"csrf_token":session["csrf"],"synthetic_only":True,"ai_backend":"fixture"}
    @app.post("/auth/logout")
    def logout(request:Request):
        mutation(request);result=identity.logout(request.cookies.get("rwe-session",""))
        response=JSONResponse({"state":result});response.delete_cookie("rwe-session");return response
    from .routes import register_routes
    register_routes(app,doc,runtime)
    if stage in {"P3","P4"}:
        from .task_routes import register_task_routes
        register_task_routes(app,doc,runtime)
    if stage=="P4":
        from .ui_api import register_ui
        register_ui(app,runtime)
    return app
