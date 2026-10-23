import sys
import unittest
import uuid
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.ptds_node import PersonalNode,NodeError
from rwe.fixtures import get_fixture

class PTDSNodeTests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-node-test-"+uuid.uuid4().hex)
        self.runtime.mkdir(parents=True)
        self.node=PersonalNode(self.runtime,1)
    def now(self):return datetime.now(timezone.utc).isoformat()
    def test_native_six_rows_reopen_and_idempotency(self):
        fixture=get_fixture(1)
        receipt=self.node.import_fixture(fixture["id"],fixture["sha256"])
        self.assertEqual(receipt["native_count"],6)
        cutoff=self.now();view=self.node.snapshot(cutoff)
        self.assertEqual(view["status"],"READY")
        self.assertEqual([x["value"] for x in view["rows"]],[str(x) for x in range(11,17)])
        self.assertEqual(self.node.import_fixture(fixture["id"],fixture["sha256"])["native_count"],6)
        reopened=PersonalNode(self.runtime,1)
        self.assertEqual(reopened.snapshot(cutoff)["digest"],view["digest"])
        self.assertTrue((reopened.root/"startorch"/"startorch.db").is_file())
        self.assertTrue((reopened.root/"startrack"/"startrack.db").is_file())
    def test_unknown_digest_and_other_person_fixture_rejected(self):
        fixture=get_fixture(1)
        with self.assertRaises(NodeError):self.node.import_fixture(fixture["id"],"0"*64)
        other=get_fixture(2)
        with self.assertRaises(NodeError):self.node.import_fixture(other["id"],other["sha256"])
        self.assertFalse(self.node.root.exists())
    def test_later_correction_and_retraction_do_not_rewrite_as_known(self):
        f=get_fixture(1);self.node.import_fixture(f["id"],f["sha256"])
        cutoff=self.now();before=self.node.snapshot(cutoff)
        correction=get_fixture(1,"correct-first")
        self.node.import_fixture(correction["id"],correction["sha256"])
        self.assertEqual(self.node.snapshot(cutoff)["digest"],before["digest"])
        current=self.node.snapshot(self.now())
        self.assertEqual(current["rows"][0]["value"],"111")
        self.assertEqual(current["rows"][0]["revision"],2)
        self.node.retract_first("RETRACT-first-01")
        self.assertEqual(self.node.snapshot(cutoff)["digest"],before["digest"])
        self.assertEqual(self.node.snapshot(self.now())["status"],"INCOMPLETE")
    def test_late_missing_record_does_not_cross_cutoff(self):
        f=get_fixture(1,"missing-last");self.node.import_fixture(f["id"],f["sha256"])
        cutoff=self.now();before=self.node.snapshot(cutoff)
        self.assertEqual(len(before["rows"]),5)
        f=get_fixture(1,"fill-last");self.node.import_fixture(f["id"],f["sha256"])
        self.assertEqual(self.node.snapshot(cutoff)["digest"],before["digest"])
        self.assertEqual(self.node.snapshot(self.now())["status"],"READY")
    def test_unknown_unit_and_future_rejected_before_native_save(self):
        for variant,reason in [("unknown-unit","UNIT_"),("future","FUTURE_OBSERVATION")]:
            f=get_fixture(1,variant)
            with self.assertRaisesRegex(NodeError,reason):self.node.import_fixture(f["id"],f["sha256"])
        self.assertEqual(self.node.native_count(),0)
    def test_missing_availability_is_not_guessed(self):
        from unittest.mock import patch
        f=get_fixture(1)
        with patch.object(self.node,"meta",side_effect=RuntimeError("SIMULATED_METADATA_FAILURE")):
            with self.assertRaisesRegex(RuntimeError,"SIMULATED_METADATA_FAILURE"):
                self.node.import_fixture(f["id"],f["sha256"])
        view=self.node.snapshot(self.now())
        self.assertEqual(view["rows"],[])
        self.assertEqual(len(view["excluded"]),6)
        self.assertTrue(all(x["reason"]=="MISSING_AVAILABILITY" for x in view["excluded"]))
    def test_comparator_is_not_a_numeric_point_value(self):
        f=get_fixture(1);self.node.import_fixture(f["id"],f["sha256"])
        f=get_fixture(1,"inequality");self.node.import_fixture(f["id"],f["sha256"])
        view=self.node.snapshot(self.now())
        self.assertEqual(view["status"],"INCOMPLETE")
        self.assertEqual(view["excluded"][0]["reason"],"INEQUALITY_NOT_EXACT")
    def test_source_reference_resolves_to_exact_fixture_bytes(self):
        import hashlib
        f=get_fixture(1);self.node.import_fixture(f["id"],f["sha256"])
        for row in self.node.snapshot(self.now())["rows"]:
            raw=(self.node.root/"sources"/(row["source_sha256"]+".csv")).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(),f["sha256"])
            self.assertTrue(row["source_ref"].startswith("TABLE:"+f["sha256"][:16]+"#row"))
    def test_concurrent_same_request_has_one_native_commit(self):
        from concurrent.futures import ThreadPoolExecutor
        f=get_fixture(1)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results=list(pool.map(lambda _:PersonalNode(self.runtime,1).import_fixture(f["id"],f["sha256"]),range(3)))
        self.assertTrue(all(r["native_count"]==6 for r in results))
        self.assertEqual(len(self.node.snapshot(self.now())["rows"]),6)
    def test_real_nature_replay_and_ambiguous_time_rejected(self):
        fixture=get_fixture(1)
        with self.assertRaises(NodeError):self.node.import_fixture(fixture['id'],fixture['sha256'],nature='REAL')
        replay=PersonalNode(self.runtime,1,replay=True)
        with self.assertRaises(replay.modules['h1_common'].H1Error):replay.import_fixture(fixture['id'],fixture['sha256'])
        self.assertEqual(self.node.native_count(),0)
        self.node.import_fixture(fixture['id'],fixture['sha256'])
        for cutoff in ['bad','2026-10-22',None]:
            with self.assertRaises(NodeError):self.node.snapshot(cutoff)

if __name__=="__main__":unittest.main()
