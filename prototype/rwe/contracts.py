"""Fixed protocol contract. P2 can negotiate it; execution is a separate gate."""
from .native import ROOT
from .ptds_node import digest
from .dependencies import sha256

ALGORITHM_ID="subject-mean/1"
DEFINITION={"id":ALGORITHM_ID,"field":"AST","unit":"U/L","records_per_subject":6,
            "subject_reduce":"Decimal sum / 6","population_reduce":"sum(subject_means) / distinct_subject_count",
            "missing_rule":"REJECT_INCOMPLETE_SUBJECT","minimum_domain_subjects":3,
            "output_schema":"subject-mean-result/1","free_code":False,"free_sql":False}
def algorithm_contract():
    implementation=ROOT/"rwe"/"fixed_algorithm.py"
    source_digest=sha256(implementation) if implementation.is_file() else None
    return {"id":ALGORITHM_ID,"digest":digest({"definition":DEFINITION,"implementation_sha256":source_digest}),
            "implementation_state":"REGISTERED" if source_digest else "DECLARED_NOT_EXECUTABLE"}
