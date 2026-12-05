"""One authorized CAP-01 window. Private request enters through stdin."""
import base64
import hashlib
import hmac
import json
import re
import sys
from time import monotonic, sleep
from datetime import datetime, timedelta, timezone
from pathlib import Path

from operational_admission import Admission, REPO_HEAD, _request, run_approved
from supervisor_runner import Candidate, LocalDocker, SafeAbort
from supervisor_guards import verify_abort_identity, verify_candidate
from windows_telemetry import checked_directory, volume_identity_sha256, fixed_volume_free_bytes, windows_memory_bytes

# Set only in a separately reviewed execution copy, never from the input.
REVIEWED_WINDOW_PERMIT_SHA256 = None
GIB = 1024**3


def record(stage, **fields):
    print(json.dumps({"stage": stage, "utc": datetime.now(timezone.utc).isoformat(), **fields}), flush=True)


def put(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, sort_keys=True)
    return hashlib.file_digest(path.open("rb"), "sha256").hexdigest()


def local_path(source):
    alias = re.fullmatch(r"/(?:run/desktop/mnt/host|host_mnt)/([A-Za-z])/(.+)", source)
    return alias[1] + ":/" + alias[2] if alias else source


def require_window_permit(config):
    pinned = REVIEWED_WINDOW_PERMIT_SHA256
    if not isinstance(pinned, str) or not re.fullmatch(r"[a-f0-9]{64}", pinned):
        raise SafeAbort("REVIEWED_WINDOW_PERMIT_REQUIRED")
    encoded = config.get("window_permit_b64")
    if not isinstance(encoded, str) or not 0 < len(encoded) <= 21848:
        raise SafeAbort("WINDOW_PERMIT_TRANSPORT_INVALID")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 16384 or not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), pinned):
            raise SafeAbort("WINDOW_PERMIT_HASH_MISMATCH")
        permit = json.loads(raw)
        if (not isinstance(permit, dict) or permit.get("schema") != "cap01-owner-window-permit/v1" or
                permit.get("task") != "NLE-INFRA-WO-003/CAP-01" or permit.get("head") != REPO_HEAD or
                permit.get("approved") is not True or
                any(not isinstance(permit.get(key), str) or not permit[key].strip()
                    for key in ("ownerAuthorizationReceipt", "independentApprovalReceipt"))):
            raise SafeAbort("WINDOW_PERMIT_BINDING_INVALID")
        start = datetime.fromisoformat(permit["windowStartUtc"])
        end = datetime.fromisoformat(permit["windowEndUtc"])
        if (start.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0) or
                end - start != timedelta(minutes=35) or
                start != datetime.fromisoformat(config["window_start"]) or
                end != datetime.fromisoformat(config["window_end"])):
            raise SafeAbort("WINDOW_PERMIT_BINDING_INVALID")
    except (KeyError, TypeError, ValueError) as error:
        raise SafeAbort("WINDOW_PERMIT_TRANSPORT_INVALID") from error
    return start, end


def main(config):
    start, end = require_window_permit(config)
    d = Path(__file__).resolve().parent
    now = datetime.now(timezone.utc)
    if not start <= now < end or (end - now).total_seconds() < 30 * 60:
        raise SafeAbort("WINDOW_UNAVAILABLE")
    docker = LocalDocker(config["docker"], config["context"])
    paperclip = docker._capture("PAPERCLIP_LIST")
    if not re.fullmatch(r"[a-f0-9]{64}", paperclip):
        raise SafeAbort("PAPERCLIP_TARGET_NOT_UNIQUE")
    info = docker._capture("PAPERCLIP_HEALTH_INSPECT", cid=paperclip)
    match = re.fullmatch(r"(sha256:[a-f0-9]{64})\|running\|healthy", info)
    if not match:
        raise SafeAbort("PAPERCLIP_NOT_HEALTHY")
    image = match[1]
    image_data = docker._capture("IMAGE_INSPECT", image=image)
    digests, implicit, os_name, arch = image_data.split("|", 3)
    if json.loads(implicit) or os_name != "linux" or arch not in ("amd64", "arm64"):
        raise SafeAbort("IMAGE_ISOLATION_UNVERIFIED")
    if not any(value in config["locked_repo_digests"] for value in json.loads(digests)):
        raise SafeAbort("CACHED_IMAGE_DIGEST_MISMATCH")
    origin = checked_directory(local_path(json.loads(
        docker._capture("PAPERCLIP_BIND_INSPECT", cid=paperclip)
    )))
    engine = checked_directory(config["engine_root"])
    scratch = checked_directory(str(d / "scratch"))
    fixture = d / "fixture.cjs"
    if any(scratch.iterdir()) or scratch.parent != d or d in origin.parents or origin in scratch.parents:
        raise SafeAbort("SCRATCH_NOT_ISOLATED")
    if any("," in str(path) for path in (scratch, fixture)):
        raise SafeAbort("MOUNT_ARGUMENT_NOT_UNAMBIGUOUS")
    # Confirm the current Windows identity against the reviewed physical-volume evidence.
    volume_hash = volume_identity_sha256(str(engine))
    if volume_hash != config["reviewed_volume_identity_sha256"]:
        raise SafeAbort("ENGINE_VOLUME_IDENTITY_CHANGED")
    current = {
        "windowsAvailableMiB": windows_memory_bytes() // 1024**2,
        "paperclipVolumeFreeMiB": fixed_volume_free_bytes(origin) // 1024**2,
        "engineVolumeFreeMiB": fixed_volume_free_bytes(engine) // 1024**2,
        "scratchVolumeFreeMiB": fixed_volume_free_bytes(scratch) // 1024**2,
    }
    if current["windowsAvailableMiB"] < 3 * 1024 or any(
        value < 10 * 1024 for key, value in current.items() if key.endswith("FreeMiB")
    ):
        record("PRECHECK_BELOW_FLOOR", **current)
        raise SafeAbort("REFERENCE_BELOW_LIMIT")
    with fixture.open("rb") as f:
        fixture_sha = hashlib.file_digest(f, "sha256").hexdigest()
    if fixture_sha != config["fixture_sha256"]:
        raise SafeAbort("FIXTURE_DRIFT")
    nonce = config["nonce"]
    if not re.fullmatch(r"[a-f0-9]{32}", nonce):
        raise SafeAbort("BAD_NONCE")
    cid = None
    primary = "NONE"
    phase = "CREATE"
    record("WINDOW_PREFLIGHT_PASS", **current)
    try:
        created = docker._capture(
            "CANDIDATE_CREATE", nonce=nonce, image=image,
            fixture=str(fixture), scratch=str(scratch), timeout=12,
        )
        if not re.fullmatch(r"[a-f0-9]{64}", created) or created == paperclip:
            raise SafeAbort("CANDIDATE_ID_NOT_PROVED")
        cid = created
        record("EXACT_CANDIDATE_CREATED")
        phase = "VERIFY_CANDIDATE"
        candidate = Candidate(cid, nonce, image, str(fixture), str(scratch))
        verify_candidate(docker.candidate(cid), cid, nonce, image, str(fixture), str(scratch),
                         docker.confirm_local())
        record("CANDIDATE_POLICY_CHECKED")
        phase = "ADMISSION_BINDING"
        binding = {
            "schema": "cap01-engine-storage/v1",
            "head": "00128af4eb8a70ee11814d2a4bb0e1f55b73e81e",
            "association": "PROVED",
            "observedAt": datetime.now(timezone.utc).isoformat(),
            "engineVolumeDirSha256": config["reviewed_engine_path_sha256"],
            "volumeIdentitySha256": volume_hash,
            "reviewedStorageManifestSha256": config["reviewed_storage_manifest_sha256"],
        }
        import operational_admission as admission_module
        proof_hash = put(d / admission_module.STORAGE_PROOF_NAME, binding)
        approval = Admission(start, end, "Codex/Windows under Clayton supervision", True, True,
                              proof_hash, fixture_sha, paperclip, str(origin), str(engine),
                              str(d), str(scratch), d / "stop.marker")
        # Trust originates in the owner message for this session, the reviewed manifest/volume
        # pins checked by the parent, and the fresh exact-ID candidate validation above.
        authorization_sha = put(d / admission_module.APPROVAL_NAME, _request(approval, candidate))
        admission_module.TRUSTED_OPERATIONAL_APPROVAL_SHA256 = authorization_sha
        record("EXACT_CANDIDATE_ADMITTED", authorizationSha256=authorization_sha)
        def observe(phase, linux, written, host, cgroup):
            record("SAMPLE", phase=phase, linuxAvailableKiB=linux, bytesWritten=written, **cgroup,
                   windowsAvailableMiB=host.windows_bytes // 1024**2,
                   volumeAvailableMiB=[n // 1024**2 for n in host.volume_bytes],
                   paperclipHealth=host.health)

        phase = "SUPERVISE"
        status, state = run_approved(docker, candidate, approval, observe=observe)
        record("FIXTURE_RESULT", status=status, **state)
        return 0 if status == "FIXTURE_COMPLETED" else 2
    except (SafeAbort, ValueError, OSError, KeyError, TypeError) as error:
        proposed_reason = str(error) if isinstance(error, (SafeAbort, ValueError)) else ""
        primary = proposed_reason if re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", proposed_reason) else type(error).__name__
        record("PRIMARY_OUTCOME", phase=phase, reason=primary)
        raise
    finally:
        if cid is None:
            try:
                recovered = docker._capture("CANDIDATE_FIND_BY_NAME", nonce=nonce)
                if re.fullmatch(r"[a-f0-9]{64}", recovered) and recovered != paperclip:
                    cid = recovered
            except SafeAbort:
                pass
        if cid is not None:
            try:
                docker.terminate_exact(cid, nonce)
                snap = docker.candidate(cid, identity_only=True)
                verify_abort_identity(snap, cid, nonce)
                if snap["State"]["Running"]:
                    raise SafeAbort("CLEANUP_NOT_SAFE")
                try:
                    docker._capture("CANDIDATE_REMOVE", cid=cid, nonce=nonce, timeout=12)
                except SafeAbort:
                    # A client timeout does not cancel a removal already queued in the daemon.
                    deadline = monotonic() + 25
                    while True:
                        docker.confirm_local()
                        remaining = docker._capture(
                            "CANDIDATE_FIND_BY_ID", cid=cid, nonce=nonce,
                        )
                        if not remaining:
                            break
                        if remaining != cid or monotonic() >= deadline:
                            raise SafeAbort("CANDIDATE_CLEANUP_UNVERIFIED") from None
                        sleep(1)
                record("CANDIDATE_CLEANUP_CONFIRMED")
            except (SafeAbort, ValueError, KeyError, OSError):
                record("CANDIDATE_CLEANUP_UNVERIFIED", primaryReason=primary)
                if primary == "NONE":
                    raise SafeAbort("CANDIDATE_CLEANUP_UNVERIFIED") from None


if __name__ == "__main__":
    try:
        if REVIEWED_WINDOW_PERMIT_SHA256 is None:
            raise SafeAbort("REVIEWED_WINDOW_PERMIT_REQUIRED")
        sys.exit(main(json.load(sys.stdin)))
    except SafeAbort as error:
        record("BLOCKED_OR_ABORTED", reason=str(error))
        sys.exit(3)
    except (OSError, ValueError, KeyError, TypeError):
        record("BLOCKED_OR_ABORTED", reason="RUNTIME_PREFLIGHT_OR_TRANSPORT_ERROR")
        sys.exit(4)
