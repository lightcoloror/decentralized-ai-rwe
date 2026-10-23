"""Authlib OIDC code+PKCE client; Keycloak remains the identity authority.

No password grant, custom identity JWT, user-supplied issuer or unlimited auth
cache. Every protected request introspects the current access token online.
"""
import hashlib
import hmac
import json
import secrets
import time
import httpx
from authlib.integrations.httpx_client import OAuth2Client
from authlib.oidc.core import CodeIDToken
from joserfc import jwt
from joserfc.jwk import KeySet
from .database import database,transaction
from .isolation import safe_path
from .native import ROOT

CLIENT_ID="rwe-web"
class IdentityError(ValueError):pass
def fingerprint(value):return hashlib.sha256(value.encode("utf-8")).hexdigest()

def validate_id_token(raw,keys,issuer,nonce,access_token=None):
    try:
        decoded=jwt.decode(raw,keys,algorithms=["RS256"])
        options={"iss":{"essential":True,"value":issuer},"aud":{"essential":True,"value":CLIENT_ID}}
        params={"nonce":nonce,"client_id":CLIENT_ID,"access_token":access_token}
        claims=CodeIDToken(decoded.claims,decoded.header,options,params);claims.validate(leeway=0)
        if not claims["sub"] or time.time()>=claims["exp"]:raise ValueError()
        return dict(claims)
    except Exception as error:raise IdentityError("OIDC_TOKEN_REJECTED") from error

AUTH_DDL="""
CREATE TABLE IF NOT EXISTS flows (key TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (key TEXT PRIMARY KEY,payload TEXT NOT NULL);
"""
class AuthStore:
    def __init__(self,runtime):
        self.path=safe_path(runtime/"auth.sqlite",ROOT/".runtime")
        with database(self.path,AUTH_DDL):pass
    def put_flow(self,cookie,record):
        with database(self.path) as conn:
            conn.execute("INSERT INTO flows VALUES(?,?)",(fingerprint(cookie),json.dumps(record)))
    def consume_flow(self,cookie,state):
        with database(self.path) as conn,transaction(conn):
            row=conn.execute("SELECT payload FROM flows WHERE key=?",(fingerprint(cookie),)).fetchone()
            conn.execute("DELETE FROM flows WHERE key=?",(fingerprint(cookie),))
        if not row:raise IdentityError("LOGIN_STATE_REJECTED")
        record=json.loads(row[0])
        if time.time()>=record["expires"] or not hmac.compare_digest(record["state"],state):raise IdentityError("LOGIN_STATE_REJECTED")
        return record
    def create_session(self,token,subject):
        cookie=secrets.token_urlsafe(48)
        payload={"subject":subject,"token":token,"csrf":secrets.token_urlsafe(32),
                 "expires":min(time.time()+900,token.get("expires_at",0))}
        with database(self.path) as conn:
            conn.execute("INSERT INTO sessions VALUES(?,?)",(fingerprint(cookie),json.dumps(payload)))
        return cookie
    def session(self,cookie):
        with database(self.path) as conn:
            row=conn.execute("SELECT payload FROM sessions WHERE key=?",(fingerprint(cookie),)).fetchone()
        if not row:raise IdentityError("LOGIN_REQUIRED")
        payload=json.loads(row[0])
        if time.time()>=payload["expires"]:raise IdentityError("SESSION_EXPIRED")
        return payload
    def delete_session(self,cookie):
        with database(self.path) as conn:conn.execute("DELETE FROM sessions WHERE key=?",(fingerprint(cookie),))

class Identity:
    def __init__(self,runtime):
        path=safe_path(runtime/"identity-settings.json",ROOT/".runtime")
        self.settings=json.loads(path.read_text(encoding="utf-8"));self.store=AuthStore(runtime)
        self.issuer=self.settings["issuer"];self.redirect=self.settings["redirect_uri"]
        self.client_secret=self.settings["client_secret"]
        self.people={r["subject"]:r for r in self.settings["principals"]}
        self.client=httpx.Client(trust_env=False,timeout=3)
    def metadata(self):
        response=self.client.get(self.issuer+"/.well-known/openid-configuration");response.raise_for_status();data=response.json()
        if data.get("issuer")!=self.issuer:raise IdentityError("ISSUER_MISMATCH")
        for key in ["authorization_endpoint","token_endpoint","jwks_uri"]:
            if not data.get(key,"").startswith(self.issuer+"/"):raise IdentityError("ISSUER_ENDPOINT_MISMATCH")
        return data
    def oauth(self):
        return OAuth2Client(CLIENT_ID,self.client_secret,scope="openid profile",redirect_uri=self.redirect,
                            code_challenge_method="S256",trust_env=False,timeout=5)
    def begin(self):
        meta=self.metadata();nonce=secrets.token_urlsafe(32);verifier=secrets.token_urlsafe(48);cookie=secrets.token_urlsafe(32)
        with self.oauth() as client:
            url,state=client.create_authorization_url(meta["authorization_endpoint"],nonce=nonce,code_verifier=verifier,prompt="login")
        self.store.put_flow(cookie,{"nonce":nonce,"verifier":verifier,"state":state,"expires":time.time()+300})
        return url,cookie
    def finish(self,cookie,state,code):
        flow=self.store.consume_flow(cookie,state);meta=self.metadata()
        with self.oauth() as client:
            token=client.fetch_token(meta["token_endpoint"],code=code,code_verifier=flow["verifier"])
        response=self.client.get(meta["jwks_uri"]);response.raise_for_status();keys=KeySet.import_key_set(response.json())
        claims=validate_id_token(token["id_token"],keys,self.issuer,flow["nonce"],token.get("access_token"))
        actor=self.verify_access(token["access_token"])
        if actor["subject"]!=claims["sub"]:raise IdentityError("TOKEN_SUBJECT_MISMATCH")
        return self.store.create_session(token,claims["sub"])
    def verify_access(self,token):
        try:
            if not isinstance(token,str) or len(token)>16384:raise ValueError()
            response=self.client.post(self.issuer+"/protocol/openid-connect/token/introspect",
                data={"token":token},auth=(CLIENT_ID,self.client_secret))
            response.raise_for_status();claims=response.json()
            aud=claims.get("aud",[]);aud=[aud] if isinstance(aud,str) else aud
            if (claims.get("active") is not True or claims.get("iss")!=self.issuer or CLIENT_ID not in aud or
                claims.get("client_id",claims.get("azp"))!=CLIENT_ID or time.time()>=claims.get("exp",0)):
                raise ValueError()
            return dict(self.people[claims["sub"]])
        except Exception as error:raise IdentityError("IDENTITY_UNAVAILABLE_OR_REJECTED") from error
    def current(self,cookie):
        session=self.store.session(cookie);actor=self.verify_access(session["token"]["access_token"])
        if actor["subject"]!=session["subject"]:raise IdentityError("SESSION_SUBJECT_MISMATCH")
        return actor,session
    def logout(self,cookie):
        session=self.store.session(cookie);self.store.delete_session(cookie)
        try:
            response=self.client.post(self.issuer+"/protocol/openid-connect/logout",auth=(CLIENT_ID,self.client_secret),
                data={"refresh_token":session["token"]["refresh_token"]})
            response.raise_for_status()
            return "LOCAL_AND_IDENTITY_ENDED"
        except Exception:return "LOCAL_ENDED_IDENTITY_UNCONFIRMED"
