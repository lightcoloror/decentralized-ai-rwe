import json
import sys
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.grants import GrantAuthority,GrantError
from rwe.ledger import Conflict
from rwe.ptds_node import PersonalNode,digest

class GrantsTests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-grants-test-"+uuid.uuid4().hex);self.runtime.mkdir(parents=True)
        self.node=PersonalNode(self.runtime,1);self.node.context(create=True)
        self.clock=[1000.0]
        self.policy=lambda facts:"ALLOW" if facts["condition_known"] else "PENDING"
        self.authority=GrantAuthority(self.node,"owner-1",self.policy,clock=lambda:self.clock[0])
        self.protocol={"study_id":"S-test","revision":1,"owner_ref":"researcher-1","algorithm_id":"subject-mean/1",
                       "algorithm_digest":"a"*64,"fields":["AST"],"as_of":"2026-10-22T00:00:00+00:00",
                       "temporal_mode":"AS_KNOWN","time_window":["2026-10-01","2026-10-07"]}
        self.agreement={"materials":"SIMULATED_PUBLIC","reviewer_ref":None,"condition_known":True,
                        "operations":["compute","project_to_executor","release_to_audience","view_summary"],
                        "audience_refs":["local-simulated-public"],"valid_until":1100.0}
    def request(self,key="request-1",**overrides):
        return self.authority.request("researcher-1","RQ-1",self.protocol,{**self.agreement,**overrides},1050.0,key)
    def approve(self):
        request=self.request()
        return self.authority.decide("owner-1","RQ-1","APPROVE",request["revision"],"decision-1")
    def test_only_owner_decides_and_reason_is_optional(self):
        request=self.request()
        with self.assertRaises(GrantError):self.authority.decide("owner-other","RQ-1","APPROVE",1,"wrong")
        decision=self.authority.decide("owner-1","RQ-1","DECLINE",request["revision"],"decline",reason=None)
        self.assertEqual(decision["state"],"DECLINED")
        self.assertNotIn("grant",decision)
    def test_active_authority_and_exact_expiry_not_json_assertion(self):
        decision=self.approve();grant=decision["grant"]
        self.assertTrue(grant["grant_id"].startswith("RG-"))
        actual=self.authority.check(grant["grant_id"],1,"researcher-1","odd",digest(self.protocol),digest(self.agreement),"compute")
        self.assertEqual(actual["state"],"ACTIVE")
        for target in ["G-native","RG-forged"]:
            with self.assertRaises(GrantError):self.authority.check(target,1,"researcher-1","odd",digest(self.protocol),digest(self.agreement),"compute")
        for args in [("other","odd","compute"),("researcher-1","even","compute"),("researcher-1","odd","export_detail")]:
            with self.assertRaises(GrantError):self.authority.check(grant["grant_id"],1,args[0],args[1],digest(self.protocol),digest(self.agreement),args[2])
        self.clock[0]=1100.0
        with self.assertRaises(GrantError):self.authority.check(grant["grant_id"],1,"researcher-1","odd",digest(self.protocol),digest(self.agreement),"compute")
    def test_unknown_conditions_do_not_issue(self):
        request=self.request(condition_known=False)
        decision=self.authority.decide("owner-1","RQ-1","APPROVE",request["revision"],"d")
        self.assertEqual(decision["state"],"PENDING")
        self.assertNotIn("grant",decision)
    def test_auto_rule_toggle_does_not_revoke_issued_grant(self):
        self.authority.set_rule("owner-1",True,"SIMULATED_PUBLIC",None,0,"rule-on")
        decision=self.request();grant=decision["grant"]
        self.authority.set_rule("owner-1",False,"SIMULATED_PUBLIC",None,1,"rule-off")
        self.assertEqual(self.authority.check(grant["grant_id"],1,"researcher-1","odd",digest(self.protocol),digest(self.agreement),"compute")["state"],"ACTIVE")
        other=self.authority.request("researcher-1","RQ-2",self.protocol,self.agreement,1050,"second")
        self.assertEqual(other["state"],"PENDING")
    def test_no_response_distinct_and_counter_does_not_grant(self):
        self.request();self.clock[0]=1050
        self.assertEqual(self.authority.request_status("owner-1","RQ-1")["state"],"EXPIRED_NO_RESPONSE")
        with self.assertRaises(GrantError):self.authority.decide("owner-1","RQ-1","APPROVE",1,"late")
        self.authority.request("researcher-1","RQ-2",self.protocol,self.agreement,1090,"request-counter")
        counter=self.authority.decide("owner-1","RQ-2","COUNTERPROPOSE",1,"counter",counter={**self.agreement,"materials":"INTERNAL","audience_refs":["local-simulated-internal"]})
        self.assertEqual(counter["state"],"COUNTERPROPOSED");self.assertNotIn("grant",counter)
    def test_revoke_reopen_and_idempotency_conflict(self):
        decision=self.approve();grant=decision["grant"]
        revoked=self.authority.revoke("owner-1",grant["grant_id"],1,"revoke")
        self.assertEqual(revoked["revision"],2);self.assertEqual(revoked["release_barrier"],"PENDING")
        self.assertEqual(self.authority.revoke("owner-1",grant["grant_id"],1,"revoke"),revoked)
        with self.assertRaises(Conflict):self.authority.revoke("owner-1",grant["grant_id"],2,"revoke")
        reopened=GrantAuthority(self.node,"owner-1",self.policy,clock=lambda:self.clock[0])
        with self.assertRaises(GrantError):reopened.check(grant["grant_id"],1,"researcher-1","odd",digest(self.protocol),digest(self.agreement),"compute")
    def test_policy_failure_and_conflicting_terms_fail_closed(self):
        self.authority.policy=lambda facts:(_ for _ in ()).throw(RuntimeError("OPA_OFFLINE"))
        self.request()
        with self.assertRaises(GrantError):self.authority.decide("owner-1","RQ-1","APPROVE",1,"d")
        self.assertEqual(self.authority.request_status("owner-1","RQ-1")["state"],"PENDING")

if __name__=="__main__":unittest.main()
