"""Thin trusted node adapter over unchanged PTDS CSV/save/export/import primitives.

Observation values exist only in native PTDS and immutable synthetic source files.
The sidecar contains availability/provenance references, not a parallel observation DB.
Research callers must be authorized before invoking snapshot (P2 adds that boundary).
"""
import hashlib
import json
from contextlib import closing,contextmanager,ExitStack
from functools import wraps
from datetime import datetime,timezone
from pathlib import Path
from .fixtures import resolve_fixture
from .isolation import safe_path,ConfigError
from .native import load_core,ROOT

class NodeError(ValueError):pass
def now():return datetime.now(timezone.utc).isoformat()
def instant(value):
    if not isinstance(value,str):raise NodeError("INVALID_TIME")
    try:parsed=datetime.fromisoformat(value)
    except ValueError as e:raise NodeError("INVALID_TIME") from e
    if parsed.tzinfo is None:raise NodeError("TIMEZONE_REQUIRED")
    return parsed
def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")).hexdigest()

def serialized(method):
    @wraps(method)
    def call(self,*args,**kwargs):
        with self.write_lock():return method(self,*args,**kwargs)
    return call

META_DDL="""
CREATE TABLE availability (
 observation_id TEXT NOT NULL, revision INTEGER NOT NULL, payload_sha256 TEXT NOT NULL,
 available_at TEXT NOT NULL, basis TEXT NOT NULL, source_sha256 TEXT,
 PRIMARY KEY(observation_id,revision));
CREATE TRIGGER availability_no_update BEFORE UPDATE ON availability BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER availability_no_delete BEFORE DELETE ON availability BEGIN SELECT RAISE(ABORT,'append only'); END;
"""

class PersonalNode:
    def __init__(self,runtime,person,*,replay=False):
        if type(person)!=int or not 1<=person<=24:raise NodeError("NODE_NOT_ALLOWED")
        self.runtime=safe_path(runtime,ROOT/".runtime")
        if not self.runtime.name.startswith("SYN-"):raise NodeError("SYNTHETIC_RUN_REQUIRED")
        self.person=person;self.node_id=f"PN-SYN-{person:02}";self.instance_id=f"syn-person-{person:02}"
        self.root=safe_path(self.runtime/"nodes"/self.instance_id,self.runtime)
        self.spec={"replay":replay};self.modules=load_core()
        common=self.modules["h1_common"]
        dictionary=common.load_dictionary(ROOT/"vendor"/"ptds"/"app"/"core"/"h1-dictionary-0.1.json")
        self.registry=common.DictionaryRegistry([dictionary])
    @contextmanager
    def write_lock(self):
        # Separate from the native exchange lock: export_pending takes that lock
        # itself. Reuse PTDS's Windows/Unix primitive without recursive locking.
        folder=safe_path(self.runtime/"node-locks"/self.instance_id,self.runtime)
        folder.mkdir(parents=True,exist_ok=True)
        with ExitStack() as stack:
            try:stack.enter_context(self.modules["startorch_outbox"]._export_lock(folder))
            except OSError as e:raise NodeError("NODE_LOCK_UNAVAILABLE") from e
            yield
    def context(self,create=False):
        common=self.modules["h1_common"]
        safe_path(self.root,self.runtime)
        if not self.root.exists():
            if not create:raise NodeError("NODE_NOT_INITIALIZED")
            common.init_instance(self.root.parent,self.instance_id,"DEMO","Asia/Shanghai",self.node_id,now(),
                                 data_policy={"accept":["SYNTHETIC"]})
        ctx=common.load_instance(self.root)
        if ctx.kind!="DEMO" or tuple(ctx.accept)!=("SYNTHETIC",):raise NodeError("SYNTHETIC_INSTANCE_REQUIRED")
        for path in [ctx.startorch_db,ctx.startrack_db,ctx.exchange_dir,self.root/"availability.sqlite"]:
            safe_path(path,self.root)
        return ctx
    def meta(self):
        return self.modules["sqlite_util"].open_db(self.root/"availability.sqlite","rwe-availability/1",META_DDL,root=self.root)
    @serialized
    def import_fixture(self,fixture_id,expected_sha,*,nature="SYNTHETIC"):
        guard=self.modules["input_guard"]
        if guard.nature(nature,default="SYNTHETIC")!="SYNTHETIC":raise NodeError("SYNTHETIC_ONLY")
        guard.require_writable(self)
        try:fixture=resolve_fixture(fixture_id)
        except ValueError as e:raise NodeError("FIXTURE_NOT_ALLOWED") from e
        if fixture["person"]!=self.person or fixture["sha256"]!=expected_sha:raise NodeError("FIXTURE_NOT_ALLOWED")
        ctx=self.context(create=True)
        source=safe_path(self.root/"sources"/(expected_sha+".csv"),self.root)
        if source.exists() and hashlib.sha256(source.read_bytes()).hexdigest()!=expected_sha:raise NodeError("SOURCE_CHANGED")
        try:
            batch,items=self.modules["startorch_table"].parse_table(fixture["csv"],ctx,synthetic=True)
            _,future=self.modules["obs_time"].split(items,ctx.tz)
            if future:raise NodeError("FUTURE_OBSERVATION")
            outbox=self.modules["startorch_outbox"]
            with closing(outbox.open_startorch(ctx)) as conn:
                results=outbox.save_batch(conn,ctx,self.registry,items,batch_id=batch,
                                          request_id="CSV-"+fixture_id,saved_at=now())
                source.parent.mkdir(exist_ok=True)
                if not source.exists():source.write_bytes(fixture["csv"])
                outbox.export_pending(conn,ctx,exported_at=now())
            self._sync(ctx,results,expected_sha)
        except self.modules["h1_common"].H1Error as e:raise NodeError(e.code) from e
        return {"node_id":self.node_id,"fixture_id":fixture_id,"source_sha256":expected_sha,
                "native_count":self.native_count(),"revisions":[{"observation_id":r.observation_id,"revision":r.revision,"outcome":r.outcome} for r in results]}
    def _sync(self,ctx,results,source_sha):
        with closing(self.modules["startrack_server"].open_startrack(ctx)) as incoming:
            summary=self.modules["startrack_import"].import_pending(incoming,ctx,self.registry,imported_at=now())
            if summary.error:raise NodeError("NATIVE_IMPORT_FAILED:"+summary.error["code"])
            with closing(self.meta()) as meta:
                with self.modules["sqlite_util"].transaction(meta):
                    for result in results:
                        row=incoming.execute("SELECT payload_sha256, imported_at FROM h1_inbox WHERE observation_id=? AND revision=?",
                                             (result.observation_id,result.revision)).fetchone()
                        if not row:raise NodeError("NATIVE_REVISION_MISSING")
                        # A retry preserves an existing availability fact. A missing
                        # fact is only established now, never backdated to observation.
                        meta.execute("INSERT OR IGNORE INTO availability VALUES(?,?,?,?,?,?)",
                                     (result.observation_id,result.revision,row[0],now(),"adapter-observed-complete-import",source_sha))
    def native_count(self):
        if not self.root.exists():return 0
        ctx=self.context()
        with closing(self.modules["startorch_outbox"].open_startorch(ctx)) as conn:
            return conn.execute("SELECT COUNT(DISTINCT observation_id) FROM formal_observation").fetchone()[0]
    @serialized
    def retract_first(self,request_id):
        self.modules["input_guard"].require_writable(self)
        if request_id!=f"RETRACT-first-{self.person:02}":raise NodeError("FIXTURE_NOT_ALLOWED")
        ctx=self.context();outbox=self.modules["startorch_outbox"]
        # Resolve the exact native observation using its structured temporal field,
        # not a guessed unique-key serialization or mutable row index.
        with closing(outbox.open_startorch(ctx)) as conn:
            candidates=[json.loads(r[0]) for r in conn.execute("SELECT payload FROM formal_observation WHERE revision=1")]
            matches=[p for p in candidates if p["code"]=="AST" and p["temporal"]=={"role":"INSTANT","observed_at":"2026-10-01T08:00:00+08:00"}]
            if len(matches)!=1:raise NodeError("RETRACTION_TARGET_AMBIGUOUS")
            observation_id=matches[0]["observation_id"]
            result=outbox.retract_observation(conn,ctx,self.registry,observation_id,batch_id=request_id,request_id=request_id,saved_at=now())
            outbox.export_pending(conn,ctx,exported_at=now())
        with closing(self.meta()) as meta:
            previous=meta.execute("SELECT source_sha256 FROM availability WHERE observation_id=? ORDER BY revision DESC LIMIT 1",(observation_id,)).fetchone()
        self._sync(ctx,[result],previous[0] if previous else None)
        return {"observation_id":observation_id,"revision":result.revision,"outcome":result.outcome}
    def snapshot(self,as_of,*,mode="AS_KNOWN"):
        cutoff=instant(as_of)
        if mode not in {"AS_KNOWN","RETROSPECTIVE_COMPLETE"}:raise NodeError("TEMPORAL_MODE_UNSUPPORTED")
        ctx=self.context();versions={};unknown=set()
        with closing(self.meta()) as meta:
            mapping={(r[0],r[1]):r[2:] for r in meta.execute("SELECT observation_id,revision,payload_sha256,available_at,basis,source_sha256 FROM availability")}
        with closing(self.modules["startrack_server"].open_startrack(ctx)) as conn:
            for observation_id,revision,raw,payload_sha,imported_at in conn.execute("SELECT observation_id,revision,payload,payload_sha256,imported_at FROM h1_inbox ORDER BY revision"):
                payload=json.loads(raw)
                if mode=="AS_KNOWN" and max(instant(payload["saved_at"]),instant(imported_at))>cutoff:continue
                available=mapping.get((observation_id,revision))
                if not available or available[0]!=payload_sha:
                    unknown.add(observation_id);continue
                if mode=="AS_KNOWN" and instant(available[1])>cutoff:continue
                versions[observation_id]=(payload,imported_at,available)
        rows=[];excluded=[]
        for observation_id in sorted(unknown):excluded.append({"observation_id":observation_id,"reason":"MISSING_AVAILABILITY"})
        for observation_id,(p,imported_at,available) in versions.items():
            if observation_id in unknown or p["status"]!="ACTIVE":continue
            observed=p["temporal"].get("observed_at")
            if not observed:excluded.append({"observation_id":observation_id,"reason":"UNKNOWN_OBSERVATION_TIME"});continue
            if not instant("2026-10-01T00:00:00+08:00")<=instant(observed)<instant("2026-10-07T00:00:00+08:00"):continue
            if p["code"]!="AST" or p["unit_raw"]!="U/L" or p["unit_canonical"]!="U/L":
                excluded.append({"observation_id":observation_id,"reason":"UNSUPPORTED_FIELD_OR_UNIT"});continue
            if p["comparator"] is not None:
                excluded.append({"observation_id":observation_id,"reason":"INEQUALITY_NOT_EXACT"});continue
            rows.append({"observation_id":observation_id,"revision":p["revision"],"value":p["value_canonical"],"unit":"U/L",
                         "observed_at":observed,"saved_at":p["saved_at"],"imported_at":imported_at,"available_at":available[1],
                         "source_ref":p["source_ref"],"source_sha256":available[3],"payload_sha256":available[0]})
        rows.sort(key=lambda r:instant(r["observed_at"]))
        view={"node_id":self.node_id,"temporal_mode":mode,"as_of":as_of,"mapping_version":"availability/1",
              "rows":rows,"excluded":excluded,"status":"READY" if len(rows)==6 and not excluded else "INCOMPLETE"}
        view["digest"]=digest(view)
        return view
