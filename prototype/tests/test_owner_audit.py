"""Owner-only audit projections; real local release ledger, synthetic RPC double."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import test_release
from rwe.database import database
from rwe.node_api import RPCError
from rwe.owner_audit import owner_revocation_status
from rwe.release import ReleaseAuthority


class OwnerNodes:
    def __init__(self, state="STOPPED", unavailable=False):
        self.state, self.unavailable, self.calls = state, unavailable, []

    def call(self, person, path, payload, session):
        self.calls.append((person, path, payload))
        if self.unavailable:
            raise RPCError("NODE_UNAVAILABLE", 503)
        return {"grant_id": payload["grant_id"], "stop_state": self.state}


class OwnerAuditTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_release.ReleaseTests()
        self.fixture.setUp()
        self.releases = self.fixture.authority
        self.actor = {"subject": "owner-1", "person": 1}
        self.grant = {"grant_id": "RG-1", "node_id": "PN-SYN-01",
                      "owner_ref": "owner-1", "state": "REVOKED", "revision": 2,
                      "revoked_at": 1001, "release_barrier": "PENDING"}
        self.nodes = OwnerNodes()

    def view(self, grant=None, actor=None):
        return owner_revocation_status(actor or self.actor,
            {"node_id": "PN-SYN-01", "grants": [grant or self.grant]},
            self.nodes, {}, self.releases)

    def test_local_revocation_without_barrier_remains_pending(self):
        item = self.view()["entries"][0]
        self.assertEqual(item["barrier"]["state"], "PENDING")
        self.assertEqual(item["stop_state"], "STOPPED")
        self.assertEqual(item["deliveries"], [])
        self.assertEqual(self.grant["release_barrier"], "PENDING")

    def test_confirmed_barrier_overlays_history_without_rewriting_it(self):
        barrier = self.releases.barrier("RG-1", 2, "revoke")
        item = self.view()["entries"][0]
        self.assertEqual(item["barrier"]["state"], "CONFIRMED")
        self.assertEqual(item["barrier"]["seq"], barrier["barrier_seq"])
        self.assertEqual(item["node_state"], "REVOKED")
        self.assertEqual(self.grant["release_barrier"], "PENDING")

    def test_barrier_first_shows_no_committed_delivery(self):
        prepared = self.fixture.prepare()
        self.releases.barrier("RG-1", 2, "revoke")
        with self.assertRaises(ValueError):
            self.releases.commit("researcher", prepared["release_id"], "commit", lambda p: True)
        self.assertEqual(self.view()["entries"][0]["deliveries"], [])

    def test_commit_first_and_receipt_are_distinct_after_restart(self):
        prepared = self.fixture.prepare()
        committed = self.releases.commit("researcher", prepared["release_id"], "commit", lambda p: True)
        self.releases.barrier("RG-1", 2, "revoke")
        delivery = self.view()["entries"][0]["deliveries"][0]
        self.assertEqual(delivery["order"], "BEFORE_BARRIER")
        self.assertEqual(delivery["receipt_state"], "ACCESS_COMMITTED_PENDING_ACK")
        self.releases.acknowledge("audience", committed["delivery_id"], committed["result_hash"], "ack")
        self.releases = ReleaseAuthority(self.fixture.runtime)
        delivery = self.view()["entries"][0]["deliveries"][0]
        self.assertEqual(delivery["receipt_state"], "RECEIPT_RECORDED")

    def test_order_uses_ledger_sequence_even_when_wall_clock_moves_back(self):
        prepared = self.fixture.prepare()
        self.releases.commit("researcher", prepared["release_id"], "commit", lambda p: True)
        self.fixture.clock[0] = 900
        self.releases.barrier("RG-1", 2, "revoke")
        item = self.view()["entries"][0]
        self.assertGreater(item["deliveries"][0]["committed_at"], item["barrier"]["at"])
        self.assertEqual(item["deliveries"][0]["order"], "BEFORE_BARRIER")

    def test_active_node_with_barrier_does_not_claim_local_revocation_or_stop(self):
        self.releases.barrier("RG-1", 2, "offline-revoke")
        item = self.view({**self.grant, "state": "ACTIVE", "revision": 1})["entries"][0]
        self.assertEqual(item["node_state"], "ACTIVE")
        self.assertEqual(item["barrier"]["state"], "CONFIRMED")
        self.assertEqual(item["stop_state"], "UNKNOWN_STOP")
        self.assertEqual(self.nodes.calls, [])

    def test_stale_barrier_is_not_confirmation_for_newer_revision(self):
        self.releases.barrier("RG-1", 2, "old-revoke")
        item = self.view({**self.grant, "revision": 3})["entries"][0]
        self.assertEqual(item["barrier"]["state"], "OUTDATED")

    def test_unavailable_or_unknown_stop_never_becomes_stopped(self):
        for nodes in [OwnerNodes(unavailable=True), OwnerNodes("UNKNOWN_STOP"), OwnerNodes("UNRECOGNIZED")]:
            with self.subTest(nodes=nodes.state, offline=nodes.unavailable):
                self.nodes = nodes
                self.assertEqual(self.view()["entries"][0]["stop_state"], "UNKNOWN_STOP")

    def test_wrong_grant_rpc_response_is_not_used(self):
        self.nodes.call = lambda *args: {"grant_id": "RG-2", "stop_state": "STOPPED"}
        self.assertEqual(self.view()["entries"][0]["stop_state"], "UNKNOWN_STOP")

    def test_ownership_checks_precede_ledger_and_stop_reads(self):
        for actor, grant in [({"subject": "stranger", "person": 1}, self.grant),
                             ({"subject": "owner-1", "person": None}, self.grant),
                             (self.actor, {**self.grant, "node_id": "PN-SYN-02"})]:
            with self.subTest(actor=actor, grant=grant["node_id"]):
                with self.assertRaises(RPCError):
                    self.view(grant, actor)
        self.assertEqual(self.nodes.calls, [])

    def test_other_grants_and_unreleased_values_are_not_exposed(self):
        prepared = self.fixture.prepare()
        before = json.dumps(self.view())
        self.assertNotIn("subject_sum", before)
        self.assertNotIn(prepared["release_id"], before)
        self.releases.commit("researcher", prepared["release_id"], "commit", lambda p: True)
        own = self.view({**self.grant, "grant_id": "RG-unrelated"})
        self.assertEqual(own["entries"][0]["deliveries"], [])
        text = json.dumps(self.view())
        for private in ["artifact", "result_hash", "subject_count", "subject_sum", "1462", "audience", "RG-2"]:
            self.assertNotIn(private, text)

    def test_read_only_snapshot_has_a_release_ledger_watermark(self):
        self.releases.barrier("RG-1", 2, "revoke")
        with database(self.releases.ledger.path) as conn:
            before = tuple(conn.execute("SELECT COUNT(*), MAX(seq) FROM events").fetchone())
        result = self.view()
        with database(self.releases.ledger.path) as conn:
            after = tuple(conn.execute("SELECT COUNT(*), MAX(seq) FROM events").fetchone())
        self.assertEqual(before, after)
        self.assertEqual(result["release_ledger_seq"], before[1])
        self.assertFalse(result["atomic_across_authorities"])

    def test_active_and_empty_nodes_do_not_create_revocation_events(self):
        self.assertEqual(self.view({**self.grant, "state": "ACTIVE", "revision": 1})["entries"], [])
        empty = owner_revocation_status(self.actor, {"node_id": "PN-SYN-01", "grants": []},
                                        self.nodes, {}, self.releases)
        self.assertEqual(empty["entries"], [])
        self.assertEqual(self.nodes.calls, [])


if __name__ == "__main__":
    unittest.main()
