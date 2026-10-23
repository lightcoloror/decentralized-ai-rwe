import json
import os
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from rwe.lifecycle import launch,stop,child_environment,is_owned_process
from rwe.isolation import safe_path,ConfigError
class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.runtime=ROOT/".runtime"/("SYN-test-"+uuid.uuid4().hex)
        self.runtime.mkdir(parents=True)
    def test_owned_child_only(self):
        import psutil
        rec=launch("test",[sys.executable,"-I","-B",str(ROOT/"tests"/"fixtures"/"owned_child.py")],self.runtime)
        try:
            self.assertTrue(psutil.pid_exists(rec["pid"]))
            self.assertEqual(stop("test",self.runtime),"STOPPED")
        finally:
            stop("test",self.runtime)
    def test_reused_pid_not_stopped(self):
        import psutil
        marker=self.runtime/"processes"/"stale.json";marker.parent.mkdir()
        marker.write_text(json.dumps({"pid":os.getpid(),"created":psutil.Process().create_time()+100,
                                     "runtime":str(self.runtime)}),encoding="utf-8")
        with self.assertRaisesRegex(ConfigError,"PID_REUSED"):stop("stale",self.runtime)
    def test_missing_marker_does_not_scan_or_kill_ports(self):
        self.assertEqual(stop("absent",self.runtime),"NOT_STARTED")
    def test_process_name_cannot_escape_ledger(self):
        with self.assertRaisesRegex(ConfigError,"PROCESS_NAME"):
            stop("../../sentinel",self.runtime)
    def test_live_duplicate_is_not_launched(self):
        command=[sys.executable,"-I","-B",str(ROOT/"tests"/"fixtures"/"owned_child.py")]
        launch("test",command,self.runtime)
        try:
            with self.assertRaisesRegex(ConfigError,"ALREADY_RUNNING"):launch("test",command,self.runtime)
        finally:stop("test",self.runtime)
    def test_owned_tree_excludes_unrelated_live_process(self):
        rec=launch("test",[sys.executable,"-I","-B",str(ROOT/"tests"/"fixtures"/"owned_child.py")],self.runtime)
        try:
            self.assertTrue(is_owned_process(rec,rec["pid"]))
            self.assertFalse(is_owned_process(rec,os.getpid()))
            self.assertFalse(is_owned_process(rec,"not-a-pid"))
        finally:stop("test",self.runtime)
    def test_concurrent_launch_has_one_owner(self):
        import concurrent.futures
        import threading
        gate=threading.Barrier(2)
        def attempt():
            gate.wait()
            try:
                launch("test",[sys.executable,"-I","-B",str(ROOT/"tests"/"fixtures"/"owned_child.py")],self.runtime)
                return "STARTED"
            except ConfigError:return "REJECTED"
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:attempt(),range(2)))
            self.assertEqual(sorted(results),["REJECTED","STARTED"])
        finally:stop("test",self.runtime)
    def test_ambient_application_secrets_not_inherited(self):
        from unittest.mock import patch
        with patch.dict(os.environ,{"OPENAI_API_KEY":"synthetic-test","PTDS_CONFIG":"LIVE_REAL","HTTP_PROXY":"synthetic-test"}):
            env=child_environment(self.runtime)
        for name in ("OPENAI_API_KEY","PTDS_CONFIG","HTTP_PROXY"):
            self.assertNotIn(name,env)
        self.assertTrue(Path(env["TEMP"]).is_relative_to(self.runtime))
    @unittest.skipUnless(os.name=="nt","Windows batch contract")
    def test_windows_batch_platform_is_explicit(self):
        env=child_environment(self.runtime)
        self.assertEqual(env.get("OS"),"Windows_NT")
        self.assertIn(".EXE",env.get("PATHEXT",""))
        self.assertIn("-DCoreEnvironmentBean.processImplementationClassName=com.arjuna.ats.internal.arjuna.utils.MBeanProcessId",env["JAVA_OPTS_APPEND"])
        self.assertNotIn("transactionStatusManagerEnable=false",env["JAVA_OPTS_APPEND"])
    @unittest.skipUnless(os.name=="nt","Windows-specific reparse check")
    def test_real_junction_is_denied(self):
        target=self.runtime/"sentinel";target.mkdir()
        link=self.runtime/"junction"
        result=subprocess.run(["cmd","/d","/c","mklink","/J",str(link),str(target)],capture_output=True)
        self.assertEqual(result.returncode,0,"Junction probe unavailable; cannot claim this boundary verified")
        with self.assertRaisesRegex(ConfigError,"REPARSE"):safe_path(link,ROOT/".runtime")
if __name__=="__main__":unittest.main()

