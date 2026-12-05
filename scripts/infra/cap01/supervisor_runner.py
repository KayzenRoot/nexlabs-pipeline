"""CAP-01 transport, watchdog and monitor; no action on import."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PureWindowsPath
from queue import Empty, Full, Queue
import re
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, sleep
from typing import Callable

if __package__:
    from .supervisor_guards import CONTAINER_ID, LOCAL_PIPE, verify_abort_identity, verify_candidate
    from .supervisor_policy import Sample, evaluate
else:
    from supervisor_guards import CONTAINER_ID, LOCAL_PIPE, verify_abort_identity, verify_candidate
    from supervisor_policy import Sample, evaluate

MAX_RECORD_BYTES = 2048
HEARTBEAT_TIMEOUT = 10
POLL_SECONDS = 0.2
DOCKER_TIMEOUT = 4
MONITOR_LIMIT = 930
BASELINE_SECONDS = 300
_DOCKER_OPERATION_IDS = frozenset({
    "CONTEXT_INSPECT", "CONTAINER_INSPECT", "CONTAINER_STOP",
    "PAPERCLIP_LIST", "PAPERCLIP_HEALTH_INSPECT", "IMAGE_INSPECT",
    "PAPERCLIP_BIND_INSPECT", "CANDIDATE_CREATE", "CANDIDATE_FIND_BY_NAME",
    "CANDIDATE_REMOVE", "CANDIDATE_FIND_BY_ID", "PAPERCLIP_TELEMETRY_INSPECT",
})
DOCKER_COMMAND = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"

_SELECTED = (
    '{"Id":{{json .Id}},"Image":{{json .Image}},'
    '"Config":{"Labels":{"nex.cap01":{{json (index .Config.Labels "nex.cap01")}}},'
    '"Entrypoint":{{json .Config.Entrypoint}},"Cmd":{{json .Config.Cmd}},'
    '"User":{{json .Config.User}},"OpenStdin":{{json .Config.OpenStdin}},'
    '"Healthcheck":{{json .Config.Healthcheck}}},'
    '"HostConfig":{"NetworkMode":{{json .HostConfig.NetworkMode}},'
    '"PortBindings":{{json (index .HostConfig "PortBindings")}},'
    '"PublishAllPorts":{{json (index .HostConfig "PublishAllPorts")}},'
    '"Privileged":{{json .HostConfig.Privileged}},'
    '"ReadonlyRootfs":{{json .HostConfig.ReadonlyRootfs}},'
    '"CapDrop":{{json .HostConfig.CapDrop}},"CapAdd":{{json (index .HostConfig "CapAdd")}},'
    '"SecurityOpt":{{json .HostConfig.SecurityOpt}},'
    '"Devices":{{json (index .HostConfig "Devices")}},"DeviceRequests":{{json (index .HostConfig "DeviceRequests")}},'
    '"VolumesFrom":{{json (index .HostConfig "VolumesFrom")}},"Tmpfs":{{json (index .HostConfig "Tmpfs")}},'
    '"PidMode":{{json (index .HostConfig "PidMode")}},"IpcMode":{{json (index .HostConfig "IpcMode")}},'
    '"UTSMode":{{json (index .HostConfig "UTSMode")}},"CgroupnsMode":{{json (index .HostConfig "CgroupnsMode")}},'
    '"GroupAdd":{{json (index .HostConfig "GroupAdd")}},'
    '"Links":{{json (index .HostConfig "Links")}},"NanoCpus":{{json .HostConfig.NanoCpus}},'
    '"Memory":{{json .HostConfig.Memory}},"MemorySwap":{{json .HostConfig.MemorySwap}},'
    '"PidsLimit":{{json .HostConfig.PidsLimit}},"RestartPolicy":{{json .HostConfig.RestartPolicy}},'
    '"LogConfig":{"Type":{{json .HostConfig.LogConfig.Type}}}},'
    '"State":{"Running":{{json .State.Running}},"Status":{{json .State.Status}},'
    '"OOMKilled":{{json .State.OOMKilled}},"ExitCode":{{json .State.ExitCode}}},'
    '"Mounts":[{{range $i,$m := .Mounts}}{{if $i}},{{end}}'
    '{"Type":{{json $m.Type}},"Source":{{json $m.Source}},'
    '"Destination":{{json $m.Destination}},"RW":{{json $m.RW}}}{{end}}]}'
)
_IDENTITY = (
    '{"Id":{{json .Id}},"Config":{"Labels":{"nex.cap01":'
    '{{json (index .Config.Labels "nex.cap01")}}}},'
    '"State":{"Running":{{json .State.Running}},"Status":{{json .State.Status}},'
    '"OOMKilled":{{json .State.OOMKilled}},"ExitCode":{{json .State.ExitCode}}}}'
)
_PAPERCLIP_HEALTH = (
    '{{.Image}}|{{.State.Status}}|'
    '{{if .State.Health}}{{.State.Health.Status}}{{else}}unknown{{end}}'
)
_IMAGE_INSPECT = (
    '{{json .RepoDigests}}|{{json .Config.Volumes}}|{{.Os}}|{{.Architecture}}'
)
_PAPERCLIP_BIND = (
    '{{range .Mounts}}{{if and (eq .Destination "/paperclip") (eq .Type "bind")}}'
    '{{json .Source}}{{println}}{{end}}{{end}}'
)
_PAPERCLIP_TELEMETRY = (
    '{"id":{{json .Id}},"name":{{json .Name}},'
    '"project":{{json (index .Config.Labels "com.docker.compose.project")}},'
    '"service":{{json (index .Config.Labels "com.docker.compose.service")}},'
    '"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}"unknown"{{end}},'
    '"running":{{json .State.Running}}}'
)


class SafeAbort(RuntimeError):
    """Error reasons are fixed codes so raw Docker output is never recorded."""


def _canonical_container_id(value, reason="FULL_CONTAINER_ID_REQUIRED"):
    if not isinstance(value, str) or not CONTAINER_ID.fullmatch(value):
        raise SafeAbort(reason)
    return bytes.fromhex(value).hex()


class LocalDocker:
    def __init__(self, _command: str, context: str):
        # Keep the prior call signature; caller input never selects the executable.
        if (not isinstance(context, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", context)
                or context.startswith("-")):
            raise SafeAbort("INVALID_DOCKER_BINDING")
        self.context = context
        self.endpoint = self.confirm_local()
        self.prefix = [DOCKER_COMMAND, "--host", self.endpoint]

    def _context_args(self, cid, template, timeout):
        if (not isinstance(self.context, str)
                or not re.fullmatch(r"[A-Za-z0-9_.-]+", self.context)
                or self.context.startswith("-") or cid is not None
                or template is not None or timeout != DOCKER_TIMEOUT):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return [DOCKER_COMMAND, "context", "inspect", "--format",
                '{{(index .Endpoints "docker").Host}}', self.context]

    def _local_prefix(self):
        if not isinstance(self.endpoint, str) or not LOCAL_PIPE.fullmatch(self.endpoint):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return [DOCKER_COMMAND, "--host", self.endpoint]

    @staticmethod
    def _no_extra_args(template, nonce, image, fixture, scratch):
        if any(value is not None for value in (template, nonce, image, fixture, scratch)):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")

    @staticmethod
    def _candidate_nonce(nonce):
        if not isinstance(nonce, str) or not re.fullmatch(r"[a-f0-9]{32}", nonce):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return nonce

    @staticmethod
    def _image_id(image):
        if not isinstance(image, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return image

    @staticmethod
    def _mount_sources(fixture, scratch):
        def checked(value, name):
            if (not isinstance(value, str) or any(ch in value for ch in ",\x00\r\n")
                    or any(ch in value for ch in "*?\"<>|")):
                raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
            path = PureWindowsPath(value)
            if (not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:", path.drive)
                    or path.root != "\\" or ".." in path.parts or path.name.lower() != name
                    or str(path).casefold() != value.casefold()
                    or any(":" in part or part.endswith((" ", ".")) for part in path.parts[1:])):
                raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
            return path

        fixture_path = checked(fixture, "fixture.cjs")
        scratch_path = checked(scratch, "scratch")
        if fixture_path.parent != scratch_path.parent:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return str(fixture_path), str(scratch_path)

    def _paperclip_list_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, nonce, image, fixture, scratch)
        if cid is not None or timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + [
            "container", "ls", "--quiet", "--no-trunc",
            "--filter", "name=^/nexlabs-paperclip-paperclip-1$",
            "--filter", "label=com.docker.compose.project=nexlabs-paperclip",
            "--filter", "label=com.docker.compose.service=paperclip",
        ]

    def _paperclip_health_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, nonce, image, fixture, scratch)
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        if timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + [
            "container", "inspect", "--format", _PAPERCLIP_HEALTH, canonical_cid,
        ]

    def _image_inspect_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, nonce, None, fixture, scratch)
        self._image_id(image)
        if cid is not None or timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + [
            "image", "inspect", "--format", _IMAGE_INSPECT, image,
        ]

    def _paperclip_bind_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, nonce, image, fixture, scratch)
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        if timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + [
            "container", "inspect", "--format", _PAPERCLIP_BIND, canonical_cid,
        ]

    def _candidate_create_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, None, None, None, None)
        self._candidate_nonce(nonce)
        self._image_id(image)
        fixture_source, scratch_source = self._mount_sources(fixture, scratch)
        if cid is not None or timeout != 12:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        name = "nexlabs-cap01-" + nonce
        return self._local_prefix() + [
            "container", "create", "--name", name, "--label", "nex.cap01=" + nonce,
            "--pull", "never", "--network", "none", "--read-only", "--user", "65532:65532",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--cpus", "1",
            "--cgroupns", "private", "--memory", "512m", "--memory-swap", "512m",
            "--pids-limit", "64", "--restart", "no", "--no-healthcheck",
            "--log-driver", "none", "--stop-timeout", "5",
            "--mount", "type=bind,source=" + fixture_source + ",target=/fixture.cjs,readonly",
            "--mount", "type=bind,source=" + scratch_source + ",target=/scratch",
            "--interactive", "--entrypoint", "node", image, "/fixture.cjs",
        ]

    def _candidate_find_by_name_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, None, image, fixture, scratch)
        nonce = self._candidate_nonce(nonce)
        if cid is not None or timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        name = "nexlabs-cap01-" + nonce
        return self._local_prefix() + [
            "container", "ls", "--all", "--quiet", "--no-trunc",
            "--filter", "name=^/" + name + "$",
            "--filter", "label=nex.cap01=" + nonce,
        ]

    def _candidate_remove_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, None, image, fixture, scratch)
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        self._candidate_nonce(nonce)
        if timeout != 12:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + ["container", "rm", canonical_cid]

    def _candidate_find_by_id_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, None, image, fixture, scratch)
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        nonce = self._candidate_nonce(nonce)
        if timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + [
            "container", "ls", "--all", "--quiet", "--no-trunc",
            "--filter", "id=" + canonical_cid,
            "--filter", "label=nex.cap01=" + nonce,
        ]

    def _paperclip_telemetry_args(self, cid, template, timeout, nonce, image, fixture, scratch):
        self._no_extra_args(template, nonce, image, fixture, scratch)
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        if timeout != DOCKER_TIMEOUT:
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return self._local_prefix() + [
            "container", "inspect", "--format", _PAPERCLIP_TELEMETRY, canonical_cid,
        ]

    def _container_inspect_args(self, cid, template, timeout):
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        if (not isinstance(self.endpoint, str) or not LOCAL_PIPE.fullmatch(self.endpoint)
                or not isinstance(template, str) or template not in {_IDENTITY, _SELECTED}
                or timeout != DOCKER_TIMEOUT):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return [DOCKER_COMMAND, "--host", self.endpoint, "container", "inspect",
                "--format", template, canonical_cid]

    def _container_stop_args(self, cid, template, timeout):
        canonical_cid = _canonical_container_id(cid, "DOCKER_ARGUMENTS_INVALID")
        if (not isinstance(self.endpoint, str) or not LOCAL_PIPE.fullmatch(self.endpoint)
                or template is not None or timeout != 8):
            raise SafeAbort("DOCKER_ARGUMENTS_INVALID")
        return [DOCKER_COMMAND, "--host", self.endpoint, "container", "stop",
                "--timeout", "5", canonical_cid]

    def _capture(self, operation_id, *, cid=None, template=None, timeout=DOCKER_TIMEOUT,
                 nonce=None, image=None, fixture=None, scratch=None):
        if not isinstance(operation_id, str) or operation_id not in _DOCKER_OPERATION_IDS:
            raise SafeAbort("DOCKER_OPERATION_ID_INVALID")
        if operation_id == "CONTEXT_INSPECT":
            self._no_extra_args(template, nonce, image, fixture, scratch)
            args = self._context_args(cid, template, timeout)
        elif operation_id == "CONTAINER_INSPECT":
            self._no_extra_args(None, nonce, image, fixture, scratch)
            args = self._container_inspect_args(cid, template, timeout)
        elif operation_id == "CONTAINER_STOP":
            self._no_extra_args(template, nonce, image, fixture, scratch)
            args = self._container_stop_args(cid, template, timeout)
        else:
            builders = {
                "PAPERCLIP_LIST": self._paperclip_list_args,
                "PAPERCLIP_HEALTH_INSPECT": self._paperclip_health_args,
                "IMAGE_INSPECT": self._image_inspect_args,
                "PAPERCLIP_BIND_INSPECT": self._paperclip_bind_args,
                "CANDIDATE_CREATE": self._candidate_create_args,
                "CANDIDATE_FIND_BY_NAME": self._candidate_find_by_name_args,
                "CANDIDATE_REMOVE": self._candidate_remove_args,
                "CANDIDATE_FIND_BY_ID": self._candidate_find_by_id_args,
                "PAPERCLIP_TELEMETRY_INSPECT": self._paperclip_telemetry_args,
            }
            args = builders[operation_id](
                cid, template, timeout, nonce, image, fixture, scratch,
            )
        try:
            out = subprocess.run(args, check=True, capture_output=True,
                                 timeout=timeout, shell=False)
            return out.stdout.decode("utf-8", errors="strict").strip()
        except subprocess.TimeoutExpired:
            category = "TIMEOUT"
        except subprocess.CalledProcessError:
            category = "NONZERO_EXIT"
        except UnicodeError:
            category = "OUTPUT_ENCODING_ERROR"
        except OSError:
            category = "OS_ERROR"
        except subprocess.SubprocessError:
            category = "PROCESS_ERROR"
        raise SafeAbort(f"DOCKER_{operation_id}_{category}") from None

    def confirm_local(self):
        pipe = self._capture("CONTEXT_INSPECT")
        if not LOCAL_PIPE.fullmatch(pipe):
            raise SafeAbort("DOCKER_CONTEXT_NOT_LOCAL")
        if hasattr(self, "endpoint") and self.endpoint != pipe:
            raise SafeAbort("DOCKER_CONTEXT_CHANGED")
        return pipe

    def candidate(self, cid, *, identity_only=False):
        cid = _canonical_container_id(cid)
        template = _IDENTITY if identity_only else _SELECTED
        data = self._capture("CONTAINER_INSPECT", cid=cid, template=template)
        try:
            return json.loads(data)
        except ValueError:
            raise SafeAbort("CANDIDATE_METADATA_INVALID") from None

    def terminate_exact(self, cid, nonce):
        self.confirm_local()
        before = self.candidate(cid, identity_only=True)
        verify_abort_identity(before, cid, nonce)
        if before["State"]["Running"]:
            self._capture("CONTAINER_STOP", cid=cid, timeout=8)
        after = self.candidate(cid, identity_only=True)
        verify_abort_identity(after, cid, nonce)
        if after["State"]["Running"] or after["State"]["Status"] not in {"created", "exited", "dead"}:
            raise SafeAbort("TERMINATION_NOT_CONFIRMED")
        return after["State"]

    def attach(self, cid, nonce):
        self.confirm_local()
        metadata = self.candidate(cid, identity_only=True)
        verify_abort_identity(metadata, cid, nonce)
        if metadata["State"]["Status"] != "created" or metadata["State"]["Running"]:
            raise SafeAbort("CANDIDATE_NOT_FRESH")
        try:
            return subprocess.Popen(
                [*self.prefix, "container", "start", "--attach", "--interactive", cid],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )
        except OSError:
            raise SafeAbort("ATTACH_FAILED") from None


@dataclass(frozen=True)
class Candidate:
    cid: str
    nonce: str
    image: str
    fixture: str
    scratch: str


@dataclass(frozen=True)
class HostRead:
    observed_at: float
    windows_bytes: int
    volume_bytes: tuple[int, ...]
    health: str


def decision_loop(next_record, read_host, process_alive, issue_start, heartbeat,
                  operator_stop, expected_volumes, *, clock=monotonic, pause=sleep, observe=None):
    """Pure orchestration apart from callbacks. Every timestamp uses a monotonic clock."""
    began = clock()
    host = None
    next_host = began
    last_fixture = None
    first_fixture = None
    load_began = None
    while True:
        if operator_stop():
            return "ABORT_OPERATOR_REQUEST"
        now = clock()
        if now >= next_host:
            host = read_host()
            now = clock()
            next_host = now + 4
        if host is None or not 0 <= now - host.observed_at < HEARTBEAT_TIMEOUT:
            return "ABORT_HOST_TELEMETRY"
        record = next_record()
        now = clock()
        if record is not None:
            if not isinstance(record, dict):
                return "ABORT_FIXTURE_TELEMETRY"
            phase = record.get("phase")
            if phase == "aborted":
                return "ABORT_FIXTURE"
            linux = record.get("memAvailableKiB")
            written = record.get("bytesWritten", 0) if phase == "baseline" else record.get("bytesWritten")
            if type(linux) is not int or type(written) is not int:
                return "ABORT_FIXTURE_TELEMETRY"
            if phase not in {"baseline", "load", "completed"}:
                return "ABORT_FIXTURE_TELEMETRY"
            if phase != "baseline" and load_began is None:
                return "ABORT_PREMATURE_LOAD"
            if first_fixture is None:
                first_fixture = now
            last_fixture = (now, linux, written, phase)
            cgroup_names = ("memoryCurrentBytes", "memoryMaxBytes", "memoryPeakBytes")
            cgroup = {name: record.get(name) for name in cgroup_names}
            current, limit, peak = cgroup.values()
            if (any(type(value) is not int for value in cgroup.values()) or
                    limit != 512 * 1024**2 or not 0 <= current <= peak <= limit):
                return "ABORT_CGROUP_TELEMETRY"
            if observe is not None:
                observe(phase, linux, written, host, cgroup)
        if last_fixture is not None and now - last_fixture[0] >= HEARTBEAT_TIMEOUT:
            return "ABORT_FIXTURE_TELEMETRY"
        sample = None
        if last_fixture is not None:
            stamp, linux, written, phase = last_fixture
            sample = Sample(min(stamp, host.observed_at), linux, host.windows_bytes,
                            host.volume_bytes, host.health, written, False)
        decision = evaluate(sample, now, began, load_began, expected_volumes)
        if decision.startswith("ABORT"):
            return decision
        if last_fixture is not None and last_fixture[3] == "completed":
            if load_began is None or now - load_began < 560:
                return "ABORT_PREMATURE_COMPLETION"
            return "FIXTURE_COMPLETED"
        if not process_alive():
            return "ABORT_ATTACH_EXIT"
        if decision == "RELEASE_LOAD" and first_fixture is not None and now - first_fixture >= BASELINE_SECONDS + 1:
            issue_start()
            load_began = clock()
        heartbeat()
        pause(POLL_SECONDS)


def stream_records(pipe, output: Queue, closed: Event):
    """Bound the backlog, decode bytes without ever logging raw payloads."""
    try:
        while True:
            buf = pipe.readline(MAX_RECORD_BYTES + 1)
            if not buf:
                break
            if len(buf) > MAX_RECORD_BYTES:
                raise ValueError("oversize")
            try:
                value = json.loads(buf)
                if not isinstance(value, dict):
                    raise ValueError("nonobject")
                output.put_nowait(value)
            except Full:
                raise ValueError("backlog") from None
    except (ValueError, OSError):
        closed.set()


def consume_records(queue: Queue, invalid_stream: Event):
    if invalid_stream.is_set():
        raise SafeAbort("FIXTURE_STREAM_INVALID")
    try:
        return queue.get_nowait()
    except Empty:
        return None


def heartbeat_line(pipe, message=b".\n"):
    try:
        pipe.write(message)
        pipe.flush()
    except (OSError, ValueError):
        raise SafeAbort("WATCHDOG_CHANNEL_UNAVAILABLE") from None


def watchdog_loop(next_signal, expired_action, *, clock=monotonic, pause=sleep,
                  inactivity=HEARTBEAT_TIMEOUT, duration=MONITOR_LIMIT):
    """Independent deadline. On EOF, wrong framing, stale heartbeat or deadline, abort."""
    started = clock()
    last = started
    while True:
        now = clock()
        if now - last >= inactivity or now - started >= duration:
            expired_action()
            return "ABORT_DEADLINE"
        signal = next_signal()
        if signal == b"D\n":
            return "DISARMED"
        if signal in {b".\n", None}:
            if signal is not None:
                last = now
        else:
            expired_action()
            return "ABORT_CHANNEL"
        pause(POLL_SECONDS)


def watchdog_process(_docker_command, context, cid, nonce):
    """Child entry point. The parent can disarm only after verifying termination."""
    docker = LocalDocker(DOCKER_COMMAND, context)
    verify_abort_identity(docker.candidate(cid, identity_only=True), cid, nonce)
    signals = Queue(maxsize=64)
    lost = Event()

    def read_input():
        while True:
            line = sys.stdin.buffer.readline(3)
            if not line:
                lost.set()
                break
            try:
                signals.put_nowait(line)
            except Full:
                lost.set()
                break

    Thread(target=read_input, daemon=True).start()

    def poll():
        try:
            return signals.get_nowait()
        except Empty:
            return b"EOF" if lost.is_set() else None

    sys.stdout.buffer.write(b"READY\n")
    sys.stdout.buffer.flush()
    status = watchdog_loop(poll, lambda: docker.terminate_exact(cid, nonce))
    return 0 if status == "DISARMED" else 2


def supervise(docker: LocalDocker, candidate: Candidate, read_host: Callable[[], HostRead],
              expected_volumes: int, operator_stop: Callable[[], bool], observe=None):
    """Operate only an already-created and approved exact synthetic candidate."""
    args = candidate
    verify_candidate(docker.candidate(args.cid), args.cid, args.nonce, args.image,
                     args.fixture, args.scratch, docker.confirm_local())
    flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
    child = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--watchdog", DOCKER_COMMAND,
         docker.context, args.cid, args.nonce],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    proc = None
    status = "ABORT_SUPERVISOR"
    abort_reason = None
    final = None
    try:
        ready = Queue(maxsize=1)
        Thread(target=lambda: ready.put(child.stdout.readline(7)), daemon=True).start()
        try:
            if ready.get(timeout=12) != b"READY\n" or child.poll() is not None:
                raise SafeAbort("WATCHDOG_NOT_AVAILABLE")
        except Empty:
            raise SafeAbort("WATCHDOG_READY_TIMEOUT") from None
        heartbeat_line(child.stdin)
        proc = docker.attach(args.cid, args.nonce)
        records = Queue(maxsize=32)
        invalid_stream = Event()
        Thread(target=stream_records, args=(proc.stdout, records, invalid_stream), daemon=True).start()

        def heartbeat():
            if child.poll() is not None:
                raise SafeAbort("WATCHDOG_EXITED")
            heartbeat_line(child.stdin)

        def start():
            heartbeat_line(proc.stdin, b"START CAP-01\n")

        status = decision_loop(lambda: consume_records(records, invalid_stream), read_host,
                               lambda: proc.poll() is None, start, heartbeat, operator_stop,
                               expected_volumes, observe=observe)
        if status == "FIXTURE_COMPLETED":
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                status = "ABORT_FIXTURE_EXIT_NOT_CONFIRMED"
    except (SafeAbort, KeyError, TypeError, ValueError, OSError) as error:
        status = "ABORT_SUPERVISOR"
        detail = str(error) if isinstance(error, SafeAbort) else ""
        abort_reason = detail if re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", detail) else type(error).__name__
    finally:
        if proc is not None and status != "FIXTURE_COMPLETED":
            proc.stdin.close()
        try:
            final = docker.terminate_exact(args.cid, args.nonce)
            if child.poll() is None:
                heartbeat_line(child.stdin, b"D\n")
        finally:
            child.stdin.close()
            if proc is not None:
                proc.stdin.close()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
    if status == "FIXTURE_COMPLETED" and (final["ExitCode"] != 0 or final["OOMKilled"]):
        status = "ABORT_FIXTURE_RUNTIME"
    return status, {"exitCode": final["ExitCode"], "oomKilled": final["OOMKilled"],
                    "abortReason": abort_reason, "atUtc": datetime.now(timezone.utc).isoformat()}


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--watchdog":
        try:
            sys.exit(watchdog_process(*sys.argv[2:]))
        except (SafeAbort, OSError, ValueError, KeyError):
            sys.exit(3)
    sys.exit("CAP-01: no operational CLI entry point admitted")
