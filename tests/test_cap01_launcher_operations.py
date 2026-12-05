import ast
from collections import Counter
import json
import subprocess
from pathlib import Path, PureWindowsPath
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
if (HERE.parent / "scripts" / "infra" / "cap01").is_dir():
    REPO_ROOT = HERE.parent
    CAP01_ROOT = REPO_ROOT / "scripts" / "infra" / "cap01"
    from scripts.infra.cap01 import supervisor_runner as supervisor_runner_module, windows_telemetry
else:
    REPO_ROOT = HERE
    CAP01_ROOT = HERE
    import supervisor_runner as supervisor_runner_module
    import windows_telemetry

DOCKER_COMMAND = supervisor_runner_module.DOCKER_COMMAND
LocalDocker = supervisor_runner_module.LocalDocker
SafeAbort = supervisor_runner_module.SafeAbort
PAPERCLIP_ID = "a" * 64
CANDIDATE_ID = "b" * 64
NONCE = "c" * 32
IMAGE_ID = "sha256:" + "d" * 64
ENDPOINT = "npipe://./pipe/docker_engine"

EXPECTED_CALLS = {
    "PAPERCLIP_LIST": 1,
    "PAPERCLIP_HEALTH_INSPECT": 1,
    "IMAGE_INSPECT": 1,
    "PAPERCLIP_BIND_INSPECT": 1,
    "CANDIDATE_CREATE": 1,
    "CANDIDATE_FIND_BY_NAME": 1,
    "CANDIDATE_REMOVE": 1,
    "CANDIDATE_FIND_BY_ID": 1,
    "PAPERCLIP_TELEMETRY_INSPECT": 1,
}


def docker_with_local_endpoint():
    docker = object.__new__(LocalDocker)
    docker.context = "desktop-linux"
    docker.endpoint = ENDPOINT
    docker.prefix = [DOCKER_COMMAND, "--host", ENDPOINT]
    return docker


def caller_operations(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_capture"
    ]
    operation_ids = []
    for call in calls:
        if (
            call.args
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
        ):
            operation_ids.append(call.args[0].value)
        else:
            operation_ids.append("<non-constant>")
    return Counter(operation_ids), calls


class LauncherOperationIntegrationTests(unittest.TestCase):
    def test_storage_proof_is_bound_to_current_package_head(self):
        tree = ast.parse((CAP01_ROOT / "launch-authorized-window.py").read_text(encoding="utf-8"))
        bindings = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "binding" for target in node.targets)
            and isinstance(node.value, ast.Dict)
        ]
        self.assertEqual(len(bindings), 1)
        head_values = [
            value
            for key, value in zip(bindings[0].keys, bindings[0].values)
            if isinstance(key, ast.Constant) and key.value == "head"
        ]
        self.assertEqual(len(head_values), 1)
        self.assertIsInstance(head_values[0], ast.Name)
        self.assertEqual(head_values[0].id, "REPO_HEAD")

    def test_launcher_and_telemetry_use_exact_fixed_operation_ids(self):
        expected_launcher = Counter({
            "PAPERCLIP_LIST": 1,
            "PAPERCLIP_HEALTH_INSPECT": 1,
            "IMAGE_INSPECT": 1,
            "PAPERCLIP_BIND_INSPECT": 1,
            "CANDIDATE_CREATE": 1,
            "CANDIDATE_FIND_BY_NAME": 1,
            "CANDIDATE_REMOVE": 1,
            "CANDIDATE_FIND_BY_ID": 1,
        })
        for source, expected in (
            (CAP01_ROOT / "launch-authorized-window.py", expected_launcher),
            (CAP01_ROOT / "windows_telemetry.py", Counter({"PAPERCLIP_TELEMETRY_INSPECT": 1})),
        ):
            with self.subTest(source=source.name):
                found, calls = caller_operations(source)
                self.assertEqual(found, expected)
                self.assertEqual(len(calls), sum(expected.values()))
                self.assertTrue(all(len(call.args) == 1 for call in calls))

    def test_all_nine_fixed_operations_build_safe_argv_with_simulated_process(self):
        fixture = r"C:\cap01\fixture.cjs"
        scratch = r"C:\cap01\scratch"
        expected_prefix = [DOCKER_COMMAND, "--host", ENDPOINT]
        cases = [
            (
                "PAPERCLIP_LIST",
                {},
                expected_prefix + [
                    "container", "ls", "--quiet", "--no-trunc",
                    "--filter", "name=^/nexlabs-paperclip-paperclip-1$",
                    "--filter", "label=com.docker.compose.project=nexlabs-paperclip",
                    "--filter", "label=com.docker.compose.service=paperclip",
                ],
                PAPERCLIP_ID,
                4,
            ),
            (
                "PAPERCLIP_HEALTH_INSPECT",
                {"cid": PAPERCLIP_ID},
                expected_prefix + [
                    "container", "inspect", "--format",
                    '{{.Image}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}unknown{{end}}',
                    PAPERCLIP_ID,
                ],
                IMAGE_ID + "|running|healthy",
                4,
            ),
            (
                "IMAGE_INSPECT",
                {"image": IMAGE_ID},
                expected_prefix + [
                    "image", "inspect", "--format",
                    '{{json .RepoDigests}}|{{json .Config.Volumes}}|{{.Os}}|{{.Architecture}}',
                    IMAGE_ID,
                ],
                '["registry.example/paperclip@' + IMAGE_ID + '"]|null|linux|amd64',
                4,
            ),
            (
                "PAPERCLIP_BIND_INSPECT",
                {"cid": PAPERCLIP_ID},
                expected_prefix + [
                    "container", "inspect", "--format",
                    '{{range .Mounts}}{{if and (eq .Destination "/paperclip") (eq .Type "bind")}}{{json .Source}}{{println}}{{end}}{{end}}',
                    PAPERCLIP_ID,
                ],
                json.dumps(r"C:\paperclip\data"),
                4,
            ),
            (
                "CANDIDATE_CREATE",
                {
                    "nonce": NONCE,
                    "image": IMAGE_ID,
                    "fixture": fixture,
                    "scratch": scratch,
                    "timeout": 12,
                },
                expected_prefix + [
                    "container", "create", "--name", "nexlabs-cap01-" + NONCE,
                    "--label", "nex.cap01=" + NONCE, "--pull", "never", "--network", "none",
                    "--read-only", "--user", "65532:65532", "--cap-drop", "ALL",
                    "--security-opt", "no-new-privileges", "--cpus", "1", "--cgroupns", "private",
                    "--memory", "512m", "--memory-swap", "512m", "--pids-limit", "64",
                    "--restart", "no", "--no-healthcheck", "--log-driver", "none",
                    "--stop-timeout", "5", "--mount",
                    "type=bind,source=" + fixture + ",target=/fixture.cjs,readonly",
                    "--mount", "type=bind,source=" + scratch + ",target=/scratch",
                    "--interactive", "--entrypoint", "node", IMAGE_ID, "/fixture.cjs",
                ],
                CANDIDATE_ID,
                12,
            ),
            (
                "CANDIDATE_FIND_BY_NAME",
                {"nonce": NONCE},
                expected_prefix + [
                    "container", "ls", "--all", "--quiet", "--no-trunc",
                    "--filter", "name=^/nexlabs-cap01-" + NONCE + "$",
                    "--filter", "label=nex.cap01=" + NONCE,
                ],
                CANDIDATE_ID,
                4,
            ),
            (
                "CANDIDATE_REMOVE",
                {"cid": CANDIDATE_ID, "nonce": NONCE, "timeout": 12},
                expected_prefix + ["container", "rm", CANDIDATE_ID],
                "",
                12,
            ),
            (
                "CANDIDATE_FIND_BY_ID",
                {"cid": CANDIDATE_ID, "nonce": NONCE},
                expected_prefix + [
                    "container", "ls", "--all", "--quiet", "--no-trunc",
                    "--filter", "id=" + CANDIDATE_ID,
                    "--filter", "label=nex.cap01=" + NONCE,
                ],
                CANDIDATE_ID,
                4,
            ),
            (
                "PAPERCLIP_TELEMETRY_INSPECT",
                {"cid": PAPERCLIP_ID},
                expected_prefix + [
                    "container", "inspect", "--format",
                    '{"id":{{json .Id}},"name":{{json .Name}},'
                    '"project":{{json (index .Config.Labels "com.docker.compose.project")}},'
                    '"service":{{json (index .Config.Labels "com.docker.compose.service")}},'
                    '"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}"unknown"{{end}},'
                    '"running":{{json .State.Running}}}',
                    PAPERCLIP_ID,
                ],
                json.dumps({
                    "id": PAPERCLIP_ID,
                    "name": "/nexlabs-paperclip-paperclip-1",
                    "project": "nexlabs-paperclip",
                    "service": "paperclip",
                    "health": "healthy",
                    "running": True,
                }),
                4,
            ),
        ]

        docker = docker_with_local_endpoint()
        with patch.object(
            supervisor_runner_module.subprocess,
            "run",
            side_effect=lambda args, **kwargs: subprocess.CompletedProcess(
                args, 0, stdout=next_output[0].encode("utf-8")
            ),
        ) as run:
            for operation_id, parameters, expected_argv, output, timeout in cases:
                with self.subTest(operation_id=operation_id):
                    next_output = [output]
                    self.assertEqual(
                        docker._capture(operation_id, **parameters),
                        output,
                    )
                    actual_argv = run.call_args.args[0]
                    self.assertEqual(actual_argv, expected_argv)
                    self.assertEqual(actual_argv[0], DOCKER_COMMAND)
                    self.assertIs(run.call_args.kwargs["shell"], False)
                    self.assertIs(run.call_args.kwargs["check"], True)
                    self.assertIs(run.call_args.kwargs["capture_output"], True)
                    self.assertEqual(run.call_args.kwargs["timeout"], timeout)

        self.assertEqual(run.call_count, sum(EXPECTED_CALLS.values()))

    def test_telemetry_call_site_uses_simulated_process_and_full_paperclip_id(self):
        docker = docker_with_local_endpoint()
        sampler = object.__new__(windows_telemetry.HostSampler)
        sampler.docker = docker
        sampler.paperclip_id = PAPERCLIP_ID
        sampler.volumes = tuple(PureWindowsPath(r"C:\synthetic") for _ in range(3))
        telemetry = json.dumps({
            "id": PAPERCLIP_ID,
            "name": "/nexlabs-paperclip-paperclip-1",
            "project": "nexlabs-paperclip",
            "service": "paperclip",
            "health": "healthy",
            "running": True,
        })

        def simulated_process(args, **kwargs):
            if "context" in args and "inspect" in args:
                output = ENDPOINT
            else:
                self.assertEqual(args[-1], PAPERCLIP_ID)
                self.assertEqual(args[3:6], ["container", "inspect", "--format"])
                output = telemetry
            return subprocess.CompletedProcess(args, 0, stdout=output.encode("utf-8"))

        with (
            patch.object(supervisor_runner_module.subprocess, "run", side_effect=simulated_process) as run,
            patch.object(windows_telemetry, "monotonic", return_value=12.5),
            patch.object(windows_telemetry, "windows_memory_bytes", return_value=8 * 1024**3),
            patch.object(
                windows_telemetry,
                "fixed_volume_free_bytes",
                side_effect=[16 * 1024**3] * 3,
            ),
        ):
            result = sampler()

        self.assertEqual(result.health, "healthy")
        self.assertEqual(result.windows_bytes, 8 * 1024**3)
        self.assertEqual(result.volume_bytes, (16 * 1024**3,) * 3)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][-1], PAPERCLIP_ID)
        self.assertIs(run.call_args.kwargs["shell"], False)

    def test_invalid_parameters_and_argv_lists_fail_before_process(self):
        docker = docker_with_local_endpoint()
        with patch.object(supervisor_runner_module.subprocess, "run") as run:
            with self.assertRaisesRegex(SafeAbort, "DOCKER_OPERATION_ID_INVALID"):
                docker._capture(["container", "stop", PAPERCLIP_ID])
            invalid_fixtures = (
                r"C:\cap01,unsafe\fixture.cjs",
                r"C:\cap01\..\fixture.cjs",
                r"C:cap01\fixture.cjs",
                r"\\server\share\fixture.cjs",
            )
            for fixture in invalid_fixtures:
                with self.subTest(fixture=fixture):
                    with self.assertRaisesRegex(SafeAbort, "DOCKER_ARGUMENTS_INVALID"):
                        docker._capture(
                            "CANDIDATE_CREATE",
                            nonce=NONCE,
                            image=IMAGE_ID,
                            fixture=fixture,
                            scratch=r"C:\cap01\scratch",
                            timeout=12,
                        )
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
