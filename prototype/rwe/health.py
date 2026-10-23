"""P0 authenticated readiness only; no PTDS or optional subsystem imports."""
import hmac
import os
from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse

def make_app(run_id,role,token,stage="P0"):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    @app.get("/health")
    async def health(request:Request):
        if not hmac.compare_digest(request.headers.get("X-RWE-Boot","").encode("utf-8"),token.encode("ascii")):
            return JSONResponse({"reason_code":"NOT_AUTHORIZED"},status_code=401)
        return {"stage":stage,"run_id":run_id,"role":role,"pid":os.getpid(),"synthetic_only":True}
    return app
