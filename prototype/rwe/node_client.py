"""Collaboration-to-node authenticated RPC. Never forwards browser-supplied identity."""
import json
import httpx
from .node_api import RPCError
class NodeClient:
    def __init__(self,doc,runtime):
        self.ports=doc["ports"]
        self.tokens=json.loads((runtime/"lab-service-secrets.json").read_text(encoding="utf-8"))
        self.client=httpx.Client(trust_env=False,timeout=10)
    def call(self,person,path,payload,session,key=""):
        if type(person)!=int or not 1<=person<=24:raise RPCError("NOT_AUTHORIZED")
        domain="odd" if person%2 else "even"
        try:
            response=self.client.post(f"http://127.0.0.1:{self.ports[domain]}"+path,json={**payload,"person":person},
                timeout=40 if path in {"/rwe/v1/executions","/rwe/v1/views/prepare"} else 10,
                headers={"X-RWE-Service":self.tokens[domain],"Authorization":"Bearer "+session["token"]["access_token"],"Idempotency-Key":key})
            if response.status_code!=200:raise RPCError("NODE_REJECTED_OR_UNAVAILABLE",response.status_code if response.status_code in {400,401,403,404,409,422,503} else 503)
            return response.json()
        except httpx.HTTPError as error:raise RPCError("NODE_UNAVAILABLE",503) from error
