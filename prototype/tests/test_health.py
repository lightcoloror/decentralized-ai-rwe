import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from rwe.health import make_app

class HealthTests(unittest.TestCase):
    def setUp(self):
        self.client=TestClient(make_app("SYN-test","odd","a"*43))
    def test_fake_native_header_and_key_are_not_identity(self):
        response=self.client.get("/health?key=SYN-test",headers={"X-PTDS":"1"})
        self.assertEqual(response.status_code,401)
    def test_boot_proof_is_bound_to_role_run_and_process(self):
        import os
        response=self.client.get("/health",headers={"X-RWE-Boot":"a"*43})
        self.assertEqual(response.json(),{"stage":"P0","run_id":"SYN-test","role":"odd","pid":os.getpid(),"synthetic_only":True})
    def test_native_upload_and_docs_routes_are_absent(self):
        for path in ["/api/torch/table","/docs","/openapi.json","/files/test"]:
            self.assertEqual(self.client.get(path).status_code,404)
