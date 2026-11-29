import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from halveth_nova.cli import main
from halveth_nova.leviathan.integration import aggregate
from halveth_nova.network_search import MAX_INDEX_BYTES
from test_network_search import public_document, public_index

try:
    from halveth_nova.leviathan.room import Room
except ModuleNotFoundError as error:
    if error.name != "cryptography":
        raise
    raise unittest.SkipTest("exchange tests require cryptography") from error


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.index = self.root / "search.json"
        self.index.write_bytes(public_index([public_document(), public_document("old", True)]))
        self.enterContext(patch.dict(os.environ, HALVETH_NETZ_PUBLIC_INDEX=str(self.index),
                                     HALVETH_LEVIATHAN_KEYS=str(self.root / "keys")))
        self.author = Room(self.root / "author")
        self.reader = Room(self.root / "reader")
        self.author.init("Same Alias")
        self.reader.init("Same Alias")
        sid = self.author.stage("study", "one", "GG24 original", "local only", b"first")["id"]
        self.parent = self.author.make("study")
        parent = self.reader.receive(self.parent)["drop"]
        self.reader.stage("response", "two", "GG24 reply", "local only", b"second",
                          links=["CONTRADICTS:" + parent + "/" + sid])
        self.child = self.reader.make("response", [parent])
        self.reader.receive(self.child)

    def search(self, **options):
        return aggregate("GG24", room=self.reader, public_index=self.index, **options)

    def test_receipt_fixes_only_the_drop_group_and_identity(self):
        first = self.search(at=1)
        last = self.search()
        self.assertEqual(first["groups"]["public"], last["groups"]["public"])
        self.assertEqual((first["groups"]["drops"]["matched"], last["groups"]["drops"]["matched"]), (1, 2))
        hits = last["groups"]["drops"]["hits"]
        self.assertEqual(len({h["room"] for h in hits}), 2)
        self.assertTrue(all(h["id"] == "drop:" + h["address"] for h in hits))
        public = last["groups"]["public"]["hits"][0]
        self.assertEqual((public["identityDomain"], public["engineId"]),
                         ("public_network", "public:" + public["id"]))
        self.assertEqual(self.search(include_historical=True)["groups"]["public"]["matched"], 2)

    def test_edge_states_are_as_received_in_scope_and_query(self):
        def edge(result):
            return result["groups"]["drops"]["relations"][0]
        self.assertEqual(edge(self.search())["targetState"], "VISIBLE")
        self.assertEqual(edge(self.search(room_scope="own"))["targetState"], "OUTSIDE_SELECTED_ROOM_SCOPE")
        limited = edge(self.search(limit=1))
        self.assertIn("OUTSIDE_QUERY_OR_LIMIT", (limited["sourceState"], limited["targetState"]))
        isolated = Room(self.root / "isolated")
        isolated.init("Receiver")
        isolated.receive(self.child)
        first = aggregate("GG24", room=isolated, source="drops", at=1)
        self.assertEqual(edge(first)["targetState"], "MISSING_AT_RECEIPT")
        isolated.receive(self.parent)
        self.assertEqual(first, aggregate("GG24", room=isolated, source="drops", at=1))
        self.assertEqual(edge(aggregate("GG24", room=isolated, source="drops"))["targetState"], "VISIBLE")

    def test_query_reads_only_selected_groups_and_preserves_local_files(self):
        def files():
            return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = files()
        with patch("socket.socket.connect", side_effect=AssertionError("network accessed")):
            self.assertEqual(self.search()["state"], "OK")
            with patch.object(Room, "connect", side_effect=AssertionError("private room accessed")):
                res = self.search(source="public")
                self.assertNotIn("drops", res["groups"])
                self.assertIsNone(res["context"]["observerRoom"])
            with patch("halveth_nova.leviathan.integration._public_group", side_effect=AssertionError("public read")):
                res = self.search(source="drops")
                self.assertNotIn("public", res["groups"])
                self.assertIsNone(res["context"]["publicSnapshotHash"])
        self.assertEqual(before, files())

    def test_partial_result_and_invalid_cli(self):
        for raw in (b"{}", b"x" * (MAX_INDEX_BYTES + 1)):
            self.index.write_bytes(raw)
            result = self.search()
            self.assertEqual((result["state"], result["groups"]["public"]["state"],
                              result["groups"]["drops"]["matched"]), ("PARTIAL", "ERROR", 2))
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(main(["--workspace", str(self.reader.store.root), "netz", "search", "GG24"]), 3)
            self.assertEqual(json.loads(output.getvalue()), result)
        self.index.unlink()
        self.assertIsNone(self.search()["context"]["publicSnapshotHash"])
        for invalid in (dict(limit=0), dict(limit=True), dict(at=-1), dict(room_scope="none"),
                        dict(source="bad"), dict(include_historical=1)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.search(**invalid)

    def test_saved_public_index_status_is_bounded_and_does_not_touch_the_room(self):
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        output = StringIO()
        with patch("socket.socket.connect", side_effect=AssertionError("network accessed")):
            with patch.object(Room, "connect", side_effect=AssertionError("room accessed")):
                with redirect_stdout(output):
                    self.assertEqual(main(["--workspace", str(self.reader.store.root), "netz", "status"]), 0)
        status = json.loads(output.getvalue())
        self.assertEqual(status["sourceMode"], "EXPLICIT_LOCAL_SNAPSHOT")
        self.assertEqual(status["source"], "SAVED_PUBLIC_INDEX")
        self.assertEqual(status["liveComparison"], "NOT_PERFORMED")
        self.assertEqual(status["documents"], 2)
        self.assertEqual(status["searchScope"], "PUBLIC_INDEX_DESCRIPTIONS_ONLY_NOT_REPOSITORY_FULL_TEXT")
        self.assertEqual(before, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_saved_public_index_status_rejects_invalid_snapshot_without_path_disclosure(self):
        self.index.write_bytes(b"{}")
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--workspace", str(self.reader.store.root), "netz", "status"]), 3)
        status = json.loads(output.getvalue())
        self.assertEqual((status["state"], status["error"]), ("ERROR", "PUBLIC_INDEX_SCHEMA_INVALID"))
        self.assertNotIn(str(self.index), output.getvalue())
