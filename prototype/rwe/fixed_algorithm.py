"""Registered descriptive synthetic algorithm. No clinical or causal interpretation."""
import io
import re
import logging
from contextvars import ContextVar
from contextlib import redirect_stdout,redirect_stderr
from decimal import Decimal,InvalidOperation,localcontext

class OutputRejected(ValueError):pass
_IN_ALGORITHM=ContextVar("rwe_fixed_algorithm",default=False)
_record_factory=logging.getLogRecordFactory()
def _guarded_record(*args,**kwargs):
    if _IN_ALGORITHM.get():raise OutputRejected("ALGORITHM_OUTPUT_REJECTED")
    return _record_factory(*args,**kwargs)
logging.setLogRecordFactory(_guarded_record)
class NoOutput(io.TextIOBase):
    def __init__(self):self.seen=False
    def write(self,text):
        if text:self.seen=True;raise OutputRejected("ALGORITHM_OUTPUT_REJECTED")
        return 0
    def flush(self):pass

def guarded_call(function,*args):
    stdout=NoOutput();stderr=NoOutput()
    token=_IN_ALGORITHM.set(True)
    try:
        with redirect_stdout(stdout),redirect_stderr(stderr):result=function(*args)
        if stdout.seen or stderr.seen:raise OutputRejected("ALGORITHM_OUTPUT_REJECTED")
        return result
    except Exception:raise OutputRejected("ALGORITHM_OUTPUT_REJECTED") from None
    finally:_IN_ALGORITHM.reset(token)

def number(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,60})?",value):raise OutputRejected("INVALID_NUMERIC_FIELD")
    try:parsed=Decimal(value)
    except InvalidOperation:raise OutputRejected("INVALID_NUMERIC_FIELD") from None
    if not parsed.is_finite():raise OutputRejected("INVALID_NUMERIC_FIELD")
    return parsed

def domain_result(views,domain):
    if domain not in {"odd","even"} or not isinstance(views,list):raise OutputRejected("DOMAIN_INPUT_REJECTED")
    unique={}
    for view in views:
        if set(view)!={"subject_ref","rows"} or not isinstance(view["subject_ref"],str):raise OutputRejected("DOMAIN_INPUT_REJECTED")
        subject=view["subject_ref"]
        if subject in unique and unique[subject]!=view["rows"]:raise OutputRejected("CONFLICTING_SUBJECT_INPUT")
        unique[subject]=view["rows"]
    if not 3<=len(unique)<=12:raise OutputRejected("CELL_NOT_RELEASABLE")
    with localcontext() as context:
        context.prec=50;total=Decimal(0)
        for rows in unique.values():
            if not isinstance(rows,list) or len(rows)!=6:raise OutputRejected("INCOMPLETE_SUBJECT")
            ids=set();values=[]
            for row in rows:
                if set(row)!={"observation_id","value","unit"} or row["unit"]!="U/L" or not isinstance(row["observation_id"],str):
                    raise OutputRejected("ROW_SCHEMA_REJECTED")
                ids.add(row["observation_id"]);values.append(number(row["value"]))
            if len(ids)!=6:raise OutputRejected("DUPLICATE_OBSERVATION")
            total+=sum(values,Decimal(0))/Decimal(6)
    return {"schema_id":"domain-mean/1","domain":domain,"subject_count":len(unique),"subject_sum":format(total,"f"),"unit":"U/L"}

def validate_domain(result):
    if not isinstance(result,dict) or set(result)!={"schema_id","domain","subject_count","subject_sum","unit"}:raise OutputRejected("OUTPUT_SCHEMA_REJECTED")
    if result["schema_id"]!="domain-mean/1" or result["domain"] not in {"odd","even"} or result["unit"]!="U/L":raise OutputRejected("OUTPUT_SCHEMA_REJECTED")
    if type(result["subject_count"])!=int or not 3<=result["subject_count"]<=12:raise OutputRejected("CELL_NOT_RELEASABLE")
    value=number(result["subject_sum"])
    if value>Decimal(1000000):raise OutputRejected("OUTPUT_RANGE_REJECTED")
    return result

def combine_results(results):
    if not isinstance(results,list) or len(results)!=2:raise OutputRejected("TWO_DOMAINS_REQUIRED")
    checked=[validate_domain(r) for r in results]
    if {r["domain"] for r in checked}!={"odd","even"}:raise OutputRejected("DUPLICATE_DOMAIN_CONTRIBUTION")
    with localcontext() as context:
        context.prec=50
        count=sum(r["subject_count"] for r in checked);total=sum((number(r["subject_sum"]) for r in checked),Decimal(0))
        mean=total/Decimal(count)
    return {"schema_id":"subject-mean-result/1","subject_count":count,"subject_sum":format(total,"f"),"mean":format(mean,"f"),"unit":"U/L"}
