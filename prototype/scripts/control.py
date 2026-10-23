"""Explicit start/stop/preflight; never autostarts, seeds data or opens a browser."""
import argparse
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.bootstrap import start_stack,stop_stack,readiness

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["start","stop","preflight"])
    ap.add_argument("--config",type=Path,required=True)
    ap.add_argument("--stage",choices=["P0","P1","P2","P3","P4"],default="P0");args=ap.parse_args()
    try:
        result=start_stack(args.config,args.stage) if args.action=="start" else {"stop":stop_stack,"preflight":readiness}[args.action](args.config)
        print(json.dumps(result,indent=2))
        sys.exit(1 if result.get("status")=="BLOCKED" or "UNKNOWN_STOP" in result.values() else 0)
    except Exception as e:
        print(json.dumps({"status":"BLOCKED","error_type":type(e).__name__,"reason":str(e)}));sys.exit(1)
