"""Offline CAP-01 admission and abort checks. Does not call Docker."""
import ntpath
import re

FIXTURE_TARGET = "/fixture.cjs"
SCRATCH_TARGET = "/scratch"
MEMORY_LIMIT = 512 * 1024 * 1024
CONTAINER_ID = re.compile(r"[a-f0-9]{64}")
IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")
NONCE = re.compile(r"[a-f0-9]{32}")
LOCAL_PIPE = re.compile(r"npipe:/{2,}\./pipe/(?:docker_engine|dockerDesktopLinuxEngine)", re.I)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def windows_bind_key(path):
    """Normalize supported representations after the caller proved path locality."""
    require(isinstance(path, str), "BIND_PATH_REQUIRED")
    drive_alias = re.fullmatch(r"/(?:run/desktop/mnt/host|host_mnt)/([A-Za-z])/(.+)", path)
    if drive_alias:
        path = drive_alias.group(1) + ":/" + drive_alias.group(2)
    require(re.match(r"^[A-Za-z]:[/\\]", path), "LOCAL_WINDOWS_PATH_REQUIRED")
    require(not any(part in (".", "..") for part in re.split(r"[/\\]", path)), "AMBIGUOUS_PATH")
    return ntpath.normcase(ntpath.normpath(path))


def verify_abort_identity(snapshot, expected_id, expected_nonce):
    """Accept only the synthetic candidate previously created by this supervisor."""
    require(isinstance(expected_id, str) and CONTAINER_ID.fullmatch(expected_id), "FULL_ID_REQUIRED")
    require(isinstance(expected_nonce, str) and NONCE.fullmatch(expected_nonce), "NONCE_REQUIRED")
    require(snapshot["Id"] == expected_id, "IDENTITY_MISMATCH")
    require(snapshot["Config"]["Labels"].get("nex.cap01") == expected_nonce, "NONCE_MISMATCH")


def verify_candidate(snapshot, expected_id, expected_nonce, expected_image,
                     fixture_source, scratch_source, endpoint):
    """Check selected metadata from the candidate before sending the start signal."""
    require(isinstance(endpoint, str) and LOCAL_PIPE.fullmatch(endpoint), "NONLOCAL_ENDPOINT")
    verify_abort_identity(snapshot, expected_id, expected_nonce)
    require(isinstance(expected_image, str) and IMAGE_ID.fullmatch(expected_image), "PIN_REQUIRED")
    require(snapshot["Image"] == expected_image, "IMAGE_MISMATCH")
    host = snapshot["HostConfig"]
    config = snapshot["Config"]
    require(host["NetworkMode"] == "none" and not host.get("PortBindings")
            and not host.get("PublishAllPorts"), "NETWORK_OR_PORT_PRESENT")
    require(not host["Privileged"] and host["ReadonlyRootfs"] is True
            and set(host["CapDrop"]) == {"ALL"} and not host.get("CapAdd")
            and "no-new-privileges" in host["SecurityOpt"], "ISOLATION_MISMATCH")
    require(not any(host.get(k) for k in ("Devices", "DeviceRequests", "VolumesFrom",
                                           "Tmpfs", "Links")), "EXTRA_HOST_RESOURCE")
    require(host["PidMode"] in (None, "", "private") and host["IpcMode"] in (None, "", "private", "none")
            and host["UTSMode"] in (None, "", "private") and host["CgroupnsMode"] in (None, "", "private")
            and not host["GroupAdd"], "NAMESPACE_OR_GROUP_MISMATCH")
    require(host["NanoCpus"] == 1_000_000_000 and host["Memory"] == MEMORY_LIMIT
            and host["MemorySwap"] == MEMORY_LIMIT and host["PidsLimit"] == 64,
            "RESOURCE_LIMIT_MISMATCH")
    require(host["RestartPolicy"]["Name"] in ("no", "")
            and host["LogConfig"]["Type"] == "none", "LIFECYCLE_OR_LOGGING_MISMATCH")
    require(config["Entrypoint"] == ["node"] and config["Cmd"] == [FIXTURE_TARGET]
            and config["User"] == "65532:65532" and config["OpenStdin"] is True
            and config["Healthcheck"]["Test"] == ["NONE"], "ENTRYPOINT_OR_HEALTH_MISMATCH")
    mounts = snapshot["Mounts"]
    require(len(mounts) == 2, "EXTRA_MOUNT")
    by_target = {mount["Destination"]: mount for mount in mounts}
    require(set(by_target) == {FIXTURE_TARGET, SCRATCH_TARGET}, "MOUNT_TARGET_MISMATCH")
    for target, expected, writable in (
        (FIXTURE_TARGET, fixture_source, False),
        (SCRATCH_TARGET, scratch_source, True),
    ):
        mount = by_target[target]
        require(mount["Type"] == "bind" and mount["RW"] is writable,
                "MOUNT_TYPE_OR_MODE_MISMATCH")
        require(windows_bind_key(mount["Source"]) == windows_bind_key(expected),
                "MOUNT_SOURCE_MISMATCH")
