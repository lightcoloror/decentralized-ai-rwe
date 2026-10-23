"""Append-only object revisions and caller-scoped atomic idempotency receipts."""
import json
import re
import time
from .database import database,transaction
from .ptds_node import digest

class Conflict(ValueError):pass
DDL="""
CREATE TABLE IF NOT EXISTS events (
 seq INTEGER PRIMARY KEY AUTOINCREMENT,object_id TEXT NOT NULL,kind TEXT NOT NULL,
 revision INTEGER NOT NULL,payload TEXT NOT NULL,at REAL NOT NULL,
 UNIQUE(object_id,revision));
CREATE TABLE IF NOT EXISTS commands (
 scope TEXT NOT NULL,key TEXT NOT NULL,content_hash TEXT NOT NULL,receipt TEXT NOT NULL,at REAL NOT NULL,
 PRIMARY KEY(scope,key));
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS commands_no_update BEFORE UPDATE ON commands BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS commands_no_delete BEFORE DELETE ON commands BEGIN SELECT RAISE(ABORT,'append only'); END;
"""
class Ledger:
    def __init__(self,path,clock=time.time):
        self.path=path;self.clock=clock
        with database(path,DDL):pass
    @staticmethod
    def latest(conn,object_id):
        row=conn.execute("SELECT payload FROM events WHERE object_id=? ORDER BY revision DESC LIMIT 1",(object_id,)).fetchone()
        return json.loads(row[0]) if row else None
    def get(self,object_id):
        with database(self.path) as conn:return self.latest(conn,object_id)
    def append(self,conn,object_id,kind,payload,expected_revision):
        previous=self.latest(conn,object_id);revision=previous["revision"] if previous else 0
        if revision!=expected_revision:raise Conflict("REVISION_CONFLICT")
        value={**payload,"revision":revision+1}
        conn.execute("INSERT INTO events(object_id,kind,revision,payload,at) VALUES(?,?,?,?,?)",
                     (object_id,kind,revision+1,json.dumps(value,sort_keys=True,allow_nan=False),self.clock()))
        return value
    def command(self,actor,operation,resource,key,payload,action):
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}",key):raise Conflict("IDEMPOTENCY_KEY_REQUIRED")
        scope=digest([actor,operation,resource]);content_hash=digest(payload)
        with database(self.path) as conn,transaction(conn):
            previous=conn.execute("SELECT content_hash,receipt FROM commands WHERE scope=? AND key=?",(scope,key)).fetchone()
            if previous:
                if previous[0]!=content_hash:raise Conflict("IDEMPOTENCY_CONFLICT")
                return json.loads(previous[1])
            result=action(conn)
            conn.execute("INSERT INTO commands VALUES(?,?,?,?,?)",(scope,key,content_hash,json.dumps(result,sort_keys=True,allow_nan=False),self.clock()))
            return result
    def command_result(self,actor,operation,resource,key,payload):
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}",key):raise Conflict("IDEMPOTENCY_KEY_REQUIRED")
        with database(self.path) as conn:
            row=conn.execute("SELECT content_hash,receipt FROM commands WHERE scope=? AND key=?",(digest([actor,operation,resource]),key)).fetchone()
        if not row:return None
        if row[0]!=digest(payload):raise Conflict("IDEMPOTENCY_CONFLICT")
        return json.loads(row[1])
    def objects(self,prefix):
        with database(self.path) as conn:
            rows=conn.execute("SELECT payload FROM events WHERE seq IN (SELECT MAX(seq) FROM events GROUP BY object_id) AND object_id LIKE ? ORDER BY seq",(prefix+"%",))
            return [json.loads(row[0]) for row in rows]
