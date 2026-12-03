"""Restore fixed binaries in a new SYN directory; never execute the binaries."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
import uuid
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('binary_restore_prepare', Path(__file__).with_name('prepare.py'))
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)
from rwe.dependencies import sha256, verify_binary_lock


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--confirm-fixed-downloads', action='store_true', required=True)
    parser.parse_args()
    project = prepare.ROOT
    run = project / '.runtime' / ('SYN-binary-restore-' + uuid.uuid4().hex[:10])
    run.mkdir(parents=True, exist_ok=False)
    original = project / 'artifacts/binary-lock.json'
    original_hash = sha256(original) if original.exists() else None
    report = {'schema_version': 'rwe-binary-restore-probe/1',
              'started_at': datetime.now(timezone.utc).isoformat(),
              'scope': 'EMPTY_BINARY_CACHE', 'binaries_executed': False,
              'application_services_started': False, 'G2': 'NOT_RUN',
              'source_sha256': {'prepare.py': sha256(project / 'scripts/prepare.py'),
                                'verify_binary_restore.py': sha256(Path(__file__))}}
    prepare.ROOT, prepare.CACHE, prepare.TOOLS = run, run / '.cache', run / '.tools'
    code = 1
    try:
        prepare.binaries()
        report['verified_files'] = verify_binary_lock(run)
        local_lock = run / 'artifacts/binary-lock.json'
        first_hash = sha256(local_lock)
        # A second restore must work without network and keep the same manifest.
        with patch.object(prepare.urllib.request, 'urlopen', side_effect=RuntimeError('UNEXPECTED_NETWORK')):
            prepare.binaries()
        if sha256(local_lock) != first_hash or verify_binary_lock(run) != report['verified_files']:
            raise RuntimeError('BINARY_RESTORE_NOT_IDEMPOTENT')
        report['offline_retry'] = 'PASS'
        report['binary_lock_sha256'] = first_hash
        report['archives'] = {p.name: {'sha256': sha256(p), 'bytes': p.stat().st_size}
                              for p in prepare.CACHE.iterdir() if p.is_file()}
        report['status'] = 'PASS_EMPTY_BINARY_CACHE'
        code = 0
    except Exception as error:
        report['status'] = 'BLOCKED'
        report['error_type'] = type(error).__name__
        if isinstance(error, RuntimeError): report['error_code'] = str(error)
        if hasattr(error, 'code'): report['http_status'] = error.code
    report['original_lock_unchanged'] = (sha256(original) if original.exists() else None) == original_hash
    if not report['original_lock_unchanged']:
        report['status'] = 'FAIL_ORIGINAL_LOCK_CHANGED'
        code = 1
    report['finished_at'] = datetime.now(timezone.utc).isoformat()
    out = run / 'receipt.json'
    out.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': report['status'], 'receipt': str(out)}))
    return code


if __name__ == '__main__': sys.exit(main())
