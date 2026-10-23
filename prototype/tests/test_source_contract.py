import hashlib
import json
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class SourceContractTests(unittest.TestCase):
    def test_all_pinned_blobs_match(self):
        lock=json.loads((ROOT/'ptds-source.lock.json').read_text(encoding='utf-8'))
        self.assertEqual(len(lock['entries']),114)
        for row in lock['entries']:
            name=row['path'].removeprefix('solutions/ptds/')
            data=(ROOT/'vendor'/'ptds'/name).read_bytes()
            blob=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
            self.assertEqual(blob,row['sha'],name)
    def test_guard_and_time_source_retained(self):
        for name in ['input_guard.py','obs_time.py']:
            self.assertTrue((ROOT/'vendor'/'ptds'/'app'/name).exists())
    def test_real_runtime_is_not_vendored(self):
        self.assertFalse((ROOT/'vendor'/'ptds'/'PTDS-data').exists())
        self.assertFalse((ROOT/'vendor'/'ptds'/'.venv-ocr').exists())

if __name__=='__main__':unittest.main()
