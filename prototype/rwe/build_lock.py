"""Explicit build freeze; normal startup never updates this manifest."""
import json
from .dependencies import project_code_digest,sha256,DependencyError
from .isolation import safe_path

def installed_inventory(root):
    folder=root/'.venv';result={}
    for part in ['Lib/site-packages','Scripts']:
        for path in sorted((folder/part).rglob('*')):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix!='.pyc':
                safe_path(path,folder);result[path.relative_to(root).as_posix()]=sha256(path)
    if not result:raise DependencyError('PRIVATE_RUNTIME_EMPTY')
    return result

def verify_code_lock(root):
    path=root/'build.lock.json'
    if not path.is_file():raise DependencyError('BUILD_LOCK_MISSING')
    doc=json.loads(path.read_text(encoding='utf-8'))
    if doc.get('code_digest')!=project_code_digest(root):raise DependencyError('UNLISTED_OR_CHANGED_PROJECT_CODE')
    return doc['code_digest']

def verify_build(root):
    code=verify_code_lock(root);doc=json.loads((root/'build.lock.json').read_text(encoding='utf-8'))
    if doc.get('installed_inventory')!=installed_inventory(root):raise DependencyError('INSTALLED_DEPENDENCY_CHANGED')
    for name,value in doc.get('locks',{}).items():
        if sha256(safe_path(root/name,root))!=value:raise DependencyError('DEPENDENCY_LOCK_CHANGED')
    if len(doc.get('locks',{}))!=3:raise DependencyError('BUILD_LOCK_INCOMPLETE')
    return code
