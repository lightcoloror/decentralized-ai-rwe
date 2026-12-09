"""Explicit project-local acquisition. Never starts application services.
Pinned upstream archives are downloaded, verified, then extracted as vendor assets.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from rwe.isolation import safe_path
from rwe.dependency_restore import restore_wheels, read_wheel_lock
CACHE=ROOT/".cache"
TOOLS=ROOT/".tools"
COMMIT="822f94a70b3a406b6754d63cd6c7a132d9a44e10"
ARTIFACTS={
 "keycloak":("https://github.com/keycloak/keycloak/releases/download/26.8.1/keycloak-26.8.1.zip","4cd312c889af358a819a74a6c6f068f9ea159a6959e49924607cec95cfd4c1a4"),
 "opa":("https://github.com/open-policy-agent/opa/releases/download/v1.21.3/opa_windows_amd64.exe","c8f08ee67544be8ca47b063f6656091c1dcb4aba6434c2cd4c5b498b0dcfa115"),
}
def digest(data):return hashlib.sha256(data).hexdigest()
def write_json(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def fetch(url,path,expected=None):
    path=safe_path(path,ROOT)
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        data=path.read_bytes()
        if expected and digest(data)!=expected:raise RuntimeError("CACHE_HASH_MISMATCH")
        return data
    print("Downloading",path.name,flush=True)
    partial=safe_path(path.with_suffix(path.suffix+".partial"),ROOT)
    if partial.exists():raise RuntimeError("PARTIAL_DOWNLOAD_EXISTS:"+partial.name)
    request=urllib.request.Request(url,headers={"User-Agent":"rwe-synthetic-source-intake"})
    with urllib.request.urlopen(request,timeout=45) as response:
        with partial.open("xb") as out:
            shutil.copyfileobj(response,out)
    data=partial.read_bytes()
    if expected and digest(data)!=expected:raise RuntimeError("DOWNLOAD_HASH_MISMATCH")
    partial.replace(path)
    return data
def source():
    manifest=json.loads((ROOT/"ptds-source.lock.json").read_text(encoding="utf-8"))
    # GitHub CLI is the approved GitHub source route; bytes stay inside this project.
    archive=CACHE/"ptds-source.tar.gz"
    if not archive.exists():
        gh=shutil.which("gh")
        if not gh:raise RuntimeError("SOURCE_REQUIRES_GH_ON_PATH")
        proc=subprocess.run([gh,"api",f"repos/osszhaoke/sjia-mas-early-warning-platform/tarball/{COMMIT}"],
                            capture_output=True,timeout=60,check=True)
        archive.parent.mkdir(parents=True,exist_ok=True);archive.write_bytes(proc.stdout)
    with tarfile.open(fileobj=io.BytesIO(archive.read_bytes()),mode="r:gz") as tar:
        files={}
        for member in tar.getmembers():
            marker="/solutions/ptds/"
            if marker not in member.name or not member.isfile():continue
            rel=member.name.split(marker,1)[1]
            if ".." in PurePosixPath(rel).parts:raise RuntimeError("ARCHIVE_PATH")
            files[rel]=tar.extractfile(member).read()
    verified=[]
    for entry in manifest["entries"]:
        rel=entry["path"].removeprefix("solutions/ptds/")
        data=files[rel]
        blob=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        if blob!=entry["sha"]:raise RuntimeError("SOURCE_BLOB_MISMATCH:"+rel)
        verified.append({"path":rel,"git_blob":blob,"sha256":digest(data)})
    vendor=ROOT/"vendor"/"ptds"
    for entry in verified:
        path=vendor/entry["path"];data=files[entry["path"]]
        if path.exists() and path.read_bytes()!=data:
            raise RuntimeError("EXISTING_VENDOR_CHANGED:"+entry["path"])
        path.parent.mkdir(parents=True,exist_ok=True)
        if not path.exists():path.write_bytes(data)
    write_json(ROOT/"artifacts"/"source-receipt.json",{"commit":COMMIT,"verified":verified,"count":len(verified),"executed":False})
    print("PTDS source verified",len(verified),flush=True)
def binaries():
    TOOLS.mkdir(parents=True,exist_ok=True)
    installed=[]
    for key,(url,sha) in ARTIFACTS.items():
        data=fetch(url,CACHE/url.rsplit("/",1)[1],sha)
        if key=="opa":
            dest=TOOLS/"opa.exe"
            if dest.exists() and digest(dest.read_bytes())!=sha:raise RuntimeError("OPA_CHANGED")
            if not dest.exists():dest.write_bytes(data)
            installed.append({"path":"opa.exe","sha256":sha})
        else:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for name in z.namelist():
                    rel=PurePosixPath(name)
                    if rel.is_absolute() or ".." in rel.parts:raise RuntimeError("ZIP_PATH")
                for item in z.infolist():
                    dest=safe_path(TOOLS/item.filename,TOOLS)
                    if item.is_dir():dest.mkdir(parents=True,exist_ok=True);continue
                    content=z.read(item)
                    if dest.exists() and dest.read_bytes()!=content:raise RuntimeError("EXISTING_BINARY_CHANGED:"+item.filename)
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    if not dest.exists():dest.write_bytes(content)
                    installed.append({"path":item.filename,"sha256":digest(content)})
    lock={k:{"url":v[0],"sha256":v[1]} for k,v in ARTIFACTS.items()}
    lock["installed_files"]=installed
    write_json(ROOT/"artifacts"/"binary-lock.json",lock)
def wheels(offline=False):
    result=restore_wheels(ROOT/"python-wheels.lock.json",CACHE/"wheels",fetch,offline=offline)
    print(json.dumps(result),flush=True)
    return result

def python_env(offline=False):
    if sys.platform!="win32" or sys.version_info[:2]!=(3,13) or sys.maxsize<=2**32:
        raise RuntimeError("REQUIRES_WINDOWS_PYTHON_313_X64")
    # Restore before creating/mutating an environment. Missing lock never re-resolves.
    wheels(offline=offline)
    env_dir=ROOT/".venv"
    env=os.environ.copy()
    for k in list(env):
        if k.startswith(("PYTHON","PIP_")):env.pop(k)
    temp=ROOT/".tmp";temp.mkdir(exist_ok=True)
    env.update({"TEMP":str(temp),"TMP":str(temp),"PIP_CACHE_DIR":str(CACHE/"pip"),"PYTHONDONTWRITEBYTECODE":"1"})
    if not env_dir.exists():subprocess.run([sys.executable,"-I","-m","venv","--without-pip",str(env_dir)],env=env,check=True)
    py=env_dir/"Scripts"/"python.exe"
    if not (env_dir/"Lib"/"site-packages"/"pip").exists():
        subprocess.run([str(py),"-I","-m","ensurepip","--default-pip"],env=env,check=True)
    wheel_dir=CACHE/"wheels"
    lock=ROOT/"python-wheels.lock.json"
    pinned=read_wheel_lock(lock)
    for entry in pinned:
        if digest((wheel_dir/entry["name"]).read_bytes())!=entry["sha256"]:raise RuntimeError("WHEEL_HASH_MISMATCH")
    subprocess.run([str(py),"-I","-m","pip","--isolated","install","--no-index","--no-deps",*[str(wheel_dir/e["name"]) for e in pinned]],env=env,check=True)
    subprocess.run([str(py),"-I","-m","pip","check"],env=env,check=True)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("part",choices=["source","binaries","python","wheels"])
    ap.add_argument("--offline",action="store_true",help="Use existing verified wheel cache only (python/wheels).")
    args=ap.parse_args()
    if args.offline and args.part not in {"python","wheels"}:ap.error("--offline applies to python/wheels only")
    if args.part in {"python","wheels"}:
        {"python":python_env,"wheels":wheels}[args.part](offline=args.offline)
    else:{"source":source,"binaries":binaries}[args.part]()

