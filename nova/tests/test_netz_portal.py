"""The original room API and the NETZ contract share an existing loopback portal."""
import errno
import json
import os
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from test_network_search import public_index

try:
    from halveth_nova.leviathan import catalog, integration, portal
    from halveth_nova.leviathan.room import Room
except ModuleNotFoundError as error:
    if error.name != "cryptography":
        raise
    raise unittest.SkipTest("The portal uses the optional cryptography package") from error


class NetzPortalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.index = root / "search.json"
        keys = patch.dict(os.environ, HALVETH_LEVIATHAN_KEYS=str(root / "keys"),
                          HALVETH_NETZ_PUBLIC_INDEX=str(self.index))
        keys.start()
        self.addCleanup(keys.stop)
        self.room = Room(root / "workspace")
        self.room.init("Portaltest")
        self.room.stage("test", "one", "GG24 Quelle", "local research", b"source")
        self.room.receive(self.room.make("test"))
        self.index.write_bytes(public_index())
        self.server = portal.LocalServer(self.room, 0, public_index=self.index)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def get(self, path, *, authorised=True):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            headers = {"X-Leviathan-Session": self.server.token} if authorised else {}
            conn.request("GET", path, headers=headers)
            res = conn.getresponse()
            self.assertEqual(res.getheader("Cache-Control"), "no-store")
            return res.status, json.load(res)
        finally:
            conn.close()

    def test_canonical_grouped_snapshot_and_original_readback(self):
        expected = integration.aggregate("GG24", room=self.room, public_index=self.index, at=1)
        self.assertEqual(self.get("/api/netz/search?q=GG24&at=1"), (200, expected))
        self.assertEqual([expected["groups"][g]["matched"] for g in ("drops", "public")], [1, 1])
        self.assertEqual(self.get("/api/search?q=GG24&at=1"), (200, catalog.search(self.room, "GG24", at=1)))
        address = expected["groups"]["drops"]["hits"][0]["address"]
        self.assertEqual(self.get("/api/object?"+urlencode({"at":1,"address":address}))[1]["content"], "source")
        _, earlier = self.get("/api/netz/search?q=GG24&at=0")
        self.assertEqual(earlier["groups"]["drops"]["matched"], 0)
        self.assertEqual(earlier["groups"]["public"], expected["groups"]["public"])
        self.room.stage("two","two","GG24 Antwort","local research",b"second")
        self.room.receive(self.room.make("two"))
        self.assertEqual(self.get("/api/netz/search?q=GG24")[1]["context"]["receiptPosition"], 2)
        self.assertEqual(self.get("/api/netz/search?q=GG24&at=1"), (200, expected))

    def test_partial_public_failure_and_source_selection(self):
        self.index.write_bytes(b"{}")
        _, partial = self.get("/api/netz/search?q=GG24")
        self.assertEqual(partial["state"], "PARTIAL")
        self.assertEqual(partial["groups"]["drops"]["matched"], 1)
        self.assertEqual(partial["groups"]["public"]["state"], "ERROR")
        self.assertIsNone(partial["context"]["publicObservedAt"])
        _, only = self.get("/api/netz/search?q=GG24&source=drops&room_scope=own&limit=1")
        self.assertEqual(set(only["groups"]), {"drops"})
        self.assertEqual(only["state"], "OK")

    def test_rejects_duplicate_or_unrecognized_options(self):
        for query in ("q=GG24&q=GG24", "q=", "q=GG24&include_historical=maybe",
                      "q=GG24&public_index=alternate", "q=GG24&limit=101"):
            with self.subTest(query=query):
                self.assertEqual(self.get("/api/netz/search?" + query)[0], 400)

    def test_identity_advertises_integrated_portal(self):
        c = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            c.request("GET", "/api/identity", headers={"X-Leviathan-Session": self.server.token})
            response = c.getresponse()
            self.assertEqual(response.getheader("X-Leviathan-Search"), "halveth.local-integration.v1")
            self.assertEqual(set(json.load(response)), {"contract", "identity"})
        finally:
            c.close()

    def test_local_client_cannot_read_or_sign_without_owner_token(self):
        for path in ("/api/status", "/api/search", "/api/object", "/api/drop", "/api/identity"):
            with self.subTest(path=path):
                self.assertEqual(self.get(path, authorised=False)[0], 403)
        status, result = self.get("/api/status")
        self.assertEqual(status, 200)
        self.assertNotIn("session", result)
        body = json.dumps({"collection": "test", "parents": []}).encode()
        headers = {"Content-Type": "application/json", "Origin": self.server.origin}
        c = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            c.request("POST", "/api/create", body, headers)
            denied = c.getresponse()
            self.assertEqual(denied.status, 403)
            denied.read()
        finally:
            c.close()
        self.assertEqual(catalog.search(self.room)["snapshot"], 1)
        headers["X-Leviathan-Session"] = self.server.token
        c = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            c.request("POST", "/api/create", body, headers)
            allowed = c.getresponse()
            self.assertEqual(allowed.status, 200)
            self.assertEqual(json.load(allowed)["receipt"], 2)
        finally:
            c.close()

    def test_occupied_port_fails_closed_without_opening_existing_listener(self):
        busy = OSError(errno.EADDRINUSE, "existing listener")
        with patch.object(portal, "LocalServer", side_effect=busy), patch.object(portal.webbrowser,"open") as opener:
            with self.assertRaisesRegex(RuntimeError, "open --port 0"):
                portal.serve(self.room, self.server.server_port, True)
            opener.assert_not_called()

    def test_invalid_utf8_query_is_rejected(self):
        self.assertEqual(self.get("/api/search?q=%FF")[0], 400)
