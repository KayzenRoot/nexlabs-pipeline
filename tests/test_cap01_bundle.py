import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.infra.check_cap01_bundle import INVOKER, MANIFEST, MEMBERS, verify_bundle


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Cap01BundleTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.bundle = Path(temporary.name)
        self.base = 'a' * 40
        self.manifest = {'task': 'NLE-INFRA-WO-003/CAP-01', 'head': self.base, 'files': {}}
        for name in MEMBERS | {INVOKER}:
            payload = name.encode()
            (self.bundle / name).write_bytes(payload)
            if name in MEMBERS:
                self.manifest['files'][name] = digest(payload)
        self.seal_manifest()

    def seal_manifest(self):
        payload = json.dumps(self.manifest).encode()
        (self.bundle / MANIFEST).write_bytes(payload)
        self.manifest_hash = digest(payload)

    def verify(self, base=None):
        return verify_bundle(self.bundle, base or self.base, self.manifest_hash, digest(INVOKER.encode()))

    def test_exact_base_and_artifacts_match(self):
        self.assertEqual(self.verify()['status'], 'MATCH')
        self.assertEqual(self.verify()['artifacts_checked'], 10)
        self.assertEqual(self.verify()['load'], 'NOT_RUN')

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
