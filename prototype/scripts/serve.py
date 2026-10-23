"""Minimal P0 listener. Not the research UI, identity or PTDS data API."""
import argparse
import json
import os
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.isolation import ConfigError,validate_config

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--config",type=Path,required=True)
    ap.add_argument("--role",choices=["app","odd","even"],required=True)
    ap.add_argument("--stage",choices=["P0","P1","P2","P3","P4"],default="P0");args=ap.parse_args()
    doc=validate_config(json.loads(args.config.read_text(encoding="utf-8")),ROOT)
    token=os.environ.pop("RWE_BOOT_TOKEN","")
    if len(token)<32:raise ConfigError("EXPLICIT_BOOT_TOKEN_REQUIRED")
    if args.stage in {"P1","P2","P3","P4"} and args.role in {"odd","even"}:
        from rwe.gateway import make_server
        from rwe.isolation import safe_path
        secret=os.environ.pop("RWE_LAB_TOKEN","")
        runtime=safe_path(doc["runtime_root"],ROOT/".runtime")
        research_api=None
        if args.stage in {"P2","P3","P4"}:
            from rwe.node_api import NodeAPI
            research_api=NodeAPI(runtime,args.role,doc["ports"]["policy"],enable_execution=args.stage in {"P3","P4"},app_port=doc["ports"]["app"],service_token=secret)
            research_api.stage=args.stage
        server=make_server(runtime,args.role,token,secret,doc["ports"][args.role],research_api=research_api)
        try:server.serve_forever()
        finally:server.server_close()
        return
    from rwe.health import make_app
    import uvicorn
    if args.stage in {"P2","P3","P4"} and args.role=="app":
        from rwe.webapp import make_app as collaboration_app
        app=collaboration_app(doc,token,stage=args.stage)
    else:app=make_app(doc["run_id"],args.role,token,args.stage)
    uvicorn.run(app,host="127.0.0.1",port=doc["ports"][args.role],access_log=False,log_level="warning")
if __name__=="__main__":main()
