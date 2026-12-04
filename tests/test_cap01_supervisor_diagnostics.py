import json
import subprocess
import unittest
from unittest.mock import patch

from scripts.infra.cap01.supervisor_runner import LocalDocker, SafeAbort


class DockerFailureDiagnosticsTests(unittest.TestCase):
    def assert_safe_failure(self, error, operation_id, category):
        args = ["docker", "--password", "private-sentinel"]
        with patch(
            "scripts.infra.cap01.supervisor_runner.subprocess.run",
            side_effect=error,
        ) as run:
            with self.assertRaises(SafeAbort) as raised:
                LocalDocker._capture(args, operation_id=operation_id)

        reason = str(raised.exception)
        self.assertEqual(reason, f"DOCKER_{operation_id}_{category}")
        self.assertNotIn("private-sentinel", reason)
        self.assertNotIn("secret-stdout", reason)
        self.assertNotIn("secret-stderr", reason)
        run.assert_called_once_with(
            args, check=True, capture_output=True, timeout=4
        )

    def test_timeout_has_fixed_operation_and_category(self):
        error = subprocess.TimeoutExpired(
            ["docker", "--password", "private-sentinel"], 4,
            output=b"secret-stdout", stderr=b"secret-stderr",
        )
        self.assert_safe_failure(error, "CONTEXT_INSPECT", "TIMEOUT")

    def test_nonzero_exit_does_not_leak_command_or_streams(self):
        error = subprocess.CalledProcessError(
            23, ["docker", "--password", "private-sentinel"],
            output=b"secret-stdout", stderr=b"secret-stderr",
        )
        self.assert_safe_failure(error, "CONTAINER_INSPECT", "NONZERO_EXIT")

    def test_os_error_does_not_leak_path(self):
        self.assert_safe_failure(
            FileNotFoundError("C:\\private\\docker.exe"),
            "CONTAINER_STOP", "OS_ERROR",
        )

    def test_output_decode_error_is_classified_without_bytes(self):
        args = ["docker", "context", "inspect"]
        with patch(
            "scripts.infra.cap01.supervisor_runner.subprocess.run",
            return_value=subprocess.CompletedProcess(args, 0, stdout=b"\xffsecret"),
        ) as run:
            with self.assertRaises(SafeAbort) as raised:
                LocalDocker._capture(args, operation_id="CONTEXT_INSPECT")

        self.assertEqual(str(raised.exception), "DOCKER_CONTEXT_INSPECT_OUTPUT_ENCODING_ERROR")
        self.assertNotIn("secret", str(raised.exception))
        run.assert_called_once_with(
            args, check=True, capture_output=True, timeout=4
        )

    def test_other_subprocess_error_uses_fixed_category(self):
        self.assert_safe_failure(
            subprocess.SubprocessError("private-sentinel secret-stdout secret-stderr"),
            "CONTAINER_INSPECT", "PROCESS_ERROR",
        )

    def test_invalid_operation_id_fails_before_subprocess(self):
        with patch("scripts.infra.cap01.supervisor_runner.subprocess.run") as run:
            for operation_id in ("PRIVATE_SENTINEL", "bad;secret", ["CONTEXT_INSPECT"]):
                with self.subTest(operation_id=type(operation_id).__name__):
                    with self.assertRaisesRegex(SafeAbort, "DOCKER_OPERATION_ID_INVALID"):
                        LocalDocker._capture(["docker"], operation_id=operation_id)
        run.assert_not_called()

    def test_successful_output_is_unchanged(self):
        args = ["docker", "context", "inspect"]
        with patch(
            "scripts.infra.cap01.supervisor_runner.subprocess.run",
            return_value=subprocess.CompletedProcess(
                args, 0, stdout=b" npipe://./pipe/docker_engine \n"
            ),
        ) as run:
            value = LocalDocker._capture(args, operation_id="CONTEXT_INSPECT")
        self.assertEqual(value, "npipe://./pipe/docker_engine")
        run.assert_called_once_with(
            args, check=True, capture_output=True, timeout=4
        )

    def test_context_inspection_uses_fixed_operation_id(self):
        docker = object.__new__(LocalDocker)
        docker.command = "docker"
        docker.context = "desktop-linux"
        with patch.object(
            LocalDocker, "_capture", return_value="npipe://./pipe/docker_engine"
        ) as capture:
            docker.confirm_local()
        self.assertEqual(capture.call_args.kwargs["operation_id"], "CONTEXT_INSPECT")

    def test_container_inspection_uses_fixed_operation_id(self):
        docker = object.__new__(LocalDocker)
        docker.prefix = ["docker", "--host", "npipe://./pipe/docker_engine"]
        cid = "a" * 64
        with patch.object(
            LocalDocker, "_capture", return_value=json.dumps({"Id": cid})
        ) as capture:
            docker.candidate(cid)
        self.assertEqual(capture.call_args.kwargs["operation_id"], "CONTAINER_INSPECT")

    def test_candidate_stop_keeps_timeout_and_fixed_operation_id(self):
        docker = object.__new__(LocalDocker)
        docker.prefix = ["docker", "--host", "npipe://./pipe/docker_engine"]
        cid = "a" * 64
        nonce = "b" * 32
        before = {
            "Id": cid,
            "Config": {"Labels": {"nex.cap01": nonce}},
            "State": {"Running": True, "Status": "running"},
        }
        after = {
            "Id": cid,
            "Config": {"Labels": {"nex.cap01": nonce}},
            "State": {"Running": False, "Status": "exited"},
        }
        with patch.object(LocalDocker, "confirm_local"), patch.object(
            LocalDocker, "candidate", side_effect=[before, after]
        ), patch.object(LocalDocker, "_capture", return_value="") as capture:
            result = docker.terminate_exact(cid, nonce)
        self.assertEqual(result, after["State"])
        self.assertEqual(capture.call_args.kwargs["operation_id"], "CONTAINER_STOP")
        self.assertEqual(capture.call_args.kwargs["timeout"], 8)


if __name__ == "__main__":
    unittest.main()
