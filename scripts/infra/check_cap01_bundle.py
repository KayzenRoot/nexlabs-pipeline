"""Verify a reviewed CAP-01 bundle without executing any of its files."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat


MANIFEST = 'manifesto-correcao-watchdog.json'
INVOKER = 'invoke-cap01-next-window.ps1'
MEMBERS = frozenset({
    'launch-authorized-window.py', 'fixture.cjs', 'supervisor_runner.py',
    'supervisor_guards.py', 'supervisor_policy.py', 'windows_telemetry.py',
    'operational_admission.py', 'test_supervisor_offline.py',
    'test_cap01_launcher_operations.py', 'validacao-watchdog.txt',
})
SOURCE_BOUND_PATHS = {
    'launch-authorized-window.py': 'scripts/infra/cap01/launch-authorized-window.py',
    'supervisor_runner.py': 'scripts/infra/cap01/supervisor_runner.py',
    'supervisor_guards.py': 'scripts/infra/cap01/supervisor_guards.py',
    'supervisor_policy.py': 'scripts/infra/cap01/supervisor_policy.py',
    'windows_telemetry.py': 'scripts/infra/cap01/windows_telemetry.py',
    'test_cap01_launcher_operations.py': 'tests/test_cap01_launcher_operations.py',
}
SOURCE_BOUND_MEMBERS = frozenset(SOURCE_BOUND_PATHS)


def is_local_windows_path(path, drive_type):
    if (not path.is_absolute() or not re.fullmatch(r'[a-zA-Z]:', path.drive) or
            any(part in {'.', '..'} or ':' in part or part.endswith((' ', '.')) for part in path.parts[1:])):
        return False
    return drive_type(path.anchor) in {2, 3}  # Removable or fixed.


def validate_directory(directory):
    if os.name == 'nt':
        import ctypes

        drive_type = ctypes.WinDLL('kernel32').GetDriveTypeW
        drive_type.argtypes = [ctypes.c_wchar_p]
        drive_type.restype = ctypes.c_uint
        if not is_local_windows_path(PureWindowsPath(directory), drive_type):
            raise ValueError('LOCAL_BUNDLE_DIRECTORY_REQUIRED')
    if not directory.is_absolute() or '..' in directory.parts:
        raise ValueError('LOCAL_BUNDLE_DIRECTORY_REQUIRED')
    for parent in [*reversed(directory.parents), directory]:
        metadata = parent.lstat()
        if not stat.S_ISDIR(metadata.st_mode) or is_reparse(metadata):
            raise ValueError('INVALID_BUNDLE_DIRECTORY')


def is_reparse(metadata):
    return bool(getattr(metadata, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def read_artifact(path):
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or is_reparse(metadata) or metadata.st_size > 1024 * 1024:
        raise ValueError('INVALID_ARTIFACT')
    with path.open('rb') as stream:
        data = stream.read(1024 * 1024 + 1)
    if len(data) > 1024 * 1024:
        raise ValueError('INVALID_ARTIFACT')
    return data


def verify_bundle(directory, base, manifest_sha256, invoker_sha256, source_root):
    validate_directory(directory)
    source_root = Path(source_root)
    if not source_root.is_absolute() or '..' in source_root.parts:
        raise ValueError('SOURCE_ROOT_REQUIRED')
    if {entry.name for entry in directory.iterdir()} != MEMBERS | {MANIFEST, INVOKER}:
        raise ValueError('UNEXPECTED_BUNDLE_CONTENTS')
    manifest_bytes = read_artifact(directory / MANIFEST)
    if hashlib.sha256(manifest_bytes).hexdigest() != manifest_sha256:
        raise ValueError('MANIFEST_DIGEST_MISMATCH')
    manifest = json.loads(manifest_bytes)
    if not isinstance(manifest, dict) or manifest.get('task') != 'NLE-INFRA-WO-003/CAP-01':
        raise ValueError('INVALID_MANIFEST')
    files = manifest.get('files')
    embedded_base = manifest.get('head')
    if (not isinstance(files, dict) or files.keys() != MEMBERS or
            not isinstance(embedded_base, str) or not re.fullmatch(r'[a-f0-9]{40}', embedded_base)):
        raise ValueError('INVALID_MANIFEST')
    for name, expected in sorted({**files, INVOKER: invoker_sha256}.items()):
        if hashlib.sha256(read_artifact(directory / name)).hexdigest() != expected:
            raise ValueError('ARTIFACT_DIGEST_MISMATCH:' + name)
    for name in sorted(SOURCE_BOUND_MEMBERS):
        bundled = read_artifact(directory / name)
        source = read_artifact(source_root / SOURCE_BOUND_PATHS[name])
        if bundled != source:
            raise ValueError('PACKAGE_SOURCE_MISMATCH:' + name)
    return {
        'integrity': 'PASS', 'artifacts_checked': len(files) + 1,
        'source_binding': 'PASS', 'base': embedded_base, 'expected_base': base,
        'status': 'MATCH' if embedded_base == base else 'STALE_BASE',
        'load': 'NOT_RUN',
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--base', required=True)
    parser.add_argument('--manifest-sha256', required=True)
    parser.add_argument('--invoker-sha256', required=True)
    args = parser.parse_args()
    if os.name != 'nt':
        parser.error('CAP-01 local drive verification requires Windows')
    if not re.fullmatch(r'[a-f0-9]{40}', args.base) or not all(
        re.fullmatch(r'[a-f0-9]{64}', value) for value in (args.manifest_sha256, args.invoker_sha256)
    ):
        parser.error('Expected lowercase commit and SHA-256 digests')
    try:
        source_root = Path(__file__).resolve().parents[2]
        result = verify_bundle(
            args.bundle, args.base, args.manifest_sha256, args.invoker_sha256,
            source_root=source_root,
        )
    except (OSError, UnicodeError, json.JSONDecodeError):
        result = {'status': 'INVALID_OR_UNREADABLE_BUNDLE', 'load': 'NOT_RUN'}
    except ValueError as error:
        result = {'status': str(error), 'load': 'NOT_RUN'}
    print(json.dumps(result, sort_keys=True))
    return 0 if result['status'] == 'MATCH' else 2


if __name__ == '__main__':
    raise SystemExit(main())
