"""Explicit project-local Keycloak/OPA preparation and bounded startup."""
import json
import secrets
import shutil
import time
import uuid
import httpx
from .dependencies import sha256
from .isolation import safe_path
from .lifecycle import launch,stop
from .native import ROOT

def prepare_identity(doc):
    runtime=safe_path(doc["runtime_root"],ROOT/".runtime");runtime.mkdir(parents=True,exist_ok=True)
    settings_path=runtime/"identity-settings.json";image=runtime/"identity-image"
    image_digest=sha256(ROOT/"artifacts"/"binary-lock.json");marker=runtime/"identity-image.digest"
    if image.exists():
        if not marker.is_file() or marker.read_text()!=image_digest:raise ValueError("RUNTIME_IMAGE_NOT_OWNED")
    else:
        shutil.copytree(ROOT/".tools"/"keycloak-26.8.1",image)
        marker.write_text(image_digest,encoding="ascii")
    if settings_path.exists():
        settings=json.loads(settings_path.read_text(encoding="utf-8"))
        if settings["config_digest"]!=sha256(runtime/"launch-config.json"):raise ValueError("IDENTITY_CONFIG_CHANGED")
        return settings
    realm="rwe-"+doc["run_id"].lower();origin=f"http://127.0.0.1:{doc['ports']['app']}"
    principal_specs=[(f"p{i:02}",["DATA","RESEARCHER"],i) for i in range(1,25)]+[
        ("researcher",["RESEARCHER"],None),("resource",["RESOURCE"],None),
        ("reviewer",["REVIEWER"],None),("audience",["AUDIENCE"],None)]
    principals=[];users=[];credentials={}
    for name,roles,person in principal_specs:
        subject=str(uuid.uuid5(uuid.NAMESPACE_URL,realm+":"+name));password=secrets.token_urlsafe(20)
        principals.append({"subject":subject,"name":name,"roles":roles,"person":person})
        credentials[name]=password
        users.append({"id":subject,"username":name,"enabled":True,"email":name+"@synthetic.invalid",
                      "emailVerified":True,"firstName":"Synthetic","lastName":name,"requiredActions":[],
                      "credentials":[{"type":"password","value":password,"temporary":False}]})
    secret=secrets.token_urlsafe(48)
    settings={"config_digest":sha256(runtime/"launch-config.json"),"realm":realm,
              "issuer":f"http://127.0.0.1:{doc['ports']['identity']}/realms/{realm}",
              "redirect_uri":origin+"/auth/callback","origin":origin,"client_secret":secret,"principals":principals}
    realm_doc={"realm":realm,"enabled":True,"sslRequired":"none","registrationAllowed":False,
               "loginWithEmailAllowed":False,"resetPasswordAllowed":False,"rememberMe":False,
               "accessTokenLifespan":900,"ssoSessionIdleTimeout":1800,"ssoSessionMaxLifespan":3600,
               "users":users,"clients":[{"clientId":"rwe-web","enabled":True,"protocol":"openid-connect",
                   "publicClient":False,"secret":secret,"fullScopeAllowed":False,"standardFlowEnabled":True,"implicitFlowEnabled":False,
                   "directAccessGrantsEnabled":False,"serviceAccountsEnabled":False,
                   "redirectUris":[settings["redirect_uri"]],"webOrigins":[origin],
                   "attributes":{"pkce.code.challenge.method":"S256"},
                   "protocolMappers":[{"name":"rwe-audience","protocol":"openid-connect","protocolMapper":"oidc-audience-mapper",
                       "config":{"included.client.audience":"rwe-web","id.token.claim":"false","access.token.claim":"true"}}]}]}
    folder=safe_path(image/"data"/"import",runtime);folder.mkdir(parents=True,exist_ok=True)
    (folder/(realm+"-realm.json")).write_text(json.dumps(realm_doc,indent=2),encoding="utf-8")
    (runtime/"synthetic-credentials.json").write_text(json.dumps(credentials,indent=2),encoding="utf-8")
    settings_path.write_text(json.dumps(settings,indent=2),encoding="utf-8")
    return settings

def wait_json(url,condition,timeout):
    deadline=time.monotonic()+timeout
    with httpx.Client(trust_env=False,timeout=2) as client:
        while time.monotonic()<deadline:
            try:
                response=client.get(url)
                if response.status_code==200 and condition(response.json()):return
            except (httpx.HTTPError,ValueError):pass
            time.sleep(.2)
    raise RuntimeError("COMPONENT_READINESS_TIMEOUT")

def start_components(doc):
    runtime=safe_path(doc["runtime_root"],ROOT/".runtime");started=[]
    try:
        settings=prepare_identity(doc)
        launch("opa",[str(ROOT/".tools"/"opa.exe"),"run","--server","--addr",f"127.0.0.1:{doc['ports']['policy']}",
               "--skip-version-check","--log-level","error","--history",str(runtime/"tmp"/"opa-history"),
               str(ROOT/"policies"/"consent.rego")],runtime);started.append("opa")
        wait_json(f"http://127.0.0.1:{doc['ports']['policy']}/health",lambda d:isinstance(d,dict),15)
        launch("keycloak",[str(runtime/"identity-image"/"bin"/"kc.bat"),"start-dev","--import-realm",
               "--http-host=127.0.0.1",f"--http-port={doc['ports']['identity']}","--http-management-host=127.0.0.1",
               f"--http-management-port={doc['ports']['identity']}","--health-enabled=false","--metrics-enabled=false","--cache=local"],runtime)
        started.append("keycloak")
        wait_json(settings["issuer"]+"/.well-known/openid-configuration",lambda d:d.get("issuer")==settings["issuer"],90)
        return settings
    except BaseException:
        for name in reversed(started):stop(name,runtime)
        raise
