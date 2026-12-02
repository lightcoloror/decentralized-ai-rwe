import importlib.util
import json
from pathlib import Path
import sys
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rwe.local_environment import describe_java, load_java, configure_local, new_run
from rwe.dependencies import project_code_digest
from rwe.isolation import ConfigError


class LocalEnvironmentTests(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / '.tmp' / ('local-env-' + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.java = self.root / 'JDK path with spaces'
        (self.java / 'bin/server').mkdir(parents=True)
        for name in ['bin/java.exe', 'bin/javac.exe', 'bin/server/jvm.dll']:
            (self.java / name).write_bytes(b'not executed test fixture')
        (self.java / 'release').write_text('JAVA_VERSION="21.0.8"\nOS_ARCH="x86_64"\nOS_NAME="Windows"\nIMAGE_TYPE="JDK"\n', encoding='utf-8')
        (self.root / 'config.synthetic.example.json').write_bytes((ROOT / 'config.synthetic.example.json').read_bytes())
        (self.root / 'requirements.txt').write_text('', encoding='utf-8')

    def test_explicit_configuration_is_idempotent_and_starts_nothing(self):
        with patch('subprocess.run', side_effect=AssertionError('must not execute Java')):
            first = configure_local(self.root, self.java)
            before = (self.root / 'config.synthetic.json').read_bytes()
            second = configure_local(self.root, self.java)
            self.assertEqual(load_java(self.root), self.java.resolve())
        self.assertEqual(first['status'], 'CONFIGURED')
        self.assertEqual(second['status'], 'UNCHANGED')
        self.assertEqual(before, (self.root / 'config.synthetic.json').read_bytes())
        self.assertFalse(first['services_started'])

    def test_missing_selection_does_not_use_ambient_java(self):
        with patch.dict('os.environ', {'JAVA_HOME': str(self.java)}):
            with self.assertRaisesRegex(ConfigError, 'JAVA_SELECTION_REQUIRED'):
                load_java(self.root)

    def test_wrong_version_or_platform_or_missing_compiler_refused(self):
        for text in ['JAVA_VERSION="21.0.9"\nOS_ARCH="x86_64"\nOS_NAME="Windows"\nIMAGE_TYPE="JDK"',
                     'JAVA_VERSION="21.0.8"\nOS_ARCH="aarch64"\nOS_NAME="Windows"\nIMAGE_TYPE="JDK"']:
            with self.subTest(release=text):
                (self.java / 'release').write_text(text)
                with self.assertRaises(ConfigError): describe_java(self.java)
        (self.java / 'bin/javac.exe').unlink()
        with self.assertRaises(ConfigError): describe_java(self.java)

    def test_runtime_replacement_is_detected(self):
        configure_local(self.root, self.java)
        (self.java / 'bin/server/jvm.dll').write_bytes(b'changed')
        with self.assertRaisesRegex(ConfigError, 'JAVA_SELECTION_CHANGED'):
            load_java(self.root)

    def test_existing_config_and_selection_never_overwritten(self):
        configure_local(self.root, self.java)
        path = self.root / '.tools/java-runtime.json'
        original = path.read_bytes()
        config = self.root / 'config.synthetic.json'
        doc = json.loads(config.read_text()); doc['synthetic_only'] = False
        config.write_text(json.dumps(doc)); bad = config.read_bytes()
        with self.assertRaises(ConfigError): configure_local(self.root, self.java)
        self.assertEqual(config.read_bytes(), bad)
        self.assertEqual(path.read_bytes(), original)

    def test_local_selection_is_bound_to_build_digest(self):
        configure_local(self.root, self.java)
        before = project_code_digest(self.root)
        path = self.root / '.tools/java-runtime.json'
        path.write_bytes(path.read_bytes() + b'\n')
        self.assertNotEqual(before, project_code_digest(self.root))

    def test_old_component_probe_cannot_launch_new_java_selection(self):
        from rwe.bootstrap import start_stack
        configure_local(self.root, self.java)
        (self.root / 'artifacts').mkdir()
        (self.root / 'artifacts/dependency-receipt.json').write_text(
            json.dumps({'status': 'PASS', 'java_selection_sha256': 'old'}))
        with patch('rwe.bootstrap.ROOT', self.root), \
             patch('rwe.bootstrap.readiness', return_value={'status': 'PASS'}), \
             patch('rwe.bootstrap.launch') as launch:
            with self.assertRaisesRegex(ConfigError, 'JAVA_COMPONENT_PROBE_STALE'):
                start_stack(self.root / 'config.synthetic.json')
            launch.assert_not_called()
        self.assertFalse((self.root / '.runtime/SYN-demo/launch-config.json').exists())

    def test_new_run_works_without_old_machine_config(self):
        first = new_run(self.root, 'demo')
        second = new_run(self.root, 'demo')
        self.assertNotEqual(first['config'], second['config'])
        doc = json.loads(Path(first['config']).read_text())
        self.assertTrue(Path(doc['runtime_root']).is_relative_to(self.root / '.runtime'))
        self.assertTrue(doc['synthetic_only'])
        self.assertFalse(first['data_seeded'])
        self.assertFalse((self.root / 'config.synthetic.json').exists())

    def test_existing_invalid_config_does_not_fallback_to_example(self):
        (self.root / 'config.synthetic.json').write_text('{"synthetic_only":false}')
        with self.assertRaises(ConfigError): new_run(self.root, 'demo')
        self.assertFalse((self.root / '.runtime').exists())

    def test_bad_name_and_wrong_template_rejected(self):
        with self.assertRaises(ConfigError): new_run(self.root, '../demo')
        path = self.root / 'config.synthetic.example.json'
        doc = json.loads(path.read_text()); doc['host'] = '0.0.0.0'
        path.write_text(json.dumps(doc))
        with self.assertRaises(ConfigError): new_run(self.root, 'demo')
        self.assertFalse((self.root / '.runtime').exists())


if __name__ == '__main__': unittest.main()
