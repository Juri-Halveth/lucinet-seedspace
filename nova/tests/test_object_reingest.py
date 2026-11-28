"""Re-ingestion must bind retained source identities to the bytes actually stored."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from halveth_nova.store import NovaStore


class ObjectReingestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = NovaStore(self.tmp.name)
        self.store.init("object-reingest")

    def test_corrupt_old_object_cannot_replace_valid_current_selection(self):
        old = self.store.ingest_bytes("source.txt", b"alpha")
        current = self.store.ingest_bytes("source.txt", b"bravo")
        path = self.store.objects / old["digest"]
        path.write_bytes(b"omega")  # Same length, wrong bytes.
        sources = self.store.sources_path.read_bytes()
        events = self.store.source_events_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "SOURCE_OBJECT_BYTES_CHANGED"):
            self.store.ingest_bytes("source.txt", b"alpha")

        self.assertEqual(self.store.sources_path.read_bytes(), sources)
        self.assertEqual(self.store.source_events_path.read_bytes(), events)
        self.assertEqual(self.store.status_map()[current["source_id"]]["status"], "active")
        self.assertEqual(path.read_bytes(), b"omega")

    def test_deduplication_cannot_record_another_source_over_corrupt_bytes(self):
        row = self.store.ingest_bytes("first.txt", b"alpha")
        (self.store.objects / row["digest"]).write_bytes(b"omega")
        sources = self.store.sources_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "SOURCE_OBJECT_BYTES_CHANGED"):
            self.store.ingest_bytes("second.txt", b"alpha")

        self.assertEqual(self.store.sources_path.read_bytes(), sources)

    def test_missing_known_object_is_restored_from_the_received_exact_bytes(self):
        old = self.store.ingest_bytes("source.txt", b"alpha")
        current = self.store.ingest_bytes("source.txt", b"bravo")
        path = self.store.objects / old["digest"]
        path.unlink()

        restored = self.store.ingest_bytes("source.txt", b"alpha")

        self.assertEqual(restored["source_id"], old["source_id"])
        self.assertFalse(restored["created"])
        self.assertEqual(path.read_bytes(), b"alpha")
        self.assertEqual(self.store.status_map()[current["source_id"]]["status"], "superseded")
        self.assertEqual(self.store.status_map()[old["source_id"]]["status"], "active")
        self.assertTrue(self.store.verify()["ok"])

    def test_object_directory_cannot_be_used_as_a_deduplicated_blob(self):
        row = self.store.ingest_bytes("source.txt", b"alpha")
        path = self.store.objects / row["digest"]
        path.unlink()
        path.mkdir()
        sources = self.store.sources_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "SOURCE_OBJECT_NOT_REGULAR"):
            self.store.ingest_bytes("second.txt", b"alpha")

        self.assertEqual(self.store.sources_path.read_bytes(), sources)

    def test_object_link_is_rejected_without_touching_its_target(self):
        row = self.store.ingest_bytes("source.txt", b"alpha")
        path = self.store.objects / row["digest"]
        target = Path(self.tmp.name) / "external.txt"
        target.write_bytes(b"alpha")
        path.unlink()
        try:
            path.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links unavailable in this environment")
        sources = self.store.sources_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "SOURCE_OBJECT_NOT_REGULAR"):
            self.store.ingest_bytes("second.txt", b"alpha")

        self.assertEqual(self.store.sources_path.read_bytes(), sources)
        self.assertEqual(target.read_bytes(), b"alpha")

    def test_restore_does_not_write_through_a_linked_object_directory(self):
        row = self.store.ingest_bytes("source.txt", b"alpha")
        (self.store.objects / row["digest"]).unlink()
        external = Path(self.tmp.name) / "external-objects"
        self.store.objects.rename(external)
        try:
            self.store.objects.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links unavailable in this environment")
        sources = self.store.sources_path.read_bytes()

        with self.assertRaisesRegex(ValueError, "SOURCE_OBJECT_PATH_UNSAFE"):
            self.store.ingest_bytes("source.txt", b"alpha")

        self.assertEqual(self.store.sources_path.read_bytes(), sources)
        self.assertEqual(list(external.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
