"""Test-only genuine browser sessions; no production password/token shortcut."""
import json
import os
from urllib.parse import urlsplit
from rwe.lifecycle import child_environment

class BrowserLab:
    def __init__(self,runtime):
        self.runtime=runtime
        self.settings=json.loads((runtime/"identity-settings.json").read_text(encoding="utf-8"))
        self.passwords=json.loads((runtime/"synthetic-credentials.json").read_text(encoding="utf-8"))
        self.origin=self.settings["origin"];self.sessions={};self.contexts=[];self.errors=[];self.blocked_network=[]
        env=child_environment(runtime);os.environ["TEMP"]=env["TEMP"];os.environ["TMP"]=env["TMP"]
        from playwright.sync_api import sync_playwright
        self.pw=sync_playwright().start()
        self.browser=self.pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
            headless=True,env=env,downloads_path=str(runtime/"browser-downloads"),
            args=["--disable-background-networking","--disable-component-update","--no-first-run","--no-default-browser-check"])
    def route(self,route):
        url=urlsplit(route.request.url)
        allowed={self.origin,"http://127.0.0.1:"+str(urlsplit(self.settings["issuer"]).port)}
        if url.scheme+"://"+url.netloc in allowed:return route.continue_()
        self.blocked_network.append("NON_LOOPBACK_REQUEST_BLOCKED");return route.abort()
    def login(self,name):
        context=self.browser.new_context(viewport={"width":1280,"height":800},service_workers="block")
        context.route("**/*",self.route);self.contexts.append(context)
        page=context.new_page();page.on("pageerror",lambda error:self.errors.append("PAGE_ERROR"))
        page.goto(self.origin+"/auth/login");page.locator("#username").fill(name)
        page.locator("#password").fill(self.passwords[name]);page.locator("#kc-login").click()
        page.wait_for_url(self.origin+"/",timeout=15000)
        result=page.evaluate("async()=>{const r=await fetch('/rwe/v1/me');return {status:r.status,body:await r.json()};}")
        if result["status"]!=200 or result["body"]["principal"]["name"]!=name:raise AssertionError("REAL_BROWSER_LOGIN_FAILED")
        self.sessions[name]={"page":page,"csrf":result["body"]["csrf_token"],"principal":result["body"]["principal"]}
        return result["body"]["principal"]
    def call(self,name,path,payload=None,key=None,*,status=200):
        session=self.sessions[name]
        result=session["page"].evaluate("""async ({path,payload,key,csrf})=>{
            const options=payload===null?{}:{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf,'Idempotency-Key':key||''},body:JSON.stringify(payload)};
            const r=await fetch(path,options);let body;try{body=await r.json();}catch{body={reason_code:'NON_JSON'};}return {status:r.status,body};
        }""",{"path":path,"payload":payload,"key":key,"csrf":session["csrf"]})
        if status is not None and result["status"]!=status:
            raise AssertionError("API_"+path.split("?")[0]+"_EXPECTED_"+str(status)+"_ACTUAL_"+str(result["status"])+"_"+result["body"].get("reason_code","UNKNOWN"))
        return result["body"] if status is not None else result
    def close(self):
        for context in self.contexts:context.close()
        self.browser.close();self.pw.stop()
