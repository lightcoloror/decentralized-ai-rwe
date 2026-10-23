"""P2 browser sub-gate. Browser plugin not available; locked Playwright + Edge.

Flow: /auth/login -> real Keycloak login form -> authenticated /rwe/v1/me;
four independent browser contexts, CSRF-protected logout, other sessions persist.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.bootstrap import start_stack,stop_stack
from rwe.dependencies import project_code_digest
from rwe.isolation import safe_path
from rwe.lifecycle import child_environment
from rwe.ptds_node import now

def main(config):
    doc=json.loads(config.read_text(encoding="utf-8"));runtime=safe_path(doc["runtime_root"],ROOT/".runtime")
    receipt={"status":"FAIL","scope":"P2 browser identity only; no consent acceptance","generated_at":now(),
             "run_id":doc["run_id"],"code_digest":project_code_digest(ROOT),"browser_route":"Browser plugin not available",
             "checks":[],"console_errors":[]}
    def check(name,condition):
        receipt["checks"].append({"id":name,"status":"PASS" if condition else "FAIL"})
        if not condition:raise AssertionError(name)
    try:
        start_stack(config,"P2")
        settings=json.loads((runtime/"identity-settings.json").read_text(encoding="utf-8"))
        passwords=json.loads((runtime/"synthetic-credentials.json").read_text(encoding="utf-8"))
        origin=settings["origin"];allowed={origin,urlsplit(settings["issuer"]).scheme+"://"+urlsplit(settings["issuer"]).netloc}
        env=child_environment(runtime)
        # This process and its browser driver only; no system environment change.
        os.environ["TEMP"]=env["TEMP"];os.environ["TMP"]=env["TMP"]
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                headless=True,env=env,downloads_path=str(runtime/"browser-downloads"),
                args=["--disable-background-networking","--disable-component-update","--no-first-run","--no-default-browser-check"])
            receipt["browser_version"]=browser.version
            contexts=[];pages=[];identities=[]
            for name in ["p01","researcher","resource","reviewer"]:
                context=browser.new_context(viewport={"width":1280,"height":800},service_workers="block")
                context.route("**/*",lambda route:route.continue_() if route.request.url.split("/",3)[0]+"//"+urlsplit(route.request.url).netloc in allowed else route.abort())
                contexts.append(context);page=context.new_page();pages.append(page)
                page.on("pageerror",lambda error:receipt["console_errors"].append("PAGE_ERROR"))
                page.goto(origin+"/auth/login");page.locator("#username").wait_for()
                check("form_visible_"+name,page.locator("#password").is_visible())
                if name=="p01":
                    page.screenshot(path=str(runtime/"auth-login.png"));receipt["login_page_title"]=page.title()
                    receipt["cookie_metadata"]=[{k:c[k] for k in ["name","secure","sameSite"]} for c in context.cookies()]
                page.locator("#username").fill(name);page.locator("#password").fill(passwords[name]);page.locator("#kc-login").click()
                page.wait_for_url(origin+"/",timeout=15000)
                user=page.evaluate("async () => { const r=await fetch('/rwe/v1/me');return {status:r.status,body:await r.json()}; }")
                check("real_browser_login_"+name,user["status"]==200 and user["body"]["principal"]["name"]==name)
                identities.append(user["body"]);print("Real browser login verified: "+name,flush=True)
            check("independent_subjects",len({u["principal"]["subject"] for u in identities})==4)
            missing=pages[0].evaluate("async()=> (await fetch('/auth/logout',{method:'POST'})).status")
            check("csrf_rejected",missing==401)
            result=pages[0].evaluate("async csrf => {const r=await fetch('/auth/logout',{method:'POST',headers:{'X-CSRF-Token':csrf}});return {status:r.status,body:await r.json()};}",identities[0]["csrf_token"])
            check("real_browser_logout",result["status"]==200 and result["body"]["state"]=="LOCAL_AND_IDENTITY_ENDED")
            check("logged_out_denied",pages[0].evaluate("async()=> (await fetch('/rwe/v1/me')).status")==401)
            check("other_session_survives",pages[1].evaluate("async()=> (await fetch('/rwe/v1/me')).status")==200)
            check("no_page_errors",not receipt["console_errors"])
            for context in contexts:context.close()
            browser.close()
        receipt["status"]="PASS"
    except Exception as error:
        receipt["error_type"]=type(error).__name__
        if isinstance(error,AssertionError):receipt["failed_check"]=str(error)
    finally:
        receipt["stop"]=stop_stack(config)
        if any(v=="UNKNOWN_STOP" for v in receipt["stop"].values()):receipt["status"]="FAIL"
        receipt["completed_at"]=now()
        for path in [runtime/"identity-browser-receipt.json",ROOT/"artifacts"/"identity-browser-receipt.json"]:
            path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(receipt,ensure_ascii=False,indent=2));return 0 if receipt["status"]=="PASS" else 1
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--config",type=Path,required=True);args=ap.parse_args();sys.exit(main(args.config))
