"""Recover fixed official downloads over bounded Range requests; final SHA256 is mandatory."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import time
import urllib.request
ROOT=Path(__file__).resolve().parents[1]
KNOWN={
 "keycloak":("https://github.com/keycloak/keycloak/releases/download/26.8.1/keycloak-26.8.1.zip",174193327,
             "4cd312c889af358a819a74a6c6f068f9ea159a6959e49924607cec95cfd4c1a4",ROOT/".cache"/"keycloak-26.8.1.zip"),
 "opa":("https://github.com/open-policy-agent/opa/releases/download/v1.21.3/opa_windows_amd64.exe",64625664,
        "c8f08ee67544be8ca47b063f6656091c1dcb4aba6434c2cd4c5b498b0dcfa115",ROOT/".cache"/"opa_windows_amd64.exe")
}
def fetch_json(url):
    with urllib.request.urlopen(url,timeout=20) as r:return json.load(r)
def spec(name):
    if name in KNOWN:return KNOWN[name]
    doc=fetch_json("https://pypi.org/pypi/playwright/1.54.0/json")
    entries=[x for x in doc["urls"] if x["filename"]=="playwright-1.54.0-py3-none-win_amd64.whl"]
    if len(entries)!=1:raise RuntimeError("FIXED_WHEEL_MISSING")
    e=entries[0]
    if not e["url"].startswith("https://files.pythonhosted.org/"):raise RuntimeError("UNEXPECTED_PYPI_HOST")
    return e["url"],e["size"],e["digests"]["sha256"],ROOT/".cache"/"wheels"/e["filename"]
def download(name,workers=4):
    url,total,sha,destination=spec(name)
    old_parts=ROOT/".cache"/"ranges"/name
    parts=ROOT/".cache"/"ranges"/(name+"-256k");parts.mkdir(parents=True,exist_ok=True)
    size=256*1024
    count=(total+size-1)//size
    # Reuse complete earlier 2 MiB ranges without requesting those bytes again.
    for old in old_parts.glob("*.part"):
        old_index=int(old.stem);old_start=old_index*2*1024*1024
        if old.stat().st_size!=min(2*1024*1024,total-old_start):continue
        data=old.read_bytes()
        for offset in range(0,len(data),size):
            target=parts/f"{(old_start+offset)//size:05}.part"
            if not target.exists():target.write_bytes(data[offset:offset+size])
    def chunk(i):
        start=i*size;end=min(total,(i+1)*size)-1
        target=parts/f"{i:05}.part"
        if target.exists() and target.stat().st_size==end-start+1:return i
        req=urllib.request.Request(url,headers={"Range":f"bytes={start}-{end}","User-Agent":"rwe-pinned-intake"})
        for attempt in range(2):
            try:
                started=time.monotonic()
                with urllib.request.urlopen(req,timeout=10) as r:
                    if r.status!=206 or r.headers.get("Content-Range")!=f"bytes {start}-{end}/{total}":
                        raise RuntimeError("RANGE_NOT_HONORED")
                    blocks=[];received=0
                    while received<end-start+1:
                        if time.monotonic()-started>35:raise TimeoutError("CHUNK_DEADLINE")
                        block=r.read(min(32768,end-start+1-received))
                        if not block:break
                        blocks.append(block);received+=len(block)
                    data=b"".join(blocks)
                if len(data)!=end-start+1:raise RuntimeError("RANGE_LENGTH")
                target.write_bytes(data);return i
            except Exception:
                if attempt:raise
    errors=[]
    pool=concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    try:
        futures={pool.submit(chunk,i):i for i in range(count)}
        for done,future in enumerate(concurrent.futures.as_completed(futures),1):
            try:future.result()
            except Exception as e:
                errors.append(futures[future])
                print(f"{name}: chunk {futures[future]} failed ({type(e).__name__})",flush=True)
            if done%32==0 or done==count:print(f"{name}: {done}/{count} checked, {len(errors)} errors",flush=True)
    finally:pool.shutdown(wait=True,cancel_futures=True)
    if errors:raise RuntimeError("MISSING_CHUNKS:"+str(errors))
    combined=destination.with_suffix(destination.suffix+".verified-download")
    destination.parent.mkdir(parents=True,exist_ok=True)
    h=hashlib.sha256()
    with combined.open("wb") as out:
        for i in range(count):
            data=(parts/f"{i:05}.part").read_bytes();h.update(data);out.write(data)
    if h.hexdigest()!=sha:raise RuntimeError("FINAL_HASH_MISMATCH")
    if destination.exists():
        if hashlib.sha256(destination.read_bytes()).hexdigest()==sha:
            print(name,"already verified",flush=True);return
        # Preserve failed downloads under this project's cache, never overwrite other data.
        backup=destination.with_name(destination.name+f".incomplete-{time.time_ns()}")
        destination.rename(backup)
    combined.rename(destination)
    print(name,"VERIFIED",sha,flush=True)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("name",choices=["keycloak","opa","playwright"])
    ap.add_argument("--workers",type=int,choices=range(1,9),default=4);a=ap.parse_args()
    download(a.name,a.workers)

