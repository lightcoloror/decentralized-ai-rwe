import sys
import time
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.studies import StudyService,StudyError
from rwe.ledger import Conflict
from rwe.ptds_node import now

class StudyTests(unittest.TestCase):
    def setUp(self):
        runtime=ROOT/".runtime"/("SYN-studies-test-"+uuid.uuid4().hex);runtime.mkdir(parents=True)
        self.actor={"subject":"researcher","roles":["RESEARCHER"]}
        self.resource={"subject":"resource","roles":["RESOURCE"]}
        self.service=StudyService(runtime,[self.actor,self.resource,{"subject":"reviewer","roles":["REVIEWER"]}])
        self.payload={"question":"合成描述性统计","confirmed":True,"as_of":now(),"materials":"SIMULATED_PUBLIC",
                      "reviewer_ref":"reviewer","resource_ref":"resource","condition_known":True,"expected_revision":0}
    def test_confirmed_fixed_protocol_only_and_idempotency(self):
        study=self.service.create(self.actor,self.payload,"create")
        self.assertEqual(study,self.service.create(self.actor,self.payload,"create"))
        self.assertEqual(study["protocol"]["fields"],["AST"])
        for payload in [{**self.payload,"confirmed":False},{**self.payload,"sql":"SELECT *"},{**self.payload,"as_of":"2999-01-01T00:00:00Z"}]:
            with self.assertRaises(StudyError):self.service.create(self.actor,payload,uuid.uuid4().hex)
        with self.assertRaises(Conflict):self.service.create(self.actor,{**self.payload,"question":"other"},"create")
    def test_resource_is_exact_party_not_data_permission(self):
        study=self.service.create(self.actor,self.payload,"create")
        with self.assertRaises(StudyError):self.service.accept_resource(self.actor,study["study_id"],study["revision"],study["agreement_hash"],"accept")
        commitment=self.service.accept_resource(self.resource,study["study_id"],study["revision"],study["agreement_hash"],"accept")
        self.assertEqual(commitment["quota"]["max_tasks"],2)
        self.assertNotIn("grant",commitment)
        self.assertEqual(self.service.ledger.objects("RQ-"),[])
    def test_per_study_read_rights_not_global_roles(self):
        study=self.service.create(self.actor,self.payload,"create")
        stranger={"subject":"another-researcher","roles":["RESEARCHER"]}
        with self.assertRaises(StudyError):self.service.get(stranger,study["study_id"])
        self.assertEqual(self.service.get(self.resource,study["study_id"])["study_id"],study["study_id"])
    def test_counter_terms_require_new_protocol_and_resource_acceptance(self):
        study=self.service.create(self.actor,self.payload,"create")
        original=self.service.accept_resource(self.resource,study["study_id"],1,study["agreement_hash"],"accept-old")
        terms={k:self.payload[k] for k in ["question","materials","reviewer_ref","condition_known"]}
        terms.update(expected_revision=1,confirmed=True,materials="INTERNAL")
        updated=self.service.revise(self.actor,study["study_id"],terms,"revision")
        self.assertEqual(updated["revision"],2)
        self.assertNotEqual(updated["protocol_hash"],study["protocol_hash"])
        self.assertNotEqual(updated["agreement_hash"],study["agreement_hash"])
        self.assertEqual(updated,self.service.revise(self.actor,study["study_id"],terms,"revision"))
        self.assertIsNone(self.service.ledger.get(self.service.resource_id(updated)))

if __name__=="__main__":unittest.main()
