"""Lifecycle of explicitly owned child processes only. No system-service changes."""
import json
import os
import subprocess
import time
import re
from contextlib import contextmanager
from pathlib import Path
from .isolation import safe_path, ConfigError

ROOT=Path(__file__).resolve().parents[1]
KEYCLOAK_PID_OPTION="-DCoreEnvironmentBean.processImplementationClassName=com.arjuna.ats.internal.arjuna.utils.MBeanProcessId"
_CHILD_HANDLES={}
def is_owned_process(record,pid):
    import psutil
    if type(pid)!=int:return False
    try:
        parent=psutil.Process(record["pid"])
        if abs(parent.create_time()-record["created"])>.01:return False
        return pid in {parent.pid,*(p.pid for p in parent.children(recursive=True))}
    except psutil.NoSuchProcess:return False
def _name(name):
    if not isinstance(name,str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}",name):raise ConfigError("PROCESS_NAME_INVALID")

@contextmanager
def _process_lock(name,runtime):
    _name(name)
    directory=safe_path(runtime/"processes",ROOT/".runtime");directory.mkdir(parents=True,exist_ok=True)
    path=safe_path(directory/(name+".lock"),directory)
    with path.open("a+b") as handle:
        handle.seek(0,2)
        if handle.tell()==0:handle.write(b"0");handle.flush()
        handle.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as e:raise ConfigError("PROCESS_CONTROL_BUSY") from e
        try:yield
        finally:
            handle.seek(0)
            if os.name=="nt":msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
def child_environment(runtime):
    runtime=safe_path(runtime, ROOT/".runtime")
    tmp=runtime/"tmp";tmp.mkdir(parents=True,exist_ok=True)
    # Do not pass ambient application secrets, proxies, REAL instance config or user homes.
    keep={"SYSTEMROOT","WINDIR","COMSPEC","NUMBER_OF_PROCESSORS","PROCESSOR_ARCHITECTURE"}
    env={key:value for key,value in os.environ.items() if key.upper() in keep}
    if os.name=="nt":env.update({"OS":"Windows_NT","PATHEXT":".COM;.EXE;.BAT;.CMD"})
    system=Path(env.get("SystemRoot",env.get("SYSTEMROOT","C:/Windows")))
    home=runtime/"home";home.mkdir(exist_ok=True)
    env.update({"TEMP":str(tmp),"TMP":str(tmp),"PYTHONDONTWRITEBYTECODE":"1",
                "USERPROFILE":str(home),"APPDATA":str(home/"AppData"/"Roaming"),
                "LOCALAPPDATA":str(home/"AppData"/"Local"),
                "PATH":os.pathsep.join([str(ROOT/".venv"/"Scripts"),
                          "D:/Program Files/Eclipse Adoptium/jdk-21.0.8.9-hotspot/bin",str(system/"System32")]),
                "JAVA_HOME":"D:/Program Files/Eclipse Adoptium/jdk-21.0.8.9-hotspot",
                # Use Narayana's built-in JVM PID provider, not a bound TCP port.
                # Do not disable transaction recovery or transaction status checks.
                "JAVA_OPTS_APPEND":f'-Xms128m -Xmx1024m -Djava.io.tmpdir="{tmp}" -Duser.home="{home}" '
                    +KEYCLOAK_PID_OPTION,
                "PLAYWRIGHT_BROWSERS_PATH":str(ROOT/".cache"/"browsers")})
    return env
def launch(name,args,runtime,extra_env=None):
    _name(name);runtime=safe_path(runtime,ROOT/".runtime")
    with _process_lock(name,runtime):return _launch(name,args,runtime,extra_env)

def _launch(name,args,runtime,extra_env=None):
    import psutil
    runtime=safe_path(runtime,ROOT/".runtime")
    owned=runtime/"processes";owned.mkdir(parents=True,exist_ok=True)
    marker=owned/(name+".json")
    if marker.exists():
        old=json.loads(marker.read_text(encoding="utf-8"))
        if psutil.pid_exists(old["pid"]) and abs(psutil.Process(old["pid"]).create_time()-old["created"])<.01:
            raise ConfigError("OWNED_PROCESS_ALREADY_RUNNING")
    logs=runtime/"logs";logs.mkdir(exist_ok=True)
    env=child_environment(runtime);env.update(extra_env or {})
    with (logs/(name+".log")).open("ab") as log:
        p=subprocess.Popen(args,cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                           creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    obj={"pid":p.pid,"created":psutil.Process(p.pid).create_time(),"command":args,"runtime":str(runtime),"name":name}
    marker.write_text(json.dumps(obj,indent=2),encoding="utf-8")
    _CHILD_HANDLES[p.pid]=p
    return obj
def stop(name,runtime):
    _name(name);runtime=safe_path(runtime,ROOT/".runtime")
    if not (runtime/"processes"/(name+".json")).exists():return "NOT_STARTED"
    with _process_lock(name,runtime):return _stop(name,runtime)

def _stop(name,runtime):
    import psutil
    runtime=safe_path(runtime,ROOT/".runtime")
    marker=runtime/"processes"/(name+".json")
    if not marker.exists():return "NOT_STARTED"
    rec=json.loads(marker.read_text(encoding="utf-8"))
    try:proc=psutil.Process(rec["pid"])
    except psutil.NoSuchProcess:return "STOPPED"
    if abs(proc.create_time()-rec["created"])>.01:raise ConfigError("PID_REUSED_NOT_STOPPED")
    # PID + creation time + retained project-owned launch record, no port-based killing.
    if rec["runtime"]!=str(runtime):raise ConfigError("PROCESS_OWNER_MISMATCH")
    actual=" ".join(proc.cmdline()).replace("\\", "/").lower()
    if str(ROOT).replace("\\", "/").lower() not in actual:
        raise ConfigError("COMMAND_OWNER_MISMATCH_NOT_STOPPED")
    children=proc.children(recursive=True)
    for child in [*children,proc]:
        try:child.terminate()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs([*children,proc],timeout=5)
    for child in alive:
        try:child.kill()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(alive,timeout=3)
    handle=_CHILD_HANDLES.pop(rec["pid"],None)
    if handle and not alive:handle.wait(timeout=1)
    return "UNKNOWN_STOP" if alive else "STOPPED"

