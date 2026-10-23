"""Start only the packaged synthetic demo, never the user's PTDS store."""
from pathlib import Path
import argparse, subprocess, sys
base=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8790);a=p.parse_args()
raise SystemExit(subprocess.call([sys.executable,'-B',str(base/'app/server.py'),'--root',str(base/'runtime-data'),'--config',str(base/'app/config.json'),'--port',str(a.port)]))
