import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from lifecycle.manifest import InvalidRelease, load, make_manifest, unpack_archive, validate, verify_archive, version_key


class ManifestTests(unittest.TestCase):
    def manifest(self, directory):
        archive = directory / "banira-v0.3.0.tar.gz"
        archive.write_bytes(b"bundle")
        manifest = make_manifest("v0.3.0", "0" * 64, "2026-12-08T00:00:00Z", "92530ab46fa1", archive)
        return archive, manifest

    def test_semver(self):
        tags = ["v0.10.0", "v0.9.0", "v0.10.0-rc.10", "v0.10.0-rc.9"]
        self.assertEqual(sorted(tags, key=version_key), [tags[1], tags[3], tags[2], tags[0]])
        for tag in ("latest", "v01.2.0", "v0.2.0-rc.01", "v0.2.0/other"):
            with self.assertRaises(InvalidRelease):
                version_key(tag)

    def test_archive_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive, manifest = self.manifest(Path(tmp))
            self.assertEqual(load(json.dumps(manifest).encode()), manifest)
            verify_archive(archive, manifest)
            archive.write_bytes(b"broken")
            with self.assertRaises(InvalidRelease):
                verify_archive(archive, manifest)

    def test_unknown_version_and_untrusted_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, manifest = self.manifest(Path(tmp))
            for change in ({"schemaVersion": True}, {"schemaVersion": 2}, {"channel": "prerelease"},
                           {"upgrade": {"command": "local"}}, {"sourceCommit": []}, {"downloadUrl": "invalid"}):
                with self.subTest(change=change), self.assertRaises(InvalidRelease):
                    validate({**manifest, **change})
            with self.assertRaises(InvalidRelease):
                validate(manifest, require_images=True)
            with self.assertRaises(InvalidRelease):
                load(b'{"schemaVersion":1,"schemaVersion":2}')

    def test_extract_regular_files_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            archive = parent / "bad.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                member = tarfile.TarInfo("banira-v0.3.0/release-version")
                member.size = 6
                output.addfile(member, io.BytesIO(b"v0.3.0"))
                member = tarfile.TarInfo("banira-v0.3.0/other")
                member.type = tarfile.SYMTYPE
                member.linkname = "/tmp"
                output.addfile(member)
            with self.assertRaises(InvalidRelease):
                unpack_archive(archive, parent, "v0.3.0")
