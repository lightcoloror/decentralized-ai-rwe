"""P0: this suite must fail before the isolation implementation exists."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rwe.isolation import validate_config, safe_path, ConfigError, port_available, canonical_listener

ROOT = Path(__file__).resolve().parents[1]
class IsolationTests(unittest.TestCase):
    def config(self):
        return {"schema_version":"rwe-lab/0.2","synthetic_only":True,
                "run_id":"SYN-test","runtime_root":str(ROOT/".runtime"/"SYN-test"),
                "instance_prefix":"SYN","host":"127.0.0.1",
                "ports":{"app":18800,"identity":18801,"policy":18802,"odd":18810,"even":18811},
                "capabilities":["csv","provenance","research"]}
    def test_valid_explicit_configuration(self):
        self.assertEqual(validate_config(self.config(), ROOT)["run_id"],"SYN-test")
    def test_missing_fields_fail_closed(self):
        for field in self.config():
            doc=self.config();doc.pop(field)
            with self.subTest(field=field), self.assertRaises(ConfigError):
                validate_config(doc,ROOT)
    def test_real_defaults_rejected(self):
        for field,value in [("synthetic_only",False),("host","0.0.0.0"),("instance_prefix","LIVE_REAL"),
                            ("runtime_root",str(ROOT.parent/"deployments")),("capabilities",["ocr"])]:
            doc=self.config();doc[field]=value
            with self.subTest(field=field),self.assertRaises(ConfigError):validate_config(doc,ROOT)
    def test_traversal_rejected(self):
        for path in [ROOT/".runtime"/"../secret", ROOT.parent/"secrets",Path("//localhost/c$/x")]:
            with self.subTest(path=path),self.assertRaises(ConfigError):safe_path(path,ROOT/".runtime")
    def test_invalid_types_fail_as_configuration_errors(self):
        for field in ["run_id","runtime_root"]:
            doc=self.config();doc[field]=None
            with self.subTest(field=field),self.assertRaises(ConfigError):validate_config(doc,ROOT)
    def test_port_conflict(self):
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1",0));s.listen()
            self.assertFalse(port_available(s.getsockname()[1]))
    def test_exact_ipv4_or_mapped_loopback_listener_only(self):
        self.assertEqual(canonical_listener("127.0.0.1",18801,18801),"127.0.0.1")
        self.assertEqual(canonical_listener("::ffff:127.0.0.1",18801,18801),"127.0.0.1")
        for host,port in [("0.0.0.0",18801),("::",18801),("192.168.1.1",18801),("::1",18801),("127.0.0.1",9000)]:
            with self.subTest(host=host,port=port),self.assertRaises(ConfigError):canonical_listener(host,port,18801)
if __name__=="__main__":unittest.main()

