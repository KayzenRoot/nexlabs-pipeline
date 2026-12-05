import hashlib
import json
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts.infra.check_cap01_bundle import (
    INVOKER, MANIFEST, MEMBERS, SOURCE_BOUND_MEMBERS,
    is_local_windows_path, verify_bundle,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Cap01BundleTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.bundle = root / 'bundle'
        self.bundle.mkdir()
        self.source_root = root / 'repo'
        source_dir = self.source_root / 'scripts' / 'infra' / 'cap01'
        source_dir.mkdir(parents=True)
        test_source_dir = self.source_root / 'tests'
        test_source_dir.mkdir(parents=True)
        self.base = 'a' * 40
        self.manifest = {'task': 'NLE-INFRA-WO-003/CAP-01', 'head': self.base, 'files': {}}
        for name in MEMBERS | {INVOKER}:
            payload = name.encode()
            (self.bundle / name).write_bytes(payload)
            if name in MEMBERS:
                self.manifest['files'][name] = digest(payload)
            if name in SOURCE_BOUND_MEMBERS:
                source_path = (
                    test_source_dir / name
                    if name == 'test_cap01_launcher_operations.py'
                    else source_dir / name
                )
                source_path.write_bytes(payload)
        self.seal_manifest()

    def seal_manifest(self):
        payload = json.dumps(self.manifest).encode()
        (self.bundle / MANIFEST).write_bytes(payload)
        self.manifest_hash = digest(payload)

    def verify(self, base=None):
        return verify_bundle(
            self.bundle, base or self.base, self.manifest_hash,
            digest(INVOKER.encode()), source_root=self.source_root,
        )

    def test_exact_base_and_artifacts_match(self):
        self.assertEqual(self.verify()['status'], 'MATCH')
        self.assertEqual(self.verify()['source_binding'], 'PASS')
        self.assertEqual(self.verify()['artifacts_checked'], 11)
        self.assertEqual(self.verify()['load'], 'NOT_RUN')

    def test_self_consistent_manifest_cannot_pin_divergent_supervisor(self):
        name = 'supervisor_runner.py'
        payload = b'different supervisor source'
        (self.bundle / name).write_bytes(payload)
        self.manifest['files'][name] = digest(payload)
        self.seal_manifest()
        with self.assertRaisesRegex(ValueError, 'PACKAGE_SOURCE_MISMATCH:supervisor_runner.py'):
            self.verify()

    def test_self_consistent_manifest_cannot_pin_divergent_launcher_or_telemetry(self):
        for name in (
            'launch-authorized-window.py',
            'windows_telemetry.py',
            'test_cap01_launcher_operations.py',
        ):
            with self.subTest(source=name):
                payload = b'different package source'
                (self.bundle / name).write_bytes(payload)
                self.manifest['files'][name] = digest(payload)
                self.seal_manifest()
                with self.assertRaisesRegex(ValueError, 'PACKAGE_SOURCE_MISMATCH:' + name):
                    self.verify()
                original = name.encode()
                (self.bundle / name).write_bytes(original)
                self.manifest['files'][name] = digest(original)
                self.seal_manifest()

    def test_old_base_is_distinct_from_corrupt_artifacts(self):
        result = self.verify('b' * 40)
        self.assertEqual(result['integrity'], 'PASS')
        self.assertEqual(result['status'], 'STALE_BASE')

    def test_invoker_tampering_fails(self):
        (self.bundle / INVOKER).write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'ARTIFACT_DIGEST_MISMATCH'):
            self.verify()

    def test_unexpected_manifest_path_fails(self):
        self.manifest['files']['../other'] = digest(b'other')
        self.seal_manifest()
        with self.assertRaisesRegex(ValueError, 'INVALID_MANIFEST'):
            self.verify()

    def test_unpinned_manifest_fails(self):
        (self.bundle / MANIFEST).write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'MANIFEST_DIGEST_MISMATCH'):
            self.verify()

    def test_unlisted_file_in_bundle_fails(self):
        (self.bundle / 'unlisted.py').touch()
        with self.assertRaisesRegex(ValueError, 'UNEXPECTED_BUNDLE_CONTENTS'):
            self.verify()

    def test_unc_and_drive_relative_never_query_drive_type(self):
        drive_type = Mock(return_value=3)
        for raw in (r'\\host\share\bundle', r'C:bundle', r'C:\parent\..\bundle'):
            with self.subTest(raw=raw):
                self.assertFalse(is_local_windows_path(PureWindowsPath(raw), drive_type))
        drive_type.assert_not_called()

    def test_mapped_drive_is_rejected(self):
        drive_type = Mock(return_value=4)
        self.assertFalse(is_local_windows_path(PureWindowsPath(r'Z:\bundle'), drive_type))
        drive_type.assert_called_once_with('Z:\\')

    def test_rejected_directory_never_reads_manifest(self):
        with patch('scripts.infra.check_cap01_bundle.read_artifact') as read:
            with self.assertRaisesRegex(ValueError, 'LOCAL_BUNDLE_DIRECTORY_REQUIRED'):
                verify_bundle(
                    Path('relative'), self.base, self.manifest_hash,
                    digest(INVOKER.encode()), source_root=self.source_root,
                )
        read.assert_not_called()
