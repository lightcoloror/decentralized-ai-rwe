"""Choose an existing pinned JDK and create missing synthetic configuration only."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rwe.local_environment import configure_local

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--java-home', type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(configure_local(ROOT, args.java_home), indent=2))
    except Exception as error:
        print(json.dumps({'status': 'BLOCKED', 'reason': str(error)}))
        sys.exit(1)
