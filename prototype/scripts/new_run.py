"""Create only an empty synthetic run configuration; no services/data are started."""
import argparse,json,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.isolation import validate_config,safe_path
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--name',default='demo');args=ap.parse_args()
    import re
    if not re.fullmatch('[a-z0-9-]{1,30}',args.name):raise SystemExit('INVALID_SYNTHETIC_RUN_NAME')
    name='SYN-'+args.name+'-'+uuid.uuid4().hex[:8];runtime=safe_path(ROOT/'.runtime'/name,ROOT/'.runtime')
    doc=json.loads((ROOT/'config.synthetic.json').read_text(encoding='utf-8'));doc.update(run_id=name,runtime_root=str(runtime));validate_config(doc,ROOT)
    runtime.mkdir();path=runtime/'config.json';path.write_text(json.dumps(doc,indent=2),encoding='utf-8')
    print(json.dumps({'config':str(path),'started':False,'data_seeded':False}))
