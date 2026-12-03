"""Regression tests for NLE-WF-specific CI gate selection."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from scripts.workflow_ci_scope import git_changed_paths, main, requires_context_gate


class WorkflowCiScopeTests(unittest.TestCase):
    def test_runtime_source_and_checkpoint_paths_require_context_gate(self):
        for path in (
            "workflow/__main__.py",
            "sources/NexLabs_Workflows/workflows.json",
            "locks/source-lock.json",
            "locks/NLE-WF-WO-001-context-lock.json",
            "docs/Checkpoint.md",
            "security/authorization.py",
            "registry/core.py",
            "work-orders/NLE-WF-WO-001.md",
        ):
            with self.subTest(path=path):
                self.assertTrue(requires_context_gate([path]))

    def test_ci_tests_and_other_work_orders_do_not_use_historical_lock(self):
        for path in (
            ".github/workflows/docs-validation.yml",
            "tests/test_workflow_controls.py",
            "tests/test_workflow_adversarial.py",
            "scripts/workflow_ci_scope.py",
            "work-orders/NLE-WF-WO-001-CI-01.md",
            "locks/NLE-WF-WO-001-CI-01-context-lock.json",
            "scripts/windows/Backup-Paperclip.ps1",
            "work-orders/NLE-INFRA-WO-003-OPS-01.md",
        ):
            with self.subTest(path=path):
                self.assertFalse(requires_context_gate([path]))

    def test_empty_and_mixed_path_sets_are_deterministic(self):
        self.assertFalse(requires_context_gate([]))
        self.assertTrue(requires_context_gate([
            "scripts/windows/Backup-Paperclip.ps1", "workflow/ledger.py"
        ]))

    def test_cli_outputs_only_boolean_for_runner_output_assignment(self):
        output = StringIO()
        with patch("scripts.workflow_ci_scope.git_changed_paths",
                   return_value=["docs/Scope.md"]), redirect_stdout(output):
            self.assertEqual(main(["--base", "a" * 40, "--head", "b" * 40]), 0)
        self.assertEqual(output.getvalue(), "true\n")

    def test_git_diff_rejects_invalid_sha_and_git_failure(self):
        with self.assertRaisesRegex(ValueError, "WORKFLOW_SCOPE_SHA_INVALID"):
            git_changed_paths("not-a-sha", "a" * 40)

        failed = subprocess.CompletedProcess(args=["git"], returncode=128,
                                             stdout=b"", stderr=b"synthetic failure")
        with patch("scripts.workflow_ci_scope.subprocess.run", return_value=failed):
            with self.assertRaisesRegex(RuntimeError, "WORKFLOW_SCOPE_GIT_DIFF_FAILED"):
                git_changed_paths("a" * 40, "b" * 40, Path("."))

        invalid_encoding = subprocess.CompletedProcess(args=["git"], returncode=0,
                                                       stdout=b"bad-\xff-name\0",
                                                       stderr=b"")
        with patch("scripts.workflow_ci_scope.subprocess.run",
                   return_value=invalid_encoding):
            with self.assertRaisesRegex(
                    RuntimeError, "WORKFLOW_SCOPE_PATH_ENCODING_INVALID"):
                git_changed_paths("a" * 40, "b" * 40, Path("."))

    def test_git_diff_classifies_committed_path_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", str(repo), "init", "--quiet"],
                           check=True, capture_output=True)

            def commit(message):
                subprocess.run(["git", "-C", str(repo), "add", "--all"],
                               check=True, capture_output=True)
                subprocess.run([
                    "git", "-C", str(repo), "-c", "user.name=CI Scope Test",
                    "-c", "user.email=ci-scope@local.invalid", "commit",
                    "--quiet", "-m", message,
                ], check=True, capture_output=True)
                return subprocess.run(
                    ["git", "-C", str(repo), "rev-parse", "HEAD"],
                    check=True, capture_output=True,
                ).stdout.decode("ascii").strip()

            (repo / "README.md").write_text("base\n", encoding="utf-8")
            base = commit("synthetic base")

            unrelated = repo / "scripts" / "windows" / "Backup-Paperclip.ps1"
            unrelated.parent.mkdir(parents=True)
            unrelated.write_text("synthetic\n", encoding="utf-8")
            unrelated_head = commit("unrelated change")
            unrelated_paths = git_changed_paths(base, unrelated_head, repo)
            self.assertEqual(unrelated_paths, ["scripts/windows/Backup-Paperclip.ps1"])
            self.assertFalse(requires_context_gate(unrelated_paths))

            workflow = repo / "workflow" / "__main__.py"
            workflow.parent.mkdir(parents=True)
            workflow.write_text("synthetic workflow change\n", encoding="utf-8")
            workflow_head = commit("workflow change")
            workflow_paths = git_changed_paths(unrelated_head, workflow_head, repo)
            self.assertEqual(workflow_paths, ["workflow/__main__.py"])
            self.assertTrue(requires_context_gate(workflow_paths))


if __name__ == "__main__":
    unittest.main()
