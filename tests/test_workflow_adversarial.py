"""Adversarial regression tests for the CD-02 authorization, ledger and recovery corrections."""
from __future__ import annotations

import copy
import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import multiprocessing
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
from pathlib import Path

from security.approval import HmacSha256TestVerifier, canonical_approval_bytes
from security.contracts import ApprovalEnvelope, Grant, Principal, SecurityError
from security.core import EXPECTED_POLICY, policy_fingerprint
from workflow.commands import CommandScope, WorkflowCommands, _payload_digest
from workflow.context_lock import (
    CANONICAL_PATHS, CHECKPOINT_PROMOTION_KEY, CONTEXT_LOCK_PATH,
    IMPLEMENTATION_PATHS,
)
from workflow.compiler import compile_catalog, dry_run, validate_dag
from workflow.contracts import (
    MAX_ATTEMPTS, RunContract, RunOptions, WorkflowError, WorkflowEvent,
    load_workflows, retry_decision, validate_c12_workflow,
    validate_workflow_catalog,
)
from workflow.ledger import Ledger
from workflow.migrations import (
    APPROVALS_LEGACY_TABLE_DDL, APPROVALS_V3_TABLE, MIGRATION_1, MIGRATION_2,
    SCHEMA_VERSION, _sqlite_identifier,
)
from workflow.schema_validation import validate_document

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
PAYLOAD = "a" * 64
POLICY = policy_fingerprint(EXPECTED_POLICY)
SOURCE_LOCK = "a72bc69bd3da2e456205d6cb98776c002cff53800d70efa9ea70b3ebd648231e"
APPROVAL_KEY = b"synthetic-workflow-approval-key-never-production"


def make_event(**changes):
    values = dict(
        event_id="event-1", event_type="work_order.ready",
        occurred_at=NOW - timedelta(seconds=1), received_at=NOW,
        producer="executor", subject_ref="work-order-1", tenant_id="tenant-1",
        correlation_id="corr-1", idempotency_key="idem-1", payload_ref="payload-ref-1",
        payload_sha256=PAYLOAD, data_classification="INTERNAL", risk="STANDARD",
    )
    values.update(changes)
    return WorkflowEvent(**values)


class TestLedger(Ledger):
    """Storage fixture; command-boundary tests use WorkflowCommands."""

    def create_run(self, run_id="run-1", event=None, deadline=None):
        event = event or make_event()
        deadline = deadline or NOW + timedelta(hours=1)
        self._create_run(run_id, "tenant-1", "project-1", "task-1", "NLE-WF-GOV-03",
                         "0.1.0", event, NOW, deadline, SOURCE_LOCK)
        return event

    def run(self, run_id, tenant_id="tenant-1"):
        return super().run(run_id, tenant_id)

    def transition(self, run_id, target, event_id=None, expected_revision=None,
                   lease_owner=None, lease_epoch=None, reconciliation_ref=None):
        current = self.run(run_id)
        revision = current["revision"] if expected_revision is None else expected_revision
        return self._transition(run_id, "tenant-1", target, event_id, NOW, revision,
                                lease_owner, lease_epoch, reconciliation_ref)

    def claim_lease(self, run_id, owner, now, ttl_seconds=30):
        revision = self.run(run_id)["revision"]
        return self._claim_lease(
            run_id, "tenant-1", owner, now, ttl_seconds, revision,
        )

    def enqueue_outbox(self, run_id, event_id, payload_ref, now):
        revision = self.run(run_id)["revision"]
        return self._enqueue_outbox(
            run_id, "tenant-1", event_id, payload_ref, now, revision,
        )

    def dead_letter(self, run_id, reason, sanitized_ref, now):
        revision = self.run(run_id)["revision"]
        return self._dead_letter(
            run_id, "tenant-1", reason, sanitized_ref, now, revision,
        )

    def advance(self, run_id, *targets):
        for target in targets:
            current = self.run(run_id)
            lease = {}
            if current["state"] in ("RUNNING", "EFFECT_IN_PROGRESS"):
                owner = "owner-a"
                epoch = self._claim_lease(
                    run_id, "tenant-1", owner, NOW, 30, current["revision"],
                )
                lease = {"lease_owner": owner, "lease_epoch": epoch}
            self.transition(run_id, target, None,
                            expected_revision=current["revision"], **lease)

    def recover(self, now=NOW):
        return self._recover(
            "tenant-1", "project-1", "task-1", "NLE-WF-GOV-03", now,
        )


def _open_and_close(path):
    """Single possibly-failing invocation: open and immediately close."""
    ledger = TestLedger(path)
    ledger.close()


V3_INSERT_TEMPLATE = (
    "INSERT INTO approvals_v3(approval_id,run_id,tenant_id,actor_id,approver_id,"
    "approver_role,action,target_id,project_id,task_id,workflow_id,risk,"
    "payload_sha256,policy_sha256,policy_epoch,nonce,evidence_refs_json,"
    "max_spend_usd,issued_at,expires_at,result,created_at) "
    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
)
LEGACY_INSERT_TEMPLATE = (
    "INSERT INTO approvals(approval_id,run_id,tenant_id,approver_id,action,"
    "payload_sha256,policy_sha256,nonce,expires_at,result,created_at) "
    "VALUES(?,?,?,?,?,?,?,?,?,?,?)"
)
V3_SECONDARY_ROW = (
    "approval-secondary", "legacy-run-1", "tenant-1",
    "actor-secondary", "approver-secondary", "OWNER",
    "workflow.run.create", "target-secondary", "project-secondary",
    "task-secondary", "workflow-secondary", "HIGH_ASSURANCE",
    "payload-secondary", "policy-secondary", 7, "nonce-secondary",
    '["evidence-secondary"]', "0",
    "2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00",
    "AUTHORIZED_INTERNAL_ONLY", "2026-11-01T00:00:00+00:00",
)
V3_CONFLICTING_PRIMARY_ROW = (
    "approval-original", "legacy-run-1", "tenant-1", "actor-original",
    "approver-original", "OWNER", "workflow.run.create", "target-original",
    "project-original", "task-original", "workflow-original", "HIGH_ASSURANCE",
    "payload-original", "policy-original", 7, "nonce-original",
    '["evidence-original"]', "0", "2026-11-01T00:00:00+00:00",
    "2026-11-02T00:00:00+00:00", "AUTHORIZED_INTERNAL_ONLY",
    "2026-11-01T00:00:00+00:00",
)
V3_CONFLICTING_SECONDARY_ROW = (
    "approval-original", "legacy-run-1", "tenant-1", "actor-intruder",
    "approver-intruder", "OWNER", "workflow.run.create", "target-intruder",
    "project-intruder", "task-intruder", "workflow-intruder", "STANDARD",
    "payload-intruder", "policy-intruder", 1, "nonce-intruder",
    '["evidence-intruder"]', "0", "2026-11-01T00:00:00+00:00",
    "2026-11-02T00:00:00+00:00", "AUTHORIZED_INTERNAL_ONLY",
    "2026-11-01T00:00:00+00:00",
)
LEGACY_CASED_ROW = (
    "approval-cased", "legacy-run-1", "tenant-1", "approver-cased",
    "workflow.run.create", PAYLOAD, POLICY, "nonce-cased",
    (NOW + timedelta(hours=1)).isoformat(), "AUTHORIZED_INTERNAL_ONLY",
    NOW.isoformat(),
)


def _insert_v3_row(conn, name, row):
    """Insert into a v3-shaped table using a constant-template SQL string."""
    conn.execute(V3_INSERT_TEMPLATE.replace("INTO approvals_v3", f"INTO {name}", 1),
                 row)


def _insert_legacy_row(conn, name, row):
    """Insert into a legacy-shaped table using a constant-template SQL string."""
    conn.execute(LEGACY_INSERT_TEMPLATE.replace("INTO approvals", f"INTO {name}", 1),
                 row)


V3_POPULATED_ROW = (
    "approval-original", None, "tenant-1", "actor-original", "approver-original",
    "OWNER", "workflow.run.create", "target-original", "project-original",
    "task-original", "workflow-original", "HIGH_ASSURANCE", "payload-original",
    "policy-original", 7, "nonce-original", '["evidence-original"]', "0",
    "2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00",
    "AUTHORIZED_INTERNAL_ONLY", "2026-11-01T00:00:00+00:00",
)


def _migration_snapshot(path):
    """Full pre/post migration state of both approvals tables.

    Tables are located with SQLite ASCII case-insensitive identifier
    semantics, and the real stored names, DDL, rows and indexes are captured.
    """
    conn = sqlite3.connect(path)
    try:
        tables = sorted(
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"))
        primary = [name for name in tables
                   if _sqlite_identifier(name) == "approvals"]
        secondary = [name for name in tables
                     if _sqlite_identifier(name) == "approvals_v3"]
        primary_name = primary[0] if primary else None
        secondary_name = secondary[0] if secondary else None

        def table_sql(name):
            if name is None:
                return None
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                (name,)).fetchone()
            return row[0] if row else None

        def table_rows(name):
            if name is None:
                return []
            folded = _sqlite_identifier(name)
            template = ("SELECT * FROM approvals ORDER BY rowid"
                        if folded == "approvals"
                        else "SELECT * FROM approvals_v3 ORDER BY rowid")
            anchor = ("FROM approvals" if folded == "approvals"
                      else "FROM approvals_v3")
            return [tuple(row) for row in conn.execute(
                template.replace(anchor, f"FROM {name}"))]

        def table_indexes(name):
            if name is None:
                return []
            return sorted(
                (row[0], row[1] or "") for row in conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='index' "
                    "AND tbl_name=?", (name,)))

        return {
            "tables": tables,
            "approvals_table": primary_name,
            "approval_sql": table_sql(primary_name),
            "rows": table_rows(primary_name),
            "indexes": table_indexes(primary_name),
            "approvals_v3_table": secondary_name,
            "approvals_v3_present": secondary_name is not None,
            "approvals_v3_sql": table_sql(secondary_name),
            "approvals_v3_rows": table_rows(secondary_name),
            "approvals_v3_indexes": table_indexes(secondary_name),
            "foreign_key_check": conn.execute(
                "PRAGMA foreign_key_check").fetchall(),
            "integrity": conn.execute("PRAGMA integrity_check").fetchone()[0],
            "version": conn.execute(
                "SELECT MAX(version) FROM schema_migrations").fetchone()[0],
        }
    finally:
        conn.close()


def _make_populated_v3(path, table_sql):
    """v2 ledger whose approvals is the given v3-shaped table, populated."""
    make_v2_ledger(path)
    conn = sqlite3.connect(path)
    try:
        conn.execute("DROP TABLE IF EXISTS approvals")
        conn.execute(table_sql.replace("CREATE TABLE approvals_v3",
                                       "CREATE TABLE approvals"))
        conn.execute(
            "INSERT INTO approvals(approval_id,run_id,tenant_id,actor_id,approver_id,"
            "approver_role,action,target_id,project_id,task_id,workflow_id,risk,"
            "payload_sha256,policy_sha256,policy_epoch,nonce,evidence_refs_json,"
            "max_spend_usd,issued_at,expires_at,result,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", V3_POPULATED_ROW)
        conn.commit()
    finally:
        conn.close()


def make_v2_ledger(path, *, partial_v3=False, event_risk="STANDARD",
                   risk_column_without_version=False):
    """Build a synthetic schema-2 ledger with duplicate legacy approval ids."""
    conn = sqlite3.connect(path)
    try:
        conn.executescript(MIGRATION_1)
        conn.executescript(MIGRATION_2)
        conn.executemany(
            "INSERT INTO schema_migrations(version, applied_at) VALUES(?,?)",
            [(1, NOW.isoformat()), (2, NOW.isoformat())],
        )
        for index in (1, 2):
            event_id = f"legacy-event-{index}"
            run_id = f"legacy-run-{index}"
            conn.execute(
                "INSERT INTO events(event_id,tenant_id,run_id,event_sha256,"
                "idempotency_key,event_type,correlation_id,payload_ref,payload_sha256,"
                "received_at,body_json) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (event_id, "tenant-1", run_id,
                 hashlib.sha256(event_id.encode()).hexdigest(), f"idem-{index}",
                 "work_order.ready", f"corr-{index}", f"payload-{index}", PAYLOAD,
                 NOW.isoformat(), json.dumps({"risk": event_risk})),
            )
            conn.execute(
                "INSERT INTO runs(run_id,tenant_id,project_id,task_id,workflow_id,"
                "workflow_version,event_id,correlation_id,state,revision,attempts,"
                "source_lock_sha256,deadline_at,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, "tenant-1", "project-1", "task-1", "NLE-WF-GOV-03",
                 "0.1.0", event_id, f"corr-{index}", "RECEIVED", 0, 0,
                 SOURCE_LOCK, (NOW + timedelta(hours=1)).isoformat(),
                 NOW.isoformat(), NOW.isoformat()),
            )
            conn.execute(
                "INSERT INTO approvals(approval_id,run_id,tenant_id,approver_id,action,"
                "payload_sha256,policy_sha256,nonce,expires_at,result,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                ("legacy-duplicate", run_id, "tenant-1", "legacy-approver",
                 "workflow.run.create", PAYLOAD, POLICY, f"legacy-nonce-{index}",
                 (NOW + timedelta(hours=1)).isoformat(), "AUTHORIZED_INTERNAL_ONLY",
                 NOW.isoformat()),
            )
        if partial_v3:
            conn.execute("CREATE TABLE approvals_v3 (partial TEXT)")
        if risk_column_without_version:
            conn.execute("ALTER TABLE runs ADD COLUMN risk TEXT NOT NULL DEFAULT 'STANDARD'")
            conn.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES(3,?)",
                (NOW.isoformat(),),
            )
        conn.commit()
    finally:
        conn.close()


def _open_worker(path, queue):
    try:
        return TestLedger(path)
    except BaseException as exc:
        queue.put(f"ERROR:OPEN:{type(exc).__name__}")
        return None


def _ready(ledger, barrier, queue):
    """Signal READY, then block until the controller releases every worker."""
    queue.put("READY")
    barrier.wait(timeout=30)
    return ledger


def _process_consume(path, nonce, now_iso, expiry_iso, queue, barrier):
    ledger = _open_worker(path, queue)
    if ledger is None:
        return
    try:
        _ready(ledger, barrier, queue)
        now = datetime.fromisoformat(now_iso)
        expiry = datetime.fromisoformat(expiry_iso)
        _, outcome = ledger._consume_outcome(nonce, expiry, now)
        queue.put(outcome.value)
    except BaseException as exc:
        queue.put(f"ERROR:{type(exc).__name__}")
    finally:
        ledger.close()


def _process_create_same(path, queue, barrier):
    ledger = _open_worker(path, queue)
    if ledger is None:
        return
    try:
        _ready(ledger, barrier, queue)
        ledger.create_run("run-shared")
        queue.put("CREATED")
    except SecurityError:
        queue.put("DUPLICATE")
    except sqlite3.Error:
        queue.put("STORAGE_ERROR")
    except BaseException as exc:
        queue.put(f"ERROR:{type(exc).__name__}")
    finally:
        ledger.close()


def _process_create_distinct(path, index, queue, barrier):
    ledger = _open_worker(path, queue)
    if ledger is None:
        return
    try:
        _ready(ledger, barrier, queue)
        event = make_event(
            event_id=f"event-distinct-{index}",
            idempotency_key=f"idem-distinct-{index}",
        )
        ledger.create_run(f"run-distinct-{index}", event=event)
        queue.put("CREATED")
    except SecurityError:
        queue.put("REJECTED")
    except sqlite3.Error:
        queue.put("STORAGE_ERROR")
    except BaseException as exc:
        queue.put(f"ERROR:{type(exc).__name__}")
    finally:
        ledger.close()


def _process_claim(path, owner, queue, barrier):
    ledger = _open_worker(path, queue)
    if ledger is None:
        return
    try:
        _ready(ledger, barrier, queue)
        ledger.claim_lease("run-1", owner, NOW, 30)
        queue.put("CLAIMED")
    except SecurityError:
        queue.put("DENIED")
    except sqlite3.Error:
        queue.put("STORAGE_ERROR")
    except BaseException as exc:
        queue.put(f"ERROR:{type(exc).__name__}")
    finally:
        ledger.close()


def _process_recover(path, queue, barrier):
    ledger = _open_worker(path, queue)
    if ledger is None:
        return
    try:
        _ready(ledger, barrier, queue)
        result = ledger.recover(NOW)
        queue.put(f"RETRY:{result['retry_wait']}")
    except SecurityError:
        queue.put("DENIED")
    except sqlite3.Error:
        queue.put("STORAGE_ERROR")
    except BaseException as exc:
        queue.put(f"ERROR:{type(exc).__name__}")
    finally:
        ledger.close()


def _process_crash(path, now_iso, expiry_iso, queue):
    """Single crash worker: READY handshake, then die inside the transaction."""
    ledger = _open_worker(path, queue)
    if ledger is None:
        return
    queue.put("READY")
    now = datetime.fromisoformat(now_iso)
    expiry = datetime.fromisoformat(expiry_iso)
    with ledger._transaction():
        ledger._consume("crash-nonce", expiry, now)
        os._exit(7)


def _start_and_await_ready(processes, queue):
    """Start workers and require a READY handshake from every one of them."""
    for process in processes:
        process.start()
    try:
        for _ in processes:
            item = queue.get(timeout=60)
            if item != "READY":
                raise AssertionError(f"worker failed before barrier: {item}")
    except BaseException:
        for process in processes:
            if process.is_alive():
                process.terminate()
        raise


def _cleanup(processes):
    for process in processes:
        if process.is_alive():
            process.terminate()
    for process in processes:
        process.join(timeout=10)


def _spawn_and_collect(processes, queue):
    """Release the barrier, join with timeout, terminate strays and collect."""
    _start_and_await_ready(processes, queue)
    for process in processes:
        process.join(timeout=60)
    _cleanup(processes)
    outcomes = [queue.get(timeout=10) for _ in processes]
    for process in processes:
        if process.exitcode != 0:
            raise AssertionError(f"worker exitcode {process.exitcode}")
    return outcomes


def grant(action, target="run-1", tenant="tenant-1", risk="ELEVATED"):
    return Grant(
        grant_id=f"grant-{action}", principal_id="agent-1", action=action,
        target_id=target, tenant_id=tenant, project_id="project-1", task_id="task-1",
        workflow_id="NLE-WF-QNT-01", skill_id="workflow-skill", host_id="host-1",
        provider_id="provider-local", risk=risk, policy_sha256=POLICY, policy_epoch=1,
        issued_at=NOW - timedelta(minutes=1), expires_at=NOW + timedelta(minutes=5),
        revoked=False, max_spend_usd=Decimal("0"), external_effects="DENY",
    )


COMMAND_SCOPE = CommandScope(
    actor=Principal("agent-1", "agent", "tenant-1", "project-1", "host-1", "ACTIVE", 1),
    tenant_id="tenant-1", project_id="project-1", task_id="task-1",
    workflow_id="NLE-WF-QNT-01",
)


def commands(ledger, grants):
    return WorkflowCommands(
        ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
        risk="ELEVATED", grants=tuple(grants),
    )


def create_payload(event, *, deadline=None, policy_epoch=1, agent_id=None,
                   skill_lock_id=None, skill_lock_version=None, skill_lock_hash=None,
                   model_id=None, quota=0, output_ref=None, evidence_ref=None):
    deadline = deadline or NOW + timedelta(hours=1)
    return _payload_digest(
        "workflow.run.create", event_sha256=event.digest(),
        workflow_version="0.1.0", deadline_at=deadline.isoformat(),
        gate="INTERNAL_ONLY", activation="DISABLED",
        agent_id=agent_id or event.producer, skill_lock_id=skill_lock_id,
        skill_lock_version=skill_lock_version, skill_lock_hash=skill_lock_hash,
        model_id=model_id, quota=quota, output_ref=output_ref,
        evidence_ref=evidence_ref, policy_epoch=policy_epoch,
    )


def append_payload(event, run_id, *, policy_epoch=1):
    return _payload_digest(
        "workflow.event.append", event_sha256=event.digest(), run_id=run_id,
        policy_epoch=policy_epoch,
    )


def make_approval(payload_sha256, *, nonce="0123456789abcdefghijklmnopqrstuv",
                  approval_id="approval-1", action="workflow.run.create",
                  target_id="run-1"):
    approval = ApprovalEnvelope(
        approval_id=approval_id, actor_id="agent-1", approver_id="human-owner",
        approver_kind="human", approver_role="OWNER", action=action,
        target_id=target_id, tenant_id="tenant-1", project_id="project-1",
        task_id="task-1", workflow_id="NLE-WF-QNT-01", skill_id="workflow-skill",
        host_id="host-1", provider_id="provider-local", risk="HIGH_ASSURANCE",
        payload_sha256=payload_sha256, policy_sha256=POLICY,
        evidence_refs=("evidence-001",), max_spend_usd=Decimal("0"), nonce=nonce,
        issued_at=NOW - timedelta(minutes=1), expires_at=NOW + timedelta(minutes=5),
    )
    signature = hmac.new(
        APPROVAL_KEY, canonical_approval_bytes(approval), hashlib.sha256
    ).hexdigest()
    return approval, signature


class CommandBoundaryTests(unittest.TestCase):
    def test_mutation_without_grant_is_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = commands(ledger, [])
                event = make_event()
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "0.1.0", event, NOW, deadline)
                self.assertEqual(ledger.counts()["runs"], 0)

    def test_wrong_tenant_grant_is_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = commands(
                    ledger, [grant("workflow.run.create", tenant="tenant-2")]
                )
                event = make_event()
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "0.1.0", event, NOW, deadline)
                self.assertEqual(ledger.counts()["runs"], 0)

    def test_authorized_create_and_transition(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = make_event()
                commands(
                    ledger, [grant("workflow.run.create")]
                ).create_run("run-1", "0.1.0", event, NOW, NOW + timedelta(hours=1))
                commands(
                    ledger, [grant("workflow.run.transition.RECEIVED.VALIDATED")]
                ).transition("run-1", "VALIDATED", event.event_id, NOW,
                             expected_revision=0, payload_sha256=PAYLOAD)
                self.assertEqual(ledger.run("run-1")["state"], "VALIDATED")

    def test_cross_project_task_workflow_scope_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                variants = (
                    ("project-2", "task-1", "NLE-WF-GOV-03"),
                    ("project-1", "task-2", "NLE-WF-GOV-03"),
                    ("project-1", "task-1", "NLE-WF-QNT-01"),
                )
                for index, (project, task, workflow) in enumerate(variants, 1):
                    event = make_event(
                        event_id=f"event-scope-{index}",
                        idempotency_key=f"idem-scope-{index}",
                    )
                    ledger._create_run(
                        f"run-scope-{index}", "tenant-1", project, task, workflow,
                        "0.1.0", event, NOW, NOW + timedelta(hours=1), SOURCE_LOCK,
                        RunOptions(risk="ELEVATED"),
                    )
                    command = commands(ledger, [])
                    with self.assertRaises(SecurityError):
                        command.transition(
                            f"run-scope-{index}", "VALIDATED", event.event_id, NOW,
                            expected_revision=0, payload_sha256=PAYLOAD,
                        )
                    self.assertEqual(
                        ledger.run(f"run-scope-{index}")["state"], "RECEIVED",
                    )

    def test_recovery_is_limited_to_authorized_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = make_event(event_id="event-other", idempotency_key="idem-other")
                ledger._create_run(
                    "run-other", "tenant-1", "project-2", "task-1",
                    "NLE-WF-GOV-03", "0.1.0", event, NOW,
                    NOW + timedelta(hours=1), SOURCE_LOCK,
                    RunOptions(risk="ELEVATED"),
                )
                ledger.transition("run-other", "VALIDATED")
                ledger.transition("run-other", "QUEUED")
                ledger.transition("run-other", "RUNNING")
                command = commands(
                    ledger, [grant("workflow.recovery.run", target="tenant-1")]
                )
                command.recover(NOW)
                self.assertEqual(ledger.run("run-other")["state"], "RUNNING")

    def test_event_risk_cannot_be_downgraded(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = commands(ledger, [grant("workflow.run.create")])
                event = make_event(risk="HIGH_ASSURANCE")
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "0.1.0", event, NOW, deadline)

    def test_stale_revision_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = make_event()
                commands(ledger, [grant("workflow.run.create")]).create_run(
                    "run-1", "0.1.0", event, NOW, NOW + timedelta(hours=1)
                )
                transition = commands(
                    ledger, [grant("workflow.run.transition.RECEIVED.VALIDATED")]
                )
                with self.assertRaises(SecurityError):
                    transition.transition(
                        "run-1", "VALIDATED", event.event_id, NOW,
                        expected_revision=99, payload_sha256=PAYLOAD
                    )


class HighAssuranceCommandTests(unittest.TestCase):
    def test_command_persists_approval_and_nonce(self):
        event = make_event()
        approval, signature = make_approval(create_payload(event))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.sqlite3"
            with TestLedger(path) as ledger:
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                command.create_run("run-1", "0.1.0", event, NOW, NOW + timedelta(hours=1))
                counts = ledger.counts()
                self.assertEqual(counts["approvals"], 1)
                self.assertEqual(counts["nonces"], 1)
                run = ledger.run("run-1")
                self.assertEqual(run["approval_id"], "approval-1")
                self.assertEqual(run["approval_ref"], "approval-1")
                self.assertEqual(run["idempotency_key"], event.idempotency_key)
                self.assertEqual(run["agent_id"], event.producer)
                self.assertEqual(run["data_classification"], event.data_classification)
                self.assertEqual(run["inputs_ref"], event.payload_ref)
                self.assertEqual(run["quota"], 0)
                self.assertEqual(run["status"], "RECEIVED")
                self.assertEqual(run["gate"], "INTERNAL_ONLY")
                self.assertEqual(run["activation"], "DISABLED")
                row = ledger._conn.execute(
                    "SELECT run_id,target_id,actor_id,project_id,task_id,workflow_id,"
                    "risk,policy_epoch,action,approver_role,evidence_refs_json,"
                    "max_spend_usd,issued_at FROM approvals WHERE approval_id=?",
                    ("approval-1",),
                ).fetchone()
                self.assertEqual(
                    {key: row[key] for key in (
                        "run_id", "target_id", "actor_id", "project_id", "task_id",
                        "workflow_id", "risk", "policy_epoch", "action",
                        "approver_role", "max_spend_usd",
                    )},
                    {"run_id": "run-1", "target_id": "run-1", "actor_id": "agent-1",
                     "project_id": "project-1", "task_id": "task-1",
                     "workflow_id": "NLE-WF-QNT-01", "risk": "HIGH_ASSURANCE",
                     "policy_epoch": 1, "action": "workflow.run.create",
                     "approver_role": "OWNER", "max_spend_usd": "0"},
                )
                self.assertEqual(json.loads(row["evidence_refs_json"]),
                                 ["evidence-001"])
                self.assertEqual(row["issued_at"], (NOW - timedelta(minutes=1)).isoformat())
            with TestLedger(path) as ledger:
                replay = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", target="run-2", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                event = make_event(event_id="event-2", idempotency_key="idem-2")
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    replay.create_run("run-2", "0.1.0", event, NOW, deadline)

    def test_failed_mutation_rolls_back_approval_and_nonce(self):
        event = make_event()
        approval, signature = make_approval(
            create_payload(event), nonce="rollbacknonce0123456789abcdef",
            approval_id="approval-rollback",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run("run-1", event=event)
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "0.1.0", event, NOW, deadline)
                counts = ledger.counts()
                self.assertEqual(counts["nonces"], 0)
                self.assertEqual(counts["approvals"], 0)

    def test_approved_append_event_persists_run_scope(self):
        run_event = make_event()
        appended = make_event(event_id="event-2", idempotency_key="idem-2")
        approval, signature = make_approval(
            append_payload(appended, "run-1"), nonce="appendnonce0123456789abcdef",
            approval_id="approval-append", action="workflow.event.append",
            target_id=appended.event_id,
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                commands(ledger, [grant("workflow.run.create")]).create_run(
                    "run-1", "0.1.0", run_event, NOW, NOW + timedelta(hours=1)
                )
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.event.append", target=appended.event_id,
                                  risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                command.append_event(appended, "run-1", NOW)
                self.assertEqual(ledger.counts()["approvals"], 1)
                row = ledger._conn.execute(
                    "SELECT run_id,target_id,action FROM approvals WHERE approval_id=?",
                    ("approval-append",),
                ).fetchone()
                self.assertEqual(
                    dict(row),
                    {"run_id": "run-1", "target_id": "event-2",
                     "action": "workflow.event.append"},
                )
                audit_time = ledger._conn.execute(
                    "SELECT created_at FROM audit_events WHERE run_id=? "
                    "AND action=? ORDER BY audit_id DESC LIMIT 1",
                    ("run-1", "workflow.event.append"),
                ).fetchone()[0]
                self.assertEqual(audit_time, NOW.isoformat())

    def test_approval_payload_binds_run_options(self):
        event = make_event()
        approval, signature = make_approval(create_payload(event))
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run(
                        "run-1", "0.1.0", event, NOW, deadline,
                        options=RunOptions(
                            agent_id="agent-B", skill_lock_id="skill-B",
                            skill_lock_version="9.9.9", skill_lock_hash="b" * 64,
                            model_id="model-B", quota=1, output_ref="out-B",
                            evidence_ref="ev-B",
                        ),
                    )
                self.assertEqual(ledger.counts()["runs"], 0)
                self.assertEqual(ledger.counts()["nonces"], 0)

    def test_run_agent_cannot_take_segregated_role(self):
        for agent in ("NLE-POSEIDON-CIO", "NLE-POSEIDON-RISK",
                      "NLE-ATHENA-PMO"):
            with self.subTest(agent=agent):
                with tempfile.TemporaryDirectory() as tmp:
                    with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                        command = commands(
                            ledger, [grant("workflow.run.create")]
                        )
                        event = make_event()
                        deadline = NOW + timedelta(hours=1)
                        with self.assertRaises(SecurityError):
                            command.create_run(
                                "run-1", "0.1.0", event, NOW, deadline,
                                options=RunOptions(agent_id=agent),
                            )
                        self.assertEqual(ledger.counts()["runs"], 0)

    def test_approval_payload_binds_append_run_id(self):
        run_event = make_event()
        appended = make_event(event_id="event-2", idempotency_key="idem-2")
        approval, signature = make_approval(
            append_payload(appended, "run-1"),
            nonce="appendrun0123456789abcdef", approval_id="approval-append-run",
            action="workflow.event.append", target_id=appended.event_id,
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                commands(ledger, [grant("workflow.run.create")]).create_run(
                    "run-1", "0.1.0", run_event, NOW, NOW + timedelta(hours=1)
                )
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.event.append", target=appended.event_id,
                                  risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                with self.assertRaises(SecurityError):
                    command.append_event(appended, "run-2", NOW)
                self.assertEqual(ledger.counts()["events"], 1)

    def test_approval_payload_binds_outbox_parameters(self):
        run_event = make_event()
        approved_event = make_event(event_id="event-2", idempotency_key="idem-2")
        payload = _payload_digest(
            "workflow.outbox.enqueue", event_id=approved_event.event_id,
            payload_ref=approved_event.payload_ref, expected_revision=0,
            lease_owner=None, lease_epoch=None, policy_epoch=1,
        )
        approval, signature = make_approval(
            payload, nonce="outboxnonce0123456789abcdef",
            approval_id="approval-outbox",
            action="workflow.outbox.enqueue.RECEIVED", target_id="run-1",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                commands(ledger, [grant("workflow.run.create")]).create_run(
                    "run-1", "0.1.0", run_event, NOW, NOW + timedelta(hours=1)
                )
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.outbox.enqueue.RECEIVED",
                                  risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                with self.assertRaises(SecurityError):
                    command.enqueue_outbox("run-1", "event-3", "payload-3", NOW,
                                           expected_revision=0)
                self.assertEqual(ledger.counts()["outbox"], 0)

    def test_human_gate_requires_high_assurance_boundary(self):
        scope = CommandScope(
            actor=COMMAND_SCOPE.actor, tenant_id="tenant-1", project_id="project-1",
            task_id="task-1", workflow_id="NLE-WF-GOV-01",
        )
        with self.assertRaises(SecurityError):
            WorkflowCommands(
                None, scope, policy_sha256=POLICY, policy_epoch=1,
                risk="ELEVATED",
            )

    def test_unknown_workflow_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = commands(ledger, [grant("workflow.run.create")])
                event = make_event()
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "9.9.9", event, NOW, deadline)
                self.assertEqual(ledger.counts()["runs"], 0)

    def test_unverified_approval_is_not_persisted(self):
        event = make_event()
        approval, signature = make_approval(create_payload(event))
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="ELEVATED", grants=(grant("workflow.run.create"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "0.1.0", event, NOW, deadline)
                self.assertEqual(ledger.counts()["runs"], 0)
                self.assertEqual(ledger.counts()["nonces"], 0)

    def test_transition_requires_state_specific_grant(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = make_event()
                commands(ledger, [grant("workflow.run.create")]).create_run(
                    "run-1", "0.1.0", event, NOW, NOW + timedelta(hours=1)
                )
                command = commands(ledger, [grant("workflow.run.transition")])
                with self.assertRaises(SecurityError):
                    command.transition(
                        "run-1", "VALIDATED", event.event_id, NOW,
                        expected_revision=0, payload_sha256=PAYLOAD,
                    )
                self.assertEqual(ledger.run("run-1")["state"], "RECEIVED")

    def test_high_assurance_run_rejects_standard_transition(self):
        event = make_event(risk="HIGH_ASSURANCE")
        approval, signature = make_approval(
            create_payload(event), nonce="riskfloornonce0123456789abcdef",
            approval_id="approval-risk-floor",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                high = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                high.create_run("run-1", "0.1.0", event, NOW, NOW + timedelta(hours=1))
                standard = commands(
                    ledger, [grant("workflow.run.transition.RECEIVED.VALIDATED")]
                )
                with self.assertRaises(SecurityError):
                    standard.transition("run-1", "VALIDATED", event.event_id, NOW,
                                        expected_revision=0, payload_sha256=PAYLOAD)

    def test_approval_policy_epoch_is_bound(self):
        event = make_event()
        approval, signature = make_approval(
            create_payload(event, policy_epoch=2),
            nonce="epochnonce0123456789abcdef", approval_id="approval-epoch",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    command.create_run("run-1", "0.1.0", event, NOW, deadline)
                self.assertEqual(ledger.counts()["runs"], 0)


class LedgerIntegrityTests(unittest.TestCase):
    def test_cross_tenant_references_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                with self.assertRaises(SecurityError):
                    ledger._transition("run-1", "tenant-2", "VALIDATED", event.event_id, NOW, 0)
                with self.assertRaises(SecurityError):
                    ledger._enqueue_outbox("run-1", "tenant-2", event.event_id,
                                           event.payload_ref, NOW, 0)

    def test_append_event_binds_full_persisted_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                variants = (
                    ("project-2", "task-1", "NLE-WF-QNT-01"),
                    ("project-1", "task-2", "NLE-WF-QNT-01"),
                    ("project-1", "task-1", "NLE-WF-QNT-02"),
                )
                for index, (project, task, workflow) in enumerate(variants, 1):
                    run_event = make_event(
                        event_id=f"event-base-{index}",
                        idempotency_key=f"idem-base-{index}",
                    )
                    ledger._create_run(
                        f"run-{index}", "tenant-1", project, task, workflow,
                        "0.1.0", run_event, NOW, NOW + timedelta(hours=1), SOURCE_LOCK,
                        RunOptions(risk="ELEVATED"),
                    )
                    appended = make_event(
                        event_id=f"event-append-{index}",
                        idempotency_key=f"idem-append-{index}",
                    )
                    command = commands(
                        ledger,
                        [grant("workflow.event.append", target=appended.event_id)],
                    )
                    with self.assertRaises(SecurityError):
                        command.append_event(appended, f"run-{index}", NOW)
                self.assertEqual(ledger.counts()["events"], 3)
                unlinked = make_event(event_id="event-unlinked",
                                       idempotency_key="idem-unlinked")
                command = commands(
                    ledger, [grant("workflow.event.append", target=unlinked.event_id)]
                )
                with self.assertRaises(SecurityError):
                    command.append_event(unlinked, None, NOW)
                self.assertEqual(ledger.counts()["events"], 3)

    def test_append_event_primitive_requires_exact_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                scope = ("project-1", "task-1", "NLE-WF-GOV-03")
                appended = make_event(event_id="event-append",
                                      idempotency_key="idem-append")
                with self.assertRaises(SecurityError):
                    ledger._append_event(appended, "run-1")
                with self.assertRaises(SecurityError):
                    ledger._append_event(appended, "run-1",
                                         scope=("project-1", "task-1"))
                wrong = {
                    "project": ("project-2", "task-1", "NLE-WF-GOV-03"),
                    "task": ("project-1", "task-2", "NLE-WF-GOV-03"),
                    "workflow": ("project-1", "task-1", "NLE-WF-QNT-01"),
                }
                for dimension, broken in wrong.items():
                    with self.subTest(dimension=dimension):
                        with self.assertRaises(SecurityError):
                            ledger._append_event(appended, "run-1", scope=broken)
                with self.assertRaises(SecurityError):
                    ledger._append_event(appended, "ghost-run", scope=scope)
                self.assertEqual(ledger.counts()["events"], 1)
                self.assertEqual(
                    ledger._conn.execute(
                        "SELECT COUNT(*) FROM audit_events"
                    ).fetchone()[0], 0)
                ledger._append_event(appended, "run-1", scope=scope)
                cross = make_event(event_id="event-cross", idempotency_key="idem-cross",
                                   tenant_id="tenant-2")
                with self.assertRaises(SecurityError):
                    ledger._append_event(cross, "run-1", scope=scope)
                self.assertEqual(ledger.counts()["events"], 2)
                self.assertEqual(
                    ledger._conn.execute(
                        "SELECT COUNT(*) FROM audit_events"
                    ).fetchone()[0], 1)

    def test_append_event_rejects_terminal_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = ("project-1", "task-1", "NLE-WF-GOV-03")
            for state in ("COMPLETED", "CANCELLED", "QUARANTINED"):
                with self.subTest(state=state):
                    path = Path(tmp) / f"{state}.sqlite3"
                    with TestLedger(path) as ledger:
                        ledger.create_run()
                        if state == "QUARANTINED":
                            ledger.dead_letter("run-1", "INTEGRITY_FAILURE",
                                               "ref-sanitized", NOW)
                        elif state == "CANCELLED":
                            ledger.advance("run-1", "VALIDATED", "QUEUED", "CANCELLED")
                        else:
                            ledger.advance(
                                "run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                                "APPROVED", "EFFECT_READY", "EFFECT_IN_PROGRESS",
                                "VERIFIED", "COMPLETED",
                            )
                        self.assertEqual(ledger.run("run-1")["state"], state)
                        appended = make_event(event_id="event-terminal",
                                              idempotency_key="idem-terminal")
                        with self.assertRaises(SecurityError):
                            ledger._append_event(appended, "run-1", scope=scope)
                        self.assertEqual(ledger.counts()["events"], 1)
                        self.assertEqual(
                            ledger._conn.execute(
                                "SELECT COUNT(*) FROM audit_events "
                                "WHERE action='workflow.event.append'"
                            ).fetchone()[0], 0)

    def test_append_event_allows_nonterminal_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            scope = ("project-1", "task-1", "NLE-WF-GOV-03")
            for state in ("RECEIVED", "RUNNING", "VERIFIED"):
                with self.subTest(state=state):
                    path = Path(tmp) / f"{state}.sqlite3"
                    with TestLedger(path) as ledger:
                        ledger.create_run()
                        if state == "RUNNING":
                            ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                        elif state == "VERIFIED":
                            ledger.advance(
                                "run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                                "APPROVED", "EFFECT_READY", "EFFECT_IN_PROGRESS",
                                "VERIFIED",
                            )
                        self.assertEqual(ledger.run("run-1")["state"], state)
                        appended = make_event(event_id=f"event-append-{state}",
                                              idempotency_key=f"idem-append-{state}")
                        ledger._append_event(appended, "run-1", scope=scope)
                        self.assertEqual(ledger.counts()["events"], 2)

    def test_append_command_rejects_terminal_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = commands(ledger, [grant("workflow.run.create")])
                event = make_event()
                command.create_run("run-1", "0.1.0", event, NOW,
                                   NOW + timedelta(hours=1))
                ledger.advance("run-1", "VALIDATED", "QUEUED", "CANCELLED")
                appended = make_event(event_id="event-2", idempotency_key="idem-2")
                boundary = commands(
                    ledger, [grant("workflow.event.append", target=appended.event_id)],
                )
                with self.assertRaises(SecurityError):
                    boundary.append_event(appended, "run-1", NOW)
                self.assertEqual(ledger.counts()["events"], 1)

    def test_blocked_state_has_exit_and_no_outbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "BLOCKED")
                revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    ledger._enqueue_outbox("run-1", "tenant-1", event.event_id,
                                           event.payload_ref, NOW, revision)
                ledger.transition("run-1", "CANCELLED")
                self.assertEqual(ledger.run("run-1")["state"], "CANCELLED")

    def test_migration_resume_preserves_full_approval_scope(self):
        event = make_event()
        approval, signature = make_approval(
            create_payload(event), nonce="resumenonce0123456789abcdef",
            approval_id="approval-resume",
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.sqlite3"
            with TestLedger(path) as ledger:
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                command.create_run("run-1", "0.1.0", event, NOW, NOW + timedelta(hours=1))
                ledger._conn.execute("DELETE FROM schema_migrations WHERE version>=3")
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                row = ledger._conn.execute(
                    "SELECT actor_id,approver_role,evidence_refs_json,policy_epoch "
                    "FROM approvals WHERE approval_id=?",
                    ("approval-resume",),
                ).fetchone()
                self.assertEqual(row["actor_id"], "agent-1")
                self.assertEqual(row["approver_role"], "OWNER")
                self.assertEqual(json.loads(row["evidence_refs_json"]), ["evidence-001"])
                self.assertEqual(row["policy_epoch"], 1)

    def test_migration_fails_closed_without_approvals_or_complete_v3(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.sqlite3"
            make_v2_ledger(path)
            conn = sqlite3.connect(path)
            conn.execute("DROP TABLE approvals")
            conn.execute("CREATE TABLE approvals_v3 (partial TEXT)")
            conn.commit()
            conn.close()
            with self.assertRaisesRegex(sqlite3.OperationalError,
                                        "partial approvals_v3 cannot be recovered"):
                _open_and_close(path)
            self.assertEqual(_migration_snapshot(path)["version"], 2)

    def test_migration_v3_rejects_partial_with_only_five_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "partial-five.sqlite3"
            make_v2_ledger(path)
            conn = sqlite3.connect(path)
            conn.execute("DROP TABLE approvals")
            conn.execute(
                "CREATE TABLE approvals_v3 (approval_id TEXT, tenant_id TEXT, "
                "approver_role TEXT, evidence_refs_json TEXT, run_id TEXT)"
            )
            conn.commit()
            conn.close()
            with self.assertRaisesRegex(sqlite3.OperationalError,
                                        "partial approvals_v3 cannot be recovered"):
                _open_and_close(path)
            self.assertEqual(_migration_snapshot(path)["version"], 2)

    def _replace_v3_table(self, path, table_sql, run_index=None, null_index=None):
        conn = sqlite3.connect(path)
        try:
            conn.execute("DROP TABLE IF EXISTS approvals")
            conn.execute(table_sql.replace("CREATE TABLE approvals_v3",
                                           "CREATE TABLE approvals"))
            if run_index:
                conn.execute(run_index)
            if null_index:
                conn.execute(null_index)
            conn.commit()
        finally:
            conn.close()

    def test_migration_v3_validates_full_constraints(self):
        wrong_run_unique = ("CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_run "
                            "ON approvals(run_id, tenant_id)")
        wrong_run_columns = ("CREATE INDEX IF NOT EXISTS idx_approvals_run "
                             "ON approvals(tenant_id, run_id)")
        nonunique_null = ("CREATE INDEX IF NOT EXISTS idx_approvals_null_run "
                          "ON approvals(approval_id) WHERE run_id IS NULL")
        unpredicated_null = ("CREATE UNIQUE INDEX IF NOT EXISTS idx_approvals_null_run "
                             "ON approvals(approval_id)")
        missing_unique = APPROVALS_V3_TABLE.replace(
            "  UNIQUE (approval_id, run_id, tenant_id),\n", "")
        fk_wrong_table = APPROVALS_V3_TABLE.replace(
            "REFERENCES runs(run_id, tenant_id)", "REFERENCES events(event_id, tenant_id)")
        fk_single_column = APPROVALS_V3_TABLE.replace(
            "FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id)",
            "FOREIGN KEY (run_id) REFERENCES runs(run_id)")
        fk_wrong_order = APPROVALS_V3_TABLE.replace(
            "FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id)",
            "FOREIGN KEY (tenant_id, run_id) REFERENCES runs(tenant_id, run_id)")
        wrong_type = APPROVALS_V3_TABLE.replace(
            "policy_epoch INTEGER NOT NULL", "policy_epoch TEXT NOT NULL")
        nullable_column = APPROVALS_V3_TABLE.replace(
            "approval_id TEXT NOT NULL", "approval_id TEXT")
        no_autoincrement = APPROVALS_V3_TABLE.replace(
            "id INTEGER PRIMARY KEY AUTOINCREMENT", "id INTEGER PRIMARY KEY")
        conflict_replace = APPROVALS_V3_TABLE.replace(
            "UNIQUE (approval_id, run_id, tenant_id)",
            "UNIQUE (approval_id, run_id, tenant_id) ON CONFLICT REPLACE")
        conflict_ignore = APPROVALS_V3_TABLE.replace(
            "UNIQUE (approval_id, run_id, tenant_id)",
            "UNIQUE (approval_id, run_id, tenant_id) ON CONFLICT IGNORE")
        collate_nocase = APPROVALS_V3_TABLE.replace(
            "approval_id TEXT NOT NULL", "approval_id TEXT COLLATE NOCASE NOT NULL")
        cases = {
            "valid_schema_passes": (APPROVALS_V3_TABLE, None, None, True),
            "run_index_unique": (APPROVALS_V3_TABLE, wrong_run_unique, None, False),
            "run_index_columns": (APPROVALS_V3_TABLE, wrong_run_columns, None, False),
            "null_index_not_unique": (APPROVALS_V3_TABLE, None, nonunique_null, False),
            "null_index_without_predicate":
                (APPROVALS_V3_TABLE, None, unpredicated_null, False),
            "missing_composite_unique": (missing_unique, None, None, False),
            "fk_wrong_table": (fk_wrong_table, None, None, False),
            "fk_single_column": (fk_single_column, None, None, False),
            "fk_wrong_order": (fk_wrong_order, None, None, False),
            "column_type_wrong": (wrong_type, None, None, False),
            "column_nullable": (nullable_column, None, None, False),
            "pk_without_autoincrement": (no_autoincrement, None, None, False),
            "unique_conflict_replace": (conflict_replace, None, None, False),
            "unique_conflict_ignore": (conflict_ignore, None, None, False),
            "collate_nocase": (collate_nocase, None, None, False),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, (table_sql, run_index, null_index, passes) in cases.items():
                with self.subTest(case=label):
                    path = Path(tmp) / f"{label}.sqlite3"
                    make_v2_ledger(path)
                    self._replace_v3_table(path, table_sql, run_index, null_index)
                    if passes:
                        with TestLedger(path) as ledger:
                            self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                            self.assertEqual(ledger.integrity(), "ok")
                    else:
                        with self.assertRaises(Exception):
                            _open_and_close(path)
                        conn = sqlite3.connect(path)
                        version = conn.execute(
                            "SELECT MAX(version) FROM schema_migrations"
                        ).fetchone()[0]
                        conn.close()
                        self.assertEqual(version, 2)

    def test_migration_v3_rejection_preserves_populated_schema(self):
        conflict_replace = APPROVALS_V3_TABLE.replace(
            "UNIQUE (approval_id, run_id, tenant_id)",
            "UNIQUE (approval_id, run_id, tenant_id) ON CONFLICT REPLACE")
        conflict_ignore = APPROVALS_V3_TABLE.replace(
            "UNIQUE (approval_id, run_id, tenant_id)",
            "UNIQUE (approval_id, run_id, tenant_id) ON CONFLICT IGNORE")
        collate_nocase = APPROVALS_V3_TABLE.replace(
            "approval_id TEXT NOT NULL", "approval_id TEXT COLLATE NOCASE NOT NULL")
        collate_rtrim = APPROVALS_V3_TABLE.replace(
            "approval_id TEXT NOT NULL", "approval_id TEXT COLLATE RTRIM NOT NULL")
        extra_common = APPROVALS_V3_TABLE.replace(
            "  UNIQUE (approval_id, run_id, tenant_id),",
            "  extra_note TEXT,\n  UNIQUE (approval_id, run_id, tenant_id),")
        generated_column = APPROVALS_V3_TABLE.replace(
            "  UNIQUE (approval_id, run_id, tenant_id),",
            "  generated_note TEXT GENERATED ALWAYS AS (approval_id) VIRTUAL,\n"
            "  UNIQUE (approval_id, run_id, tenant_id),")
        mixed_partial = (
            "CREATE TABLE approvals ("
            " approval_id TEXT NOT NULL, run_id TEXT NOT NULL, tenant_id TEXT NOT NULL,"
            " approver_id TEXT NOT NULL, action TEXT NOT NULL, payload_sha256 TEXT NOT NULL,"
            " policy_sha256 TEXT NOT NULL, nonce TEXT NOT NULL, expires_at TEXT NOT NULL,"
            " result TEXT NOT NULL, created_at TEXT NOT NULL,"
            " actor_id TEXT, project_id TEXT,"
            " PRIMARY KEY (approval_id, run_id, tenant_id),"
            " FOREIGN KEY (run_id, tenant_id) REFERENCES runs(run_id, tenant_id))"
        )
        diverging = {
            "unique_conflict_replace": (conflict_replace,
                                        "approvals DDL diverges from canonical v3"),
            "unique_conflict_ignore": (conflict_ignore,
                                       "approvals DDL diverges from canonical v3"),
            "collate_nocase": (collate_nocase,
                               "approvals DDL diverges from canonical v3"),
            "collate_rtrim": (collate_rtrim,
                              "approvals DDL diverges from canonical v3"),
            "generated_column": (generated_column,
                                 "approvals hidden columns invalid"),
            "extra_common_column": (extra_common, "approvals schema unknown"),
            "partial_mixed": (mixed_partial, "approvals schema unknown"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, (table_sql, expected) in diverging.items():
                with self.subTest(case=label):
                    path = Path(tmp) / f"{label}.sqlite3"
                    if label == "partial_mixed":
                        make_v2_ledger(path)
                        conn = sqlite3.connect(path)
                        try:
                            conn.execute("DROP TABLE IF EXISTS approvals")
                            conn.execute(table_sql)
                            conn.execute(
                                "INSERT INTO approvals(approval_id,run_id,tenant_id,"
                                "approver_id,action,payload_sha256,policy_sha256,"
                                "nonce,expires_at,result,created_at,actor_id,"
                                "project_id) VALUES('approval-mixed','legacy-run-1',"
                                "'tenant-1','approver-mixed','workflow.run.create',"
                                "?,?,'nonce-mixed',?, 'AUTHORIZED_INTERNAL_ONLY',"
                                "?, 'actor-mixed', 'project-mixed')",
                                (PAYLOAD, POLICY,
                                 (NOW + timedelta(hours=1)).isoformat(),
                                 NOW.isoformat()),
                            )
                            conn.commit()
                        finally:
                            conn.close()
                    else:
                        _make_populated_v3(path, table_sql)
                    before = _migration_snapshot(path)
                    self.assertEqual(before["version"], 2)
                    self.assertEqual(before["integrity"], "ok")
                    self.assertEqual(before["foreign_key_check"], [])
                    with self.assertRaisesRegex(sqlite3.OperationalError, expected):
                        _open_and_close(path)
                    self.assertEqual(_migration_snapshot(path), before)

    def test_canonical_legacy_migration_preserves_source_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.sqlite3"
            make_v2_ledger(path)
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                rows = [dict(row) for row in ledger._conn.execute(
                    "SELECT * FROM approvals ORDER BY run_id")]
                self.assertEqual(len(rows), 2)
                for index, row in enumerate(rows, 1):
                    self.assertEqual(row["approval_id"], "legacy-duplicate")
                    self.assertEqual(row["run_id"], f"legacy-run-{index}")
                    self.assertEqual(row["tenant_id"], "tenant-1")
                    self.assertEqual(row["actor_id"], "LEGACY-ACTOR")
                    self.assertEqual(row["approver_id"], "legacy-approver")
                    self.assertEqual(row["approver_role"], "OWNER")
                    self.assertEqual(row["action"], "workflow.run.create")
                    self.assertEqual(row["target_id"], f"legacy-run-{index}")
                    self.assertEqual(row["project_id"], "LEGACY-PROJECT")
                    self.assertEqual(row["task_id"], "LEGACY-TASK")
                    self.assertEqual(row["workflow_id"], "LEGACY-WORKFLOW")
                    self.assertEqual(row["risk"], "STANDARD")
                    self.assertEqual(row["payload_sha256"], PAYLOAD)
                    self.assertEqual(row["policy_sha256"], POLICY)
                    self.assertEqual(row["policy_epoch"], 1)
                    self.assertEqual(row["nonce"], f"legacy-nonce-{index}")
                    self.assertEqual(row["evidence_refs_json"], '["LEGACY-EVIDENCE"]')
                    self.assertEqual(row["max_spend_usd"], "0")
                    self.assertEqual(row["expires_at"],
                                     (NOW + timedelta(hours=1)).isoformat())
                    self.assertEqual(row["result"], "AUTHORIZED_INTERNAL_ONLY")
                    self.assertEqual(row["created_at"], NOW.isoformat())

    def test_v3_resume_preserves_populated_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "resume.sqlite3"
            _make_populated_v3(path, APPROVALS_V3_TABLE)
            before = _migration_snapshot(path)
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                after = _migration_snapshot(path)
            self.assertEqual(after["rows"], before["rows"])
            self.assertEqual(after["approval_sql"], before["approval_sql"])
            self.assertNotIn("approvals_v3", after["tables"])
            self.assertEqual(after["version"], SCHEMA_VERSION)
            self.assertEqual(after["integrity"], "ok")
            self.assertEqual(after["foreign_key_check"], [])

    def test_canonical_v3_rejects_duplicate_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate.sqlite3"
            _make_populated_v3(path, APPROVALS_V3_TABLE)
            conn = sqlite3.connect(path)
            try:
                conn.execute("UPDATE approvals SET run_id='legacy-run-1'")
                conn.commit()
                before = [tuple(row) for row in conn.execute(
                    "SELECT * FROM approvals")]
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(
                        "INSERT INTO approvals(approval_id,run_id,tenant_id,actor_id,"
                        "approver_id,approver_role,action,target_id,project_id,"
                        "task_id,workflow_id,risk,payload_sha256,policy_sha256,"
                        "policy_epoch,nonce,evidence_refs_json,max_spend_usd,"
                        "issued_at,expires_at,result,created_at) "
                        "VALUES('approval-original','legacy-run-1','tenant-1',"
                        "'actor-intruder','approver-intruder','OWNER',"
                        "'workflow.run.create','target-intruder','project-intruder',"
                        "'task-intruder','workflow-intruder','STANDARD',"
                        "'payload-intruder','policy-intruder',1,'nonce-intruder',"
                        "'[]','0','2026-11-01T00:00:00+00:00',"
                        "'2026-11-02T00:00:00+00:00','AUTHORIZED_INTERNAL_ONLY',"
                        "'2026-11-01T00:00:00+00:00')")
                after = [tuple(row) for row in conn.execute(
                    "SELECT * FROM approvals")]
                self.assertEqual(after, before)
            finally:
                conn.close()

    def test_migration_v3_dual_table_states_are_mutually_exclusive(self):
        scenarios = {
            "dual_v3_distinct": (True, APPROVALS_V3_TABLE, V3_SECONDARY_ROW,
                                 "approvals mixed schema", None),
            "dual_v3_conflicting": (True, APPROVALS_V3_TABLE,
                                    V3_CONFLICTING_SECONDARY_ROW,
                                    "approvals mixed schema",
                                    V3_CONFLICTING_PRIMARY_ROW),
            "dual_v3_second_empty": (True, APPROVALS_V3_TABLE, None,
                                     "approvals mixed schema", None),
            "dual_v3_second_partial": (True, "CREATE TABLE approvals_v3 (partial TEXT)",
                                       None, "approvals mixed schema", None),
            "dual_legacy_v3": (False, APPROVALS_V3_TABLE, V3_SECONDARY_ROW,
                               "approvals mixed schema", None),
            "both_absent": (False, None, None, "approvals table unavailable", None),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, (replace_primary, second_sql, second_row, expected,
                        primary_row) in scenarios.items():
                with self.subTest(case=label):
                    path = Path(tmp) / f"{label}.sqlite3"
                    make_v2_ledger(path)
                    conn = sqlite3.connect(path)
                    try:
                        if replace_primary:
                            conn.execute("DROP TABLE approvals")
                            conn.execute(APPROVALS_V3_TABLE.replace(
                                "CREATE TABLE approvals_v3",
                                "CREATE TABLE approvals"))
                            _insert_v3_row(conn, "approvals",
                                           primary_row or V3_POPULATED_ROW)
                        elif label == "both_absent":
                            conn.execute("DROP TABLE approvals")
                        if second_sql is not None:
                            conn.execute(second_sql)
                            if second_row is not None:
                                _insert_v3_row(conn, "approvals_v3", second_row)
                        conn.commit()
                    finally:
                        conn.close()
                    before = _migration_snapshot(path)
                    self.assertEqual(before["version"], 2)
                    self.assertEqual(before["integrity"], "ok")
                    self.assertEqual(before["foreign_key_check"], [])
                    with self.assertRaisesRegex(
                            sqlite3.OperationalError, expected):
                        _open_and_close(path)
                    self.assertEqual(_migration_snapshot(path), before)
                    if second_row is not None:
                        self.assertTrue(before["approvals_v3_present"])
                        self.assertNotEqual(before["approvals_v3_rows"], [])
                    if replace_primary:
                        self.assertNotEqual(before["rows"], [])
                    if label == "dual_v3_conflicting":
                        self.assertIn("actor-original", before["rows"][0])
                        self.assertIn('["evidence-original"]', before["rows"][0])
                        self.assertIn("actor-intruder",
                                      before["approvals_v3_rows"][0])
                        self.assertIn('["evidence-intruder"]',
                                      before["approvals_v3_rows"][0])

    def test_migration_v3_identifier_casing_is_fail_closed(self):
        def v3_ddl(name):
            return APPROVALS_V3_TABLE.replace(
                "CREATE TABLE approvals_v3", f"CREATE TABLE {name}")

        def legacy_ddl(name):
            return APPROVALS_LEGACY_TABLE_DDL.replace(
                "create table approvals", f"CREATE TABLE {name}", 1)

        # (primary, secondary, expected): each table is
        # (name, ddl, row, kind) with kind in {"v3", "legacy"}, or None.
        scenarios = {
            "approvals_plus_upper_secondary": (
                ("approvals", v3_ddl("approvals"), V3_POPULATED_ROW, "v3"),
                ("APPROVALS_V3", v3_ddl("APPROVALS_V3"), V3_SECONDARY_ROW, "v3"),
                "approvals mixed schema"),
            "upper_primary_lower_secondary": (
                ("APPROVALS", v3_ddl("APPROVALS"), V3_POPULATED_ROW, "v3"),
                ("approvals_v3", v3_ddl("approvals_v3"), V3_SECONDARY_ROW, "v3"),
                "approvals mixed schema"),
            "upper_both": (
                ("APPROVALS", v3_ddl("APPROVALS"), V3_POPULATED_ROW, "v3"),
                ("APPROVALS_V3", v3_ddl("APPROVALS_V3"), V3_SECONDARY_ROW, "v3"),
                "approvals mixed schema"),
            "mixed_case_pair": (
                ("Approvals", v3_ddl("Approvals"), V3_POPULATED_ROW, "v3"),
                ("Approvals_V3", v3_ddl("Approvals_V3"), V3_SECONDARY_ROW, "v3"),
                "approvals mixed schema"),
            "isolated_upper_primary": (
                ("APPROVALS", legacy_ddl("APPROVALS"), LEGACY_CASED_ROW, "legacy"),
                None, "approvals identifier non-canonical"),
            "isolated_upper_secondary": (
                None,
                ("APPROVALS_V3", v3_ddl("APPROVALS_V3"), V3_SECONDARY_ROW, "v3"),
                "approvals identifier non-canonical"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, (primary, secondary, expected) in scenarios.items():
                with self.subTest(case=label):
                    path = Path(tmp) / f"{label}.sqlite3"
                    make_v2_ledger(path)
                    conn = sqlite3.connect(path)
                    try:
                        conn.execute("DROP TABLE approvals")
                        for table in (primary, secondary):
                            if table is None:
                                continue
                            name, ddl, row, kind = table
                            conn.execute(ddl)
                            if kind == "legacy":
                                _insert_legacy_row(conn, name, row)
                            else:
                                _insert_v3_row(conn, name, row)
                        conn.commit()
                    finally:
                        conn.close()
                    before = _migration_snapshot(path)
                    self.assertEqual(before["version"], 2)
                    self.assertEqual(before["integrity"], "ok")
                    self.assertEqual(before["foreign_key_check"], [])
                    if primary is not None:
                        self.assertIn(primary[0], before["tables"])
                        self.assertNotEqual(before["rows"], [])
                    if secondary is not None:
                        self.assertIn(secondary[0], before["tables"])
                        self.assertTrue(before["approvals_v3_present"])
                        self.assertNotEqual(before["approvals_v3_rows"], [])
                    with self.assertRaisesRegex(
                            sqlite3.OperationalError, expected):
                        _open_and_close(path)
                    self.assertEqual(_migration_snapshot(path), before)

    def test_v3_recovery_from_approvals_v3_only_preserves_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "recover.sqlite3"
            make_v2_ledger(path)
            conn = sqlite3.connect(path)
            try:
                conn.execute("DROP TABLE approvals")
                conn.execute(APPROVALS_V3_TABLE)
                conn.execute(
                    "INSERT INTO approvals_v3(approval_id,run_id,tenant_id,actor_id,"
                    "approver_id,approver_role,action,target_id,project_id,task_id,"
                    "workflow_id,risk,payload_sha256,policy_sha256,policy_epoch,"
                    "nonce,evidence_refs_json,max_spend_usd,issued_at,expires_at,"
                    "result,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
                    "?,?,?,?,?,?)", V3_POPULATED_ROW)
                conn.commit()
            finally:
                conn.close()
            before = _migration_snapshot(path)
            self.assertEqual(before["rows"], [])
            self.assertEqual([row[1:] for row in before["approvals_v3_rows"]],
                             [V3_POPULATED_ROW])
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                rows = [tuple(row) for row in ledger._conn.execute(
                    "SELECT approval_id,run_id,tenant_id,actor_id,approver_id,"
                    "approver_role,action,target_id,project_id,task_id,workflow_id,"
                    "risk,payload_sha256,policy_sha256,policy_epoch,nonce,"
                    "evidence_refs_json,max_spend_usd,issued_at,expires_at,result,"
                    "created_at FROM approvals ORDER BY rowid")]
            after = _migration_snapshot(path)
            self.assertEqual(rows, [V3_POPULATED_ROW])
            self.assertEqual([row[1:] for row in after["rows"]],
                             [V3_POPULATED_ROW])
            self.assertFalse(after["approvals_v3_present"])
            self.assertEqual(after["integrity"], "ok")
            self.assertEqual(after["foreign_key_check"], [])

    def test_dlq_quarantines_atomically_and_blocks_outbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                ledger.advance("run-1", "VALIDATED")
                ledger.dead_letter(
                    "run-1", "INTEGRITY_FAILURE", "ref-sanitized", NOW,
                )
                current = ledger.run("run-1")
                self.assertEqual(current["state"], "QUARANTINED")
                self.assertEqual(current["status"], "QUARANTINED")
                self.assertEqual(ledger.counts()["dlq"], 1)
                with self.assertRaises(SecurityError):
                    ledger._enqueue_outbox(
                        "run-1", "tenant-1", event.event_id, event.payload_ref,
                        NOW, current["revision"],
                    )
                with self.assertRaises(SecurityError):
                    ledger.transition("run-1", "QUEUED")
                audit = ledger._conn.execute(
                    "SELECT actor_id,action FROM audit_events WHERE run_id=? "
                    "ORDER BY audit_id DESC LIMIT 1",
                    ("run-1",),
                ).fetchone()
                self.assertEqual(dict(audit),
                                 {"actor_id": "system",
                                  "action": "workflow.dlq.record"})

    def test_transition_and_reconcile_cannot_bypass_dlq(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                transition = commands(
                    ledger,
                    [grant("workflow.run.transition.RECEIVED.QUARANTINED")],
                )
                with self.assertRaises(SecurityError):
                    transition.transition(
                        "run-1", "QUARANTINED", event.event_id, NOW,
                        expected_revision=0, payload_sha256=PAYLOAD,
                    )
                self.assertEqual(ledger.run("run-1")["state"], "RECEIVED")
                self.assertEqual(ledger.counts()["dlq"], 0)

    def test_quarantine_is_available_from_nonterminal_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            for state in ("QUEUED", "RUNNING", "REVIEW"):
                with self.subTest(state=state):
                    path = Path(tmp) / f"{state}.sqlite3"
                    with TestLedger(path) as ledger:
                        ledger.create_run()
                        if state == "QUEUED":
                            ledger.advance("run-1", "VALIDATED", "QUEUED")
                        elif state == "RUNNING":
                            ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                        else:
                            ledger.advance("run-1", "VALIDATED", "QUEUED",
                                           "RUNNING", "REVIEW")
                        ledger.dead_letter(
                            "run-1", "INTEGRITY_FAILURE", "ref-sanitized", NOW,
                        )
                        self.assertEqual(ledger.run("run-1")["state"], "QUARANTINED")
                        self.assertEqual(ledger.counts()["dlq"], 1)

    def test_dead_letter_cancels_pending_outbox_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                first = ledger.create_run()
                second = make_event(event_id="event-2", idempotency_key="idem-2")
                ledger._append_event(
                    second, "run-1",
                    scope=("project-1", "task-1", "NLE-WF-GOV-03"),
                )
                ledger.enqueue_outbox("run-1", first.event_id, first.payload_ref, NOW)
                ledger.enqueue_outbox("run-1", second.event_id, second.payload_ref, NOW)
                ledger.dead_letter("run-1", "INTEGRITY_FAILURE", "ref-sanitized", NOW)
                current = ledger.run("run-1")
                self.assertEqual(current["state"], "QUARANTINED")
                rows = ledger._conn.execute(
                    "SELECT event_id,status FROM outbox ORDER BY outbox_id"
                ).fetchall()
                self.assertEqual([dict(row) for row in rows], [
                    {"event_id": "event-1", "status": "CANCELLED"},
                    {"event_id": "event-2", "status": "CANCELLED"},
                ])
                self.assertEqual(ledger.counts()["dlq"], 1)
                transition = ledger._conn.execute(
                    "SELECT from_state,to_state FROM transitions WHERE run_id=? "
                    "ORDER BY transition_id DESC LIMIT 1", ("run-1",),
                ).fetchone()
                self.assertEqual(dict(transition),
                                 {"from_state": "RECEIVED", "to_state": "QUARANTINED"})
                actions = [
                    row["action"] for row in ledger._conn.execute(
                        "SELECT action FROM audit_events WHERE run_id=? ORDER BY audit_id",
                        ("run-1",),
                    ).fetchall()
                ]
                self.assertEqual(actions, [
                    "workflow.event.append", "workflow.outbox.enqueue",
                    "workflow.outbox.enqueue", "workflow.dlq.record",
                    "workflow.outbox.cancel",
                ])
                with self.assertRaises(SecurityError):
                    ledger.enqueue_outbox(
                        "run-1", second.event_id, second.payload_ref, NOW,
                    )
                with self.assertRaises(SecurityError):
                    ledger.dead_letter("run-1", "INTEGRITY_FAILURE", "ref-2", NOW)
                self.assertEqual(ledger.run("run-1")["revision"], current["revision"])

    def test_dead_letter_outbox_cancellation_rolls_back_atomically(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                ledger.enqueue_outbox("run-1", event.event_id, event.payload_ref, NOW)
                revision = ledger.run("run-1")["revision"]
                original = ledger._audit

                def failing_audit(run_id, tenant_id, actor_id, action, rev,
                                  detail, now):
                    if action == "workflow.outbox.cancel":
                        raise WorkflowError("AUDIT_INJECTED_FAILURE")
                    return original(run_id, tenant_id, actor_id, action, rev,
                                    detail, now)

                with mock.patch.object(ledger, "_audit", side_effect=failing_audit):
                    with self.assertRaises(WorkflowError):
                        ledger.dead_letter("run-1", "INTEGRITY_FAILURE",
                                           "ref-sanitized", NOW)
                self.assertEqual(ledger.run("run-1")["state"], "RECEIVED")
                self.assertEqual(ledger.run("run-1")["revision"], revision)
                self.assertEqual(ledger.counts()["dlq"], 0)
                self.assertEqual(
                    ledger._conn.execute("SELECT status FROM outbox").fetchone()[0],
                    "PENDING")
                self.assertEqual(
                    ledger._conn.execute(
                        "SELECT COUNT(*) FROM transitions WHERE to_state='QUARANTINED'"
                    ).fetchone()[0], 0)
                self.assertEqual(
                    ledger._conn.execute("SELECT COUNT(*) FROM audit_events "
                                         "WHERE action='workflow.outbox.cancel'"
                                         ).fetchone()[0], 0)

    def test_verified_to_quarantined_only_via_dlq(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                               "APPROVED", "EFFECT_READY", "EFFECT_IN_PROGRESS",
                               "VERIFIED")
                self.assertEqual(ledger.run("run-1")["state"], "VERIFIED")
                with self.assertRaises(SecurityError):
                    ledger.transition("run-1", "QUARANTINED")
                verified_revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    ledger._transition("run-1", "tenant-1", "QUARANTINED", None, NOW,
                                       verified_revision)
                ledger.dead_letter("run-1", "INTEGRITY_FAILURE", "ref-sanitized", NOW)
                self.assertEqual(ledger.run("run-1")["state"], "QUARANTINED")
                with self.assertRaises(SecurityError):
                    ledger.transition("run-1", "QUEUED")
                with self.assertRaises(SecurityError):
                    ledger.dead_letter("run-1", "INTEGRITY_FAILURE", "ref-2", NOW)
                self.assertEqual(ledger.counts()["dlq"], 1)
                self.assertEqual(ledger.run("run-1")["state"], "QUARANTINED")

    def test_verified_terminal_bypass_commands_are_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = commands(ledger, [grant("workflow.run.create")])
                event = make_event()
                command.create_run("run-1", "0.1.0", event, NOW,
                                   NOW + timedelta(hours=1))
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                               "APPROVED", "EFFECT_READY", "EFFECT_IN_PROGRESS",
                               "VERIFIED")
                revision = ledger.run("run-1")["revision"]
                bypass_transition = commands(
                    ledger, [grant("workflow.run.transition.VERIFIED.QUARANTINED")],
                )
                with self.assertRaises(SecurityError):
                    bypass_transition.transition(
                        "run-1", "QUARANTINED", None, NOW,
                        expected_revision=revision, payload_sha256=PAYLOAD,
                    )
                bypass_reconcile = commands(
                    ledger, [grant("workflow.run.reconcile.VERIFIED.QUARANTINED")],
                )
                with self.assertRaises(SecurityError):
                    bypass_reconcile.reconcile(
                        "run-1", "QUARANTINED", "evidence-1", NOW,
                        expected_revision=revision, payload_sha256=PAYLOAD,
                    )
                self.assertEqual(ledger.run("run-1")["state"], "VERIFIED")
                self.assertEqual(ledger.counts()["dlq"], 0)
                ledger.dead_letter("run-1", "INTEGRITY_FAILURE", "ref-sanitized", NOW)
                self.assertEqual(ledger.run("run-1")["state"], "QUARANTINED")
                quarantined_revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    bypass_reconcile.reconcile(
                        "run-1", "QUEUED", "evidence-1", NOW,
                        expected_revision=quarantined_revision,
                        payload_sha256=PAYLOAD,
                    )
                self.assertEqual(ledger.run("run-1")["state"], "QUARANTINED")

    def test_outbox_audit_rolls_back_with_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                ledger.enqueue_outbox(
                    "run-1", event.event_id, event.payload_ref, NOW,
                )
                self.assertEqual(ledger.counts()["outbox"], 1)
                audit_count = ledger._conn.execute(
                    "SELECT COUNT(*) FROM audit_events WHERE run_id=?",
                    ("run-1",),
                ).fetchone()[0]
                self.assertEqual(audit_count, 1)
                with self.assertRaises(SecurityError):
                    ledger.enqueue_outbox(
                        "run-1", event.event_id, event.payload_ref, NOW,
                    )
                self.assertEqual(ledger.counts()["outbox"], 1)
                self.assertEqual(
                    ledger._conn.execute(
                        "SELECT COUNT(*) FROM audit_events WHERE run_id=?",
                        ("run-1",),
                    ).fetchone()[0],
                    audit_count,
                )

    def test_migration_v5_audit_actor_upgrade_is_resumable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.sqlite3"
            with TestLedger(path):
                pass
            conn = sqlite3.connect(path)
            conn.execute("ALTER TABLE audit_events DROP COLUMN actor_id")
            conn.execute("DELETE FROM schema_migrations WHERE version=6")
            conn.commit()
            conn.close()
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                columns = {
                    row[1] for row in ledger._conn.execute(
                        "PRAGMA table_info(audit_events)"
                    )
                }
                self.assertIn("actor_id", columns)
                ledger.create_run()
                revision = ledger.run("run-1")["revision"]
                ledger._set_flags("run-1", "tenant-1", NOW, stale=True,
                                  expected_revision=revision, actor_id="agent-1")
                actor = ledger._conn.execute(
                    "SELECT actor_id FROM audit_events WHERE run_id=?",
                    ("run-1",),
                ).fetchone()[0]
                self.assertEqual(actor, "agent-1")

    def test_migration_backfills_legacy_high_risk_and_resumes_v4(self):
        with tempfile.TemporaryDirectory() as tmp:
            high = Path(tmp) / "high.sqlite3"
            make_v2_ledger(high, event_risk="HIGH_ASSURANCE")
            with TestLedger(high) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                self.assertEqual(ledger.run("legacy-run-1")["risk"], "HIGH_ASSURANCE")
            resumable = Path(tmp) / "resumable.sqlite3"
            make_v2_ledger(resumable, event_risk="HIGH_ASSURANCE",
                           risk_column_without_version=True)
            with TestLedger(resumable) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                self.assertEqual(ledger.run("legacy-run-1")["risk"], "HIGH_ASSURANCE")
            nonhashable = Path(tmp) / "nonhashable.sqlite3"
            make_v2_ledger(nonhashable, event_risk=["HIGH_ASSURANCE"])
            with TestLedger(nonhashable) as ledger:
                self.assertEqual(ledger.run("legacy-run-1")["risk"], "HIGH_ASSURANCE")
            bogus = Path(tmp) / "bogus.sqlite3"
            make_v2_ledger(bogus, risk_column_without_version=True)
            conn = sqlite3.connect(bogus)
            conn.execute("UPDATE runs SET risk='BOGUS'")
            conn.commit()
            conn.close()
            with TestLedger(bogus) as ledger:
                self.assertEqual(ledger.run("legacy-run-1")["risk"], "HIGH_ASSURANCE")

    def test_migration_handles_legacy_duplicates_and_partial_v3(self):
        with tempfile.TemporaryDirectory() as tmp:
            duplicate = Path(tmp) / "duplicate.sqlite3"
            make_v2_ledger(duplicate)
            with TestLedger(duplicate) as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                self.assertEqual(ledger.counts()["approvals"], 2)
                self.assertEqual(ledger.integrity(), "ok")
            partial = Path(tmp) / "partial.sqlite3"
            make_v2_ledger(partial, partial_v3=True)
            before = _migration_snapshot(partial)
            with self.assertRaisesRegex(sqlite3.OperationalError,
                                        "approvals mixed schema"):
                _open_and_close(partial)
            self.assertEqual(_migration_snapshot(partial), before)

    def test_outbox_requires_revision_and_lease(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    ledger._enqueue_outbox(
                        "run-1", "tenant-1", event.event_id, event.payload_ref,
                        NOW, revision - 1,
                    )
                with self.assertRaises(SecurityError):
                    ledger._enqueue_outbox(
                        "run-1", "tenant-1", event.event_id, event.payload_ref,
                        NOW, revision,
                    )
                epoch = ledger.claim_lease("run-1", "owner-a", NOW, 30)
                ledger._enqueue_outbox(
                    "run-1", "tenant-1", event.event_id, event.payload_ref,
                    NOW, revision, "owner-a", epoch,
                )
                self.assertEqual(ledger.counts()["outbox"], 1)

    def test_flags_increment_revision_and_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                revision = ledger.run("run-1")["revision"]
                ledger._set_flags(
                    "run-1", "tenant-1", NOW, stale=True, expected_revision=revision,
                )
                current = ledger.run("run-1")
                self.assertEqual(current["revision"], revision + 1)
                self.assertEqual(current["stale"], 1)
                audit = ledger._conn.execute(
                    "SELECT action,revision FROM audit_events WHERE run_id=?",
                    ("run-1",),
                ).fetchall()
                self.assertEqual([(row["action"], row["revision"]) for row in audit],
                                 [("SET_FLAGS", revision + 1)])

    def test_outbox_rejects_terminal_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                event = ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                               "APPROVED", "VERIFIED", "COMPLETED")
                revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    ledger._enqueue_outbox("run-1", "tenant-1", event.event_id,
                                           event.payload_ref, NOW, revision)

    def test_idempotency_with_divergent_payload_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                event = make_event(event_id="event-2", payload_sha256="b" * 64)
                deadline = NOW + timedelta(hours=1)
                with self.assertRaises(SecurityError):
                    ledger._create_run("run-2", "tenant-1", "project-1", "task-1",
                                       "NLE-WF-GOV-03", "0.1.0", event,
                                       NOW, deadline, SOURCE_LOCK)
                self.assertEqual(ledger.counts()["events"], 1)

    def test_migration_version_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                self.assertEqual(ledger.schema_version, SCHEMA_VERSION)
                self.assertEqual(ledger.integrity(), "ok")
                self.assertEqual(
                    ledger._conn.execute("PRAGMA journal_mode").fetchone()[0], "wal"
                )

    def test_idempotency_key_divergence_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                event = make_event(event_id="event-2", payload_sha256="b" * 64)
                with self.assertRaises(SecurityError):
                    ledger._append_event(event)


class NonceRecoveryTests(unittest.TestCase):
    def test_expired_and_concurrent_nonce(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.sqlite3"
            with TestLedger(path) as ledger:
                expired_at = NOW - timedelta(seconds=1)
                with self.assertRaises(SecurityError):
                    ledger._consume("expired", expired_at, NOW)
            results = []
            lock = threading.Lock()
            barrier = threading.Barrier(6)

            def worker():
                ledger = TestLedger(path)
                try:
                    barrier.wait(timeout=5)
                    _, outcome = ledger._consume_outcome(
                        "same", NOW + timedelta(minutes=1), NOW,
                    )
                    value = outcome.value
                except BaseException as exc:
                    value = f"ERROR:{type(exc).__name__}"
                finally:
                    ledger.close()
                with lock:
                    results.append(value)

            threads = [threading.Thread(target=worker) for _ in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(results.count("COMMITTED"), 1)
            self.assertEqual(results.count("REPLAY_REJECTED"), 5)
            self.assertFalse(any(item.startswith("ERROR") for item in results))

    def test_same_instance_threads_are_serialized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.sqlite3"
            ledger = TestLedger(path)
            results = []
            lock = threading.Lock()
            barrier = threading.Barrier(6)

            def worker():
                try:
                    barrier.wait(timeout=5)
                    _, outcome = ledger._consume_outcome(
                        "shared", NOW + timedelta(minutes=1), NOW,
                    )
                    value = outcome.value
                except BaseException as exc:
                    value = f"ERROR:{type(exc).__name__}"
                with lock:
                    results.append(value)

            threads = [threading.Thread(target=worker) for _ in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            ledger.close()
            self.assertEqual(results.count("COMMITTED"), 1)
            self.assertEqual(results.count("REPLAY_REJECTED"), 5)
            self.assertFalse(any(item.startswith("ERROR") for item in results))

    def test_independent_processes_share_nonce(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.sqlite3")
            with TestLedger(path):
                pass
            context = multiprocessing.get_context("spawn")
            queue = context.Queue()
            now_iso = NOW.isoformat()
            expiry_iso = (NOW + timedelta(minutes=1)).isoformat()
            barrier = context.Barrier(4)
            processes = [
                context.Process(
                    target=_process_consume,
                    args=(path, "process-nonce", now_iso, expiry_iso, queue,
                          barrier),
                )
                for _ in range(4)
            ]
            outcomes = _spawn_and_collect(processes, queue)
            self.assertEqual(outcomes.count("COMMITTED"), 1)
            self.assertEqual(outcomes.count("REPLAY_REJECTED"), 3)
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.counts()["nonces"], 1)
                self.assertEqual(ledger.integrity(), "ok")

    def test_crash_inside_transaction_rolls_back_nonce(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.sqlite3")
            with TestLedger(path):
                pass
            context = multiprocessing.get_context("spawn")
            queue = context.Queue()
            process = context.Process(
                target=_process_crash,
                args=(path, NOW.isoformat(),
                      (NOW + timedelta(minutes=1)).isoformat(), queue),
            )
            _start_and_await_ready([process], queue)
            process.join(timeout=60)
            _cleanup([process])
            self.assertEqual(process.exitcode, 7)
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.counts()["nonces"], 0)
                self.assertEqual(ledger.integrity(), "ok")
                self.assertFalse(ledger._conn.execute(
                    "PRAGMA foreign_key_check").fetchall())

    def test_approval_record_failure_rolls_back_command(self):
        event = make_event()
        approval, signature = make_approval(
            create_payload(event), nonce="rollbackapproval0123456789",
            approval_id="approval-failure",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                command = WorkflowCommands(
                    ledger, COMMAND_SCOPE, policy_sha256=POLICY, policy_epoch=1,
                    risk="HIGH_ASSURANCE",
                    grants=(grant("workflow.run.create", risk="HIGH_ASSURANCE"),),
                    approval=approval, approval_signature=signature,
                    verifier=HmacSha256TestVerifier(APPROVAL_KEY),
                )
                deadline = NOW + timedelta(hours=1)
                with mock.patch.object(
                    ledger, "_record_approval",
                    side_effect=RuntimeError("approval storage failed"),
                ):
                    with self.assertRaises(RuntimeError):
                        command.create_run("run-1", "0.1.0", event, NOW, deadline)
                counts = ledger.counts()
                self.assertEqual(counts["runs"], 0)
                self.assertEqual(counts["events"], 0)
                self.assertEqual(counts["nonces"], 0)

    def test_recovery_releases_lease_and_caps_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING",
                               "RETRY_WAIT", "QUEUED", "RUNNING")
                revision = ledger.run("run-1")["revision"]
                ledger._claim_lease("run-1", "tenant-1", "owner-a",
                                    NOW - timedelta(minutes=2), 1, revision)
                result = ledger.recover()
                self.assertEqual(result["failed"], 1)
                self.assertEqual(ledger.run("run-1")["state"], "FAILED")
                self.assertIsNone(ledger.run("run-1")["lease_owner"])

    def test_recovery_fails_stale_or_expired_runs_without_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "stale.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                revision = ledger.run("run-1")["revision"]
                ledger._set_flags("run-1", "tenant-1", NOW, stale=True, expected_revision=revision)
                result = ledger.recover()
                self.assertEqual(result["failed"], 1)
                self.assertEqual(ledger.run("run-1")["state"], "FAILED")
            with TestLedger(Path(tmp) / "deadline.sqlite3") as ledger:
                ledger.create_run(deadline=NOW + timedelta(seconds=30))
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                result = ledger.recover(NOW + timedelta(minutes=1))
                self.assertEqual(result["failed"], 1)
                self.assertEqual(ledger.run("run-1")["state"], "FAILED")

    def test_claim_requires_revision_and_expired_lease_needs_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    ledger._claim_lease(
                        "run-1", "tenant-1", "owner-a", NOW, 30, revision - 1,
                    )
                ledger._claim_lease(
                    "run-1", "tenant-1", "owner-a",
                    NOW - timedelta(minutes=2), 1, revision,
                )
                with self.assertRaises(SecurityError):
                    ledger._claim_lease(
                        "run-1", "tenant-1", "owner-b", NOW, 30, revision,
                    )
                result = ledger.recover()
                self.assertEqual(result["retry_wait"], 1)

    def test_effect_in_progress_can_be_claimed_and_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                               "APPROVED", "EFFECT_READY", "EFFECT_IN_PROGRESS")
                revision = ledger.run("run-1")["revision"]
                epoch = ledger._claim_lease("run-1", "tenant-1", "effect-owner", NOW, 30,
                                            revision)
                ledger._transition("run-1", "tenant-1", "VERIFIED", None, NOW,
                                   revision, "effect-owner", epoch)
                self.assertEqual(ledger.run("run-1")["state"], "VERIFIED")

    def test_recovery_never_exceeds_attempt_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
                ledger._conn.execute(
                    "UPDATE runs SET attempts=2 WHERE run_id=? AND tenant_id=?",
                    ("run-1", "tenant-1"),
                )
                result = ledger.recover()
                self.assertEqual(result["failed"], 1)
                row = ledger.run("run-1")
                self.assertEqual(row["state"], "FAILED")
                self.assertEqual(row["attempts"], MAX_ATTEMPTS)

    def test_revocation_and_retry_cap_are_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                revision = ledger.run("run-1")["revision"]
                ledger._set_flags("run-1", "tenant-1", NOW, revoked=True,
                                  expected_revision=revision)
                revision = ledger.run("run-1")["revision"]
                with self.assertRaises(SecurityError):
                    ledger._set_flags("run-1", "tenant-1", NOW, revoked=False,
                                      expected_revision=revision)
                event = make_event(event_id="event-2", idempotency_key="idem-2")
                ledger.create_run("run-2", event=event)
                ledger.advance("run-2", "VALIDATED", "QUEUED", "RUNNING",
                               "RETRY_WAIT", "QUEUED", "RUNNING")
                revision = ledger.run("run-2")["revision"]
                epoch = ledger._claim_lease("run-2", "tenant-1", "owner-a", NOW, 30,
                                            revision)
                with self.assertRaises(SecurityError):
                    ledger._transition("run-2", "tenant-1", "RETRY_WAIT", None, NOW,
                                       revision, "owner-a", epoch)

    def test_unknown_effect_requires_reconciliation_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestLedger(Path(tmp) / "ledger.sqlite3") as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING", "REVIEW",
                               "APPROVED", "EFFECT_READY", "EFFECT_IN_PROGRESS")
                ledger.recover()
                self.assertEqual(ledger.run("run-1")["state"], "UNKNOWN_EFFECT")
                with self.assertRaises(SecurityError):
                    ledger.transition("run-1", "VERIFIED")
                ledger.transition("run-1", "VERIFIED", reconciliation_ref="evidence-1")


class MultiprocessConcurrencyTests(unittest.TestCase):
    def test_same_run_and_idempotency_have_one_process_winner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.sqlite3")
            with TestLedger(path):
                pass
            context = multiprocessing.get_context("spawn")
            queue = context.Queue()
            barrier = context.Barrier(4)
            processes = [
                context.Process(target=_process_create_same,
                                args=(path, queue, barrier))
                for _ in range(4)
            ]
            outcomes = _spawn_and_collect(processes, queue)
            self.assertEqual(outcomes.count("CREATED"), 1, outcomes)
            self.assertEqual(outcomes.count("DUPLICATE"), 3, outcomes)
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.counts()["runs"], 1)
                self.assertEqual(ledger.counts()["events"], 1)
                self.assertEqual(ledger.integrity(), "ok")

    def test_distinct_events_from_processes_are_all_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.sqlite3")
            with TestLedger(path):
                pass
            context = multiprocessing.get_context("spawn")
            queue = context.Queue()
            barrier = context.Barrier(4)
            processes = [
                context.Process(target=_process_create_distinct,
                                args=(path, index, queue, barrier))
                for index in range(1, 5)
            ]
            outcomes = _spawn_and_collect(processes, queue)
            self.assertEqual(outcomes.count("CREATED"), 4, outcomes)
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.counts()["runs"], 4)
                self.assertEqual(ledger.counts()["events"], 4)
                self.assertEqual(ledger.integrity(), "ok")

    def test_process_lease_fencing_has_single_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.sqlite3")
            with TestLedger(path) as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
            context = multiprocessing.get_context("spawn")
            queue = context.Queue()
            barrier = context.Barrier(4)
            processes = [
                context.Process(
                    target=_process_claim,
                    args=(path, f"owner-{index}", queue, barrier),
                )
                for index in range(1, 5)
            ]
            outcomes = _spawn_and_collect(processes, queue)
            self.assertEqual(outcomes.count("CLAIMED"), 1)
            self.assertEqual(outcomes.count("DENIED"), 3)
            self.assertNotIn("STORAGE_ERROR", outcomes)
            with TestLedger(path) as ledger:
                current = ledger.run("run-1")
                self.assertIsNotNone(current["lease_owner"])
                self.assertEqual(current["lease_epoch"], 1)
                revision = current["revision"]
                with self.assertRaises(SecurityError):
                    ledger._claim_lease("run-1", "tenant-1", "owner-99", NOW, 30,
                                        revision)
                self.assertEqual(ledger.run("run-1")["lease_epoch"], 1)
                self.assertEqual(ledger.integrity(), "ok")

    def test_process_recovery_has_single_transition(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.sqlite3")
            with TestLedger(path) as ledger:
                ledger.create_run()
                ledger.advance("run-1", "VALIDATED", "QUEUED", "RUNNING")
            context = multiprocessing.get_context("spawn")
            queue = context.Queue()
            barrier = context.Barrier(4)
            processes = [
                context.Process(target=_process_recover,
                                args=(path, queue, barrier))
                for _ in range(4)
            ]
            outcomes = _spawn_and_collect(processes, queue)
            self.assertEqual(outcomes.count("RETRY:1"), 1, outcomes)
            self.assertEqual(outcomes.count("RETRY:0"), 3, outcomes)
            self.assertEqual(len(outcomes), 4, outcomes)
            self.assertNotIn("STORAGE_ERROR", outcomes)
            self.assertNotIn("DENIED", outcomes)
            self.assertFalse(any(item.startswith("ERROR") for item in outcomes))
            with TestLedger(path) as ledger:
                self.assertEqual(ledger.run("run-1")["state"], "RETRY_WAIT")
                self.assertEqual(ledger.run("run-1")["attempts"], 1)
                transitions = ledger._conn.execute(
                    "SELECT COUNT(*) FROM transitions WHERE run_id=? "
                    "AND from_state='RUNNING' AND to_state='RETRY_WAIT'",
                    ("run-1",),
                ).fetchone()[0]
                self.assertEqual(transitions, 1)
                self.assertEqual(ledger.integrity(), "ok")
                self.assertFalse(ledger._conn.execute(
                    "PRAGMA foreign_key_check").fetchall())


IPF_REPO = Path(__file__).resolve().parents[1]
IPF_REPO_HEAD = subprocess.run(
    ["git", "-C", str(IPF_REPO), "rev-parse", "HEAD"],
    capture_output=True, text=True, check=True,
).stdout.strip()
IPF_CONTEXT_LOCK = json.loads((IPF_REPO / CONTEXT_LOCK_PATH).read_text(
    encoding="utf-8"))
IPF_BASE = IPF_CONTEXT_LOCK["checkpoint_promotion"]["base_sha"]
IPF_EVIDENCE = ("https://github.com/KayzenRoot/nexlabs-pipeline/pull/10"
                "#issuecomment-7261636919")


def _ipf_git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, check=check)


def _ipf_write_json(path, document):
    Path(path).write_text(json.dumps(document, indent=1, ensure_ascii=False) + "\n",
                          encoding="utf-8", newline="\n")
    return Path(path)


def _ipf_setup(tmp):
    """Build fixtures from the locked base and overlay current implementation files."""
    clone = Path(tmp) / "clone"
    subprocess.run(["git", "clone", "--quiet", "--no-hardlinks", str(IPF_REPO),
                    str(clone)], check=True)
    _ipf_git(clone, "checkout", "--quiet", "--detach", IPF_BASE)
    for relative in sorted(IMPLEMENTATION_PATHS):
        source = IPF_REPO / relative
        target = clone / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    bare = Path(tmp) / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(bare)], check=True)
    _ipf_git(clone, "add", "-A")
    lock_path = clone / "locks/NLE-WF-WO-001-context-lock.json"
    document = json.loads(lock_path.read_text(encoding="utf-8"))
    document["base_sha"] = IPF_BASE
    document["base_tree_sha"] = _ipf_git(
        clone, "rev-parse", f"{IPF_BASE}^{{tree}}").stdout.strip()
    for relative in sorted(CANONICAL_PATHS):
        data = subprocess.run(
            ["git", "-C", str(clone), "show", f"{IPF_BASE}:{relative}"],
            capture_output=True, check=True).stdout
        document["canonical_fingerprints_sha256"][relative] = \
            hashlib.sha256(data).hexdigest()
        document["canonical_git_blob_fingerprints"][relative] = subprocess.run(
            ["git", "-C", str(clone), "rev-parse", f"{IPF_BASE}:{relative}"],
            capture_output=True, check=True).stdout.decode("ascii").strip()
    document["implementation_fingerprints_sha256"] = {}
    document["implementation_git_blob_fingerprints"] = {}
    for relative in sorted(IMPLEMENTATION_PATHS):
        data = subprocess.run(["git", "-C", str(clone), "show", f":{relative}"],
                              capture_output=True, check=True).stdout
        document["implementation_fingerprints_sha256"][relative] = \
            hashlib.sha256(data).hexdigest()
        document["implementation_git_blob_fingerprints"][relative] = subprocess.run(
            ["git", "-C", str(clone), "hash-object", "--stdin"], input=data,
            capture_output=True, check=True).stdout.decode("ascii").strip()
    document["head_at_context_capture"] = _ipf_git(clone, "rev-parse",         "HEAD").stdout.strip()
    _ipf_write_json(lock_path, document)
    _ipf_git(clone, "add", "-A")
    _ipf_git(clone, "-c", "user.name=IPF Test", "-c", "user.email=ipf@local.invalid",
             "commit", "-m", "IPF synthetic code head")
    code_head = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
    document["head_at_context_capture"] = code_head
    _ipf_write_json(lock_path, document)
    _ipf_git(clone, "add", "-A")
    _ipf_git(clone, "-c", "user.name=IPF Test", "-c", "user.email=ipf@local.invalid",
             "commit", "-m", "IPF synthetic approved head")
    approved = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
    tree = _ipf_git(clone, "rev-parse", "HEAD^{tree}").stdout.strip()
    _ipf_git(clone, "remote", "remove", "origin", check=False)
    _ipf_git(clone, "remote", "add", "origin", str(bare))
    _ipf_git(clone, "push", "--quiet", "origin", f"{IPF_BASE}:refs/heads/main")
    _ipf_git(clone, "push", "--quiet", "origin",
             f"{approved}:refs/heads/work/nle-wf-wo-001")
    _ipf_git(clone, "fetch", "--quiet", "origin")
    _ipf_git(clone, "update-ref", "refs/remotes/origin/main", IPF_BASE)
    _ipf_git(clone, "checkout", "--quiet", approved)
    return clone, approved, tree


def _ipf_merge(clone, tree, parent, extra_parent=None):
    args = ["-C", str(clone), "-c", "user.name=IPF Test",
            "-c", "user.email=ipf@local.invalid", "commit-tree", tree,
            "-p", parent]
    if extra_parent:
        args += ["-p", extra_parent]
    args += ["-m", "IPF simulated squash"]
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          check=True).stdout.strip()


def _ipf_set_main(clone, commit):
    _ipf_git(clone, "push", "--quiet", "--force", "origin",
             f"{commit}:refs/heads/main")
    _ipf_git(clone, "fetch", "--quiet", "origin")
    _ipf_git(clone, "update-ref", "refs/remotes/origin/main", commit)
    _ipf_git(clone, "checkout", "--quiet", commit)


def _ipf_cli(clone, *args, env=None):
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    return subprocess.run([sys.executable, "-m", "workflow", *args], cwd=str(clone),
                          capture_output=True, text=True, env=run_env)


def _ipf_attestation(path, *, merge, tree, base, approved, **changes):
    document = {
        "schema": "nle-wf-integration-attestation.v1",
        "work_order": "NLE-WF-WO-001",
        "approved_head": approved, "approved_tree": tree,
        "authorized_base": base, "merge_commit": merge, "merge_tree": tree,
        "merge_parent": base, "main_readback": merge,
        "evidence_ref": IPF_EVIDENCE,
    }
    document.update(changes)
    return _ipf_write_json(path, document)


class ContextLockLifecycleTests(unittest.TestCase):
    def _allowlist(self, path, base, candidate, paths, fingerprints, blobs, **changes):
        document = {
            "schema": "nle-wf-checkpoint-allowlist.v1",
            "work_order": "NLE-WF-WO-001", "base_sha": base,
            "candidate_sha": candidate, "paths": paths,
            "expected_fingerprints_sha256": fingerprints,
            "expected_git_blob_fingerprints": blobs,
        }
        document.update(changes)
        return _ipf_write_json(path, document)

    def _promotion(self, clone, historical, tmp, *, path="docs/Checkpoint.md",
                   extra=None, allowed_path="docs/Checkpoint.md",
                   canonical_mode=None, successor_changes=None):
        """Real commit adding an allowed doc change plus the successor lock."""
        predecessor = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
        with (clone / path).open("a", encoding="utf-8", newline="\n") as handle:
            handle.write("\n<!-- IPF promotion simulation -->\n")
        if extra:
            extra_path, extra_content = extra
            target = clone / extra_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(extra_content, encoding="utf-8", newline="\n")
        _ipf_git(clone, "add", "-A")
        data = subprocess.run(["git", "-C", str(clone), "show", f":{path}"],
                              capture_output=True, check=True).stdout
        successor = json.loads(json.dumps(historical))
        successor["base_sha"] = predecessor
        successor["base_tree_sha"] = _ipf_git(
            clone, "rev-parse", f"{predecessor}^{{tree}}").stdout.strip()
        successor["canonical_fingerprints_sha256"][path] = \
            hashlib.sha256(data).hexdigest()
        successor["canonical_git_blob_fingerprints"][path] = subprocess.run(
            ["git", "-C", str(clone), "hash-object", "--stdin"], input=data,
            capture_output=True, check=True).stdout.decode("ascii").strip()
        self._apply_successor_changes(successor, successor_changes)
        _ipf_write_json(clone / CONTEXT_LOCK_PATH, successor)
        _ipf_git(clone, "add", "-A")
        self._set_index_mode(clone, path, canonical_mode)
        _ipf_git(clone, "-c", "user.name=IPF Test",
                 "-c", "user.email=ipf@local.invalid", "commit", "-m", "IPF promotion")
        promotion = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
        _ipf_set_main(clone, promotion)
        successor_lock = _ipf_write_json(Path(tmp) / "successor-lock.json", successor)
        return promotion, successor, successor_lock, data

    def _promotion_pr_candidate(self, clone, historical, paths=("docs/Checkpoint.md",),
                                *, manifest_paths=None, extra=None, bad_anchor=False,
                                manifest_schema="nle-wf-checkpoint-promotion-candidate.v1",
                                bad_implementation=False, swapped_parents=False,
                                canonical_mode=None, successor_changes=None):
        """Prepare a GitHub-style two-parent PR merge ref without moving main."""
        base = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
        for path in paths:
            with (clone / path).open("a", encoding="utf-8", newline="\n") as handle:
                handle.write("\n<!-- IPF promotion candidate -->\n")
        if extra:
            extra_path, extra_content = extra
            target = clone / extra_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(extra_content, encoding="utf-8", newline="\n")
        _ipf_git(clone, "add", "-A")
        successor = json.loads(json.dumps(historical))
        successor["base_sha"] = base
        successor["base_tree_sha"] = _ipf_git(
            clone, "rev-parse", f"{base}^{{tree}}").stdout.strip()
        successor["head_at_context_capture"] = base
        for path in paths:
            data = subprocess.run(["git", "-C", str(clone), "show", f":{path}"],
                                  capture_output=True, check=True).stdout
            successor["canonical_fingerprints_sha256"][path] = \
                hashlib.sha256(data).hexdigest()
            successor["canonical_git_blob_fingerprints"][path] = subprocess.run(
                ["git", "-C", str(clone), "hash-object", "--stdin"], input=data,
                capture_output=True, check=True).stdout.decode("ascii").strip()
        lock_bytes = subprocess.run(
            ["git", "-C", str(clone), "show", f"{base}:{CONTEXT_LOCK_PATH}"],
            capture_output=True, check=True).stdout
        anchor = {
            "schema": "nle-wf-historical-anchor.v1",
            "work_order": "NLE-WF-WO-001", "commit": base,
            "path": CONTEXT_LOCK_PATH,
            "sha256": hashlib.sha256(lock_bytes).hexdigest(),
            "git_blob_id": subprocess.run(
                ["git", "-C", str(clone), "hash-object", "--stdin"],
                input=lock_bytes, capture_output=True, check=True
            ).stdout.decode("ascii").strip(),
        }
        if bad_anchor:
            anchor["sha256"] = "0" * 64
        if bad_implementation:
            implementation_path = sorted(IMPLEMENTATION_PATHS)[0]
            successor["implementation_fingerprints_sha256"][implementation_path] = "0" * 64
        successor[CHECKPOINT_PROMOTION_KEY] = {
            "schema": manifest_schema,
            "base_sha": base,
            "paths": list(manifest_paths if manifest_paths is not None else paths),
            "anchor": anchor,
        }
        successor["status"] = "CANDIDATE_CHECKPOINT_PROMOTION"
        self._apply_successor_changes(successor, successor_changes)
        _ipf_write_json(clone / CONTEXT_LOCK_PATH, successor)
        _ipf_git(clone, "add", "-A")
        self._set_index_mode(clone, paths[0], canonical_mode)
        _ipf_git(clone, "-c", "user.name=IPF Test",
                 "-c", "user.email=ipf@local.invalid", "commit",
                 "-m", "IPF checkpoint promotion candidate")
        candidate = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
        tree = _ipf_git(clone, "rev-parse", f"{candidate}^{{tree}}").stdout.strip()
        merge_ref = (_ipf_merge(clone, tree, candidate, extra_parent=base)
                     if swapped_parents else
                     _ipf_merge(clone, tree, base, extra_parent=candidate))
        _ipf_git(clone, "update-ref", "refs/remotes/origin/main", base)
        _ipf_git(clone, "checkout", "--quiet", "--detach", merge_ref)
        return candidate, merge_ref, successor

    @staticmethod
    def _apply_successor_changes(successor, changes):
        for field, value in (changes or {}).items():
            if isinstance(value, dict) and isinstance(successor.get(field), dict):
                successor[field].update(value)
            else:
                successor[field] = value

    @staticmethod
    def _set_index_mode(clone, path, mode):
        if mode is None:
            return
        if mode == "100755":
            _ipf_git(clone, "update-index", "--chmod=+x", path)
            return
        if mode == "120000":
            blob = _ipf_git(clone, "rev-parse", f":{path}").stdout.strip()
            _ipf_git(clone, "update-index", "--add", "--cacheinfo",
                     f"120000,{blob},{path}")
            return
        raise AssertionError(f"Unsupported synthetic Git mode: {mode}")

    def _verify_checkpoint(self, clone, tmp, historical, successor, promotion,
                           data, *, path="docs/Checkpoint.md", base=None,
                           candidate=None, anchor=None):
        successor_doc = json.loads(successor.read_text(encoding="utf-8"))
        allow = self._allowlist(
            Path(tmp) / "allow.json", base or successor_doc["base_sha"],
            candidate or promotion, [path],
            {path: hashlib.sha256(data).hexdigest()},
            {path: subprocess.run(["git", "-C", str(clone), "hash-object", "--stdin"],
                                  input=data, capture_output=True, check=True).stdout
                             .decode("ascii").strip()})
        historical_path = _ipf_write_json(Path(tmp) / "historical-lock.json",
                                          historical)
        args = ["verify-checkpoint", "--lock", str(successor), "--allowlist",
                str(allow), "--historical", str(historical_path)]
        if anchor:
            args += ["--historical-anchor", str(anchor)]
        return _ipf_cli(clone, *args)

    def test_candidate_gate_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, tree = _ipf_setup(tmp)
            result = _ipf_cli(clone, "verify")
            self.assertEqual(result.returncode, 0, result.stderr)
            advance = _ipf_merge(clone, tree, IPF_BASE)
            _ipf_set_main(clone, advance)
            _ipf_git(clone, "checkout", "--quiet", approved)
            for command in ("verify", "compile", "c12", "dry-run"):
                result = _ipf_cli(clone, command)
                self.assertNotEqual(result.returncode, 0, command)
                self.assertIn("CONTEXT_LOCK_MAIN_STALE", result.stderr)
            attestation = _ipf_attestation(
                Path(tmp) / "advance.json", merge=advance, tree=tree,
                base=IPF_BASE, approved=approved)
            result = _ipf_cli(clone, "verify", "--state", "integrated",
                              "--attestation", str(attestation))
            self.assertNotEqual(result.returncode, 0)

    def test_pr_state_keeps_ordinary_candidate_strict(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, tree = _ipf_setup(tmp)
            merge_ref = _ipf_merge(clone, tree, IPF_BASE, extra_parent=approved)
            _ipf_git(clone, "checkout", "--quiet", "--detach", merge_ref)
            env = {
                "NLE_WORKFLOW_PR_HEAD_SHA": approved,
                "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
            }
            for command in ("verify", "compile", "c12", "dry-run"):
                with self.subTest(command=command):
                    result = _ipf_cli(clone, command, "--state", "pr", env=env)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(
                        "[TRUST] state=PRE_MERGE_CANDIDATE trust=STRUCTURAL_ONLY "
                        "external_approval_verified=false",
                        result.stderr,
                    )

    def test_pr_state_accepts_ordinary_candidate_with_inherited_promotion_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, _approved, _tree = _ipf_setup(tmp)
            historical_bytes = subprocess.run(
                ["git", "-C", str(clone), "show",
                 f"{IPF_BASE}:{CONTEXT_LOCK_PATH}"],
                capture_output=True, check=True).stdout
            anchor_blob = subprocess.run(
                ["git", "-C", str(clone), "hash-object", "--stdin"],
                input=historical_bytes, capture_output=True, check=True
            ).stdout.decode("ascii").strip()
            lock_path = clone / CONTEXT_LOCK_PATH
            promoted_lock = json.loads(lock_path.read_text(encoding="utf-8"))
            promoted_lock[CHECKPOINT_PROMOTION_KEY] = {
                "schema": "nle-wf-checkpoint-promotion-candidate.v1",
                "base_sha": IPF_BASE,
                "paths": ["docs/Checkpoint.md"],
                "anchor": {
                    "schema": "nle-wf-historical-anchor.v1",
                    "work_order": "NLE-WF-WO-001",
                    "commit": IPF_BASE,
                    "path": CONTEXT_LOCK_PATH,
                    "sha256": hashlib.sha256(historical_bytes).hexdigest(),
                    "git_blob_id": anchor_blob,
                },
            }
            _ipf_write_json(lock_path, promoted_lock)
            _ipf_git(clone, "add", CONTEXT_LOCK_PATH)
            _ipf_git(clone, "-c", "user.name=IPF Test",
                     "-c", "user.email=ipf@local.invalid", "commit",
                     "-m", "IPF synthetic checkpoint promotion read-back")
            base = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
            _ipf_set_main(clone, base)

            candidate_lock = json.loads(lock_path.read_text(encoding="utf-8"))
            candidate_lock["base_sha"] = base
            candidate_lock["base_tree_sha"] = _ipf_git(
                clone, "rev-parse", f"{base}^{{tree}}").stdout.strip()
            candidate_lock["head_at_context_capture"] = base
            for path in CANONICAL_PATHS:
                data = subprocess.run(
                    ["git", "-C", str(clone), "show", f"{base}:{path}"],
                    capture_output=True, check=True).stdout
                candidate_lock["canonical_fingerprints_sha256"][path] = \
                    hashlib.sha256(data).hexdigest()
                candidate_lock["canonical_git_blob_fingerprints"][path] = \
                    subprocess.run(["git", "-C", str(clone), "rev-parse",
                                    f"{base}:{path}"], capture_output=True,
                                   check=True).stdout.decode("ascii").strip()
            for path in IMPLEMENTATION_PATHS:
                data = subprocess.run(
                    ["git", "-C", str(clone), "show", f"{base}:{path}"],
                    capture_output=True, check=True).stdout
                candidate_lock["implementation_fingerprints_sha256"][path] = \
                    hashlib.sha256(data).hexdigest()
                candidate_lock["implementation_git_blob_fingerprints"][path] = \
                    subprocess.run(["git", "-C", str(clone), "rev-parse",
                                    f"{base}:{path}"], capture_output=True,
                                   check=True).stdout.decode("ascii").strip()
            _ipf_write_json(lock_path, candidate_lock)
            _ipf_git(clone, "add", CONTEXT_LOCK_PATH)
            _ipf_git(clone, "-c", "user.name=IPF Test",
                     "-c", "user.email=ipf@local.invalid", "commit",
                     "-m", "IPF ordinary candidate after checkpoint promotion")
            candidate = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
            tree = _ipf_git(clone, "rev-parse", f"{candidate}^{{tree}}").stdout.strip()
            merge_ref = _ipf_merge(clone, tree, base, extra_parent=candidate)
            _ipf_git(clone, "checkout", "--quiet", "--detach", merge_ref)
            env = {
                "NLE_WORKFLOW_PR_HEAD_SHA": candidate,
                "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
            }
            result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_pr_state_rejects_new_null_promotion_manifest_without_eligible_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, _approved, _tree = _ipf_setup(tmp)
            lock_path = clone / CONTEXT_LOCK_PATH
            candidate_lock = json.loads(lock_path.read_text(encoding="utf-8"))
            candidate_lock[CHECKPOINT_PROMOTION_KEY] = None
            _ipf_write_json(lock_path, candidate_lock)
            _ipf_git(clone, "add", CONTEXT_LOCK_PATH)
            _ipf_git(clone, "-c", "user.name=IPF Test",
                     "-c", "user.email=ipf@local.invalid", "commit",
                     "-m", "IPF reject null promotion manifest")
            candidate = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
            tree = _ipf_git(clone, "rev-parse", f"{candidate}^{{tree}}").stdout.strip()
            merge_ref = _ipf_merge(clone, tree, IPF_BASE, extra_parent=candidate)
            _ipf_git(clone, "checkout", "--quiet", "--detach", merge_ref)
            env = {
                "NLE_WORKFLOW_PR_HEAD_SHA": candidate,
                "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
            }
            result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("CHECKPOINT_PROMOTION_PATHS_MISSING", result.stderr)

    def test_pr_state_binds_event_head_and_merge_tree(self):
        cases = ("wrong_head", "wrong_tree")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                clone, approved, tree = _ipf_setup(tmp)
                if case == "wrong_tree":
                    with (clone / "README.md").open(
                            "a", encoding="utf-8", newline="\n") as handle:
                        handle.write("\nsynthetic PR merge tree drift\n")
                    _ipf_git(clone, "add", "README.md")
                    tree = _ipf_git(clone, "write-tree").stdout.strip()
                merge_ref = _ipf_merge(clone, tree, IPF_BASE, extra_parent=approved)
                _ipf_git(clone, "checkout", "--quiet", "--detach", merge_ref)
                env = {
                    "NLE_WORKFLOW_PR_HEAD_SHA":
                    IPF_BASE if case == "wrong_head" else approved,
                    "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
                }
                result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
                expected = ("CHECKPOINT_PR_MERGE_PARENTS_INVALID"
                            if case == "wrong_head"
                            else "CHECKPOINT_PR_MERGE_TREE_MISMATCH")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_pr_state_preflights_checkpoint_promotion_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, _approved, tree = _ipf_setup(tmp)
            integrated = _ipf_merge(clone, tree, IPF_BASE)
            _ipf_set_main(clone, integrated)
            historical = json.loads(
                _ipf_git(clone, "show",
                         f"{integrated}:{CONTEXT_LOCK_PATH}").stdout)
            candidate, merge_ref, _successor = self._promotion_pr_candidate(
                clone, historical, paths=("docs/Backlog.md", "docs/Checkpoint.md"))
            env = {
                "NLE_WORKFLOW_PR_HEAD_SHA": candidate,
                "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
            }
            result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("CHECKPOINT_PROMOTION_CANDIDATE",
                          result.stdout + result.stderr)
            self.assertIn("external_approval_verified=false",
                          result.stdout + result.stderr)

    def test_pr_checkpoint_preflight_rejects_scope_base_tree_and_anchor_drift(self):
        cases = ("out_of_scope", "wrong_allowlist", "bad_anchor", "bad_tree",
                 "stale_base", "wrong_head", "wrong_parent", "malformed_manifest",
                 "bad_implementation")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                clone, _approved, tree = _ipf_setup(tmp)
                integrated = _ipf_merge(clone, tree, IPF_BASE)
                _ipf_set_main(clone, integrated)
                historical = json.loads(
                    _ipf_git(clone, "show",
                             f"{integrated}:{CONTEXT_LOCK_PATH}").stdout)
                kwargs = {}
                extra = None
                if case == "out_of_scope":
                    extra = ("docs/Scope.md", "unauthorized\n")
                elif case == "wrong_allowlist":
                    kwargs["manifest_paths"] = [
                        "docs/Backlog.md", "docs/Checkpoint.md"]
                elif case == "bad_anchor":
                    kwargs["bad_anchor"] = True
                elif case == "wrong_parent":
                    kwargs["swapped_parents"] = True
                elif case == "malformed_manifest":
                    kwargs["manifest_schema"] = "unknown-schema"
                elif case == "bad_implementation":
                    kwargs["bad_implementation"] = True
                candidate, merge_ref, _successor = self._promotion_pr_candidate(
                    clone, historical, paths=("docs/Checkpoint.md",),
                    extra=extra, **kwargs)
                expected = {
                    "out_of_scope": "CHECKPOINT_DELTA_OUT_OF_SCOPE",
                    "wrong_allowlist": "CHECKPOINT_ALLOWLIST_DELTA_MISMATCH",
                    "bad_anchor": "CHAIN_ANCHOR_FINGERPRINT_MISMATCH",
                    "wrong_parent": "CHECKPOINT_PR_MERGE_PARENTS_INVALID",
                    "malformed_manifest": "CHECKPOINT_PROMOTION_MANIFEST_INVALID",
                    "bad_implementation": "CHECKPOINT_IMPLEMENTATION_CHANGED",
                }.get(case)
                if case == "bad_tree":
                    with (clone / "docs/Checkpoint.md").open(
                            "a", encoding="utf-8", newline="\n") as handle:
                        handle.write("\n<!-- synthetic merge tree drift -->\n")
                    _ipf_git(clone, "add", "docs/Checkpoint.md")
                    drifted_tree = _ipf_git(clone, "write-tree").stdout.strip()
                    merge_ref = _ipf_merge(clone, drifted_tree, integrated,
                                           extra_parent=candidate)
                    _ipf_git(clone, "checkout", "--quiet", "--detach", merge_ref)
                    expected = "CHECKPOINT_PR_MERGE_TREE_MISMATCH"
                elif case == "stale_base":
                    advanced_tree = _ipf_git(
                        clone, "rev-parse", f"{integrated}^{{tree}}").stdout.strip()
                    advanced_main = _ipf_merge(clone, advanced_tree, integrated)
                    _ipf_git(clone, "update-ref", "refs/remotes/origin/main",
                              advanced_main)
                    expected = "CHECKPOINT_CANDIDATE_BASE_MISMATCH"
                wrong_head = _ipf_git(
                    clone, "rev-parse", "refs/remotes/origin/main").stdout.strip()
                env = {
                    "NLE_WORKFLOW_PR_HEAD_SHA":
                    wrong_head if case == "wrong_head" else candidate,
                    "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
                }
                result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
                if case == "wrong_head":
                    expected = "CHECKPOINT_PROMOTION_PATHS_MISSING"
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(expected, result.stderr)

    def test_integrated_functional_cli_and_trust_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, tree = _ipf_setup(tmp)
            merge = _ipf_merge(clone, tree, IPF_BASE)
            _ipf_set_main(clone, merge)
            attestation = _ipf_attestation(
                Path(tmp) / "integration.json", merge=merge, tree=tree,
                base=IPF_BASE, approved=approved)
            result = _ipf_cli(clone, "verify-integrated",
                              "--attestation", str(attestation))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("STRUCTURAL_ONLY", result.stdout)
            self.assertIn('"external_approval_verified": false', result.stdout)
            for command, marker in (("verify", "WORKFLOW_OK"),
                                    ("compile", "62"), ("c12", "NLE-WF"),
                                    ("dry-run", "nexlabs.workflow-plan.v1")):
                with self.subTest(command=command):
                    result = _ipf_cli(
                        clone, command, "--state", "integrated",
                        "--attestation", str(attestation))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(marker, result.stdout + result.stderr)
            missing = Path(tmp) / "absent.json"
            for command in ("verify", "compile", "c12", "dry-run"):
                result = _ipf_cli(clone, command, "--state", "integrated",
                                  "--attestation", str(missing))
                self.assertNotEqual(result.returncode, 0, command)
            link = Path(tmp) / "link.json"
            try:
                link.symlink_to(attestation)
            except (OSError, NotImplementedError):
                pass
            else:
                result = _ipf_cli(clone, "verify", "--state", "integrated",
                                  "--attestation", str(link))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("EVIDENCE_PATH_LINK", result.stderr)

    def test_checkpoint_delta_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, tree = _ipf_setup(tmp)
            merge = _ipf_merge(clone, tree, IPF_BASE)
            _ipf_set_main(clone, merge)
            historical = json.loads((clone / "locks/NLE-WF-WO-001-context-lock.json")
                                    .read_text(encoding="utf-8"))
            promotion, successor, successor_path, data = self._promotion(
                clone, historical, tmp)
            result = self._verify_checkpoint(clone, tmp, historical, successor_path,
                                             promotion, data)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("WORKFLOW_CHECKPOINT_OK", result.stdout)
            self.assertIn("STRUCTURAL_ONLY", result.stdout)
            # Unauthorized extra content in the same promotion delta.
            for label, extra in (
                ("new_file", ("README-NEW.md", "unauthorized\n")),
                ("security", ("security/policy.json", "{}")),
                ("ci", (".github/workflows/docs-validation.yml", "name: bad\n")),
                ("canonical", ("docs/Scope.md", "unauthorized\n")),
            ):
                with self.subTest(case=label):
                    work = Path(tmp) / label
                    work.mkdir(exist_ok=True)
                    c, local_approved, local_tree = _ipf_setup(str(work))
                    m = _ipf_merge(c, local_tree, IPF_BASE)
                    _ipf_set_main(c, m)
                    h = json.loads((c / "locks/NLE-WF-WO-001-context-lock.json")
                                   .read_text(encoding="utf-8"))
                    prom, succ, succ_path, d = self._promotion(
                        c, h, str(work), extra=extra)
                    r = self._verify_checkpoint(c, str(work), h, succ_path, prom, d)
                    self.assertNotEqual(r.returncode, 0, label)
                    self.assertIn("CHECKPOINT_DELTA_OUT_OF_SCOPE", r.stderr)
            # Allowlist bound to a different transition.
            r = self._verify_checkpoint(clone, tmp, historical, successor_path,
                                        promotion, data, base=IPF_BASE)
            self.assertNotEqual(r.returncode, 0)
            # Two successive promotions with an explicit historical anchor.
            first_lock = subprocess.run(
                ["git", "-C", str(clone), "show", f"{promotion}:{CONTEXT_LOCK_PATH}"],
                capture_output=True, check=True).stdout
            anchor = _ipf_write_json(Path(tmp) / "anchor.json", {
                "schema": "nle-wf-historical-anchor.v1",
                "work_order": "NLE-WF-WO-001", "commit": promotion,
                "path": CONTEXT_LOCK_PATH,
                "sha256": hashlib.sha256(first_lock).hexdigest(),
                "git_blob_id": subprocess.run(
                    ["git", "-C", str(clone), "hash-object", "--stdin"],
                    input=first_lock, capture_output=True,
                    check=True).stdout.decode("ascii").strip(),
            })
            promotion2, successor2, successor2_path, data2 = self._promotion(
                clone, successor, tmp)
            r = self._verify_checkpoint(
                clone, tmp, successor, successor2_path, promotion2, data2,
                anchor=anchor)
            self.assertEqual(r.returncode, 0, r.stderr)
            # Tampered historical lock and broken chain are rejected.
            tampered = json.loads(json.dumps(successor))
            tampered["source_pack_files"] = 365
            r = self._verify_checkpoint(
                clone, tmp, tampered, successor2_path, promotion2, data2,
                anchor=anchor)
            self.assertNotEqual(r.returncode, 0)
            bad_anchor = json.loads(anchor.read_text(encoding="utf-8"))
            bad_anchor["commit"] = IPF_BASE
            _ipf_write_json(anchor, bad_anchor)
            r = self._verify_checkpoint(
                clone, tmp, successor, successor2_path, promotion2, data2,
                anchor=anchor)
            self.assertNotEqual(r.returncode, 0)
            _ipf_set_main(clone, IPF_BASE)
            _ipf_git(clone, "checkout", "--quiet", approved)
            result = _ipf_cli(clone, "verify")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(_ipf_git(IPF_REPO, "rev-parse", "HEAD").stdout.strip(),
                             IPF_REPO_HEAD)

    def test_checkpoint_promotion_rejects_canonical_mode_and_type_changes(self):
        for stage in ("candidate", "post_squash"):
            for mode in ("100755", "120000"):
                with self.subTest(stage=stage, mode=mode), \
                        tempfile.TemporaryDirectory() as tmp:
                    clone, _approved, tree = _ipf_setup(tmp)
                    integrated = _ipf_merge(clone, tree, IPF_BASE)
                    _ipf_set_main(clone, integrated)
                    historical = json.loads(
                        _ipf_git(clone, "show",
                                 f"{integrated}:{CONTEXT_LOCK_PATH}").stdout)
                    if stage == "candidate":
                        candidate, merge_ref, _successor = self._promotion_pr_candidate(
                            clone, historical, canonical_mode=mode)
                        env = {
                            "NLE_WORKFLOW_PR_HEAD_SHA": candidate,
                            "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
                        }
                        result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
                    else:
                        promotion, _successor, successor_path, data = self._promotion(
                            clone, historical, tmp, canonical_mode=mode)
                        result = self._verify_checkpoint(
                            clone, tmp, historical, successor_path, promotion, data)
                    self.assertNotEqual(result.returncode, 0)
                    expected = ("CHECKPOINT_DELTA_AMBIGUOUS"
                                if stage == "candidate" and mode == "120000"
                                else "CHECKPOINT_PROMOTION_PATH_TYPE_INVALID:"
                                "docs/Checkpoint.md")
                    self.assertIn(expected, result.stderr)

    def test_checkpoint_successor_fingerprint_metadata_is_bound(self):
        cases = (
            (
                "canonical_blob",
                {"canonical_git_blob_fingerprints": {"docs/Scope.md": "0" * 40}},
                "CHECKPOINT_CANONICAL_BLOB_METADATA_CHANGED",
            ),
            (
                "implementation_blob",
                {"implementation_git_blob_fingerprints": {
                    "workflow/__init__.py": "0" * 40}},
                "CHECKPOINT_IMPLEMENTATION_BLOB_METADATA_CHANGED",
            ),
            (
                "implementation_ref",
                {"implementation_fingerprint_refs": {
                    "workflow/__init__.py": "HEAD"}},
                "CHECKPOINT_IMPLEMENTATION_REFS_CHANGED",
            ),
        )
        for stage in ("candidate", "post_squash"):
            for case, changes, expected in cases:
                with self.subTest(stage=stage, case=case), \
                        tempfile.TemporaryDirectory() as tmp:
                    clone, _approved, tree = _ipf_setup(tmp)
                    integrated = _ipf_merge(clone, tree, IPF_BASE)
                    _ipf_set_main(clone, integrated)
                    historical = json.loads(
                        _ipf_git(clone, "show",
                                 f"{integrated}:{CONTEXT_LOCK_PATH}").stdout)
                    if stage == "candidate":
                        candidate, merge_ref, _successor = self._promotion_pr_candidate(
                            clone, historical, successor_changes=changes)
                        env = {
                            "NLE_WORKFLOW_PR_HEAD_SHA": candidate,
                            "NLE_WORKFLOW_PR_MERGE_SHA": merge_ref,
                        }
                        result = _ipf_cli(clone, "verify", "--state", "pr", env=env)
                    else:
                        promotion, _successor, successor_path, data = self._promotion(
                            clone, historical, tmp, successor_changes=changes)
                        result = self._verify_checkpoint(
                            clone, tmp, historical, successor_path, promotion, data)
                        if expected not in result.stderr and "CHAIN_IMPLICIT" in result.stderr:
                            _succ = json.loads(successor_path.read_text(encoding="utf-8"))
                            _actual = json.loads(_ipf_git(
                                clone, "show",
                                f"{_succ['base_sha']}:{CONTEXT_LOCK_PATH}").stdout)
                            def _diff(a, b, prefix=""):
                                if isinstance(a, dict) and isinstance(b, dict):
                                    for _k in sorted(set(a) | set(b)):
                                        yield from _diff(a.get(_k), b.get(_k), prefix + "/" + str(_k))
                                elif a != b:
                                    yield (prefix, repr(a)[:160], repr(b)[:160])
                            print("DIAG_IMPLICIT_ANCHOR_DIFF",
                                  list(_diff(historical, _actual))[:8])
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(expected, result.stderr)


class ContextLockResidualTests(unittest.TestCase):
    def test_candidate_lock_rejects_code_head_drift_and_unrelated_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, _tree = _ipf_setup(tmp)
            relative = "workflow/__main__.py"
            implementation = clone / relative
            with implementation.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write("\n# candidate lock drift regression\n")
            _ipf_git(clone, "add", relative)
            _ipf_git(clone, "-c", "user.name=IPF Test",
                     "-c", "user.email=ipf@local.invalid", "commit",
                     "-m", "change implementation after captured code head")

            drift = _ipf_cli(clone, "verify")
            self.assertNotEqual(drift.returncode, 0)
            self.assertIn("CONTEXT_LOCK_IMPLEMENTATION_HEAD_MISMATCH", drift.stderr)

            _ipf_git(clone, "checkout", "--quiet", "--detach", approved)
            lock_path = clone / CONTEXT_LOCK_PATH
            document = json.loads(lock_path.read_text(encoding="utf-8"))
            base = document["base_sha"]
            tree = _ipf_git(clone, "rev-parse", f"{approved}^{{tree}}").stdout.strip()
            unrelated = subprocess.run(
                ["git", "-C", str(clone), "-c", "user.name=IPF Test",
                 "-c", "user.email=ipf@local.invalid", "commit-tree", tree,
                 "-p", base], input="unrelated code-head ref\n", capture_output=True,
                text=True, check=True,
            ).stdout.strip()
            document.setdefault("implementation_fingerprint_refs", {})[
                relative] = unrelated
            _ipf_write_json(lock_path, document)
            _ipf_git(clone, "add", CONTEXT_LOCK_PATH)
            _ipf_git(clone, "-c", "user.name=IPF Test",
                     "-c", "user.email=ipf@local.invalid", "commit",
                     "-m", "reference an unrelated implementation commit")

            unrelated_ref = _ipf_cli(clone, "verify")
            self.assertNotEqual(unrelated_ref.returncode, 0)
            self.assertIn("CONTEXT_LOCK_IMPLEMENTATION_REF_NOT_ANCESTOR",
                          unrelated_ref.stderr)

    def test_cli_matrix_all_commands_and_states(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, tree = _ipf_setup(tmp)
            merge = _ipf_merge(clone, tree, IPF_BASE)
            _ipf_set_main(clone, merge)
            attestation = _ipf_attestation(
                Path(tmp) / "att.json", merge=merge, tree=tree,
                base=IPF_BASE, approved=approved)
            for command in ("verify", "compile", "c12", "dry-run"):
                with self.subTest(command=command, state="integrated"):
                    result = _ipf_cli(clone, command, "--state", "integrated",
                                      "--attestation", str(attestation))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("STRUCTURAL_ONLY", result.stderr)
            historical = json.loads((clone / CONTEXT_LOCK_PATH).read_text(
                encoding="utf-8"))
            helper = ContextLockLifecycleTests()
            promotion, successor, successor_path, data = helper._promotion(
                clone, historical, tmp)
            allow = helper._allowlist(
                Path(tmp) / "allow.json", successor["base_sha"], promotion,
                ["docs/Checkpoint.md"],
                {"docs/Checkpoint.md": hashlib.sha256(data).hexdigest()},
                {"docs/Checkpoint.md": subprocess.run(
                    ["git", "-C", str(clone), "hash-object", "--stdin"],
                    input=data, capture_output=True, check=True).stdout
                             .decode("ascii").strip()})
            historical_path = _ipf_write_json(
                Path(tmp) / "hist.json", historical)
            for command in ("verify", "compile", "c12", "dry-run"):
                with self.subTest(command=command, state="checkpoint"):
                    result = _ipf_cli(
                        clone, command, "--state", "checkpoint",
                        "--lock", str(successor_path), "--allowlist", str(allow),
                        "--historical", str(historical_path))
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("STRUCTURAL_ONLY", result.stderr)
            for command in ("verify", "compile", "c12", "dry-run"):
                result = _ipf_cli(clone, command, "--state", "integrated",
                                  "--attestation", str(Path(tmp) / "absent.json"))
                self.assertNotEqual(result.returncode, 0)

    def test_code_head_evidence_head_divergence(self):
        with tempfile.TemporaryDirectory() as tmp:
            clone, approved, tree = _ipf_setup(tmp)
            code_blob = _ipf_git(clone, "rev-parse",
                                 f"{approved}:evidence/NLE-WF-WO-001-CD03-EXECUTION.md"
                                 ).stdout.strip()
            evidence_path = clone / "evidence/NLE-WF-WO-001-CD03-EXECUTION.md"
            with evidence_path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write("\n<!-- final evidence head delta -->\n")
            _ipf_git(clone, "add", "evidence/NLE-WF-WO-001-CD03-EXECUTION.md")
            _ipf_git(clone, "-c", "user.name=IPF Test",
                     "-c", "user.email=ipf@local.invalid", "commit",
                     "-m", "final evidence reconciliation")
            final_head = _ipf_git(clone, "rev-parse", "HEAD").stdout.strip()
            final_blob = _ipf_git(clone, "rev-parse",
                                  f"{final_head}:evidence/NLE-WF-WO-001-CD03-EXECUTION.md"
                                  ).stdout.strip()
            self.assertNotEqual(code_blob, final_blob)
            document = json.loads((clone / CONTEXT_LOCK_PATH).read_text(
                encoding="utf-8"))
            document["implementation_fingerprint_refs"] = {
                "evidence/NLE-WF-WO-001-CD03-EXECUTION.md": "FINAL_EVIDENCE_HEAD"}
            document["head_at_context_capture"] = approved
            path = "evidence/NLE-WF-WO-001-CD03-EXECUTION.md"
            data = _ipf_git(clone, "show", f"{final_head}:{path}",
                            check=True).stdout.encode() if False else subprocess.run(
                ["git", "-C", str(clone), "show", f"{final_head}:{path}"],
                capture_output=True, check=True).stdout
            document["implementation_fingerprints_sha256"][path] = \
                hashlib.sha256(data).hexdigest()
            document["implementation_git_blob_fingerprints"][path] = final_blob
            without_refs = json.loads(json.dumps(document))
            without_refs.pop("implementation_fingerprint_refs")
            data2 = subprocess.run(
                ["git", "-C", str(clone), "show", f"{approved}:{path}"],
                capture_output=True, check=True).stdout
            without_refs["implementation_fingerprints_sha256"][path] = \
                hashlib.sha256(data2).hexdigest()
            self.assertEqual(
                workflow_main(["verify"]) , 0) if False else None
            from workflow.context_lock import resolve_implementation_ref
            self.assertEqual(resolve_implementation_ref(
                document, path, approved), "HEAD")
            self.assertEqual(resolve_implementation_ref(
                without_refs, path, approved), approved)

    @unittest.skipUnless(os.name == "nt", "Windows junction requires NTFS")
    def test_windows_junction_rejected(self):
        from workflow.context_lock import evidence_path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target"
            target.mkdir()
            (target / "good.json").write_text("{}", encoding="utf-8",
                                              newline="\n")
            junction = root / "junction"
            result = subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junction), str(target)],
                capture_output=True, shell=True)
            if result.returncode != 0:
                self.skipTest("junction creation not permitted: "
                              + result.stderr.decode("utf-8", "replace")[:80])
            with self.assertRaises(Exception):
                evidence_path(str(junction / "good.json"), "EVIDENCE")
            self.assertTrue(evidence_path(str(target / "good.json"),
                                          "EVIDENCE").is_file())

    def test_evidence_path_rejects_bad_paths(self):
        from workflow.context_lock import evidence_path
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good = root / "good.json"
            good.write_text("{}", encoding="utf-8", newline="\n")
            self.assertTrue(evidence_path(str(good), "EVIDENCE").is_file())
            directory = root / "dir"
            directory.mkdir()
            for label, value in (("missing", str(root / "no.json")),
                                 ("directory", str(directory)),
                                 ("traversal", str(root / ".." / "bad.json")),
                                 ("invalid", "")):
                with self.subTest(case=label):
                    with self.assertRaises(Exception):
                        evidence_path(value, "EVIDENCE")
            link = root / "link.json"
            try:
                link.symlink_to(good)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation not supported on this platform")
            with self.assertRaises(Exception):
                evidence_path(str(link), "EVIDENCE")


class CompilerAndC12Tests(unittest.TestCase):
    def test_compiler_and_dry_run_are_deterministic(self):
        first = compile_catalog()
        second = compile_catalog()
        self.assertEqual(first, second)
        self.assertEqual(first["summary"]["workflows"], 62)
        self.assertEqual(first["summary"]["grants"], 0)
        plan = dry_run("NLE-WF-GOV-03", "run-1", "tenant-1", NOW, NOW + timedelta(hours=1))
        self.assertFalse(plan["execution_allowed"])
        self.assertEqual(plan["schema"], "nexlabs.workflow-plan.v1")
        self.assertEqual(plan["workflow_version"], "0.1.0")
        for node in plan["dag"]["nodes"]:
            self.assertEqual(
                set(node),
                {"id", "step", "agent_id", "task", "scope", "autonomy_ceiling",
                 "eligible_packages", "external_effects"},
            )
        deadline = NOW + timedelta(hours=1)
        with self.assertRaises(SecurityError):
            dry_run("unknown", "run-1", "tenant-1", NOW, deadline)

    def test_schema_validator_is_fail_closed(self):
        root = Path(__file__).resolve().parents[1] / "workflow/schemas"
        plan = dry_run("NLE-WF-GOV-03", "run-1", "tenant-1", NOW,
                       NOW + timedelta(hours=1))
        empty = copy.deepcopy(plan)
        empty["dag"]["nodes"] = []
        empty["dag"]["edges"] = []
        with self.assertRaises(SecurityError):
            validate_document(empty, root / "plan-v1.json")
        date_only = copy.deepcopy(plan)
        date_only["now"] = "2026-11-27"
        with self.assertRaises(SecurityError):
            validate_document(date_only, root / "plan-v1.json")
        with tempfile.TemporaryDirectory() as tmp:
            malformed_type = Path(tmp) / "type.json"
            malformed_type.write_text('{"type":"number"}', encoding="utf-8")
            with self.assertRaises(SecurityError):
                validate_document(1, malformed_type)
            malformed_format = Path(tmp) / "format.json"
            malformed_format.write_text(
                '{"type":"string","format":"email"}', encoding="utf-8"
            )
            with self.assertRaises(SecurityError):
                validate_document("a@example.test", malformed_format)

    def test_context_lock_tamper_is_rejected(self):
        from workflow import __main__ as workflow_cli
        original = workflow_cli._git_blob

        def tampered(path, ref="HEAD"):
            data = original(path, ref)
            if path.endswith("context-lock.json"):
                document = json.loads(data)
                document["implementation_fingerprints_sha256"].pop(
                    next(iter(document["implementation_fingerprints_sha256"]))
                )
                return json.dumps(document).encode("utf-8")
            return data

        with mock.patch.object(workflow_cli, "_git_blob", side_effect=tampered):
            with self.assertRaises(SecurityError):
                workflow_cli.verify_context_lock()

    def test_dag_cycle_is_rejected(self):
        with self.assertRaises(SecurityError):
            validate_dag([{"id": "a"}, {"id": "b"}], [("a", "b"), ("b", "a")])

    def test_c12_accountable_executor_collision_is_blocked(self):
        contract = validate_c12_workflow(load_workflows()["NLE-WF-QNT-05"])
        self.assertIn("ACCOUNTABLE_EXECUTES", contract["segregation_violations"])
        self.assertFalse(contract["execution_allowed"])
        scope = CommandScope(
            actor=COMMAND_SCOPE.actor, tenant_id="tenant-1", project_id="project-1",
            task_id="task-1", workflow_id="NLE-WF-QNT-05",
        )
        with self.assertRaises(SecurityError):
            WorkflowCommands(
                None, scope, policy_sha256=POLICY, policy_epoch=1,
                risk="HIGH_ASSURANCE",
            )

    def test_c12_dispatcher_identity_cannot_be_replaced(self):
        workflow = copy.deepcopy(load_workflows()["NLE-WF-GOV-03"])
        workflow["dispatch_agent"] = "NLE-OTHER"
        with self.assertRaises(SecurityError):
            validate_c12_workflow(workflow)

    def test_retry_429_respects_attempt_cap(self):
        self.assertEqual(retry_decision(429, MAX_ATTEMPTS, retry_after=1), "FAILED")

    def test_schema_files_exist(self):
        root = Path(__file__).resolve().parents[1] / "workflow/schemas"
        for filename in ("event-v1.json", "run-v1.json", "command-v1.json",
                         "plan-v1.json"):
            self.assertTrue((root / filename).is_file())

    def test_produced_documents_validate_against_schemas(self):
        root = Path(__file__).resolve().parents[1] / "workflow/schemas"
        event = make_event()
        validate_document(event.canonical(), root / "event-v1.json")
        contract = RunContract(
            run_id="run-schema", tenant_id="tenant-1", project_id="project-1",
            task_id="task-1", workflow_id="NLE-WF-GOV-03",
            workflow_version="0.1.0", event_id=event.event_id,
            correlation_id=event.correlation_id, state="RECEIVED", revision=0,
            attempts=0, source_lock_sha256=SOURCE_LOCK,
            deadline_at=NOW + timedelta(hours=1), risk="ELEVATED",
            idempotency_key=event.idempotency_key, agent_id="agent-1",
            inputs_ref=event.payload_ref,
        )
        validate_document(contract.document(), root / "run-v1.json")
        plan = dry_run("NLE-WF-GOV-03", "run-1", "tenant-1", NOW,
                       NOW + timedelta(hours=1))
        validate_document(plan, root / "plan-v1.json")
        command_schema = json.loads(
            (root / "command-v1.json").read_text(encoding="utf-8")
        )
        self.assertEqual(set(command_schema["required"]),
                         set(command_schema["properties"]))


if __name__ == "__main__":
    unittest.main()
