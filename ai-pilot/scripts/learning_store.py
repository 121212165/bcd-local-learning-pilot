import json
import pathlib
import re
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone

from learning_contract import canonical, digest


_SCHEMA = """
CREATE TABLE IF NOT EXISTS templates (
    version TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS content_nodes (
    id TEXT PRIMARY KEY,
    session TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('input', 'candidate', 'edit', 'rollback')),
    parent_id TEXT REFERENCES content_nodes(id),
    rollback_target TEXT REFERENCES content_nodes(id),
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS nodes_session ON content_nodes(session);
CREATE TABLE IF NOT EXISTS approvals (
    token_hash TEXT PRIMARY KEY,
    session TEXT NOT NULL,
    preview_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    session TEXT NOT NULL,
    event_type TEXT NOT NULL,
    content_hash TEXT,
    template_version TEXT,
    provider TEXT,
    model TEXT,
    status TEXT NOT NULL,
    error_code TEXT,
    attempt INTEGER NOT NULL,
    usage TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_session ON events(session);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS version_provenance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version_id INTEGER NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
    origin_kind TEXT NOT NULL,
    source_version_id INTEGER REFERENCES versions(id) ON DELETE SET NULL,
    template_id TEXT,
    prompt_id TEXT,
    model TEXT,
    provider TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS version_provenance_version ON version_provenance(version_id, created_at);
"""


def _now():
    return datetime.now(timezone.utc).isoformat()


def _code(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,96}", value):
        raise ValueError("invalid_metadata_code")
    return value


def _decode(row):
    if row is None:
        return None
    result = dict(row)
    for key in ("content", "usage"):
        if key in result:
            result[key] = json.loads(result[key])
    return result


class LearningStore:
    def __init__(self, database_path):
        path = pathlib.Path(database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, timeout=30, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._connections = [self._db]
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(_SCHEMA)
        for table in ("templates", "content_nodes", "events"):
            for operation in ("UPDATE", "DELETE"):
                self._db.execute(
                    f"CREATE TRIGGER IF NOT EXISTS immutable_{table}_{operation} "
                    f"BEFORE {operation} ON {table} BEGIN "
                    "SELECT RAISE(ABORT, 'append_only'); END"
                )
        self._db.commit()
        for name in ("add_template", "get_template", "head", "get_node", "list_nodes", "append_node",
                     "rollback", "create_approval", "consume_approval", "revoke_approval",
                     "record_event", "list_events", "add_version", "list_versions",
                     "add_version_provenance", "list_version_provenance"):
            setattr(self, name, self._locked(getattr(self, name)))

    def _locked(self, func):
        def wrapper(*args, **kwargs):
            with self._lock:
                return func(*args, **kwargs)
        return wrapper

    def close(self):
        with self._lock:
            for connection in self._connections:
                connection.close()
            self._connections.clear()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def add_template(self, version, content):
        _code(version)
        try:
            with self._db:
                self._db.execute("INSERT INTO templates VALUES (?, ?, ?, ?)",
                                 (version, canonical(content), digest(content), _now()))
        except sqlite3.IntegrityError:
            raise ValueError("template_version_exists") from None
        return self.get_template(version)

    def get_template(self, version):
        return _decode(self._db.execute("SELECT * FROM templates WHERE version = ?", (version,)).fetchone())

    def head(self, session):
        return _decode(self._db.execute(
            "SELECT * FROM content_nodes WHERE session = ? ORDER BY rowid DESC LIMIT 1", (session,)
        ).fetchone())

    def get_node(self, session, node_id):
        return _decode(self._db.execute(
            "SELECT * FROM content_nodes WHERE session = ? AND id = ?", (session, node_id)
        ).fetchone())

    def list_nodes(self, session):
        return [_decode(row) for row in self._db.execute(
            "SELECT * FROM content_nodes WHERE session = ? ORDER BY rowid", (session,)
        )]

    def _insert_node(self, session, kind, content, status, rollback_target=None):
        head = self.head(session)
        node_id = uuid.uuid4().hex
        self._db.execute("INSERT INTO content_nodes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (node_id, session, kind, head["id"] if head else None, rollback_target,
                          canonical(content), digest(content), status, _now()))
        return self.get_node(session, node_id)

    def append_node(self, session, kind, content, status="created"):
        _code(session)
        _code(status)
        if kind not in {"input", "candidate", "edit"}:
            raise ValueError("invalid_node_kind")
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            return self._insert_node(session, kind, content, status)

    def rollback(self, session, target_id):
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            target = self.get_node(session, target_id)
            if target is None:
                raise ValueError("rollback_target_not_found")
            return self._insert_node(session, "rollback", target["content"], "created", target_id)

    def create_approval(self, session, preview):
        _code(session)
        token = secrets.token_urlsafe(32)
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        with self._db:
            self._db.execute("INSERT INTO approvals VALUES (?, ?, ?, ?)",
                             (digest(token), session, digest(preview), _now()))
            self._db.execute("DELETE FROM approvals WHERE created_at < ?", (cutoff,))
        return token

    def consume_approval(self, session, token, preview):
        with self._db:
            cursor = self._db.execute(
                "DELETE FROM approvals WHERE token_hash = ? AND session = ? AND preview_hash = ?",
                (digest(token), session, digest(preview)),
            )
            return cursor.rowcount == 1

    def revoke_approval(self, session, token):
        with self._db:
            cursor = self._db.execute(
                "DELETE FROM approvals WHERE token_hash = ? AND session = ?",
                (digest(token), session),
            )
            return cursor.rowcount == 1

    def record_event(self, session, event_type, *, content_hash=None, template_version=None,
                     provider=None, model=None, status="created", error_code=None, attempt=1, usage=None):
        for value in (session, event_type, status):
            _code(value)
        for value in (template_version, provider, model, error_code):
            if value is not None:
                _code(value)
        if content_hash is not None and (not isinstance(content_hash, str) or
                                         not re.fullmatch(r"[0-9a-f]{64}", content_hash)):
            raise ValueError("invalid_content_hash")
        if type(attempt) is not int or attempt < 1:
            raise ValueError("invalid_attempt")
        usage = {} if usage is None else usage
        if (not isinstance(usage, dict) or set(usage) - {"input_tokens", "output_tokens", "total_tokens"}
                or any(type(value) is not int or value < 0 for value in usage.values())):
            raise ValueError("invalid_usage")
        event_id = uuid.uuid4().hex
        with self._db:
            self._db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (event_id, session, event_type, content_hash, template_version,
                              provider, model, status, error_code, attempt, canonical(usage), _now()))
        return _decode(self._db.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone())

    def list_events(self, session):
        return [_decode(row) for row in self._db.execute(
            "SELECT * FROM events WHERE session = ? ORDER BY rowid", (session,)
        )]

    def add_version(self, version, title, body):
        for value in (version, title, body):
            if not isinstance(value, str):
                raise ValueError("invalid_version_field")
        if len(body.encode("utf-8")) > 512 * 1024:
            raise ValueError("version_body_too_large")
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO versions (version, title, body, created_at) VALUES (?, ?, ?, ?)",
                (version, title, body, _now()),
            )
        return dict(self._db.execute("SELECT * FROM versions WHERE id = ?", (cursor.lastrowid,)).fetchone())

    def list_versions(self):
        return [dict(row) for row in self._db.execute("SELECT * FROM versions ORDER BY id")]

    def add_version_provenance(self, version_id, origin_kind, *, source_version_id=None, template_id=None,
                               prompt_id=None, model=None, provider=None, status="draft"):
        if type(version_id) is not int or (source_version_id is not None and type(source_version_id) is not int):
            raise ValueError("invalid_version_id")
        for value in (origin_kind, status):
            if not isinstance(value, str):
                raise ValueError("invalid_metadata_code")
            _code(value)
        for value in (template_id, prompt_id, model, provider):
            if value is not None:
                _code(value)
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO version_provenance "
                "(version_id, origin_kind, source_version_id, template_id, prompt_id, model, provider, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (version_id, origin_kind, source_version_id, template_id, prompt_id, model, provider, status, _now()),
            )
        return dict(self._db.execute("SELECT * FROM version_provenance WHERE id = ?", (cursor.lastrowid,)).fetchone())

    def list_version_provenance(self, version_id):
        if type(version_id) is not int:
            raise ValueError("invalid_version_id")
        return [dict(row) for row in self._db.execute(
            "SELECT * FROM version_provenance WHERE version_id = ? ORDER BY created_at DESC, id DESC", (version_id,)
        )]
