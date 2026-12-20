"""Application-controlled local learner notes, isolated by trusted owner and namespace.

SQLite is a local adapter; use a mounted persistent disk for a single-host deployment.
It is not a distributed MongoDB implementation or a full learner assessment system.
"""
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

class LearnerMemory:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, namespace TEXT NOT NULL,
                concept TEXT NOT NULL, observation TEXT NOT NULL, source TEXT NOT NULL,
                session TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL,
                approval_key TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS audit (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, namespace TEXT NOT NULL,
                action TEXT NOT NULL, detail TEXT NOT NULL, created REAL NOT NULL);
            """)

    @contextmanager
    def connect(self):
        # sqlite3.Connection's own context manager commits/rolls back, but does
        # not close the handle. Always close it explicitly, including on errors.
        db = sqlite3.connect(self.path, timeout=20)
        try:
            with db:
                yield db
        finally:
            db.close()

    def audit(self, owner, namespace, action, detail):
        with self.connect() as db:
            db.execute("DELETE FROM audit WHERE created < ?", (time.time()-365*86400,))
            db.execute("INSERT INTO audit VALUES(?,?,?,?,?,?)", (uuid.uuid4().hex,owner,namespace,action,json.dumps(detail),time.time()))

    def add(self, owner, namespace, concept, observation, source, session, days, approval_key):
        if not owner or not concept.strip() or not observation.strip():
            raise ValueError("A learner, concept and observation are required.")
        if source not in {"student_report", "educator", "diagnostic_tool", "tutor_observation"}:
            raise ValueError("Invalid evidence source.")
        if len(concept)>120 or len(observation)>1000:
            raise ValueError("Learning note is too long.")
        now=time.time(); id=uuid.uuid4().hex
        with self.connect() as db:
            db.execute("DELETE FROM notes WHERE expires <= ?", (now,))
            db.execute("INSERT OR IGNORE INTO notes VALUES(?,?,?,?,?,?,?,?,?,?)", (id,owner,namespace,concept.strip(),observation.strip(),source,session,now,now+days*86400,approval_key))
            row=db.execute("SELECT id FROM notes WHERE approval_key=? AND owner=? AND namespace=?",(approval_key,owner,namespace)).fetchone()
        return row[0] if row else None

    def list(self, owner, namespace, limit=12):
        with self.connect() as db:
            db.execute("DELETE FROM notes WHERE expires <= ?", (time.time(),))
            db.row_factory=sqlite3.Row
            rows=db.execute("SELECT id,concept,observation,source,session,created,expires FROM notes WHERE owner=? AND namespace=? ORDER BY created DESC LIMIT ?",(owner,namespace,limit)).fetchall()
        return [dict(row) for row in rows]

    def delete(self, owner, namespace, id):
        with self.connect() as db:
            return db.execute("DELETE FROM notes WHERE id=? AND owner=? AND namespace=?",(id,owner,namespace)).rowcount == 1

    def audit_list(self, owner, namespace):
        with self.connect() as db:
            db.row_factory=sqlite3.Row
            rows=db.execute("SELECT action,detail,created FROM audit WHERE owner=? AND namespace=? ORDER BY created DESC LIMIT 50",(owner,namespace)).fetchall()
        return [dict(row) for row in rows]
