"""Explicit online, empty-cache wheel restoration probe; no installs/services."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import uuid
import importlib.util
import subprocess
from datetime import datetime, timezone

spec = importlib.util.spec_from_file_location('rwe_prepare_probe', Path(__file__).with_name('prepare.py'))
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--confirm-fixed-downloads', action='store_true', required=True)
    parser.add_argument('--install-python', action='store_true',
                        help='Also create a new isolated project-local Python environment.')
    args = parser.parse_args()
    project = prepare.ROOT
    run = project / '.runtime' / ('SYN-wheel-restore-' + uuid.uuid4().hex[:10])
    run.mkdir(parents=True, exist_ok=False)
    lock = project / 'python-wheels.lock.json'
    before = lock.read_bytes()
    (run / lock.name).write_bytes(before)
    (run / 'requirements.txt').write_bytes((project / 'requirements.txt').read_bytes())
    prepare.ROOT = run
    prepare.CACHE = run / '.cache'
    receipt = {'schema_version': 'rwe-wheel-restore-probe/1',
               'started_at': datetime.now(timezone.utc).isoformat(),
               'lock_sha256': hashlib.sha256(before).hexdigest(),
               'scope': 'EMPTY_WHEEL_CACHE_ONLY', 'installed': False,
               'services_started': False, 'G2': 'NOT_RUN'}
    code = 1
    try:
        receipt['online'] = prepare.wheels()
        receipt['offline'] = prepare.wheels(offline=True)
        if args.install_python:
            prepare.python_env(offline=True)
            py = run / '.venv' / 'Scripts' / 'python.exe'
            expected = {row['name'].split('-')[0]: row['name'].split('-')[1]
                        for row in prepare.read_wheel_lock(run / lock.name)}
            code_text = ('import importlib.metadata as m,json,sys; '
                         'print(json.dumps({"prefix":sys.prefix,"versions":'
                         '{n:m.version(n) for n in ' + repr(list(expected)) + '}}))')
            result = subprocess.run([str(py), '-I', '-B', '-c', code_text],
                                    capture_output=True, text=True, check=True, timeout=30)
            actual = json.loads(result.stdout)
            if Path(actual['prefix']).resolve() != (run / '.venv').resolve() or actual['versions'] != expected:
                raise RuntimeError('INSTALLED_VERSION_OR_PREFIX_MISMATCH')
            receipt['python'] = actual
            receipt['installed'] = True
        if before != lock.read_bytes() or before != (run / lock.name).read_bytes():
            raise RuntimeError('LOCK_CHANGED_DURING_PROBE')
        receipt['status'] = 'PASS_FRESH_PYTHON_RESTORE' if args.install_python else 'PASS_EMPTY_WHEEL_CACHE'
        code = 0
    except Exception as error:
        receipt['status'] = 'BLOCKED'
        # Public source URLs only; do not serialize proxy settings or auth context.
        receipt['error_type'] = type(error).__name__
        if isinstance(error, RuntimeError): receipt['error_code'] = str(error)
        if hasattr(error, 'code'): receipt['http_status'] = error.code
        receipt['verified_cached'] = [p.name for p in (prepare.CACHE / 'wheels').glob('*.whl')]
    receipt['finished_at'] = datetime.now(timezone.utc).isoformat()
    path = run / 'receipt.json'
    path.write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps({'status': receipt['status'], 'receipt': str(path)}))
    return code


if __name__ == '__main__':
    sys.exit(main())
