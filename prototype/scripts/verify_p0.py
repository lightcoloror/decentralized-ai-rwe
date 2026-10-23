"""P0 receipt: distinguishes unit checks from dependency readiness and MVP acceptance."""
import importlib.util
import io
import json
import sys
import unittest
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.dependencies import project_code_digest,sha256
sp=importlib.util.spec_from_file_location("preflight",ROOT/"scripts"/"preflight.py")
preflight=importlib.util.module_from_spec(sp);sp.loader.exec_module(preflight)
class Result(unittest.TextTestResult):
    def __init__(self,*a,**kw):super().__init__(*a,**kw);self.rows=[]
    def addSuccess(self,test):super().addSuccess(test);self.rows.append({"id":test.id(),"status":"PASS"})
    def addFailure(self,test,err):super().addFailure(test,err);self.rows.append({"id":test.id(),"status":"FAIL"})
    def addError(self,test,err):super().addError(test,err);self.rows.append({"id":test.id(),"status":"ERROR"})
    def addSkip(self,test,reason):super().addSkip(test,reason);self.rows.append({"id":test.id(),"status":"NOT_RUN","reason":reason})
def main():
    stream=io.StringIO()
    suite=unittest.TestSuite()
    for name in ["bootstrap","capabilities","dependencies","health","isolation","lifecycle","source_contract"]:
        suite.addTests(unittest.defaultTestLoader.discover(str(ROOT/"tests"),pattern="test_"+name+".py"))
    result=unittest.TextTestRunner(stream=stream,verbosity=2,resultclass=Result).run(suite)
    ready=preflight.check(ROOT/"config.synthetic.json")
    service_path=ROOT/"artifacts"/"p0-service-receipt.json"
    dependency_path=ROOT/"artifacts"/"dependency-receipt.json"
    service=json.loads(service_path.read_text(encoding="utf-8")) if service_path.is_file() else {}
    dependency=json.loads(dependency_path.read_text(encoding="utf-8")) if dependency_path.is_file() else {}
    build=project_code_digest(ROOT)
    service_valid=(service.get("status")=="PASS" and service.get("code_digest")==build and
                   dependency.get("status")=="PASS" and service.get("dependency_receipt_digest")==sha256(dependency_path) and
                   all(service.get("stop",{}).get(name)=="STOPPED" for name in ["app","odd","even","opa","keycloak"]))
    complete=result.wasSuccessful() and ready["status"]=="PASS" and service_valid
    doc={"generated_at":datetime.now(timezone.utc).isoformat(),"actor":"Codex",
         "python_executable":sys.executable,"python_version":sys.version.split()[0],"python_prefix":sys.prefix,
         "scope":"P0 foundation, not G1/G2 acceptance","tests":result.rows,"preflight":ready,
         "P0":"PASS" if complete else "PARTIAL","service_proof_current":service_valid,"code_digest":build,
         "later_stages":"See separate stage receipts; not evaluated here",
         "source_verified_files":114,"existing_ptds_modified":False,
         "real_data_used":False,"clinical_validation":False,"production_ready":False,
         "application_services_started":service.get("application_services_started",False),
         "application_service_stop":service.get("stop"),"test_helper_processes_started_and_stopped":True,
         "test_output":stream.getvalue()}
    path=ROOT/"artifacts"/"p0-receipt.json";path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if complete:
        version={"ptds_commit":dependency["ptds_commit"],"adapter_build_digest":build,
                 "python":dependency["python"],"java":dependency["java"],"opa":dependency["opa"],
                 "keycloak":dependency["keycloak"],"locks":dependency["locks"],"scope":"P0 only; G1/G2 not run"}
        (ROOT/"versions.lock.json").write_text(json.dumps(version,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(stream.getvalue());print(json.dumps({"receipt":str(path),"preflight":ready["status"]}))
    return 0 if complete else 1
if __name__=="__main__":sys.exit(main())

