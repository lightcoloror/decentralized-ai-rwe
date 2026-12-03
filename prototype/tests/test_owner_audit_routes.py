"""HTTP projection and authorization tests; identity/node doubles, no OIDC claim."""
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from rwe.node_api import RPCError
from rwe.routes import error_envelope
from rwe.studies import StudyService
from rwe.task_routes import register_task_routes


class NodeDouble:
    def __init__(self):
        self.calls = []
        self.unavailable = False

    def call(self, person, path, payload, session):
        self.calls.append((person, path))
        if self.unavailable:
            raise RPCError("NODE_UNAVAILABLE", 503)
        if path == "/rwe/v1/owner":
            return {"node_id": f"PN-SYN-{person:02}", "usage": [], "grants": [
                {"grant_id": f"RG-{person}", "node_id": f"PN-SYN-{person:02}",
                 "owner_ref": f"owner-{person}", "state": "REVOKED", "revision": 2}]}
        return {"grant_id": payload["grant_id"], "stop_state": "UNKNOWN_STOP"}


class OwnerAuditRouteTests(unittest.TestCase):
    def setUp(self):
        self.runtime = ROOT / ".runtime" / ("SYN-owner-audit-api-" + uuid.uuid4().hex)
        self.nodes = NodeDouble()
        self.app = FastAPI()
        self.actor = {"subject": "owner-1", "person": 1, "roles": ["RESEARCHER"]}
        def current(request):
            if self.actor is None:
                raise RPCError("AUTHENTICATION_REQUIRED", 401)
            return self.actor, {}
        self.app.state.current = current
        self.app.state.nodes = self.nodes
        self.app.state.identity = SimpleNamespace(settings={"principals": []})
        self.app.state.studies = StudyService(self.runtime, [])
        self.app.add_exception_handler(RPCError, lambda request, error: error_envelope(error.status, error.code))
        register_task_routes(self.app, {}, self.runtime)
        self.client = TestClient(self.app)

    def tearDown(self):
        self.client.close()
        self.app.state.tasks.close()

    def test_authenticated_owner_receives_only_own_projection(self):
        self.app.state.tasks.releases.barrier("RG-1", 2, "revoke-1")
        self.app.state.tasks.releases.barrier("RG-2", 2, "revoke-2")
        response = self.client.get("/rwe/v1/audit?scope=mine")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revocations"]["entries"][0]["grant_id"], "RG-1")
        self.assertNotIn("RG-2", response.text)
        self.assertTrue(all(person == 1 for person, _ in self.nodes.calls))

    def test_cross_account_filters_cannot_change_scope(self):
        for query in ["?person=2", "?scope=all", "?scope=mine&grant_id=RG-2"]:
            with self.subTest(query=query):
                self.assertEqual(self.client.get("/rwe/v1/audit" + query).status_code, 403)
        self.assertEqual(self.nodes.calls, [])

    def test_no_identity_is_unauthorized(self):
        self.actor = None
        self.assertEqual(self.client.get("/rwe/v1/audit").status_code, 401)
        self.assertEqual(self.nodes.calls, [])

    def test_reviewer_cannot_use_personal_audit(self):
        self.actor = {"subject": "reviewer", "person": None, "roles": ["REVIEWER"]}
        response = self.client.get("/rwe/v1/audit")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"scope": "ASSIGNED_STUDIES_ONLY", "studies": []})
        self.assertEqual(self.nodes.calls, [])

    def test_unavailable_node_returns_error_not_cached_confirmation(self):
        self.nodes.unavailable = True
        response = self.client.get("/rwe/v1/audit")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("revocations", response.json())


if __name__ == "__main__":
    unittest.main()
