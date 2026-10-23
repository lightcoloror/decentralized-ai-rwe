"""Real Keycloak code-flow probe using isolated HTTP cookie sessions.

This drives the genuine login form, not the password grant or a mocked token.
P4 will independently exercise the same routes with real browser contexts.
"""
import json
import sys
import uuid
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import httpx
from rwe.bootstrap import start_stack,stop_stack
from rwe.ptds_node import now
from rwe.dependencies import project_code_digest

class LoginForm(HTMLParser):
    def __init__(self):super().__init__();self.action=None;self.data={};self.inside=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="form" and attrs.get("id")=="kc-form-login":self.inside=True;self.action=attrs.get("action")
        if self.inside and tag=="input" and attrs.get("type")=="hidden" and attrs.get("name"):
            self.data[attrs["name"]]=attrs.get("value","")
    def handle_endtag(self,tag):
        if tag=="form":self.inside=False

def login(client,origin,issuer,name,password):
    response=client.get(origin+"/auth/login");response.raise_for_status()
    parser=LoginForm();parser.feed(response.text)
    if not parser.action or not parser.action.startswith(issuer+"/login-actions/"):raise ValueError("REAL_LOGIN_FORM_MISSING")
    data={**parser.data,"username":name,"password":password,"credentialId":""}
    response=client.post(parser.action,data=data);response.raise_for_status()
    response=client.get(origin+"/rwe/v1/me");response.raise_for_status();return response.json()

def main():
    runtime=ROOT/".runtime"/("SYN-identity-integration-"+uuid.uuid4().hex[:8]);runtime.mkdir(parents=True)
    doc=json.loads((ROOT/"config.synthetic.json").read_text(encoding="utf-8"))
    doc.update(run_id=runtime.name,runtime_root=str(runtime));config=runtime/"config.json"
    config.write_text(json.dumps(doc,indent=2),encoding="utf-8")
    receipt={"status":"FAIL","scope":"P2 real identity sub-gate only","generated_at":now(),"run_id":runtime.name,
             "code_digest":project_code_digest(ROOT),"checks":[],"consent_flow":"NOT_TESTED"}
    clients=[]
    def check(name,value):
        receipt["checks"].append({"id":name,"status":"PASS" if value else "FAIL"})
        if not value:raise AssertionError(name)
    try:
        print("Preparing isolated synthetic realm and starting fixed components",flush=True)
        start_stack(config,"P2")
        settings=json.loads((runtime/"identity-settings.json").read_text(encoding="utf-8"))
        passwords=json.loads((runtime/"synthetic-credentials.json").read_text(encoding="utf-8"))
        origin=settings["origin"]
        anonymous=httpx.Client(trust_env=False,timeout=15,follow_redirects=True);clients.append(anonymous)
        check("anonymous_denied",anonymous.get(origin+"/rwe/v1/me").status_code==401)
        check("forged_header_denied",anonymous.get(origin+"/rwe/v1/me",headers={"X-PTDS":"1","Authorization":"Bearer fake"}).status_code==401)
        subjects=[]
        for name in ["p01","researcher","resource","reviewer"]:
            client=httpx.Client(trust_env=False,timeout=20,follow_redirects=True);clients.append(client)
            user=login(client,origin,settings["issuer"],name,passwords[name]);subjects.append(user["principal"]["subject"])
            check("real_login_"+name,user["principal"]["name"]==name)
            print("Verified independent login: "+name,flush=True)
        check("four_distinct_subjects",len(set(subjects))==4)
        check("csrf_missing_rejected",clients[1].post(origin+"/auth/logout").status_code==401)
        user=clients[1].get(origin+"/rwe/v1/me").json()
        response=clients[1].post(origin+"/auth/logout",headers={"Origin":origin,"X-CSRF-Token":user["csrf_token"]})
        check("real_logout",response.status_code==200 and response.json()["state"]=="LOCAL_AND_IDENTITY_ENDED")
        check("logged_out_denied",clients[1].get(origin+"/rwe/v1/me").status_code==401)
        check("other_session_preserved",clients[2].get(origin+"/rwe/v1/me").status_code==200)
        receipt["status"]="PASS"
    except Exception as error:
        receipt["error_type"]=type(error).__name__
        # Assertion identifiers are controlled; never record redirect URLs/tokens.
        if isinstance(error,AssertionError):receipt["failed_check"]=str(error)
    finally:
        for client in clients:client.close()
        receipt["stop"]=stop_stack(config)
        if any(v=="UNKNOWN_STOP" for v in receipt["stop"].values()):receipt["status"]="FAIL"
        receipt["completed_at"]=now()
        for path in [runtime/"identity-receipt.json",ROOT/"artifacts"/"identity-receipt.json"]:
            path.write_text(json.dumps(receipt,indent=2),encoding="utf-8")
    print(json.dumps(receipt,indent=2));return 0 if receipt["status"]=="PASS" else 1
if __name__=="__main__":sys.exit(main())
