"""Restore exact wheel bytes from a reviewed lock; never resolve new versions."""
import hashlib
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from rwe.isolation import safe_path


def read_wheel_lock(path):
    path = Path(path)
    if not path.is_file():
        raise RuntimeError('WHEEL_LOCK_REQUIRED')
    try:
        def require(condition):
            if not condition: raise ValueError('invalid lock')
        doc = json.loads(path.read_text(encoding='utf-8'))
        entries = doc['wheels']
        require(isinstance(entries, list) and entries)
        names = set()
        for entry in entries:
            require(isinstance(entry, dict) and set(entry) == {'name', 'sha256'})
            name = entry['name']
            require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_.+]+(?:-[A-Za-z0-9_.+]+){4,5}\.whl', name))
            require(name.lower() not in names)
            names.add(name.lower())
            require(isinstance(entry['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', entry['sha256']))
    except (KeyError, TypeError, ValueError):
        raise RuntimeError('WHEEL_LOCK_INVALID') from None
    return entries


def restore_wheels(lock_path, cache, fetch, *, offline=False):
    entries = read_wheel_lock(lock_path)
    cache = Path(cache)
    safe_path(cache, cache)
    missing = []
    # Validate every existing file before any download, preserving corrupt evidence.
    for entry in entries:
        path = safe_path(cache / entry['name'], cache)
        if path.exists():
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
                raise RuntimeError('WHEEL_HASH_MISMATCH:' + entry['name'])
        else:
            missing.append(entry)
    if offline and missing:
        raise RuntimeError('WHEEL_CACHE_MISSING:' + ','.join(e['name'] for e in missing))
    cache.mkdir(parents=True, exist_ok=True)
    downloaded = []
    for entry in missing:
        package, version = entry['name'].split('-')[:2]
        url = 'https://pypi.org/pypi/{}/{}/json'.format(
            urllib.parse.quote(package, safe=''), urllib.parse.quote(version, safe=''))
        request = urllib.request.Request(url, headers={'User-Agent': 'rwe-locked-wheel-restore'})
        with urllib.request.urlopen(request, timeout=45) as response:
            doc = json.load(response)
        matches = [row for row in doc.get('urls', []) if row.get('filename') == entry['name']
                   and row.get('packagetype') == 'bdist_wheel']
        if len(matches) != 1:
            raise RuntimeError('LOCKED_WHEEL_UNAVAILABLE:' + entry['name'])
        row = matches[0]
        if row.get('digests', {}).get('sha256') != entry['sha256']:
            raise RuntimeError('WHEEL_METADATA_HASH_MISMATCH:' + entry['name'])
        address = urllib.parse.urlsplit(row.get('url', ''))
        if (address.scheme != 'https' or address.netloc != 'files.pythonhosted.org'
                or address.fragment):
            raise RuntimeError('WHEEL_DOWNLOAD_ORIGIN_REJECTED')
        target = safe_path(cache / entry['name'], cache)
        fetch(row['url'], target, entry['sha256'])
        if hashlib.sha256(target.read_bytes()).hexdigest() != entry['sha256']:
            raise RuntimeError('WHEEL_HASH_MISMATCH:' + entry['name'])
        downloaded.append(entry['name'])
    return {'verified': [e['name'] for e in entries], 'downloaded': downloaded,
            'lock_unchanged': True, 'installed': False}
