import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.node_api import NodeAPI,RPCError
from rwe.fixtures import get_fixture

class NodeAPITests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-node-api-test-"+uuid.uuid4().hex);self.runtime.mkdir(parents=True)
        self.actor={"subject":"owner1","person":1,"roles":["DATA"]}
        self.patch=patch("rwe.node_api.Identity");identity=self.patch.start().return_value
        identity.settings={"principals":[self.actor,{"subject":"owner3","person":3,"roles":["DATA"]}]}
        identity.verify_access.side_effect=lambda token:self.actor
        self.api=NodeAPI(self.runtime,"odd",18802)
    def tearDown(self):self.patch.stop()
    def call(self,path,payload):return self.api.handle(path,payload,"Bearer unit-test-identity","key")
    def test_cross_owner_and_old_lab_view_denied(self):
        with self.assertRaises(RPCError):self.call("/rwe/v1/node",{"person":3})
        with self.assertRaises(RPCError):self.call("/rwe/v1/node",{"person":2})
        self.call("/rwe/v1/rules",{"person":1,"enabled":False,"materials":"INTERNAL","reviewer_ref":None,"expected_revision":0})
        with self.assertRaises(RPCError):self.call("/lab/v1/node/view",{"person":1,"as_of":"2026-10-22T00:00:00Z","mode":"AS_KNOWN"})
    def test_import_requires_confirmation_and_self(self):
        f=get_fixture(1);payload={"person":1,"fixture_id":f["id"],"sha256":f["sha256"],"confirmed":False,"expected_revision":0}
        with self.assertRaises(RPCError):self.call("/lab/v1/imports",payload)
        self.assertFalse((self.runtime/"nodes").exists())
        payload["confirmed"]=True
        self.assertEqual(self.call("/lab/v1/imports",payload)["native_count"],6)

if __name__=="__main__":unittest.main()
