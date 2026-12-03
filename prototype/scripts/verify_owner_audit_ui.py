"""Offline browser rendering check with explicit HTTP fixtures, NOT OIDC acceptance.

Starts one temporary Edge browser, no application server. Every request is
intercepted; unknown requests are blocked. Screenshots/receipt stay in a new
SYN runtime directory. Requires an existing Playwright and Edge installation.
"""
import argparse
import copy
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--edge-path", default="C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
    args = parser.parse_args()
    runtime = ROOT / ".runtime" / ("SYN-owner-audit-ui-" + uuid.uuid4().hex[:8])
    runtime.mkdir(parents=True)
    temp = runtime / "tmp"
    temp.mkdir()
    old_temp = {k: os.environ.get(k) for k in ["TEMP", "TMP"]}
    os.environ.update(TEMP=str(temp), TMP=str(temp))
    origin = "http://127.0.0.1:18899"
    checked, blocked, errors = [], [], []
    actor = {"subject": "owner-21", "name": "p21", "person": 21, "roles": ["OWNER", "RESEARCHER"]}
    grant_id = "RG-synthetic-owner21"
    base = {"grant_id": grant_id, "node_state": "REVOKED", "node_revision": 2,
            "revoked_at": 1793284001, "barrier": {"state": "PENDING", "seq": None, "grant_revision": None, "at": None},
            "stop_state": "UNKNOWN_STOP", "deliveries": []}
    current = {"item": copy.deepcopy(base)}
    def route(request_route):
        request = request_route.request
        url = urlsplit(request.url)
        if f"{url.scheme}://{url.netloc}" != origin or request.method != "GET":
            blocked.append(request.url)
            return request_route.abort()
        if url.path in {"/", "/assets/app.js", "/assets/app.css"}:
            file, mime = {"/": ("index.html", "text/html"), "/assets/app.js": ("app.js", "text/javascript"),
                          "/assets/app.css": ("app.css", "text/css")}[url.path]
            return request_route.fulfill(body=(ROOT / "ui" / file).read_bytes(), content_type=mime)
        if url.path == "/favicon.ico":
            return request_route.fulfill(status=204)
        own = {"node_id": "PN-SYN-21", "native_count": 6, "rule": None, "requests": [],
               "grants": [{"grant_id": grant_id, "state": current["item"]["node_state"], "revision": 2}]}
        fixtures = {
            "/rwe/v1/me": {"principal": actor, "csrf_token": "FIXTURE_ONLY"},
            "/rwe/v1/directory": {"principals": [actor]}, "/rwe/v1/studies": {"studies": []},
            "/rwe/v1/my-node": own, "/lab/v1/fixtures": {"fixtures": []},
            "/rwe/v1/deliveries": {"deliveries": []},
            "/rwe/v1/audit": {"scope": "SELF_ONLY", "grants": own["grants"], "usage": [], "revocations": {
                "schema_id": "owner-revocation-status/1", "scope": "SELF_ONLY", "checked_at": 1793285000,
                "release_ledger_seq": 15, "atomic_across_authorities": False, "entries": [current["item"]]}},
        }
        if url.path not in fixtures:
            blocked.append(request.url)
            return request_route.abort()
        request_route.fulfill(json=fixtures[url.path])

    receipt = {"scope": "OFFLINE_UI_FIXTURES_ONLY", "oidc_tested": False, "live_services_tested": False,
               "status": "FAIL", "runtime": str(runtime), "checks": checked,
               "source_sha256": {name: hashlib.sha256((ROOT / "ui" / name).read_bytes()).hexdigest()
                                 for name in ["app.js", "app.css", "index.html"]}}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=args.edge_path, headless=True, args=["--disable-gpu"])
            try:
                context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
                context.route("**/*", route)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(origin + "/#data", wait_until="networkidle")
                panel = page.locator("#revocation-status")
                panel.wait_for()
                assert "尚未确认，请继续核对" in panel.inner_text()
                assert "尚未确认停止（UNKNOWN_STOP）" in panel.inner_text()
                checked.append("pending_and_unknown_stop_are_explicit")
                panel.screenshot(path=str(runtime / "pending-desktop.png"))
                current["item"]["barrier"] = {"state": "CONFIRMED", "seq": 12, "grant_revision": 2, "at": 1793284002}
                current["item"]["stop_state"] = "STOPPED"
                page.get_by_role("button", name="刷新", exact=True).click()
                page.get_by_text("执行停止：已确认停止", exact=True).wait_for()
                assert "已确认阻止旧许可的新交付" in panel.inner_text()
                checked.append("refresh_updates_confirmed_barrier_and_stop")
                panel.screenshot(path=str(runtime / "confirmed-desktop.png"))
                current["item"]["deliveries"] = [{"delivery_id": "DEL-synthetic-example",
                    "release_id": "REL-example", "commit_seq": 8, "committed_at": 1793284000,
                    "order": "BEFORE_BARRIER", "receipt_state": "ACCESS_COMMITTED_PENDING_ACK"}]
                page.get_by_role("button", name="刷新", exact=True).click()
                page.get_by_text("可收件，尚无确认回执", exact=True).wait_for()
                checked.append("access_commit_is_not_a_receipt")
                current["item"]["deliveries"][0]["receipt_state"] = "RECEIPT_RECORDED"
                page.get_by_role("button", name="刷新", exact=True).click()
                page.get_by_text("已有受众确认收件（不代表全部受众）", exact=True).wait_for()
                assert "在撤回屏障之前提交" in panel.inner_text()
                panel.screenshot(path=str(runtime / "received-desktop.png"))
                checked.append("historical_receipt_and_barrier_order_visible")
                page.set_viewport_size({"width": 390, "height": 844})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
                panel.screenshot(path=str(runtime / "received-mobile.png"))
                checked.append("mobile_no_page_horizontal_overflow")
                page.get_by_role("link", name="结果与审计", exact=True).click()
                page.get_by_role("heading", name="当前账户的审计范围", exact=True).wait_for()
                assert panel.is_visible()
                assert not page.locator("details pre").is_visible()
                checked.append("audit_page_keeps_raw_history_collapsed")
                current["item"]["node_state"] = "ACTIVE"
                current["item"]["stop_state"] = "UNKNOWN_STOP"
                page.get_by_role("button", name="刷新", exact=True).click()
                page.get_by_text("放行账本已有屏障，但个人节点尚未确认撤回。不能把屏障记录视为节点已撤回。", exact=True).wait_for()
                checked.append("barrier_does_not_impersonate_node_confirmation")
                # Reproduce simultaneous initial/hash/refresh render requests.
                # Without serialization each awaited view appends another panel.
                page.evaluate("async()=>{await Promise.all([render(),render(),render()]);}")
                assert page.locator("#revocation-status").count() == 1
                assert page.get_by_role("heading", name="当前账户的审计范围", exact=True).count() == 1
                checked.append("overlapping_render_requests_do_not_duplicate_panels")
                assert not errors and not blocked
                checked.append("no_page_errors_or_unhandled_network_requests")
                receipt["status"] = "PASS"
            finally:
                browser.close()
    except Exception as error:
        receipt["error_type"] = type(error).__name__
        raise
    finally:
        for key, value in old_temp.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        receipt.update(completed_at=time.time(), blocked_requests=blocked, page_errors=errors)
        (runtime / "receipt.json").write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": receipt["status"], "scope": receipt["scope"], "receipt": str(runtime / "receipt.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
