import sys
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.executor import DomainExecutor,ExecutionError
from rwe.ptds_node import PersonalNode,now,digest
from rwe.fixtures import get_fixture
from rwe.grants import GrantAuthority,OPS
from rwe.contracts import algorithm_contract
from rwe.studies import StudyService

class ExecutorTests(unittest.TestCase):
    def setUp(self):
        import time
        self.runtime=ROOT/".runtime"/("SYN-executor-test-"+uuid.uuid4().hex);self.runtime.mkdir(parents=True)
        self.policy=lambda facts:"ALLOW";self.owners={i:f"owner-{i}" for i in [1,3,9]};self.authorities={}
        for person in self.owners:
            node=PersonalNode(self.runtime,person);fixture=get_fixture(person);node.import_fixture(fixture["id"],fixture["sha256"])
            self.authorities[person]=GrantAuthority(node,self.owners[person],self.policy)
        self.actor={"subject":"researcher","roles":["RESEARCHER"]}
        algorithm=algorithm_contract()
        protocol={"study_id":"S-test","revision":1,"owner_ref":"researcher","fields":["AST"],"temporal_mode":"AS_KNOWN",
                  "as_of":now(),"time_window":["2026-10-01","2026-10-07"],"algorithm_id":"subject-mean/1","algorithm_digest":algorithm["digest"]}
        agreement={"materials":"SIMULATED_PUBLIC","reviewer_ref":None,"condition_known":True,"operations":OPS,
                   "audience_refs":["local-simulated-public"],"valid_until":time.time()+300}
        refs=[]
        for person,authority in self.authorities.items():
            request_id=f"RQ-{person}"
            authority.request("researcher",request_id,protocol,agreement,agreement["valid_until"],"request")
            approved=authority.decide(self.owners[person],request_id,"APPROVE",1,"approve")
            refs.append({"person":person,"grant_id":approved["grant"]["grant_id"],"grant_revision":1})
        self.manifest={"task_id":"TASK-test","attempt_id":"ATT-test","logical_run_key":"LOG-test","domain":"odd",
            "requester_ref":"researcher","protocol":protocol,"protocol_hash":digest(protocol),"agreement":agreement,
            "agreement_hash":digest(agreement),"algorithm_digest":algorithm["digest"],"grant_refs":refs,
            "resource_ref":"RC-test","resource_hash":"b"*64,"output_schema":"domain-mean/1"}
        self.worker=DomainExecutor(self.runtime,"odd",self.owners,self.policy,lambda manifest:True)
    def test_real_native_views_and_idempotent_contribution(self):
        result=self.worker.execute(self.manifest,self.actor)
        self.assertEqual(result["payload"]["subject_count"],3)
        self.assertEqual(result["payload"]["subject_sum"],"140.5")
        self.assertEqual(self.worker.execute(self.manifest,self.actor),result)
        self.assertEqual(len(self.worker.ledger.objects("CONTRIBUTION-")),1)
    def test_revoke_before_read_zero_usage(self):
        grant=self.manifest["grant_refs"][0]
        self.authorities[1].revoke("owner-1",grant["grant_id"],1,"revoke")
        with self.assertRaises(ExecutionError):self.worker.execute(self.manifest,self.actor)
        self.assertEqual(self.authorities[1].ledger.objects("USE-"),[])
    def test_revoke_between_view_and_domain_exit_quarantines(self):
        grant=self.manifest["grant_refs"][0]
        def revoke(stage):
            if stage=="AFTER_VIEWS":self.authorities[1].revoke("owner-1",grant["grant_id"],1,"revoke")
        self.worker.hook=revoke
        with self.assertRaises(ExecutionError):self.worker.execute(self.manifest,self.actor)
        self.assertEqual(self.worker.ledger.objects("CONTRIBUTION-"),[])
    def test_manifest_tamper_no_arbitrary_sql_or_wrong_actor(self):
        with self.assertRaises(ExecutionError):self.worker.execute({**self.manifest,"sql":"select *"},self.actor)
        with self.assertRaises(ExecutionError):self.worker.execute(self.manifest,{"subject":"other","roles":["RESEARCHER"]})
        changed={**self.manifest,"algorithm_digest":"0"*64}
        with self.assertRaises(ExecutionError):self.worker.execute(changed,self.actor)
    def test_resource_outage_and_small_domain_do_not_read(self):
        self.worker.resource_check=lambda manifest:False
        with self.assertRaises(ExecutionError):self.worker.execute(self.manifest,self.actor)
        self.worker.resource_check=lambda manifest:True
        with self.assertRaises(ExecutionError):self.worker.execute({**self.manifest,"grant_refs":self.manifest["grant_refs"][:2]},self.actor)
        self.assertEqual(self.authorities[1].ledger.objects("USE-"),[])
    def test_prepared_handles_are_opaque_and_bound_to_manifest(self):
        prepared=self.worker.prepare(self.manifest,self.actor)
        self.assertEqual(len(prepared["view_handles"]),3)
        self.assertNotIn("140.5",str(prepared))
        self.assertNotIn("rows",str(prepared))
        with self.assertRaises(ExecutionError):
            self.worker.execute(self.manifest,self.actor,["forged"]*3)
        result=self.worker.execute(self.manifest,self.actor,prepared["view_handles"])
        self.assertEqual(result["payload"]["subject_count"],3)
        self.assertEqual(len(self.authorities[1].ledger.objects("USE-")),1)
    def test_preparation_is_active_for_stop_status(self):
        from unittest.mock import patch
        original=PersonalNode.snapshot;states=[];ref=self.manifest['grant_refs'][0]
        def observing(node,*args,**kwargs):
            states.append(self.worker.stop_status(ref['grant_id']))
            return original(node,*args,**kwargs)
        with patch.object(PersonalNode,'snapshot',observing):self.worker.prepare(self.manifest,self.actor)
        self.assertEqual(states,['UNKNOWN_STOP']*3)
        self.assertEqual(self.worker.stop_status(ref['grant_id']),'STOPPED')
    def test_withdraw_during_preparation_never_reports_stopped_early(self):
        from unittest.mock import patch
        original=PersonalNode.snapshot;states=[];ref=self.manifest['grant_refs'][0]
        def observing(node,*args,**kwargs):
            result=original(node,*args,**kwargs)
            if node.person==1:
                self.authorities[1].revoke('owner-1',ref['grant_id'],1,'during-preparation')
                states.append(self.worker.stop_status(ref['grant_id']))
            return result
        with patch.object(PersonalNode,'snapshot',observing),self.assertRaises(ExecutionError):self.worker.prepare(self.manifest,self.actor)
        self.assertEqual(states,['UNKNOWN_STOP'])
        self.assertEqual(self.worker.ledger.objects('CONTRIBUTION-'),[])

if __name__=="__main__":unittest.main()
