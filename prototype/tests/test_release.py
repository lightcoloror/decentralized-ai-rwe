import sys
import threading
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.release import ReleaseAuthority,ReleaseError
from rwe.ledger import Conflict
from rwe.ptds_node import digest

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-release-test-"+uuid.uuid4().hex);self.runtime.mkdir(parents=True)
        self.clock=[1000.0]
        self.authority=ReleaseAuthority(self.runtime,clock=lambda:self.clock[0])
        self.artifact={"schema_id":"subject-mean-result/1","subject_count":12,"subject_sum":"1462.0","mean":"121.83333333333333333333333333333333333333333333333333","unit":"U/L"}
        self.audience=["researcher","audience"]
        self.permits=[{"permit_id":f"RP-{i}","node_id":f"PN-SYN-{i:02}","grant_id":f"RG-{i}","grant_revision":1,
            "task_id":"TASK-1","result_hash":digest(self.artifact),"audience_hash":digest(self.audience),"expires_at":1030.0,"single_use":True} for i in range(1,13)]
    def prepare(self,key="prepare"):
        return self.authority.prepare("researcher","TASK-1",self.artifact,self.audience,self.permits,True,key)
    def test_quarantine_and_review_gate(self):
        with self.assertRaises(ReleaseError):self.authority.prepare("researcher","TASK-1",self.artifact,self.audience,self.permits,False,"no-review")
        prepared=self.prepare()
        with self.assertRaises(ReleaseError):self.authority.delivery("audience",prepared["delivery_id"])
    def test_barrier_first_prevents_commit_even_after_permit_check(self):
        prepared=self.prepare();entered=threading.Event();resume=threading.Event();outcomes=[]
        def verify(permit):entered.set();self.assertTrue(resume.wait(5));return True
        def commit():
            try:self.authority.commit("researcher",prepared["release_id"],"commit",verify);outcomes.append("COMMITTED")
            except ReleaseError:outcomes.append("BLOCKED")
        worker=threading.Thread(target=commit);worker.start();self.assertTrue(entered.wait(5))
        self.authority.barrier("RG-1",2,"revoke-1");resume.set();worker.join(5)
        self.assertEqual(outcomes,["BLOCKED"])
        with self.assertRaises(ReleaseError):self.authority.delivery("audience",prepared["delivery_id"])
    def test_commit_first_retained_and_timeout_reconciles_same_id(self):
        prepared=self.prepare();commit=self.authority.commit("researcher",prepared["release_id"],"commit",lambda p:True)
        barrier=self.authority.barrier("RG-1",2,"revoke-1")
        self.assertLess(commit["commit_seq"],barrier["barrier_seq"])
        actual=self.authority.delivery("audience",commit["delivery_id"])
        self.assertEqual(actual["artifact"],self.artifact)
        self.assertEqual(actual["state"],"ACCESS_COMMITTED_PENDING_ACK")
        self.authority.acknowledge("audience",commit["delivery_id"],actual["result_hash"],"actual-receipt")
        self.assertEqual(self.authority.delivery("audience",commit["delivery_id"])["state"],"DELIVERED")
        self.assertEqual(self.authority.commit("researcher",prepared["release_id"],"commit",lambda p:False),commit)
        with self.assertRaises(ReleaseError):self.authority.delivery("stranger",commit["delivery_id"])
    def test_exact_expiry_result_mismatch_and_permit_reuse(self):
        prepared=self.prepare();self.clock[0]=1030
        with self.assertRaises(ReleaseError):self.authority.commit("researcher",prepared["release_id"],"expired",lambda p:True)
        self.clock[0]=1000
        with self.assertRaises(ReleaseError):self.authority.prepare("researcher","TASK-1",{**self.artifact,"mean":"999"},self.audience,self.permits,True,"wrong-result")
        self.authority.commit("researcher",prepared["release_id"],"ok",lambda p:True)
        second=self.prepare("prepare-again")
        self.assertEqual(second["release_id"],prepared["release_id"])
        self.assertEqual(self.authority.commit("researcher",second["release_id"],"different-retry",lambda p:False)["delivery_id"],prepared["delivery_id"])
    def test_disclosure_history_blocks_differencing_and_cross_study_bypass(self):
        prepared=self.prepare();self.authority.commit("researcher",prepared["release_id"],"commit",lambda p:True)
        artifact={**self.artifact,"subject_count":8,"subject_sum":"548","mean":"68.5"}
        permits=[{**p,"permit_id":"RP-new-"+str(i),"grant_id":"RG-new-"+str(i),"task_id":"TASK-2","result_hash":digest(artifact)} for i,p in enumerate(self.permits[:8])]
        with self.assertRaises(ReleaseError):self.authority.prepare("researcher","TASK-2",artifact,self.audience,permits,True,"difference")
    def test_materials_receipt_and_restart_are_content_bound(self):
        materials={"protocol":{"question":"合成测试","revision":2,"supersedes_protocol_hash":"old"},"agreement_hash":"a"*64}
        prepared=self.authority.prepare("researcher","TASK-1",self.artifact,self.audience,self.permits,True,"materials",materials)
        committed=self.authority.commit("researcher",prepared["release_id"],"commit",lambda p:True)
        fresh=ReleaseAuthority(self.runtime,clock=lambda:self.clock[0])
        delivered=fresh.delivery("audience",committed["delivery_id"])
        self.assertEqual(delivered["materials"],materials)
        with self.assertRaises(ReleaseError):fresh.acknowledge("audience",committed["delivery_id"],delivered["result_hash"],"wrong","0"*64)
        ack=fresh.acknowledge("audience",committed["delivery_id"],delivered["result_hash"],"correct",delivered["materials_hash"])
        self.assertEqual(ack["obligation_state"],"FULFILLED_SIMULATED")

if __name__=="__main__":unittest.main()
