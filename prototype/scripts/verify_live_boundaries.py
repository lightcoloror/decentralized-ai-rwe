"""Opt-in actual OIDC/browser + node boundary verification on fresh SYN data.

Only one stack, at most two browser contexts. Cached login state lives only in
memory. No dependency downloads, real data, arbitrary uploads or remote calls.
8/12-person disclosures use separate realms, reviewer and audience subjects.
This is supplemental live evidence, not a blanket rerun of the G2 matrix.
"""
import argparse
import json
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
import psutil
from browser_support import BrowserLab
from rwe import bootstrap
from rwe.database import database
from rwe.dependencies import project_code_digest, sha256
from rwe.fixtures import get_fixture
from rwe.ptds_node import now, digest

PEOPLE12 = [1, 2, 3, 4, 9, 10, 11, 12, 21, 22, 23, 24]
PEOPLE8 = PEOPLE12[:8]


class SmallBrowserLab(BrowserLab):
    """Restore only states obtained by a genuine login in this same run."""
    def __init__(self, runtime):
        super().__init__(runtime)
        self.saved = {}
        self.principals = {}
        self.order = []
        self.peak_contexts = 0

    def ensure(self, name):
        if name in self.sessions:
            self.order.remove(name)
            self.order.append(name)
            return self.sessions[name]
        if len(self.sessions) == 2:
            old = self.order.pop(0)
            session = self.sessions.pop(old)
            context = session["page"].context
            self.saved[old] = {"state": context.storage_state(), "csrf": session["csrf"], "principal": session["principal"]}
            context.close()
            self.contexts.remove(context)
        if name not in self.saved:
            super().login(name)
        else:
            saved = self.saved[name]
            context = self.browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block", storage_state=saved["state"])
            context.route("**/*", self.route)
            self.contexts.append(context)
            page = context.new_page()
            page.on("pageerror", lambda error: self.errors.append("PAGE_ERROR"))
            page.goto(self.origin + "/")
            self.sessions[name] = {"page": page, "csrf": saved["csrf"], "principal": saved["principal"]}
        self.principals[name] = self.sessions[name]["principal"]
        self.order.append(name)
        self.peak_contexts = max(self.peak_contexts, len(self.contexts))
        return self.sessions[name]

    def call(self, name, *args, **kwargs):
        self.ensure(name)
        return super().call(name, *args, **kwargs)


class Run:
    def __init__(self, scenario):
        self.scenario = scenario
        self.runtime = ROOT / ".runtime" / ("SYN-live-" + scenario + "-" + uuid.uuid4().hex[:8])
        self.runtime.mkdir(parents=True)
        doc = json.loads((ROOT / "config.synthetic.json").read_text(encoding="utf-8"))
        doc.update(run_id=self.runtime.name, runtime_root=str(self.runtime))
        self.config = self.runtime / "config.json"
        self.config.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        self.receipt = {"status": "FAIL", "scenario": scenario, "run_id": self.runtime.name, "started_at": now(),
            "code_digest": project_code_digest(ROOT), "checks": [], "screenshots": [], "resource_samples": [],
            "scope": "WINDOWS_LOCAL_SYNTHETIC_REAL_OIDC_REAL_NODES_AI_STANDIN", "full_G2_rerun": False,
            "test_only_gate": scenario == "boundaries12", "not_run": ["production_decentralization", "real_health_data", "real_AI", "clinical_validity"]}
        self.lab = None
        self.original_launch = bootstrap.launch
        self.grants = {}
        self.refs = {}
        self.study = None

    def save(self):
        path = self.runtime / "live-boundaries-receipt.json"
        path.write_text(json.dumps(self.receipt, ensure_ascii=False, indent=2), encoding="utf-8")

    def check(self, name, condition, **evidence):
        self.receipt["checks"].append({"id": name, "status": "PASS" if condition else "FAIL", **evidence})
        self.save()
        if not condition:
            raise AssertionError(name)

    def resources(self, phase):
        root = psutil.Process()
        procs = [root, *root.children(recursive=True)]
        rss = 0
        for proc in procs:
            try:
                rss += proc.memory_info().rss
            except psutil.Error:
                pass
        free = psutil.virtual_memory().available
        self.receipt["resource_samples"].append({"phase": phase, "own_family_rss_bytes": rss, "system_available_bytes": free, "at": now()})
        self.save()
        if free < 768 * 1024 ** 2:
            raise AssertionError("RESOURCE_AVAILABLE_MEMORY_BELOW_768_MIB")

    def start(self):
        self.resources("before_start")
        if self.scenario == "boundaries12":
            def launch(name, command, *args, **kwargs):
                if name == "odd":
                    command = [str(ROOT / "tests" / "live_boundary_server.py") if value == str(ROOT / "scripts" / "serve.py") else value for value in command]
                return self.original_launch(name, command, *args, **kwargs)
            bootstrap.launch = launch
        print("LIVE " + self.scenario + ": starting isolated fixed services", flush=True)
        bootstrap.start_stack(self.config, "P4")
        self.lab = SmallBrowserLab(self.runtime)

    def api(self, name, path, body=None, key=None, status=200):
        return self.lab.call(name, path, body, key, status=status)

    def denied(self, name, path, body=None, key=None, statuses=(403,)):
        response = self.api(name, path, body, key, status=None)
        self.check("denied_" + (key or path), response["status"] in statuses,
                   http_status=response["status"], reason=response["body"].get("reason_code"))
        return response

    def seed(self):
        for name in ["reviewer", "resource", "researcher", "audience"]:
            self.lab.ensure(name)
        self.reviewer = self.lab.principals["reviewer"]["subject"]
        self.provider = self.lab.principals["resource"]["subject"]
        self.receipt["isolated_audience_subject"] = self.lab.principals["audience"]["subject"]
        self.receipt["isolated_reviewer_subject"] = self.reviewer
        for person in range(1, 25):
            name = f"p{person:02}"
            fixture = get_fixture(person)
            payload = {"fixture_id": fixture["id"], "sha256": fixture["sha256"], "confirmed": True, "expected_revision": 0}
            value = self.api(name, "/lab/v1/imports", payload, "baseline")
            self.check(f"native_import_{person:02}", value["native_count"] == 6)
            if person == 1:
                again = self.api(name, "/lab/v1/imports", payload, "baseline-repeat")
                self.check("duplicate_import_not_counted", again["native_count"] == 6)
            if person % 4 == 0:
                self.resources("import_" + str(person))
                print(f"LIVE {self.scenario}: {person}/24 real browser logins and native imports", flush=True)
        for person in range(1, 5):
            self.api(f"p{person:02}", "/rwe/v1/rules", {"enabled": True, "materials": "SIMULATED_PUBLIC", "reviewer_ref": self.reviewer, "expected_revision": 0}, "enable-rule")
        self.check("all_28_principals_authenticated_by_browser", len(self.lab.principals) == 28)

    def protocol(self, label, people=PEOPLE12, initial_all=False):
        data = {"question": "固定模拟 AST 个人均值：" + label, "confirmed": True, "materials": "SIMULATED_PUBLIC", "reviewer_ref": self.reviewer, "condition_known": True}
        if self.study is None:
            data.update(expected_revision=0, resource_ref=self.provider, as_of=now())
            self.study = self.api("researcher", "/rwe/v1/protocols", data, "protocol")
        else:
            data.update(expected_revision=self.study["revision"])
            self.study = self.api("researcher", "/rwe/v1/protocols/" + self.study["study_id"] + "/revisions", data, "revise-v" + str(self.study["revision"] + 1))
        sid = self.study["study_id"]
        rev = self.study["revision"]
        for person in (range(1, 25) if initial_all else people):
            name = f"p{person:02}"
            ref = self.api("researcher", "/rwe/v1/access-requests", {"study_id": sid, "person": person, "expected_revision": rev}, f"invite-v{rev}-{person}")
            self.refs[person] = ref
            decision = {"decision": "APPROVE", "expected_revision": 1, "reason": None, "counter": None}
            if person <= 4:
                self.check(f"automatic_rule_v{rev}_{person}", ref["state_at_creation"] == "APPROVED")
            elif person in people:
                self.api(name, "/rwe/v1/requests/" + ref["request_id"] + "/decisions", decision, f"approve-v{rev}")
            elif person in range(5, 9):
                counter = {**self.study["agreement"], "materials": "INTERNAL", "audience_refs": ["local-simulated-internal"]}
                self.api(name, "/rwe/v1/requests/" + ref["request_id"] + "/decisions", {**decision, "decision": "COUNTERPROPOSE", "counter": counter}, "counter")
            elif person in range(13, 17):
                self.api(name, "/rwe/v1/requests/" + ref["request_id"] + "/decisions", {**decision, "decision": "DECLINE"}, "decline")
            if person in people:
                own = self.api(name, "/rwe/v1/my-node")
                self.grants[person] = next(g for g in own["grants"] if g["protocol_hash"] == self.study["protocol_hash"] and g["state"] == "ACTIVE")
        self.api("resource", "/rwe/v1/resource-commitments", {"study_id": sid, "expected_revision": rev, "agreement_hash": self.study["agreement_hash"]}, f"resource-v{rev}")
        print(f"LIVE {self.scenario}: protocol v{rev} authorized for {len(people)}", flush=True)
        self.resources("authorized_v" + str(rev))

    def task(self, people):
        value = self.api("researcher", "/rwe/v1/tasks", {"study_id": self.study["study_id"], "expected_revision": self.study["revision"], "people": people}, "task-v" + str(self.study["revision"]))
        current = self.status(value["task_id"])
        self.check("task_ready_v" + str(self.study["revision"]), current["state"] == "READY")
        return current

    def status(self, task_id):
        return self.api("researcher", "/rwe/v1/tasks/" + task_id)

    def start_task(self, task):
        path = "/rwe/v1/tasks/" + task["task_id"] + "/run"
        body = {"expected_revision": task["revision"]}
        first = self.api("researcher", path, body, "run")
        again = self.api("researcher", path, body, "run")
        self.check("idempotent_start_" + task["task_id"], first == again)

    def wait_task(self, task):
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline:
            current = self.status(task["task_id"])
            if current["state"] != "RUNNING":
                return current
            time.sleep(.2)
        raise AssertionError("TASK_TIMEOUT")

    def compute(self, people):
        task = self.task(people)
        self.start_task(task)
        current = self.wait_task(task)
        self.check("quarantined_" + task["task_id"], current["state"] == "QUARANTINED")
        self.check("status_no_aggregate_" + task["task_id"], not {"artifact", "mean", "subject_sum", "payload"}.intersection(current))
        self.denied("researcher", "/rwe/v1/tasks/" + task["task_id"] + "/review-summary")
        self.denied("researcher", "/rwe/v1/releases/prepare", {"task_id": task["task_id"], "expected_revision": current["revision"]}, "premature-" + task["task_id"], (422,))
        pids = []
        for domain in ["odd", "even"]:
            row = self.execution(domain, task["task_id"])
            marker = json.loads((self.runtime / "processes" / (domain + ".json")).read_text(encoding="utf-8"))
            self.check("real_executor_" + domain + "_" + task["task_id"], row["pid"] == marker["service_pid"] and row["state"] == "COMPLETED", pid=row["pid"])
            pids.append(row["pid"])
        self.check("distinct_executors_" + task["task_id"], len(set(pids)) == 2)
        return current

    def execution(self, domain, task_id):
        with database(self.runtime / "domain-private" / (domain + ".sqlite")) as conn:
            row = conn.execute("SELECT payload FROM events WHERE object_id=? ORDER BY revision DESC LIMIT 1", ("EXEC-" + task_id,)).fetchone()
            return json.loads(row[0]) if row else None

    def review(self, task, decision="ACCEPT"):
        summary = self.api("reviewer", "/rwe/v1/tasks/" + task["task_id"] + "/review-summary")
        self.check("review_aggregate_only_" + task["task_id"], summary["detail_permission"] is False and "rows" not in summary["artifact"])
        self.api("reviewer", "/rwe/v1/reviews", {"task_id": task["task_id"], "task_revision": summary["task_revision"], "result_hash": summary["result_hash"], "decision": decision, "expected_revision": 0}, "review")

    def prepare(self, task, key="prepare"):
        result = self.api("researcher", "/rwe/v1/releases/prepare", {"task_id": task["task_id"], "expected_revision": task["revision"]}, key)
        self.check("prepare_metadata_only_" + key + task["task_id"], not {"artifact", "permits"}.intersection(result))
        self.denied("audience", "/rwe/v1/deliveries/" + result["delivery_id"])
        return result

    def revoke(self, person, key="revoke"):
        grant = self.grants[person]
        result = self.api(f"p{person:02}", "/rwe/v1/grants/" + grant["grant_id"] + "/revoke", {"expected_revision": grant["revision"]}, key)
        self.check("revoked_" + grant["grant_id"], result["local_revoked"] and result["release_barrier_ack"])
        return result

    def cancel(self, task):
        current = self.status(task["task_id"])
        if current["state"] != "CANCELLED":
            self.api("researcher", "/rwe/v1/tasks/" + task["task_id"] + "/cancel", {"expected_revision": current["revision"]}, "cancel")

    def audit(self, person=21):
        return self.api(f"p{person:02}", "/rwe/v1/audit")

    def screenshot(self, name, filename, expected, mobile=False):
        from playwright.sync_api import expect
        page = self.lab.ensure(name)["page"]
        if mobile:
            page.set_viewport_size({"width": 390, "height": 844})
        page.goto(self.lab.origin + "/#results")
        page.locator("#revocation-status").wait_for()
        page.locator("#main[aria-busy='false']").wait_for()
        # goto to the same fragment need not fetch anything. Exercise the real
        # refresh control and wait for its response before asserting new facts.
        with page.expect_response(lambda response: response.url == self.lab.origin + "/rwe/v1/audit" and response.status == 200):
            page.locator("[data-action='refresh']").click()
        expect(page.locator("#revocation-status")).to_contain_text(expected)
        page.locator("#main[aria-busy='false']").wait_for()
        text = page.locator("#revocation-status").inner_text()
        self.check("live_ui_" + filename, expected in text and "放行屏障" in text)
        self.check("live_ui_refresh_" + filename, page.locator("#revocation-status").count() == 1 and expected in page.locator("#revocation-status").inner_text())
        image = self.runtime / (filename + ".png")
        page.screenshot(path=str(image), full_page=True)
        self.receipt["screenshots"].append({"path": str(image), "sha256": sha256(image), "source": "LIVE_P4_OIDC"})
        self.save()

    def deliver(self, prepared, people):
        body = {"release_id": prepared["release_id"], "expected_revision": prepared["revision"]}
        committed = self.api("researcher", "/rwe/v1/releases/commit", body, "commit")
        received = self.api("audience", "/rwe/v1/deliveries/" + committed["delivery_id"])
        self.check("pending_ack_truthful", received["state"] == "ACCESS_COMMITTED_PENDING_ACK")
        actual = received["artifact"]
        # Independent arithmetic from the fixture specification (not production algorithm).
        expected_sum = sum(sum(Decimal(10 * p + t) for t in range(1, 7)) / 6 for p in people)
        expected_mean = expected_sum / len(people)
        self.check("independent_exact_count_sum_mean", actual["subject_count"] == len(people) and Decimal(actual["subject_sum"]) == expected_sum and abs(Decimal(actual["mean"]) - expected_mean) <= Decimal("1e-9"), expected_sum=str(expected_sum), expected_mean=str(expected_mean), actual=actual)
        ack_body = {"result_hash": received["result_hash"], "materials_hash": received["materials_hash"]}
        ack = self.api("audience", "/rwe/v1/deliveries/" + committed["delivery_id"] + "/ack", ack_body, "ack")
        self.check("acknowledged_received_content", ack["state"] == "DELIVERED" and ack["result_hash"] == digest(actual) and ack["obligation_state"] == "FULFILLED_SIMULATED")
        self.check("duplicate_ack_same_receipt", self.api("audience", "/rwe/v1/deliveries/" + committed["delivery_id"] + "/ack", ack_body, "ack") == ack)
        self.check("duplicate_commit_same_receipt", self.api("researcher", "/rwe/v1/releases/commit", body, "commit") == committed)
        confirmed = self.api("audience", "/rwe/v1/deliveries/" + committed["delivery_id"])
        (self.runtime / "actual-received-confirmed.json").write_text(json.dumps(confirmed, ensure_ascii=False, indent=2), encoding="utf-8")
        self.receipt.update(actual_received=actual, delivery_id=committed["delivery_id"], task_id=self.status_from_release(prepared), confirmed_received_file="actual-received-confirmed.json")
        return committed

    def status_from_release(self, prepared):
        # Public metadata only; no private artifact reading here.
        tasks = self.api("researcher", "/rwe/v1/tasks")["tasks"]
        return next(t["task_id"] for t in tasks if t.get("release", {}).get("release_id") == prepared["release_id"])

    def cross_account(self):
        self.denied("p05", "/rwe/v1/audit?person=9")
        self.denied("p05", "/rwe/v1/requests/" + self.refs[9]["request_id"] + "/decisions", {"decision": "APPROVE", "expected_revision": 1, "reason": None, "counter": None}, "foreign-decision")
        self.denied("p05", "/rwe/v1/grants/" + self.grants[9]["grant_id"] + "/revoke", {"expected_revision": 1}, "foreign-grant")
        self.denied("reviewer", "/rwe/v1/my-observations")
        self.denied("researcher", "/quarantine.sqlite", statuses=(404,))
        audit = self.api("p05", "/rwe/v1/audit")
        self.check("owner_audit_self_only", audit["scope"] == "SELF_ONLY" and all(g["node_id"] == "PN-SYN-05" for g in audit["grants"]))

    def before8(self):
        self.protocol("执行前撤回", initial_all=True)
        self.cross_account()
        task = self.task(PEOPLE12)
        for person in range(21, 25):
            self.revoke(person)
        current = self.status(task["task_id"])
        self.check("queued_revocation_cancels_before_execution", current["state"] == "CANCELLED" and all(self.execution(d, task["task_id"]) is None for d in ["odd", "even"]))
        self.denied("researcher", "/rwe/v1/tasks/" + task["task_id"] + "/run", {"expected_revision": current["revision"]}, "run-after-revoke", (422,))
        self.protocol("新版本仅八人", PEOPLE8)
        current = self.compute(PEOPLE8)
        self.review(current)
        committed = self.deliver(self.prepare(current), PEOPLE8)
        for person in range(1, 25):
            audit = self.audit(person)
            self.check(f"authorized_reads_only_{person:02}", len(audit["usage"]) == (1 if person in PEOPLE8 else 0))
        self.screenshot("p21", "pre-execution-revoked", "已确认停止")
        self.restart_check(committed, current)

    def boundaries12(self):
        self.protocol("运行中撤回", initial_all=True)
        self.cross_account()
        task = self.task(PEOPLE12)
        self.lab.ensure("p21")
        self.lab.ensure("researcher")
        (self.runtime / "fault-control.json").write_text(json.dumps({"task_id": task["task_id"], "domain": "odd", "stage": "AFTER_VIEWS"}), encoding="utf-8")
        try:
            self.start_task(task)
            deadline = time.monotonic() + 20
            while not (self.runtime / "fault-entered.json").exists():
                if time.monotonic() > deadline:
                    raise AssertionError("LIVE_EXECUTION_GATE_NOT_REACHED")
                time.sleep(.05)
            entered = json.loads((self.runtime / "fault-entered.json").read_text(encoding="utf-8"))
            record = self.execution("odd", task["task_id"])
            self.check("gate_is_actual_running_process", record["state"] == "RUNNING" and record["pid"] == entered["pid"], gate=entered)
            revoked = self.revoke(21)
            self.check("running_revocation_not_claimed_stopped", revoked["stop_state"] == "UNKNOWN_STOP")
            audit = self.audit()
            entry = next(e for e in audit["revocations"]["entries"] if e["grant_id"] == self.grants[21]["grant_id"])
            self.check("live_owner_audit_running_unknown", entry["stop_state"] == "UNKNOWN_STOP" and entry["barrier"]["state"] == "CONFIRMED" and not entry["deliveries"])
            self.screenshot("p21", "running-revocation-unknown", "尚未确认停止")
        finally:
            (self.runtime / "fault-release").write_text("release test gate", encoding="utf-8")
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            record = self.execution("odd", task["task_id"])
            if record and record["state"] != "RUNNING":
                break
            time.sleep(.1)
        self.check("running_revocation_executor_quarantined", record["state"] == "QUARANTINED")
        current = self.status(task["task_id"])
        self.denied("researcher", "/rwe/v1/releases/prepare", {"task_id": task["task_id"], "expected_revision": current["revision"]}, "running-revoked-release", (403, 422))
        self.screenshot("p21", "running-revocation-confirmed", "已确认停止")
        self.cancel(task)
        # Remove only this test gate control, not evidence or production state.
        (self.runtime / "fault-control.json").unlink()
        self.protocol("复核拒绝")
        rejected = self.compute(PEOPLE12)
        self.review(rejected, "REJECT")
        self.denied("researcher", "/rwe/v1/releases/prepare", {"task_id": rejected["task_id"], "expected_revision": rejected["revision"]}, "review-rejected", (422,))
        self.check("rejected_review_visible", self.status(rejected["task_id"])["review_state"] == "REJECT")
        self.cancel(rejected)
        self.protocol("屏障早于提交")
        barred = self.compute(PEOPLE12)
        self.review(barred)
        prepared = self.prepare(barred)
        revoke = self.revoke(21)
        self.denied("researcher", "/rwe/v1/releases/commit", {"release_id": prepared["release_id"], "expected_revision": prepared["revision"]}, "barrier-before-commit", (403, 422))
        self.denied("audience", "/rwe/v1/deliveries/" + prepared["delivery_id"])
        self.check("barrier_no_committed_delivery", not next(e for e in self.audit()["revocations"]["entries"] if e["grant_id"] == self.grants[21]["grant_id"])["deliveries"], barrier_seq=revoke["barrier_seq"])
        self.cancel(barred)
        self.protocol("单次许可到期与正式交付")
        final = self.compute(PEOPLE12)
        self.review(final)
        expired = self.prepare(final, "expire")
        print("LIVE boundaries12: waiting 62 seconds for real permit expiry", flush=True)
        for _ in range(31):
            time.sleep(2)
            self.resources("permit-expiry-wait")
        self.denied("researcher", "/rwe/v1/releases/commit", {"release_id": expired["release_id"], "expected_revision": expired["revision"]}, "expired-permit", (403,))
        self.denied("audience", "/rwe/v1/deliveries/" + expired["delivery_id"])
        committed = self.deliver(self.prepare(final, "renew"), PEOPLE12)
        revoke = self.revoke(21, "after-commit")
        self.check("commit_before_later_barrier", committed["commit_seq"] < revoke["barrier_seq"])
        self.check("delivered_copy_not_recalled", self.api("audience", "/rwe/v1/deliveries/" + committed["delivery_id"])["state"] == "DELIVERED")
        entry = next(e for e in self.audit()["revocations"]["entries"] if e["grant_id"] == self.grants[21]["grant_id"])
        self.check("owner_audit_historical_delivery_order_and_receipt", len(entry["deliveries"]) == 1 and entry["deliveries"][0]["order"] == "BEFORE_BARRIER" and entry["deliveries"][0]["receipt_state"] == "RECEIPT_RECORDED")
        self.screenshot("p21", "delivered-then-revoked-desktop", "已有受众确认收件")
        self.screenshot("p21", "delivered-then-revoked-mobile", "已有受众确认收件", mobile=True)
        self.restart_check(committed, final)

    def restart_check(self, committed, task):
        audit_before = self.audit()
        self.receipt["browser_version"] = self.lab.browser.version
        self.check("at_most_two_browser_contexts", self.lab.peak_contexts <= 2)
        self.check("browser_no_javascript_errors", not self.lab.errors)
        self.lab.close()
        self.lab = None
        stopped = bootstrap.stop_stack(self.config)
        self.check("first_shutdown_verified", all(v == "STOPPED" for v in stopped.values()), components=stopped)
        print("LIVE " + self.scenario + ": restart and persistence checks", flush=True)
        bootstrap.start_stack(self.config, "P4")
        self.lab = SmallBrowserLab(self.runtime)
        actual = self.api("audience", "/rwe/v1/deliveries/" + committed["delivery_id"])
        self.check("restart_preserves_ack_and_result", actual["state"] == "DELIVERED" and actual["artifact"] == self.receipt["actual_received"])
        self.check("restart_native_count", self.api("p01", "/rwe/v1/my-node")["native_count"] == 6)
        self.check("restart_revocation_and_barrier_facts", self.audit()["revocations"]["entries"] == audit_before["revocations"]["entries"])
        self.check("restart_completed_task", self.status(task["task_id"])["state"] == "COMPLETED")
        self.screenshot("p21", "restart-owner-audit", "已确认停止")
        self.resources("after_restart")

    def execute(self):
        try:
            self.start()
            self.seed()
            if self.scenario == "before8":
                self.before8()
            else:
                self.boundaries12()
            self.receipt["status"] = "PASS"
        except Exception as error:
            self.receipt["error_type"] = type(error).__name__
            import traceback
            self.receipt["error_frames"] = [{"file": Path(frame.filename).name, "line": frame.lineno, "function": frame.name}
                                             for frame in traceback.extract_tb(error.__traceback__)]
            if isinstance(error, (AssertionError, ValueError)):
                self.receipt["failed_check"] = str(error)[:250]
            print("LIVE failed: " + self.receipt.get("failed_check", type(error).__name__), flush=True)
        finally:
            (self.runtime / "fault-release").write_text("cleanup release", encoding="utf-8")
            if self.lab:
                self.receipt["peak_browser_contexts"] = self.lab.peak_contexts
                self.receipt["browser_page_errors"] = self.lab.errors
                self.receipt["blocked_external_page_requests"] = len(self.lab.blocked_network)
                self.lab.close()
            self.receipt["stop"] = bootstrap.stop_stack(self.config)
            bootstrap.launch = self.original_launch
            if any(value not in {"STOPPED", "NOT_STARTED"} for value in self.receipt["stop"].values()):
                self.receipt["status"] = "FAIL"
            self.receipt["completed_at"] = now()
            self.save()
        print(json.dumps({"status": self.receipt["status"], "receipt": str(self.runtime / "live-boundaries-receipt.json"), "checks": len(self.receipt["checks"]), "stop": self.receipt["stop"]}), flush=True)
        return self.receipt["status"] == "PASS"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=["before8", "boundaries12"], required=True)
    parser.add_argument("--confirm-local-synthetic-services", action="store_true", required=True)
    args = parser.parse_args()
    sys.exit(0 if Run(args.scenario).execute() else 1)
