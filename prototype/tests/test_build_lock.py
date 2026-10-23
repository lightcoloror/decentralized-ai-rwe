import sys,unittest,json,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.dependencies import project_code_digest,DependencyError
class BuildLockTests(unittest.TestCase):
    def test_missing_changed_and_unlisted_source_refused(self):
        from rwe.build_lock import verify_code_lock
        root=ROOT/'.runtime'/('SYN-build-test-'+uuid.uuid4().hex);root.mkdir(parents=True)
        (root/'rwe').mkdir();(root/'rwe'/'example.py').write_text('x=1',encoding='utf-8')
        for name in ['requirements.txt','config.synthetic.json']:(root/name).write_text('{}',encoding='utf-8')
        with self.assertRaises(DependencyError):verify_code_lock(root)
        lock={'code_digest':project_code_digest(root)};(root/'build.lock.json').write_text(json.dumps(lock),encoding='utf-8')
        self.assertEqual(verify_code_lock(root),lock['code_digest'])
        (root/'rwe'/'unlisted.py').write_text('x=2',encoding='utf-8')
        with self.assertRaises(DependencyError):verify_code_lock(root)
