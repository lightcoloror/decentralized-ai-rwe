import json
import sys
import threading
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import httpx
from rwe.fixtures import get_fixture
from rwe.ptds_node import now
from rwe.gateway import make_server

class GatewayTests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-gateway-test-"+uuid.uuid4().hex)
        self.runtime.mkdir(parents=True)
        self.token="a"*48
        self.server=make_server(self.runtime,"odd","boot"*12,self.token,0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.client=httpx.Client(base_url=f"http://127.0.0.1:{self.server.server_port}",trust_env=False,timeout=5)
    def tearDown(self):
        self.client.close();self.server.shutdown();self.server.server_close();self.thread.join(3)
    def post(self,route,data,headers=None):
        return self.client.post("/lab/v1/node/"+route,json=data,headers=headers or {"X-RWE-Service":self.token})
    def test_wrong_or_legacy_credentials_no_read_or_creation(self):
        for headers in [{"X-PTDS":"1"},{"X-RWE-Service":"bad"},{"Authorization":"Bearer admin"}]:
            self.assertEqual(self.post("status",{"person":1},headers).status_code,401)
        self.assertFalse((self.runtime/"nodes").exists())
    def test_cross_domain_and_browser_requests_rejected(self):
        self.assertEqual(self.post("status",{"person":2}).status_code,403)
        self.assertEqual(self.post("status",{"person":1},{"X-RWE-Service":self.token,"Origin":"http://evil.invalid"}).status_code,403)
    def test_actual_import_view_and_no_path_input(self):
        fixture=get_fixture(1)
        response=self.post("import",{"person":1,"fixture_id":fixture["id"],"sha256":fixture["sha256"],"nature":"SYNTHETIC"})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["native_count"],6)
        self.assertEqual(len(self.post("view",{"person":1,"as_of":now(),"mode":"AS_KNOWN"}).json()["rows"]),6)
        self.assertEqual(self.post("status",{"person":1,"path":"D:/existing"}).status_code,400)
        self.assertEqual(self.client.get("/sources/anything.csv").status_code,404)
    def test_limits_strict_json_and_no_error_echo(self):
        for raw,status in [(b"[]",400),(b'{"person":NaN}',400),(b"x"*8193,413)]:
            response=self.client.post("/lab/v1/node/status",content=raw,headers={"X-RWE-Service":self.token,"Content-Type":"application/json"})
            self.assertEqual(response.status_code,status)
            self.assertNotIn("NaN",response.text)
            self.assertNotIn(str(self.runtime),response.text)
        response=self.post("status",{"person":"1\nPRIVATE_VALUE"})
        self.assertEqual(response.status_code,403)
        self.assertNotIn("PRIVATE_VALUE",response.text)
    def test_slow_body_times_out_without_node_creation(self):
        import socket,time
        with socket.create_connection(('127.0.0.1',self.server.server_port),timeout=5) as connection:
            raw=(f'POST /lab/v1/node/status HTTP/1.1\r\nHost: 127.0.0.1\r\nX-RWE-Service: {self.token}\r\nContent-Type: application/json\r\nContent-Length: 12\r\n\r\n'+'{').encode()
            start=time.monotonic();connection.sendall(raw);response=connection.recv(4096)
            self.assertIn(b'408',response);self.assertLess(time.monotonic()-start,4.5)
        self.assertFalse((self.runtime/'nodes').exists())

if __name__=="__main__":unittest.main()
