"""P1 trusted lab gateway. No browser, patient login or ResearchGrant claim.

The lab routes exist ONLY under explicit P1 mode. P2 must add user/grant-scoped
operations instead of making this fixture-validation credential a public admin.
"""
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from .native import load_core
from .ptds_node import PersonalNode,NodeError

def make_server(runtime,role,boot_token,service_token,port,*,research_api=None):
    if role not in {"odd","even"} or len(service_token)<32:raise ValueError("GATEWAY_CONFIG_INVALID")
    modules=load_core();guard=modules["input_guard"]
    limits={"request_limits":{"idle_seconds":2,"json_seconds":5}}
    shapes={"import":{"person","fixture_id","sha256","nature"},"status":{"person"},
            "view":{"person","as_of","mode"},"retract":{"person","request_id"}}
    def matches(value,expected):return hmac.compare_digest(value.encode("utf-8"),expected.encode("ascii"))
    class Handler(BaseHTTPRequestHandler):
        server_version="RWE-Lab";sys_version=""
        def setup(self):
            super().setup();self.connection.settimeout(5)
        def log_message(self,*args):pass  # Never echo paths, bodies or exception details.
        def reply(self,status,payload):
            self.close_connection=True
            raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8")
            self.send_response(status);self.send_header("Content-Type","application/json; charset=utf-8")
            self.send_header("Content-Length",str(len(raw)));self.send_header("Cache-Control","no-store")
            self.send_header("Connection","close");self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            try:self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):pass
        def reject(self,status,reason):self.reply(status,{"reason_code":reason})
        def do_GET(self):
            if self.path!="/health":return self.reject(404,"NOT_FOUND")
            if not matches(self.headers.get("X-RWE-Boot",""),boot_token):return self.reject(401,"NOT_AUTHORIZED")
            self.reply(200,{"stage":research_api.stage if research_api else "P1","run_id":runtime.name,"role":role,"pid":os.getpid(),"synthetic_only":True})
        def do_POST(self):
            if self.headers.get("Origin") or self.headers.get("Sec-Fetch-Site"):
                return self.reject(403,"INTERNAL_CLIENT_ONLY")
            if len(self.headers.get_all("X-RWE-Service",[]))!=1 or not matches(self.headers.get("X-RWE-Service",""),service_token):
                return self.reject(401,"NOT_AUTHORIZED")
            action=self.path.removeprefix("/lab/v1/node/")
            if research_api is None and (self.path!="/lab/v1/node/"+action or action not in shapes):return self.reject(404,"NOT_FOUND")
            try:
                if self.headers.get("Content-Type","").split(";")[0]!="application/json":raise guard.RequestError("JSON_REQUIRED",415)
                with guard.request_body(self,self.path,limits,maximum=8192) as size:
                    payload=guard.json_object(self.rfile.read(size))
                if research_api is not None:
                    from .node_api import RPCError
                    from .identity import IdentityError
                    from .grants import GrantError
                    from .ledger import Conflict
                    try:
                        result=research_api.handle(self.path,payload,self.headers.get("Authorization",""),self.headers.get("Idempotency-Key",""))
                    except RPCError as error:return self.reject(error.status,error.code)
                    except IdentityError:return self.reject(401,"AUTHENTICATION_REQUIRED_OR_UNAVAILABLE")
                    except Conflict:return self.reject(409,"REVISION_OR_IDEMPOTENCY_CONFLICT")
                    except GrantError as error:return self.reject(503 if str(error)=="POLICY_UNAVAILABLE" else 403,"AUTHORITY_REJECTED_OR_UNAVAILABLE")
                    return self.reply(200,result)
                if set(payload)!=shapes[action]:raise guard.RequestError("FIELDS_INVALID")
                person=payload["person"]
                if type(person)!=int or not 1<=person<=24 or (person%2==1)!=(role=="odd"):
                    raise guard.RequestError("NODE_NOT_ALLOWED",403)
                node=PersonalNode(runtime,person)
                if action=="import":
                    result=node.import_fixture(payload["fixture_id"],payload["sha256"],nature=payload["nature"])
                elif action=="status":result={"node_id":node.node_id,"native_count":node.native_count()}
                elif action=="retract":result=node.retract_first(payload["request_id"])
                else:result=node.snapshot(payload["as_of"],mode=payload["mode"])
                self.reply(200,result)
            except guard.RequestError as error:self.reject(error.status,error.code)
            except modules["h1_common"].H1Error as error:self.reject(400,error.code)
            except NodeError:self.reject(400,"NODE_REQUEST_REJECTED")
            except Exception:self.reject(503,"NODE_OPERATION_FAILED")
    class Server(ThreadingHTTPServer):
        daemon_threads=True;request_queue_size=16
        def handle_error(self,*args):pass
    return Server(("127.0.0.1",port),Handler)
