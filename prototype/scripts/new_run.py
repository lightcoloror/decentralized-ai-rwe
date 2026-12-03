"""Create only an empty synthetic run configuration; no services/data are started."""
import argparse,json,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.local_environment import new_run
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--name',default='demo');args=ap.parse_args()
    print(json.dumps(new_run(ROOT,args.name)))
