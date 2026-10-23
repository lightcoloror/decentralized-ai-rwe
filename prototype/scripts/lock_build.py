"""Intentional project build freeze, never called automatically by startup."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.build_lock import installed_inventory
from rwe.dependencies import project_code_digest,sha256,verify_binary_lock,verify_wheel_lock
from rwe.native import verify_source
from rwe.ptds_node import now
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--confirm-synthetic-build',action='store_true',required=True);ap.parse_args()
    verify_source();verify_binary_lock(ROOT);verify_wheel_lock(ROOT)
    path=ROOT/'build.lock.json'
    if path.exists():
        old=json.loads(path.read_text(encoding='utf-8'));archive=ROOT/'artifacts'/'build-history';archive.mkdir(exist_ok=True)
        target=archive/(sha256(path)+'.json')
        if not target.exists():target.write_bytes(path.read_bytes())
    manifest={'schema_version':'rwe-build/1','generated_at':now(),'code_digest':project_code_digest(ROOT),'ptds_commit':verify_source(),
        'locks':{p:sha256(ROOT/p) for p in ['ptds-source.lock.json','python-wheels.lock.json','artifacts/binary-lock.json']},
        'installed_inventory':installed_inventory(ROOT),'clinical_validation':False,'real_ai':False}
    path.write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps({'build_digest':manifest['code_digest'],'installed_files':len(manifest['installed_inventory']),'status':'FROZEN_NOT_YET_ACCEPTED'}))
