"""Selected Windows and Docker metadata for a previously admitted CAP-01 target."""
from __future__ import annotations

import ctypes
import json
from ctypes import wintypes
from pathlib import Path
import re
import stat
from time import monotonic

if __package__:
    from .supervisor_runner import HostRead, SafeAbort
else:
    from supervisor_runner import HostRead, SafeAbort

REPARSE_POINT = 0x400


class MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.DWORD), ("memory_load", wintypes.DWORD),
        ("total_phys", ctypes.c_uint64), ("avail_phys", ctypes.c_uint64),
        ("total_page", ctypes.c_uint64), ("avail_page", ctypes.c_uint64),
        ("total_virtual", ctypes.c_uint64), ("avail_virtual", ctypes.c_uint64),
        ("avail_extended_virtual", ctypes.c_uint64),
    ]


def checked_directory(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute() or not re.fullmatch(r"[A-Za-z]:", p.drive):
        raise SafeAbort("WINDOWS_DIRECTORY_NOT_LOCAL")
    if ".." in p.parts:
        raise SafeAbort("WINDOWS_DIRECTORY_AMBIGUOUS")
    for ancestor in (p, *p.parents):
        data = ancestor.lstat()
        if not stat.S_ISDIR(data.st_mode) or data.st_file_attributes & REPARSE_POINT:
            raise SafeAbort("WINDOWS_DIRECTORY_UNSAFE")
    return p


def windows_memory_bytes() -> int:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    fn = kernel.GlobalMemoryStatusEx
    fn.argtypes = [ctypes.POINTER(MemoryStatus)]
    fn.restype = wintypes.BOOL
    state = MemoryStatus(length=ctypes.sizeof(MemoryStatus))
    if not fn(ctypes.byref(state)):
        raise SafeAbort("WINDOWS_MEMORY_UNAVAILABLE")
    return state.avail_phys


def fixed_volume_free_bytes(directory: Path) -> int:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes = [wintypes.LPCWSTR]
    drive_type.restype = wintypes.UINT
    if drive_type(directory.anchor) != 3:
        raise SafeAbort("WINDOWS_VOLUME_NOT_FIXED")
    fn = kernel.GetDiskFreeSpaceExW
    ptr = ctypes.POINTER(ctypes.c_uint64)
    fn.argtypes = [wintypes.LPCWSTR, ptr, ptr, ptr]
    fn.restype = wintypes.BOOL
    available = ctypes.c_uint64()
    free = ctypes.c_uint64()
    if not fn(str(directory), ctypes.byref(available), None, ctypes.byref(free)):
        raise SafeAbort("WINDOWS_DISK_UNAVAILABLE")
    return min(free.value, available.value)


class HostSampler:
    def __init__(self, docker, paperclip_id: str, volumes: tuple[str, ...]):
        if not re.fullmatch(r"[a-f0-9]{64}", paperclip_id):
            raise SafeAbort("PAPERCLIP_NOT_IDENTIFIED")
        if len(volumes) != 3:
            raise SafeAbort("ALL_VOLUME_ROLES_REQUIRED")
        self.docker = docker
        self.paperclip_id = paperclip_id
        self.volumes = tuple(checked_directory(p) for p in volumes)

    def __call__(self):
        began = monotonic()
        self.docker.confirm_local()
        data = json.loads(self.docker._capture(
            "PAPERCLIP_TELEMETRY_INSPECT", cid=self.paperclip_id,
        ))
        identity = (data["id"], data["name"], data["project"], data["service"], data["running"])
        expected = (self.paperclip_id, "/nexlabs-paperclip-paperclip-1",
                    "nexlabs-paperclip", "paperclip", True)
        if identity != expected:
            raise SafeAbort("PAPERCLIP_IDENTITY_CHANGED")
        health = data["health"]
        return HostRead(began, windows_memory_bytes(),
                        tuple(fixed_volume_free_bytes(p) for p in self.volumes), health)

def volume_identity_sha256(path: str) -> str:
    """Return a digest of the current Windows volume identity, never its raw identifier."""
    import hashlib
    directory = checked_directory(path)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    volume_root = ctypes.create_unicode_buffer(1024)
    root_fn = kernel.GetVolumePathNameW
    root_fn.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    root_fn.restype = wintypes.BOOL
    if not root_fn(str(directory), volume_root, len(volume_root)):
        raise SafeAbort("VOLUME_ROOT_UNKNOWN")
    identifier = ctypes.create_unicode_buffer(128)
    name_fn = kernel.GetVolumeNameForVolumeMountPointW
    name_fn.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    name_fn.restype = wintypes.BOOL
    if not name_fn(volume_root.value, identifier, len(identifier)) or not identifier.value:
        raise SafeAbort("VOLUME_IDENTITY_UNKNOWN")
    return hashlib.sha256(identifier.value.casefold().encode("utf-8")).hexdigest()

