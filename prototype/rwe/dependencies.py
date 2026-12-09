"""Fail-closed verification of project-local pinned dependency artifacts."""
import hashlib
import json
import re
from pathlib import Path
from .isolation import safe_path

class DependencyError(ValueError):pass

def project_code_digest(root):
    root=Path(root);entries={}
    for directory in ["rwe","scripts","tests","policies","ui","fixtures","schemas","expected"]:
        base=root/directory
        if not base.exists():continue
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in {".py",".java",".rego",".json",".html",".css",".js",".csv"}:
                safe_path(path,root)
                entries[path.relative_to(root).as_posix()]=sha256(path)
    for name in ["requirements.txt","config.synthetic.json"]:
        entries[name]=sha256(root/name)
    selection=root/'.tools/java-runtime.json'
    entries['.tools/java-runtime.json']=sha256(safe_path(selection,root)) if selection.exists() else None
    return hashlib.sha256(json.dumps(entries,sort_keys=True,separators=(",",":")).encode()).hexdigest()

def sha256(path):
    h=hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):h.update(block)
    return h.hexdigest()

def verify_wheel_lock(root):
    root=Path(root)
    lock=safe_path(root/"python-wheels.lock.json",root)
    if not lock.is_file():raise DependencyError("WHEEL_LOCK_MISSING")
    doc=json.loads(lock.read_text(encoding="utf-8"))
    entries=doc.get("wheels")
    if not isinstance(entries,list) or not entries:raise DependencyError("WHEEL_LOCK_EMPTY")
    names=set()
    for entry in entries:
        name=entry.get("name","")
        if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_.+!-]+\.whl",name) or ".." in name or name in names:
            raise DependencyError("WHEEL_NAME_INVALID")
        names.add(name)
        if not re.fullmatch(r"[a-f0-9]{64}",str(entry.get("sha256",""))):raise DependencyError("WHEEL_DIGEST_INVALID")
        path=safe_path(root/".cache"/"wheels"/name,root/".cache"/"wheels")
        if not path.is_file():raise DependencyError("WHEEL_MISSING:"+name)
        if sha256(path)!=entry["sha256"]:raise DependencyError("WHEEL_HASH_MISMATCH:"+name)
    return len(entries)

def verify_binary_lock(root):
    root=Path(root)
    lock=root/"artifacts"/"binary-lock.json"
    if not lock.is_file():raise DependencyError("BINARY_LOCK_MISSING")
    doc=json.loads(lock.read_text(encoding="utf-8"))
    expected={"keycloak":"4cd312c889af358a819a74a6c6f068f9ea159a6959e49924607cec95cfd4c1a4",
              "opa":"c8f08ee67544be8ca47b063f6656091c1dcb4aba6434c2cd4c5b498b0dcfa115"}
    for name,digest in expected.items():
        if doc.get(name,{}).get("sha256")!=digest:raise DependencyError("BINARY_PIN_MISMATCH")
    files=doc.get("installed_files")
    if not isinstance(files,list) or not files:raise DependencyError("BINARY_FILES_MISSING")
    for entry in files:
        path=safe_path(root/".tools"/entry["path"],root/".tools")
        if not path.is_file() or sha256(path)!=entry["sha256"]:raise DependencyError("BINARY_CHANGED:"+entry["path"])
    return len(files)
