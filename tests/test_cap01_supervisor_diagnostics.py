import json
import os
import subprocess
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.infra.cap01.supervisor_runner import (
    DOCKER_COMMAND, LocalDocker, SafeAbort, _SELECTED,
)


class DockerFailureDiagnosticsTests(unittest.TestCase):
    def make_docker(self):
        docker = object.__new__(LocalDocker)
        docker.context = "desktop-linux"
        docker.endpoint = "npipe://./pipe/docker_engine"
        docker.prefix = [DOCKER_COMMAND, "--host", docker.endpoint]
        return docker

    def test_constructor_ignores_caller_supplied_executable_path(self):
        endpoint = "npipe://./pipe/docker_engine"
        with patch.object(LocalDocker, "confirm_local", return_value=endpoint):
            docker = LocalDocker("C:\\private\\evil.exe", "desktop-linux")
        self.assertEqual(docker.prefix, [DOCKER_COMMAND, "--host", endpoint])

    def test_path_shadowing_does_not_select_untrusted_executable(self):
        endpoint = "npipe://./pipe/docker_engine"
        with TemporaryDirectory() as directory:
            fake = Path(directory) / "docker.exe"
            fake.write_bytes(b"synthetic executable placeholder")
            with patch.dict(os.environ, {"PATH": directory}), patch.object(
                LocalDocker, "confirm_local", return_value=endpoint
            ):
                docker = LocalDocker(str(fake), "desktop-linux")

        self.assertTrue(PureWindowsPath(DOCKER_COMMAND).is_absolute())
        self.assertEqual(docker.prefix[0], DOCKER_COMMAND)
        self.assertNotEqual(docker.prefix[0], str(fake))

    def capture(self, docker, operation_id):
        if operation_id == "CONTEXT_INSPECT":
            return docker._capture(operation_id)
        if operation_id == "CONTAINER_INSPECT":
            return docker._capture(operation_id, cid="a" * 64, template=_SELECTED)
        return docker._capture(operation_id, cid="a" * 64, timeout=8)

    def assert_safe_failure(self, error, operation_id, category):
        docker = self.make_docker()
        with patch(
            "scripts.infra.cap01.supervisor_runner.subprocess.run",
            side_effect=error,
        ) as run:
            with self.assertRaises(SafeAbort) as raised:
                self.capture(docker, operation_id)

        reason = str(raised.exception)
        self.assertEqual(reason, f"DOCKER_{operation_id}_{category}")
        self.assertNotIn("private-sentinel", reason)
        self.assertNotIn("secret-stdout", reason)
        self.assertNotIn("secret-stderr", reason)
        args = run.call_args.args[0]
        self.assertEqual(args[0], DOCKER_COMMAND)
        if operation_id == "CONTEXT_INSPECT":
            expected_tail = [
                "context", "inspect", "--format",
                '{{(index .Endpoints "docker").Host}}', "desktop-linux",
            ]
            expected_timeout = 4
        elif operation_id == "CONTAINER_INSPECT":
            expected_tail = [
                "--host", "npipe://./pipe/docker_engine", "container", "inspect",
                "--format", _SELECTED, "a" * 64,
            ]
            expected_timeout = 4
        else:
            expected_tail = [
                "--host", "npipe://./pipe/docker_engine", "container", "stop",
                "--timeout", "5", "a" * 64,
            ]
            expected_timeout = 8
        self.assertEqual(args[1:], expected_tail)
        self.assertEqual(run.call_args.kwargs["timeout"], expected_timeout)
        self.assertIs(run.call_args.kwargs["shell"], False)
        self.assertIs(run.call_args.kwargs["check"], True)
        self.assertIs(run.call_args.kwargs["capture_output"], True)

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
        with patch(
            "scripts.infra.cap01.supervisor_runner.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["docker"], 0, stdout=b"\xffsecret"
            ),
        ) as run:
            with self.assertRaises(SafeAbort) as raised:
                self.capture(self.make_docker(), "CONTEXT_INSPECT")

        self.assertEqual(str(raised.exception), "DOCKER_CONTEXT_INSPECT_OUTPUT_ENCODING_ERROR")
        self.assertNotIn("secret", str(raised.exception))
        run.assert_called_once()
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_other_subprocess_error_uses_fixed_category(self):
        self.assert_safe_failure(
            subprocess.SubprocessError("private-sentinel secret-stdout secret-stderr"),
            "CONTAINER_INSPECT", "PROCESS_ERROR",
        )

    def test_invalid_operation_id_fails_before_subprocess(self):
        docker = self.make_docker()
        with patch("scripts.infra.cap01.supervisor_runner.subprocess.run") as run:
            for operation_id in ("PRIVATE_SENTINEL", "bad;secret", ["CONTEXT_INSPECT"]):
                with self.subTest(operation_id=type(operation_id).__name__):
                    with self.assertRaisesRegex(SafeAbort, "DOCKER_OPERATION_ID_INVALID"):
                        docker._capture(operation_id)
        run.assert_not_called()

    def test_malformed_context_is_rejected_before_subprocess(self):
        docker = self.make_docker()
        docker.context = "--help"
        with patch("scripts.infra.cap01.supervisor_runner.subprocess.run") as run:
            with self.assertRaisesRegex(SafeAbort, "DOCKER_ARGUMENTS_INVALID"):
                docker._capture("CONTEXT_INSPECT")
        run.assert_not_called()

    def test_malformed_container_id_is_rejected_before_subprocess(self):
        docker = self.make_docker()
        with patch("scripts.infra.cap01.supervisor_runner.subprocess.run") as run:
            with self.assertRaisesRegex(SafeAbort, "DOCKER_ARGUMENTS_INVALID"):
                docker._capture("CONTAINER_INSPECT", cid="--rm", template=_SELECTED)
        run.assert_not_called()

    def test_malformed_container_template_is_rejected_before_subprocess(self):
        docker = self.make_docker()
        with patch("scripts.infra.cap01.supervisor_runner.subprocess.run") as run:
            with self.assertRaisesRegex(SafeAbort, "DOCKER_ARGUMENTS_INVALID"):
                docker._capture("CONTAINER_INSPECT", cid="a" * 64, template=[])
        run.assert_not_called()

    def test_nonlocal_endpoint_is_rejected_before_subprocess(self):
        docker = self.make_docker()
        docker.endpoint = "tcp://remote.example:2375"
        with patch("scripts.infra.cap01.supervisor_runner.subprocess.run") as run:
            with self.assertRaisesRegex(SafeAbort, "DOCKER_ARGUMENTS_INVALID"):
                docker._capture("CONTAINER_INSPECT", cid="a" * 64, template=_SELECTED)
        run.assert_not_called()

    def test_successful_output_is_unchanged(self):
        docker = self.make_docker()
        with patch(
            "scripts.infra.cap01.supervisor_runner.subprocess.run",
            return_value=subprocess.CompletedProcess(
                ["docker"], 0, stdout=b" npipe://./pipe/docker_engine \n"
            ),
        ) as run:
            value = docker._capture("CONTEXT_INSPECT")
        self.assertEqual(value, "npipe://./pipe/docker_engine")
        args = run.call_args.args[0]
        self.assertEqual(args[1:], [
            "context", "inspect", "--format",
            '{{(index .Endpoints "docker").Host}}', "desktop-linux",
        ])
        self.assertEqual(run.call_args.kwargs["timeout"], 4)
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_context_inspection_uses_fixed_operation_id(self):
        docker = self.make_docker()
        with patch.object(
            LocalDocker, "_capture", return_value="npipe://./pipe/docker_engine"
        ) as capture:
            docker.confirm_local()
        capture.assert_called_once_with("CONTEXT_INSPECT")

    def test_container_inspection_uses_fixed_operation_id(self):
        docker = self.make_docker()
        cid = "a" * 64
        with patch.object(
            LocalDocker, "_capture", return_value=json.dumps({"Id": cid})
        ) as capture:
            docker.candidate(cid)
        capture.assert_called_once_with(
            "CONTAINER_INSPECT", cid=cid, template=_SELECTED
        )

    def test_candidate_stop_keeps_timeout_and_fixed_operation_id(self):
        docker = self.make_docker()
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
        self.assertEqual(result["Status"], "exited")
        self.assertIs(result["Running"], False)
        self.assertEqual(capture.call_args.args, ("CONTAINER_STOP",))
        capture.assert_called_once_with("CONTAINER_STOP", cid=cid, timeout=8)


if __name__ == "__main__":
    unittest.main()
