"""Versioned SQLite schema migrations for the offline workflow ledger."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
import sqlite3

from .contracts import CLASSIFICATIONS, RISK_LEVELS, load_workflows

SCHEMA_VERSION = 6

MIGRATION_1 = """
CREATE TABLE IF NOT EXISTS schema_migrations (
  version INTEGER PRIMARY KEY,
  applied_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  event_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  run_id TEXT,
  event_sha256 TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  event_type TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  payload_ref TEXT NOT NULL,
  payload_sha256 TEXT NOT NULL,
  received_at TEXT NOT NULL,
  body_json TEXT NOT NULL,
  PRIMARY KEY (event_id, tenant_id),
  UNIQUE (idempotency_key, tenant_id),
  UNIQUE (event_sha256, tenant_id)
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  workflow_id TEXT NOT NULL,
  workflow_version TEXT NOT NULL,
  event_id TEXT NOT NULL,
  correlation_id TEXT NOT NULL,
  state TEXT NOT NULL,
  revision INTEGER NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  lease_owner TEXT,
  lease_expires_at TEXT,
  lease_epoch INTEGER NOT NULL DEFAULT 0,
  approval_id TEXT,
  source_lock_sha256 TEXT NOT NULL,
  deadline_at TEXT NOT NULL,
  stale INTEGER NOT NULL DEFAULT 0,
  revoked INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (run_id, tenant_id),
  UNIQUE (run_id, tenant_id),
  FOREIGN KEY (event_id, tenant_id) REFERENCES events(event_id, tenant_id)
);
CREATE TABLE IF NOT EXISTS transitions (
  transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  from_state TEXT,
  to_state TEXT NOT NULL,
  event_id TEXT,
  revision INTEGER NOT NULL,
  reconciliation_ref TEXT,
  occurred_at TEXT NOT NULL,
  FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id),
  FOREIGN KEY (event_id, tenant_id) REFERENCES events(event_id, tenant_id)
);
CREATE TABLE IF NOT EXISTS approvals (
  approval_id TEXT NOT NULL,
  run_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  approver_id TEXT NOT NULL,
  action TEXT NOT NULL,
  payload_sha256 TEXT NOT NULL,
  policy_sha256 TEXT NOT NULL,
  nonce TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  result TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (approval_id, run_id, tenant_id),
  FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id)
);
CREATE TABLE IF NOT EXISTS nonces (
  nonce TEXT PRIMARY KEY,
  run_id TEXT,
  tenant_id TEXT,
  approval_id TEXT,
  expires_at TEXT NOT NULL,
  consumed_at TEXT NOT NULL,
  retention_until TEXT NOT NULL,
  result TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
  outbox_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  event_id TEXT NOT NULL,
  payload_ref TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (run_id, tenant_id, event_id),
  FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id),
  FOREIGN KEY (event_id, tenant_id) REFERENCES events(event_id, tenant_id)
);
CREATE TABLE IF NOT EXISTS dlq (
  dlq_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  reason TEXT NOT NULL,
  sanitized_ref TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id)
);
CREATE TRIGGER IF NOT EXISTS events_no_update
BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT, 'IMMUTABLE_EVENT'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete
BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT, 'IMMUTABLE_EVENT'); END;
"""

MIGRATION_2 = """
CREATE INDEX IF NOT EXISTS idx_runs_tenant_state ON runs(tenant_id, state);
CREATE INDEX IF NOT EXISTS idx_transitions_run ON transitions(run_id, tenant_id, revision);
CREATE INDEX IF NOT EXISTS idx_outbox_pending ON outbox(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_nonce_retention ON nonces(retention_until);
"""

APPROVALS_V3_TABLE = """
CREATE TABLE approvals_v3 (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  approval_id TEXT NOT NULL,
  run_id TEXT,
  tenant_id TEXT NOT NULL,
  actor_id TEXT NOT NULL,
  approver_id TEXT NOT NULL,
  approver_role TEXT NOT NULL,
  action TEXT NOT NULL,
  target_id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  workflow_id TEXT NOT NULL,
  risk TEXT NOT NULL,
  payload_sha256 TEXT NOT NULL,
  policy_sha256 TEXT NOT NULL,
  policy_epoch INTEGER NOT NULL,
  nonce TEXT NOT NULL,
  evidence_refs_json TEXT NOT NULL,
  max_spend_usd TEXT NOT NULL,
  issued_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  result TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (approval_id, run_id, tenant_id),
  FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id)
)
"""

APPROVALS_V3_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_approvals_run ON approvals(run_id, tenant_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_null_run "
    "ON approvals(approval_id) WHERE run_id IS NULL",
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row[0] for row in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    )}


APPROVALS_V3_REQUIRED_COLUMNS = frozenset({
    "id", "approval_id", "run_id", "tenant_id", "actor_id", "approver_id",
    "approver_role", "action", "target_id", "project_id", "task_id",
    "workflow_id", "risk", "payload_sha256", "policy_sha256", "policy_epoch",
    "nonce", "evidence_refs_json", "max_spend_usd", "issued_at", "expires_at",
    "result", "created_at",
})

# PRAGMA table_info tuples: (name, type, notnull, default, pk) in table order.
APPROVALS_V3_COLUMN_SPECS = (
    ("id", "INTEGER", 0, None, 1),
    ("approval_id", "TEXT", 1, None, 0),
    ("run_id", "TEXT", 0, None, 0),
    ("tenant_id", "TEXT", 1, None, 0),
    ("actor_id", "TEXT", 1, None, 0),
    ("approver_id", "TEXT", 1, None, 0),
    ("approver_role", "TEXT", 1, None, 0),
    ("action", "TEXT", 1, None, 0),
    ("target_id", "TEXT", 1, None, 0),
    ("project_id", "TEXT", 1, None, 0),
    ("task_id", "TEXT", 1, None, 0),
    ("workflow_id", "TEXT", 1, None, 0),
    ("risk", "TEXT", 1, None, 0),
    ("payload_sha256", "TEXT", 1, None, 0),
    ("policy_sha256", "TEXT", 1, None, 0),
    ("policy_epoch", "INTEGER", 1, None, 0),
    ("nonce", "TEXT", 1, None, 0),
    ("evidence_refs_json", "TEXT", 1, None, 0),
    ("max_spend_usd", "TEXT", 1, None, 0),
    ("issued_at", "TEXT", 1, None, 0),
    ("expires_at", "TEXT", 1, None, 0),
    ("result", "TEXT", 1, None, 0),
    ("created_at", "TEXT", 1, None, 0),
)
APPROVALS_V3_UNIQUE_COLUMNS = ("approval_id", "run_id", "tenant_id")
APPROVALS_V3_RUN_INDEX_SQL = "create index idx_approvals_run on approvals(run_id, tenant_id)"
APPROVALS_V3_NULL_RUN_INDEX_SQL = (
    "create unique index idx_approvals_null_run on approvals(approval_id) "
    "where run_id is null"
)
APPROVALS_V3_FK_ACTION = "NO ACTION"


def _normalized_sql(sql: str) -> str:
    return " ".join(sql.replace('"', "").replace("`", "").split()).lower()


def _index_columns(conn: sqlite3.Connection, name: str) -> tuple[str, ...]:
    return tuple(row[2] for row in conn.execute(f"PRAGMA index_info({name})"))


def _index_sql(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='index' AND name=?", (name,)
    ).fetchone()
    return None if row is None else _normalized_sql(row[0] or "")


def _canonical_legacy_approvals_ddl() -> str:
    """Normalized canonical legacy DDL, derived from MIGRATION_1 verbatim."""
    start = MIGRATION_1.index("CREATE TABLE IF NOT EXISTS approvals (")
    end = MIGRATION_1.index(");", start) + 1
    statement = MIGRATION_1[start:end].replace(
        "CREATE TABLE IF NOT EXISTS approvals", "CREATE TABLE approvals"
    )
    return _normalized_sql(statement)


APPROVALS_LEGACY_TABLE_DDL = _canonical_legacy_approvals_ddl()
# pk values are the composite key positions as reported by PRAGMA table_info.
APPROVALS_LEGACY_COLUMN_SPECS = (
    ("approval_id", "TEXT", 1, None, 1),
    ("run_id", "TEXT", 1, None, 2),
    ("tenant_id", "TEXT", 1, None, 3),
    ("approver_id", "TEXT", 1, None, 0),
    ("action", "TEXT", 1, None, 0),
    ("payload_sha256", "TEXT", 1, None, 0),
    ("policy_sha256", "TEXT", 1, None, 0),
    ("nonce", "TEXT", 1, None, 0),
    ("expires_at", "TEXT", 1, None, 0),
    ("result", "TEXT", 1, None, 0),
    ("created_at", "TEXT", 1, None, 0),
)


def _validate_canonical_legacy_approvals(conn: sqlite3.Connection) -> None:
    """Fail closed on unknown, partial or newer legacy approvals shapes.

    The dual-table state classification rejects mixed and absent states
    before this validator runs, prior to any destructive operation.
    """
    info = conn.execute("PRAGMA table_xinfo(approvals)").fetchall()
    specs = tuple(
        (row[1], (row[2] or "").upper(), row[3], row[4], row[5]) for row in info
    )
    if (specs != APPROVALS_LEGACY_COLUMN_SPECS
            or len(info) != len(APPROVALS_LEGACY_COLUMN_SPECS)
            or any(row[6] != 0 for row in info)):
        raise sqlite3.OperationalError("approvals schema unknown")
    table_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='approvals'"
    ).fetchone()
    if table_sql is None or _normalized_sql(table_sql[0] or "") != APPROVALS_LEGACY_TABLE_DDL:
        raise sqlite3.OperationalError("approvals schema unknown")


def _validate_preexisting_approvals_v3(conn: sqlite3.Connection) -> None:
    columns = _columns(conn, "approvals_v3")
    if columns != set(APPROVALS_V3_REQUIRED_COLUMNS):
        raise sqlite3.OperationalError("partial approvals_v3 cannot be recovered")
    hidden = conn.execute("PRAGMA table_xinfo(approvals_v3)").fetchall()
    if any(row[6] != 0 for row in hidden):
        raise sqlite3.OperationalError("approvals hidden columns invalid")


def _validate_approvals_v3_columns(conn: sqlite3.Connection) -> None:
    specs = tuple(
        (row[1], (row[2] or "").upper(), row[3], row[4], row[5])
        for row in conn.execute("PRAGMA table_info(approvals)")
    )
    if specs != APPROVALS_V3_COLUMN_SPECS:
        raise sqlite3.OperationalError("approvals schema incomplete")
    hidden = conn.execute("PRAGMA table_xinfo(approvals)").fetchall()
    if len(hidden) != len(APPROVALS_V3_COLUMN_SPECS) or any(row[6] != 0 for row in hidden):
        raise sqlite3.OperationalError("approvals hidden columns invalid")
    table_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='approvals'"
    ).fetchone()
    canonical = _normalized_sql(
        APPROVALS_V3_TABLE.replace("CREATE TABLE approvals_v3", "CREATE TABLE approvals")
    )
    if table_sql is None or _normalized_sql(table_sql[0] or "") != canonical:
        # Full normalized DDL equality pins the default conflict policy (ABORT)
        # and BINARY collations; REPLACE/IGNORE/COLLATE divergences fail closed.
        raise sqlite3.OperationalError("approvals DDL diverges from canonical v3")


def _validate_approvals_v3_composite_unique(conn: sqlite3.Connection,
                                            index_list: list) -> None:
    for index in index_list:
        # PRAGMA index_list: (seq, name, unique, origin, partial)
        if (index[3] == "u" and index[2] == 1 and not index[4]
                and _index_columns(conn, index[1]) == APPROVALS_V3_UNIQUE_COLUMNS):
            return
    raise sqlite3.OperationalError("approvals composite unique missing")


def _validate_approvals_v3_indexes(conn: sqlite3.Connection,
                                   index_list: list) -> None:
    indexes = {row[1]: row for row in index_list}
    run_index = indexes.get("idx_approvals_run")
    if (run_index is None or run_index[2] != 0 or run_index[3] != "c"
            or run_index[4] != 0
            or _index_columns(conn, "idx_approvals_run") != ("run_id", "tenant_id")
            or _index_sql(conn, "idx_approvals_run") != APPROVALS_V3_RUN_INDEX_SQL):
        raise sqlite3.OperationalError("approvals run index invalid")
    null_run_index = indexes.get("idx_approvals_null_run")
    if (null_run_index is None or null_run_index[2] != 1 or null_run_index[3] != "c"
            or null_run_index[4] != 1
            or _index_columns(conn, "idx_approvals_null_run") != ("approval_id",)
            or _index_sql(conn, "idx_approvals_null_run")
            != APPROVALS_V3_NULL_RUN_INDEX_SQL):
        raise sqlite3.OperationalError("approvals null-run index invalid")


def _validate_approvals_v3_foreign_keys(conn: sqlite3.Connection) -> None:
    groups: dict[int, list[tuple]] = {}
    for row in conn.execute("PRAGMA foreign_key_list(approvals)").fetchall():
        groups.setdefault(row[0], []).append(row)
    rows = next(iter(groups.values()), ()) if len(groups) == 1 else ()
    if (len(rows) != 2
            or rows[0][2] != "runs" or rows[1][2] != "runs"
            or (rows[0][3], rows[0][4]) != ("run_id", "run_id")
            or (rows[1][3], rows[1][4]) != ("tenant_id", "tenant_id")
            or rows[0][5] != APPROVALS_V3_FK_ACTION
            or rows[0][6] != APPROVALS_V3_FK_ACTION
            or rows[1][5] != APPROVALS_V3_FK_ACTION
            or rows[1][6] != APPROVALS_V3_FK_ACTION):
        raise sqlite3.OperationalError("approvals foreign key invalid")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        raise sqlite3.OperationalError("approvals foreign key violation")


def _validate_approvals_v3(conn: sqlite3.Connection) -> None:
    index_list = conn.execute("PRAGMA index_list(approvals)").fetchall()
    _validate_approvals_v3_columns(conn)
    _validate_approvals_v3_composite_unique(conn, index_list)
    _validate_approvals_v3_indexes(conn, index_list)
    _validate_approvals_v3_foreign_keys(conn)


def _sqlite_identifier(name: str) -> str:
    """Fold an identifier exactly like SQLite name resolution: ASCII only."""
    return "".join(
        chr(ord(char) + 32) if "A" <= char <= "Z" else char for char in name
    )


APPROVALS_TABLE_NAME = "approvals"
APPROVALS_V3_TABLE_NAME = "approvals_v3"


def _classify_approvals_state(conn: sqlite3.Connection, tables: set[str]) -> str:
    """Classify the approvals dual-table state, mutually exclusive and fail-closed.

    Presence is resolved with SQLite ASCII case-insensitive identifier
    semantics, so an uppercase or mixed-case secondary cannot hide behind a
    case-sensitive Python membership test. Coexistence of both tables is
    rejected here, before any DROP, COPY, RENAME or substitution; no table
    is discarded even when empty and no authority or merge between tables is
    inferred. Non-canonical spellings are rejected before any mutation and
    never renamed automatically.
    """
    primary = [name for name in tables
               if _sqlite_identifier(name) == APPROVALS_TABLE_NAME]
    secondary = [name for name in tables
                 if _sqlite_identifier(name) == APPROVALS_V3_TABLE_NAME]
    if primary and secondary:
        raise sqlite3.OperationalError("approvals mixed schema")
    if not primary and not secondary:
        raise sqlite3.OperationalError("approvals table unavailable")
    if primary:
        if primary[0] != APPROVALS_TABLE_NAME:
            raise sqlite3.OperationalError("approvals identifier non-canonical")
        if _columns(conn, APPROVALS_TABLE_NAME) == set(
                APPROVALS_V3_REQUIRED_COLUMNS):
            return "APPROVALS_V3_CANONICAL"
        _validate_canonical_legacy_approvals(conn)
        return "APPROVALS_LEGACY_CANONICAL"
    if secondary[0] != APPROVALS_V3_TABLE_NAME:
        raise sqlite3.OperationalError("approvals identifier non-canonical")
    _validate_preexisting_approvals_v3(conn)
    return "APPROVALS_V3_RECOVERABLE"


def _migrate_v3(conn: sqlite3.Connection) -> None:
    state = _classify_approvals_state(conn, _tables(conn))
    if state == "APPROVALS_LEGACY_CANONICAL":
        conn.execute(APPROVALS_V3_TABLE)
        conn.execute(
            "INSERT INTO approvals_v3("
            "approval_id,run_id,tenant_id,actor_id,approver_id,approver_role,action,"
            "target_id,project_id,task_id,workflow_id,risk,payload_sha256,policy_sha256,"
            "policy_epoch,nonce,evidence_refs_json,max_spend_usd,issued_at,expires_at,"
            "result,created_at) "
            "SELECT approval_id,run_id,tenant_id,'LEGACY-ACTOR',approver_id,'OWNER',"
            "action,run_id,'LEGACY-PROJECT','LEGACY-TASK','LEGACY-WORKFLOW','STANDARD',"
            "payload_sha256,policy_sha256,1,nonce,'[\"LEGACY-EVIDENCE\"]','0',"
            "created_at,expires_at,result,created_at FROM approvals"
        )
        conn.execute("DROP TABLE approvals")
        conn.execute("ALTER TABLE approvals_v3 RENAME TO approvals")
        for statement in APPROVALS_V3_INDEXES:
            conn.execute(statement)
        _validate_approvals_v3(conn)
        return
    if state == "APPROVALS_V3_CANONICAL":
        _validate_approvals_v3_columns(conn)
        for statement in APPROVALS_V3_INDEXES:
            conn.execute(statement)
        _validate_approvals_v3(conn)
        return
    conn.execute("ALTER TABLE approvals_v3 RENAME TO approvals")
    for statement in APPROVALS_V3_INDEXES:
        conn.execute(statement)
    _validate_approvals_v3(conn)


def _event_risk(conn: sqlite3.Connection, event_id: str, tenant_id: str) -> str:
    row = conn.execute(
        "SELECT body_json FROM events WHERE event_id=? AND tenant_id=?",
        (event_id, tenant_id),
    ).fetchone()
    if row is None:
        return "HIGH_ASSURANCE"
    try:
        risk = json.loads(row[0]).get("risk")
    except (TypeError, ValueError, AttributeError):
        return "HIGH_ASSURANCE"
    return risk if isinstance(risk, str) and risk in RISK_LEVELS else "HIGH_ASSURANCE"


def _migrate_v4(conn: sqlite3.Connection) -> None:
    if "risk" not in _columns(conn, "runs"):
        conn.execute("ALTER TABLE runs ADD COLUMN risk TEXT NOT NULL DEFAULT 'STANDARD'")
    rows = conn.execute("SELECT run_id,tenant_id,event_id,risk FROM runs").fetchall()
    for run_id, tenant_id, event_id, current in rows:
        if not isinstance(current, str) or current not in RISK_LEVELS:
            conn.execute(
                "UPDATE runs SET risk='HIGH_ASSURANCE' WHERE run_id=? AND tenant_id=?",
                (run_id, tenant_id),
            )
            continue
        event_risk = _event_risk(conn, event_id, tenant_id)
        if RISK_LEVELS[event_risk] > RISK_LEVELS[current]:
            conn.execute(
                "UPDATE runs SET risk=? WHERE run_id=? AND tenant_id=?",
                (event_risk, run_id, tenant_id),
            )


TEXT_NOT_NULL_EMPTY = "TEXT NOT NULL DEFAULT ''"
RUN_V5_COLUMNS = (
    ("idempotency_key", TEXT_NOT_NULL_EMPTY),
    ("agent_id", TEXT_NOT_NULL_EMPTY),
    ("skill_lock_id", "TEXT"),
    ("skill_lock_version", "TEXT"),
    ("skill_lock_hash", "TEXT"),
    ("model_id", "TEXT"),
    ("quota", "INTEGER NOT NULL DEFAULT 0"),
    ("data_classification", "TEXT NOT NULL DEFAULT 'INTERNAL'"),
    ("inputs_ref", TEXT_NOT_NULL_EMPTY),
    ("output_ref", "TEXT"),
    ("evidence_ref", "TEXT"),
    ("approval_ref", "TEXT"),
    ("status", "TEXT NOT NULL DEFAULT 'RECEIVED'"),
    ("gate", "TEXT NOT NULL DEFAULT 'INTERNAL_ONLY'"),
    ("activation", "TEXT NOT NULL DEFAULT 'DISABLED'"),
)

AUDIT_TABLE = """
CREATE TABLE IF NOT EXISTS audit_events (
  audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,
  tenant_id TEXT NOT NULL,
  actor_id TEXT NOT NULL DEFAULT 'system',
  action TEXT NOT NULL,
  revision INTEGER NOT NULL,
  detail_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id)
)
"""


def _event_payload(conn: sqlite3.Connection, event_id: str, tenant_id: str) -> dict:
    row = conn.execute(
        "SELECT body_json FROM events WHERE event_id=? AND tenant_id=?",
        (event_id, tenant_id),
    ).fetchone()
    if row is None:
        return {}
    try:
        value = json.loads(row[0])
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _migrate_v5(conn: sqlite3.Connection) -> None:
    columns = _columns(conn, "runs")
    for name, definition in RUN_V5_COLUMNS:
        if name not in columns:
            conn.execute(f"ALTER TABLE runs ADD COLUMN {name} {definition}")
    conn.execute(AUDIT_TABLE)
    if "actor_id" not in _columns(conn, "audit_events"):
        conn.execute(
            "ALTER TABLE audit_events ADD COLUMN actor_id TEXT NOT NULL DEFAULT 'system'"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_run ON audit_events(run_id, tenant_id)"
    )
    workflows = load_workflows()
    rows = conn.execute(
        "SELECT run_id,tenant_id,workflow_id,event_id,state,approval_id,"
        "idempotency_key,agent_id,data_classification,inputs_ref FROM runs"
    ).fetchall()
    for row in rows:
        payload = _event_payload(conn, row["event_id"], row["tenant_id"])
        workflow = workflows.get(row["workflow_id"], {})
        idempotency_key = payload.get("idempotency_key") or row["idempotency_key"] \
            or f"legacy-{row['run_id']}"
        agent_id = payload.get("producer") or row["agent_id"] or "legacy-agent"
        classification = payload.get("data_classification") \
            if payload.get("data_classification") in CLASSIFICATIONS else None
        classification = classification or row["data_classification"] or "INTERNAL"
        inputs_ref = payload.get("payload_ref") or row["inputs_ref"] or "legacy-input"
        gate = workflow.get("gate") if workflow.get("gate") else "HUMAN_APPROVAL_REQUIRED"
        conn.execute(
            "UPDATE runs SET idempotency_key=?,agent_id=?,data_classification=?,"
            "inputs_ref=?,status=?,gate=?,activation='DISABLED',approval_ref=? "
            "WHERE run_id=? AND tenant_id=?",
            (idempotency_key, agent_id, classification, inputs_ref, row["state"],
             gate, row["approval_id"], row["run_id"], row["tenant_id"]),
        )


def _migrate_v6(conn: sqlite3.Connection) -> None:
    audit_columns = _columns(conn, "audit_events")
    if "actor_id" not in audit_columns:
        conn.execute(
            "ALTER TABLE audit_events ADD COLUMN actor_id TEXT NOT NULL DEFAULT 'system'"
        )
    transition_columns = _columns(conn, "transitions")
    if "actor_id" not in transition_columns:
        conn.execute(
            "ALTER TABLE transitions ADD COLUMN actor_id TEXT NOT NULL DEFAULT 'system'"
        )
    if "action" not in transition_columns:
        conn.execute(
            "ALTER TABLE transitions ADD COLUMN action TEXT NOT NULL DEFAULT 'LEGACY'"
        )


MIGRATIONS = {1: MIGRATION_1, 2: MIGRATION_2, 3: _migrate_v3, 4: _migrate_v4,
              5: _migrate_v5, 6: _migrate_v6}


@contextmanager
def _migration_lock(conn: sqlite3.Connection):
    row = conn.execute("PRAGMA database_list").fetchone()
    path = row[2] if row else ""
    if not path:
        yield
        return
    lock_path = path + ".migration.lock"
    handle = open(lock_path, "a+b")
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def apply_migrations(conn: sqlite3.Connection) -> int:
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        current = conn.execute(
            "SELECT COALESCE(MAX(version),0) FROM schema_migrations"
        ).fetchone()[0]
    except sqlite3.OperationalError:
        current = 0
    if current >= SCHEMA_VERSION:
        return current
    with _migration_lock(conn):
        return _apply_migrations_locked(conn)


def _apply_migrations_locked(conn: sqlite3.Connection) -> int:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations "
        "(version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    current = conn.execute("SELECT COALESCE(MAX(version),0) FROM schema_migrations").fetchone()[0]
    for version in sorted(MIGRATIONS):
        if version <= current:
            continue
        migration = MIGRATIONS[version]
        if callable(migration):
            conn.execute("BEGIN IMMEDIATE")
            try:
                migration(conn)
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) "
                    "VALUES(?, datetime('now'))",
                    (version,),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        else:
            conn.executescript(migration)
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) "
                "VALUES(?, datetime('now'))",
                (version,),
            )
        current = version
    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    return current
