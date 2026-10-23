import sys
import json
import logging
import unittest
import uuid
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/"tests")]
import test_executor
from rwe.fixed_algorithm import guarded_call,OutputRejected
from rwe.tasks import TaskService,TaskError
from rwe.studies import StudyService
from rwe.database import database,transaction
from rwe.ptds_node import digest
from rwe.ledger import Conflict
from rwe.executor import DomainExecutor,ExecutionError

class P3FaultTests(unittest.TestCase):
    def setUp(self):
        self.fixture=test_executor.ExecutorTests();self.fixture.setUp();self.f=self.fixture
    def test_logging_and_error_cannot_carry_values(self):
        captured=[]
        class Collector(logging.Handler):
            def emit(self,record):captured.append(record.getMessage())
        logger=logging.getLogger("rwe-leak-test");handler=Collector();logger.addHandler(handler);logger.setLevel(logging.WARNING)
        try:
            with self.assertRaises(OutputRejected):guarded_call(lambda:logger.warning("PRIVATE_SENTINEL"))
            self.assertEqual(captured,[])
            def fail():raise ValueError("PRIVATE_SENTINEL")
            with self.assertRaises(OutputRejected) as raised:guarded_call(fail)
            self.assertNotIn("PRIVATE_SENTINEL",str(raised.exception))
        finally:logger.removeHandler(handler)
    def test_timeout_and_expired_grant_at_compute_boundary(self):
        f=self.f;prepared=f.worker.prepare(f.manifest,f.actor)
        with patch("rwe.executor.time.monotonic",side_effect=[0,31]):
            with self.assertRaises(ExecutionError):f.worker.execute(f.manifest,f.actor,prepared["view_handles"])
        self.assertEqual(f.worker.ledger.objects("CONTRIBUTION-"),[])
    def test_process_restart_invalidates_transient_handles(self):
        f=self.f;prepared=f.worker.prepare(f.manifest,f.actor)
        fresh=DomainExecutor(f.runtime,"odd",f.owners,f.policy,lambda m:True)
        with self.assertRaises(ExecutionError):fresh.execute(f.manifest,f.actor,prepared["view_handles"])
    def test_contribution_schema_replay_conflict_and_quarantine(self):
        f=self.f;envelope=f.worker.execute(f.manifest,f.actor)
        studies=StudyService(f.runtime,[]);service=TaskService(f.runtime,studies,None,[])
        task={"task_id":f.manifest["task_id"],"state":"RUNNING","manifests":{"odd":f.manifest}}
        with database(studies.ledger.path) as conn,transaction(conn):studies.ledger.append(conn,task["task_id"],"UNIT_MANIFEST",task,0)
        # Unit boundary double; the browser acceptance uses actual resource authority.
        service._resource=lambda t:True
        try:
            with self.assertRaises(TaskError):service.accept_contribution("odd",{**envelope,"logs":"PRIVATE_SENTINEL"})
            receipt=service.accept_contribution("odd",envelope)
            self.assertEqual(service.accept_contribution("odd",envelope),receipt)
            self.assertNotIn("payload",receipt)
            changed={**envelope,"payload":{**envelope["payload"],"subject_sum":"999"}}
            changed["digest"]=digest(changed["payload"])
            with self.assertRaises(Conflict):service.accept_contribution("odd",changed)
            self.assertEqual(len(service.private.objects("CONTRIB-")),1)
        finally:service.close()
    def test_restart_retains_revocation_and_usage(self):
        f=self.f;f.worker.prepare(f.manifest,f.actor);ref=f.manifest["grant_refs"][0]
        f.authorities[1].revoke("owner-1",ref["grant_id"],1,"revoke")
        fresh=DomainExecutor(f.runtime,"odd",f.owners,f.policy,lambda m:True)
        with self.assertRaises(ExecutionError):fresh.prepare(f.manifest,f.actor)
        self.assertEqual(len(f.authorities[1].ledger.objects("USE-")),1)
    def test_live_pid_is_unknown_stop_not_claimed_stopped(self):
        import os,psutil
        f=self.f;record={"manifest":f.manifest,"state":"RUNNING","epoch":"old-process-epoch","pid":os.getpid(),"pid_created":psutil.Process().create_time()}
        with database(f.worker.ledger.path) as conn,transaction(conn):f.worker.ledger.append(conn,"EXEC-"+f.manifest["task_id"],"UNIT_RUNNING",record,0)
        self.assertEqual(f.worker.stop_status(f.manifest["grant_refs"][0]["grant_id"]),"UNKNOWN_STOP")
        self.assertEqual(f.worker.status(f.manifest["task_id"],f.actor)["state"],"INTERRUPTED_PROCESS_RESTART")
    def test_node_offline_revoke_commits_barrier_but_reports_unknown(self):
        from rwe.node_api import RPCError
        f=self.f
        class Offline:
            def call(self,*args):raise RPCError("NODE_UNAVAILABLE",503)
        studies=StudyService(f.runtime,[]);service=TaskService(f.runtime,studies,Offline(),[])
        record={"task_id":f.manifest["task_id"],"grant_refs":f.manifest["grant_refs"],"state":"RUNNING"}
        with database(studies.ledger.path) as conn,transaction(conn):studies.ledger.append(conn,record["task_id"],"UNIT_RUNNING",record,0)
        try:
            ref=f.manifest["grant_refs"][0]
            result=service.revoke({"person":1,"subject":"owner-1"},{},ref["grant_id"],1,"offline-revoke")
            self.assertFalse(result["local_revoked"]);self.assertTrue(result["release_barrier_ack"])
            self.assertEqual(result["stop_state"],"UNKNOWN_STOP")
            self.assertEqual(studies.ledger.get(record["task_id"])["reason_code"],"REVOCATION_QUARANTINE")
        finally:service.close()

if __name__=="__main__":unittest.main()
