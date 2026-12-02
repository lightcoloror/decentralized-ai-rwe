"""Cold-cache restoration must preserve the reviewed lock and fail closed."""
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import uuid
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rwe.dependency_restore import restore_wheels
spec = importlib.util.spec_from_file_location('prepare_for_test', ROOT / 'scripts' / 'prepare.py')
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class WheelRestoreTests(unittest.TestCase):
    def setUp(self):
        # Avoid tempfile's restrictive Windows ACL; retain per-run test evidence.
        self.root = ROOT / '.tmp' / ('wheel-test-' + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.cache = self.root / 'wheels'
        self.lock = self.root / 'python-wheels.lock.json'
        self.payload = b'locked wheel test fixture'
        self.entry = {'name': 'sample_pkg-1.2.3-py3-none-any.whl',
                      'sha256': hashlib.sha256(self.payload).hexdigest()}
        self.write_lock([self.entry])

    def write_lock(self, entries):
        self.lock.write_text(json.dumps({'wheels': entries}), encoding='utf-8')

    def metadata(self, **overrides):
        row = {'filename': self.entry['name'], 'packagetype': 'bdist_wheel',
               'digests': {'sha256': self.entry['sha256']},
               'url': 'https://files.pythonhosted.org/packages/sample.whl'}
        row.update(overrides)
        return io.BytesIO(json.dumps({'urls': [row]}).encode())

    def download(self, url, path, expected):
        self.assertEqual(expected, self.entry['sha256'])
        path.write_bytes(self.payload)

    def test_empty_cache_downloads_exact_file_without_rewriting_lock(self):
        before = self.lock.read_bytes()
        with patch('rwe.dependency_restore.urllib.request.urlopen', return_value=self.metadata()) as request:
            receipt = restore_wheels(self.lock, self.cache, self.download)
        self.assertIn('/sample_pkg/1.2.3/json', request.call_args.args[0].full_url)
        self.assertEqual(receipt['downloaded'], [self.entry['name']])
        self.assertEqual(before, self.lock.read_bytes())

    def test_valid_cache_is_offline_and_idempotent(self):
        self.cache.mkdir()
        (self.cache / self.entry['name']).write_bytes(self.payload)
        with patch('rwe.dependency_restore.urllib.request.urlopen', side_effect=AssertionError('network')):
            receipt = restore_wheels(self.lock, self.cache, self.download, offline=True)
        self.assertEqual(receipt['downloaded'], [])
        self.assertEqual(receipt['verified'], [self.entry['name']])

    def test_bad_existing_cache_is_preserved_and_not_redownloaded(self):
        self.cache.mkdir()
        p = self.cache / self.entry['name']; p.write_bytes(b'changed')
        with patch('rwe.dependency_restore.urllib.request.urlopen', side_effect=AssertionError('network')):
            with self.assertRaisesRegex(RuntimeError, 'WHEEL_HASH_MISMATCH'):
                restore_wheels(self.lock, self.cache, self.download)
        self.assertEqual(p.read_bytes(), b'changed')

    def test_offline_missing_file_does_not_use_network(self):
        with patch('rwe.dependency_restore.urllib.request.urlopen', side_effect=AssertionError('network')):
            with self.assertRaisesRegex(RuntimeError, 'WHEEL_CACHE_MISSING'):
                restore_wheels(self.lock, self.cache, self.download, offline=True)

    def test_missing_lock_is_not_generated(self):
        self.lock.unlink()
        with self.assertRaisesRegex(RuntimeError, 'WHEEL_LOCK_REQUIRED'):
            restore_wheels(self.lock, self.cache, self.download)
        self.assertFalse(self.lock.exists())

    def test_invalid_locks_fail_before_network(self):
        for entries in [[], [self.entry, self.entry],
                        [dict(self.entry, name='../bad.whl')],
                        [dict(self.entry, sha256='bad')],
                        [dict(self.entry, name='C:evil-1-py3-none-any.whl')]]:
            with self.subTest(entries=entries):
                self.write_lock(entries)
                with patch('rwe.dependency_restore.urllib.request.urlopen', side_effect=AssertionError('network')):
                    with self.assertRaisesRegex(RuntimeError, 'WHEEL_LOCK_INVALID'):
                        restore_wheels(self.lock, self.cache, self.download)

    def test_metadata_cannot_select_other_file_or_hash_or_host(self):
        for changes in [{'filename': 'sample_pkg-2.0-py3-none-any.whl'},
                        {'digests': {'sha256': '0' * 64}},
                        {'url': 'https://untrusted.example/wheel'},
                        {'url': 'http://files.pythonhosted.org/wheel'},
                        {'url': 'https://user:secret@files.pythonhosted.org/wheel'}]:
            with self.subTest(changes=changes):
                with patch('rwe.dependency_restore.urllib.request.urlopen', return_value=self.metadata(**changes)):
                    with self.assertRaises(RuntimeError):
                        restore_wheels(self.lock, self.cache, self.download)
                self.assertFalse((self.cache / self.entry['name']).exists())

    def test_download_is_rehashed_even_if_downloader_returns_success(self):
        def wrong(url, path, expected): path.write_bytes(b'wrong')
        with patch('rwe.dependency_restore.urllib.request.urlopen', return_value=self.metadata()):
            with self.assertRaisesRegex(RuntimeError, 'WHEEL_HASH_MISMATCH'):
                restore_wheels(self.lock, self.cache, wrong)

    def test_real_fetch_keeps_bad_partial_without_promoting_it(self):
        target = self.root / 'asset.zip'
        with patch.object(prepare, 'ROOT', self.root), patch.object(prepare.urllib.request, 'urlopen', return_value=io.BytesIO(b'bad')):
            with self.assertRaisesRegex(RuntimeError, 'DOWNLOAD_HASH_MISMATCH'):
                prepare.fetch('https://github.com/example/releases/download/v1/asset.zip', target, self.entry['sha256'])
        self.assertFalse(target.exists())
        self.assertEqual(target.with_suffix('.zip.partial').read_bytes(), b'bad')

    def test_real_fetch_uses_https_without_github_cli_and_promotes_verified_bytes(self):
        target = self.root / 'asset.zip'
        with patch.object(prepare, 'ROOT', self.root), patch.object(prepare.urllib.request, 'urlopen', return_value=io.BytesIO(self.payload)), patch.object(prepare.subprocess, 'run', side_effect=AssertionError('must not invoke gh')):
            prepare.fetch('https://github.com/example/releases/download/v1/asset.zip', target, self.entry['sha256'])
        self.assertEqual(target.read_bytes(), self.payload)
        self.assertFalse(target.with_suffix('.zip.partial').exists())

    def test_real_fetch_preserves_interrupted_partial(self):
        target = self.root / 'asset.zip'
        partial = target.with_suffix('.zip.partial'); partial.write_bytes(b'old partial')
        with patch.object(prepare, 'ROOT', self.root), patch.object(prepare.urllib.request, 'urlopen', side_effect=AssertionError('network')):
            with self.assertRaisesRegex(RuntimeError, 'PARTIAL_DOWNLOAD_EXISTS'):
                prepare.fetch('https://example.org/asset.zip', target, self.entry['sha256'])
        self.assertEqual(partial.read_bytes(), b'old partial')

    def test_real_fetch_rejects_outside_project_before_network(self):
        with patch.object(prepare, 'ROOT', self.root), patch.object(prepare.urllib.request, 'urlopen', side_effect=AssertionError('network')):
            with self.assertRaisesRegex(ValueError, 'PATH_OUTSIDE_PROJECT'):
                prepare.fetch('https://example.org/a', self.root.parent / 'outside.whl', self.entry['sha256'])

    def test_python_missing_lock_does_not_create_environment_or_resolve_versions(self):
        self.lock.unlink()
        with patch.object(prepare, 'ROOT', self.root), patch.object(prepare, 'CACHE', self.root / '.cache'), patch.object(prepare.subprocess, 'run', side_effect=AssertionError('subprocess')):
            with self.assertRaisesRegex(RuntimeError, 'WHEEL_LOCK_REQUIRED'):
                prepare.python_env()
        self.assertFalse((self.root / '.venv').exists())


if __name__ == '__main__':
    (ROOT / '.tmp').mkdir(exist_ok=True)
    unittest.main()
