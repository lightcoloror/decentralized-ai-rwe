import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.native import load_core,require_capability
from rwe.isolation import ConfigError
class CapabilityTests(unittest.TestCase):
    def test_optional_capabilities_fail_closed(self):
        for name in ["ocr","muse","oura","devices","llm","medication","unknown"]:
            with self.subTest(name=name),self.assertRaises(ConfigError):require_capability(name)
    def test_native_core_loads_without_optional_modules(self):
        core=load_core()
        self.assertIn("input_guard",core)
        for name in ["server","muse_sessions","recognize","oura","pillbox"]:
            self.assertNotIn(name,sys.modules)
    def test_guards_keep_strict_nature_and_json(self):
        core=load_core();guard=core["input_guard"]
        self.assertEqual(guard.nature("SYNTHETIC",default="SYNTHETIC"),"SYNTHETIC")
        with self.assertRaises(core["h1_common"].H1Error):guard.nature("real",default="SYNTHETIC")
        with self.assertRaises(guard.RequestError):guard.json_object(b'[]')
        with self.assertRaises(guard.RequestError):guard.json_object(b'{"x":NaN}')
if __name__=="__main__":unittest.main()

