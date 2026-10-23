"""Closed synthetic catalog. No user-supplied path or file-content ingestion."""
import hashlib
import re

VARIANTS={"baseline","correct-first","missing-last","fill-last","unknown-unit","future","inequality"}
HEADER="code,value,unit,comparator,observed_at,observed_date,tz\n"

def get_fixture(person,variant="baseline"):
    if type(person)!=int or not 1<=person<=24 or variant not in VARIANTS:raise ValueError("FIXTURE_NOT_ALLOWED")
    times=range(1,7)
    if variant=="missing-last":times=range(1,6)
    if variant=="fill-last":times=[6]
    if variant in {"correct-first","unknown-unit","future","inequality"}:times=[1]
    lines=[]
    for t in times:
        value=10*person+t+(100 if variant=="correct-first" else 0)
        unit="UNKNOWN_UNIT" if variant=="unknown-unit" else "U/L"
        comparator="<" if variant=="inequality" else ""
        year=2999 if variant=="future" else 2026
        lines.append(f"AST,{value},{unit},{comparator},{year}-10-{t:02}T08:00:00+08:00,,\n")
    raw=(HEADER+"".join(lines)).encode("utf-8")
    return {"id":f"{variant}-{person:02}","person":person,"variant":variant,"csv":raw,
            "sha256":hashlib.sha256(raw).hexdigest(),"synthetic_only":True}

def resolve_fixture(fixture_id):
    if not isinstance(fixture_id,str):raise ValueError("FIXTURE_NOT_ALLOWED")
    match=re.fullmatch(r"([a-z-]+)-(\d{2})",fixture_id)
    if not match:raise ValueError("FIXTURE_NOT_ALLOWED")
    return get_fixture(int(match[2]),match[1])
