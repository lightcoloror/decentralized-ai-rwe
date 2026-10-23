import json
import sys
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.dependencies import verify_wheel_lock, DependencyError

class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.root=ROOT/".runtime"/("SYN-deps-"+uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        (self.root/".cache"/"wheels").mkdir(parents=True)
    def lock(self,entries):
        (self.root/"python-wheels.lock.json").write_text(json.dumps({"wheels":entries}),encoding="utf-8")
    def test_absent_or_empty_lock_fails(self):
        with self.assertRaises(DependencyError):verify_wheel_lock(self.root)
        self.lock([])
        with self.assertRaises(DependencyError):verify_wheel_lock(self.root)
    def test_changed_wheel_fails(self):
        self.lock([{"name":"synthetic-0.1-py3-none-any.whl","sha256":"0"*64}])
        (self.root/".cache"/"wheels"/"synthetic-0.1-py3-none-any.whl").write_bytes(b"synthetic")
        with self.assertRaisesRegex(DependencyError,"WHEEL_HASH"):verify_wheel_lock(self.root)
    def test_path_escape_fails_before_read(self):
        self.lock([{"name":"../../sentinel.whl","sha256":"0"*64}])
        with self.assertRaisesRegex(DependencyError,"WHEEL_NAME"):verify_wheel_lock(self.root)
