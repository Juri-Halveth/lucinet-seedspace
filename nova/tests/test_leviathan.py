"""Offline contracts with synthetic keys, files, peers and notifications."""
import io
import hashlib
import json
import os
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import warnings
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
except ModuleNotFoundError as exc:
    if exc.name != "cryptography":
        raise
    raise unittest.SkipTest("LEVIATHAN exchange tests require the optional cryptography package") from exc
from halveth_nova.leviathan import catalog, packet, portal
from halveth_nova.leviathan.room import Room


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        e = patch.dict(os.environ, HALVETH_LEVIATHAN_KEYS=str(self.root/"keys"))
        e.start()
        self.addCleanup(e.stop)
        self.a = Room(self.root/"a")
        self.b = Room(self.root/"b")
        self.ia = self.a.init("Alpha")
        self.ib = self.b.init("Beta")
        self.sid = self.a.stage("demo", "one", "Probe", "local research",
                                b"unique-text-591", kind="dataset")["id"]
        self.data = self.a.make("demo")
        self.p = packet.decode(self.data)
        self.key = Ed25519PrivateKey.from_private_bytes((self.a.keyring/(self.ia["room"]+".key")).read_bytes())

    def test_exact_signature_identity_and_compression(self):
        import hashlib
        # Noncanonical but valid signed bytes must be verified in the original representation.
        raw = json.dumps(self.p.manifest, ensure_ascii=True, indent=3).encode()
        sig = self.key.sign(raw)
        d1 = packet.encode(raw, sig, self.p.payloads, zipfile.ZIP_STORED)
        d2 = packet.encode(raw, sig, self.p.payloads, zipfile.ZIP_DEFLATED)
        self.assertNotEqual(d1, d2)
        self.assertEqual(self.b.receive(d1)["drop"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.b.receive(d2)["state"], "already-present")
        self.assertEqual(packet.decode(self.b.repack(hashlib.sha256(raw).hexdigest())).raw, raw)

    def test_stored_member_sizes_must_agree_before_reading(self):
        stored = packet.encode(self.p.raw, self.p.signature, self.p.payloads, zipfile.ZIP_STORED)
        with zipfile.ZipFile(io.BytesIO(stored)) as archive:
            infos = archive.infolist()
        member = infos[0]
        for difference in (-1, 1):
            with self.subTest(difference=difference):
                member.compress_size = member.file_size + difference
                with (
                    patch.object(zipfile.ZipFile, "infolist", return_value=infos),
                    patch.object(zipfile.ZipFile, "open", side_effect=AssertionError("unexpected read")),
                ):
                    with self.assertRaisesRegex(ValueError, "inconsistent stored member sizes"):
                        packet.decode(stored)

    def test_inspection_and_key_status_are_separate(self):
        r = self.b.receive(self.data, inspect=True)
        self.assertEqual((r["state"], r["signature"], r["key"]), ("inspected","valid","unassigned"))
        self.assertEqual(catalog.search(self.b)["snapshot"], 0)
        self.b.pin(self.ia["publisher"])
        self.assertEqual(self.b.receive(self.data)["key"], "known")
        self.assertFalse(self.a.store.sources() == self.b.store.sources())

    def test_corrupt_payload_and_signature_do_not_write(self):
        digest, data = next(iter(self.p.payloads.items()))
        with self.assertRaisesRegex(ValueError,"digest mismatch"):
            self.b.receive(packet.encode(self.p.raw,self.p.signature,{digest:b"?"+data[1:]}))
        with self.assertRaisesRegex(ValueError,"signature"):
            self.b.receive(packet.encode(self.p.raw,bytes(64),self.p.payloads))
        self.assertEqual(catalog.search(self.b)["snapshot"], 0)

    def test_same_length_stored_corruption_is_unavailable_and_redelivery_fails_closed(self):
        self.b.receive(self.data)
        digest, original = next(iter(self.p.payloads.items()))
        altered = b"evil__" + b"x" * (len(original) - 6)
        self.assertEqual(len(altered), len(original))
        with self.b.connect(writing=True) as db:
            db.execute("UPDATE blobs SET data=? WHERE id=?", (altered, digest))
        state = catalog.search(self.b)
        self.assertEqual(state["snapshot"], 1)
        self.assertFalse(state["drops"][0]["complete"])
        self.assertIn("object:" + digest, state["drops"][0]["missing"])
        self.assertFalse(state["hits"][0]["available"])
        self.assertEqual(catalog.search(self.b, "evil__")["matched"], 0)
        with self.assertRaisesRegex(ValueError, "stored object integrity failure"):
            catalog.read_object(self.b, self.p.id + "/" + self.sid)
        with self.assertRaisesRegex(ValueError, "stored object integrity failure"):
            self.b.receive(self.data)
        self.assertEqual(catalog.search(self.b)["snapshot"], 1)

    def test_unlisted_zip_gap_is_rejected_before_portable_packing(self):
        end = len(self.data) - 22
        offset = struct.unpack_from("<L", self.data, end + 16)[0]
        extra = b"UNDECLARED_HIDDEN_BYTES_IN_ENVELOPE"
        gapped = bytearray(self.data[:offset] + extra + self.data[offset:])
        struct.pack_into("<L", gapped, len(gapped) - 22 + 16, offset + len(extra))
        with self.assertRaisesRegex(ValueError, "unlisted ZIP local bytes"):
            packet.decode(bytes(gapped))
        starter = self.root / "gapped.hlv"
        starter.write_bytes(gapped)
        bundle = self.root / "unlisted.zip"
        packer = Path(__file__).resolve().parents[1] / "examples/leviathan/pack_client.py"
        packed = subprocess.run([sys.executable, "-B", str(packer), str(starter), str(bundle)],
                                cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertNotEqual(packed.returncode, 0)
        self.assertFalse(bundle.exists())

    def test_trailing_bytes_inside_declared_deflate_stream_are_rejected(self):
        with zipfile.ZipFile(io.BytesIO(self.data)) as archive:
            member = max(archive.infolist(), key=lambda info: info.header_offset)
            self.assertEqual(member.compress_type, zipfile.ZIP_DEFLATED)
            self.assertEqual(archive.read(member), next(iter(self.p.payloads.values())))
        name_size, extra_size = struct.unpack_from("<2H", self.data, member.header_offset + 26)
        compressed_end = member.header_offset + 30 + name_size + extra_size + member.compress_size
        central_offset = struct.unpack_from("<L", self.data, len(self.data) - 22 + 16)[0]
        extra = b"UNLISTED_AFTER_DEFLATE"
        changed = bytearray(self.data[:compressed_end] + extra + self.data[compressed_end:])
        struct.pack_into("<L", changed, member.header_offset + 18, member.compress_size + len(extra))
        cursor = central_offset + len(extra)
        while cursor < len(changed) - 22:
            name_len, extra_len, comment_len = struct.unpack_from("<3H", changed, cursor + 28)
            name = changed[cursor+46:cursor+46+name_len].decode("ascii")
            if name == member.filename:
                struct.pack_into("<L", changed, cursor + 20, member.compress_size + len(extra))
                break
            cursor += 46 + name_len + extra_len + comment_len
        else:
            self.fail("central ZIP member not found")
        struct.pack_into("<L", changed, len(changed) - 22 + 16, central_offset + len(extra))
        with zipfile.ZipFile(io.BytesIO(changed)) as archive:
            self.assertEqual(archive.read(member.filename), next(iter(self.p.payloads.values())))
        with self.assertRaisesRegex(ValueError, "unlisted compressed member bytes"):
            packet.decode(bytes(changed))

    def test_duplicate_json_unsupported_contract_and_time(self):
        raw = self.p.raw.replace(b'{"authored_at":', b'{"type":"publication","authored_at":', 1)
        with self.assertRaisesRegex(ValueError,"duplicate JSON"):
            self.b.receive(packet.encode(raw,self.key.sign(raw),self.p.payloads))
        for k,v in (("contract","future-format"),("authored_at","yesterday"),("public_key","")):
            with self.subTest(k=k), self.assertRaises(ValueError):
                packet.check_manifest({**self.p.manifest, k:v})

    def test_archive_members_limits_and_rejected_names(self):
        for unexpected, mode in [("another/path.txt",stat.S_IFREG),("ed25519.sig",stat.S_IFREG),
                                 ("objects/"+"a"*64,stat.S_IFLNK)]:
            buf=io.BytesIO(self.data)
            with warnings.catch_warnings(), zipfile.ZipFile(buf,"a") as z:
                warnings.simplefilter("ignore",UserWarning)
                entry=zipfile.ZipInfo(unexpected);entry.external_attr=mode<<16
                z.writestr(entry,b"a")
            with self.subTest(unexpected=unexpected), self.assertRaises(ValueError):
                self.b.receive(buf.getvalue())
        with self.assertRaises(ValueError):
            self.b.receive(bytes(packet.MAX_PACKET+1))
        self.assertEqual(catalog.search(self.b)["snapshot"],0)

    def test_late_payload_is_atomic_and_historical(self):
        thin = packet.encode(self.p.raw,self.p.signature,{})
        first=self.b.receive(thin)
        self.assertTrue(first["missing_payloads"])
        old=catalog.search(self.b)
        self.assertFalse(old["drops"][0]["complete"])
        self.assertFalse(old["hits"][0]["available"])
        self.assertEqual(self.b.receive(self.data)["state"],"supplemented")
        self.assertTrue(catalog.search(self.b)["hits"][0]["available"])
        self.assertEqual(catalog.search(self.b,at=old["snapshot"]),old)
        self.assertFalse(catalog.read_object(self.b,self.p.id+"/"+self.sid,old["snapshot"])["available"])
        self.assertEqual(self.b.receive(thin)["state"],"already-present")

    def test_missing_parent_relation_and_reordering(self):
        self.a.receive(self.data)
        self.a.stage("follow","two","Next","test", b"child", links=["REFERENCES:"+self.p.id+"/"+self.sid])
        child=self.a.make("follow")
        a=self.b.receive(child)
        self.assertEqual(a["direct_missing_parents"],[self.p.id])
        initial=catalog.search(self.b)
        self.assertIn("drop:"+self.p.id, initial["drops"][0]["missing"])
        self.a.receive(child)
        self.b.receive(self.data)
        sa,sb=[catalog.search(r) for r in (self.a,self.b)]
        self.assertEqual([(h["origin"],h["sha256"]) for h in sa["hits"]], [(h["origin"],h["sha256"]) for h in sb["hits"]])
        self.assertEqual(sa["relations"],sb["relations"])
        self.assertTrue(all(d["complete"] for d in sb["drops"]))
        self.assertEqual(catalog.search(self.b,at=1),initial)

    def test_local_relation_binds_this_edition_and_preserves_previous_receipt(self):
        self.b.receive(self.data)
        before = catalog.search(self.b)
        sid = self.a.stage("demo", "two", "Auswertung", "test", b"result",
                           links=["DERIVED_FROM:@" + self.sid])["id"]
        data = self.a.make("demo")
        edition = packet.decode(data)
        self.assertEqual(edition.manifest["parents"], [])
        self.assertEqual(edition.manifest["relations"], [
            {"source": sid, "predicate": "DERIVED_FROM", "target_drop": None, "target": self.sid}])
        self.b.receive(data)
        self.assertIn({"source": edition.id + "/" + sid, "predicate": "DERIVED_FROM",
                       "target": edition.id + "/" + self.sid}, catalog.search(self.b)["relations"])
        self.assertEqual(catalog.search(self.b, at=before["snapshot"]), before)

    def test_local_relation_requires_exact_selected_target_before_file_delivery(self):
        self.a.stage("demo", "two", "Auswertung", "test", b"result", links=["REFERENCES:@" + self.sid])
        self.a.unselect("demo", self.sid)
        out = self.root / "absent.hlv"
        with self.assertRaisesRegex(ValueError, "local target is absent"):
            self.a.create("demo", out)
        self.assertFalse(out.exists())
        self.assertEqual(catalog.search(self.a)["snapshot"], 0)

    def test_unresolved_foreign_reference_survives_known_parent(self):
        self.b.receive(self.data)
        m={**self.p.manifest,"parents":[self.p.id],"relations":[
            {"source":self.sid,"predicate":"REFERENCES","target_drop":self.p.id,"target":"src_"+"c"*20}]}
        self.b.receive(packet.signed(m,self.key,self.p.payloads))
        self.assertTrue(any(x.startswith("reference:") for d in catalog.search(self.b)["drops"] for x in d["missing"]))

    def test_clock_skew_fork_and_late_receipts(self):
        self.a.receive(self.data)
        self.b.receive(self.data)
        left={**self.p.manifest,"parents":[self.p.id],"authored_at":"2099-02-01T00:00:00Z"}
        self.b.stage("b","b","Counterpoint","test", b"separate", links=["CONTRADICTS:"+self.p.id+"/"+self.sid])
        right=packet.decode(self.b.make("b"))
        right.manifest["authored_at"]="1999-02-01T00:00:00Z"
        bkey=Ed25519PrivateKey.from_private_bytes((self.b.keyring/(self.ib["room"]+".key")).read_bytes())
        rb=packet.signed(right.manifest,bkey,right.payloads)
        lb=packet.signed(left,self.key,self.p.payloads)
        for room,order in [(self.a,(lb,rb)),(self.b,(rb,lb))]:
            for d in order:room.receive(d)
        expected=sorted([packet.decode(lb).id,packet.decode(rb).id])
        for room in (self.a,self.b):
            state=catalog.search(room)
            self.assertEqual(state["parallel_successors"][self.p.id],expected)
            self.assertEqual(state["relations"][0]["predicate"],"CONTRADICTS")
            self.assertEqual(state["matched"],3)

    def test_equal_content_preserves_issuers_and_scope(self):
        self.b.stage("demo","one","Own publication","test",b"unique-text-591")
        self.b.receive(self.b.make("demo"));self.b.receive(self.data)
        result=catalog.search(self.b,"unique-text")
        self.assertEqual(result["source_count"],2)
        self.assertEqual(len({h["sha256"] for h in result["hits"]}),1)
        self.assertEqual(len({h["origin"] for h in result["hits"]}),2)
        for scope in ("own","peers"):
            self.assertEqual(catalog.search(self.b,scope=scope)["matched"],1)
        self.assertTrue(catalog.search(self.b,limit=1)["truncated"])

    def test_no_private_metadata_or_private_control_in_packet(self):
        secret = self.a.store.ingest_bytes("private/person.txt",b"unique-private-control",metadata={"hidden_path":"never.export"})
        public = packet.decode(self.a.make("demo"))
        body=public.raw+b"".join(public.payloads.values())
        for value in (b"unique-private-control",b"private/person.txt",b"never.export",
                      secret["digest"].encode(),secret["source_id"].encode(),str(self.root).encode()):
            self.assertNotIn(value,body)
        with self.assertRaisesRegex(ValueError,"empty"):
            self.a.make("private")

    def test_portable_package_runs_from_extracted_recipient_directory(self):
        private = b"private-control-not-for-the-recipient-527"
        self.a.store.ingest_bytes("private/control.txt", private)
        starter = self.root / "starter.hlv"
        starter.write_bytes(self.data)
        bundle = self.root / "recipient.zip"
        packer = Path(__file__).resolve().parents[1] / "examples/leviathan/pack_client.py"
        packed = subprocess.run([sys.executable, "-B", str(packer), str(starter), str(bundle)],
                                cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(packed.returncode, 0, packed.stderr)
        self.assertEqual(json.loads(packed.stdout)["starter"], self.p.id)
        recipient = self.root / "recipient"
        recipient.mkdir()
        with zipfile.ZipFile(bundle) as archive:
            self.assertIsNone(archive.testzip())
            names = set(archive.namelist())
            manifest = json.loads(archive.read("MANIFEST.json"))
            self.assertEqual(set(manifest), names - {"MANIFEST.json"})
            for name, record in manifest.items():
                content = archive.read(name)
                self.assertEqual((len(content), hashlib.sha256(content).hexdigest()),
                                 (record["bytes"], record["sha256"]))
                self.assertNotIn(private, content)
            self.assertNotIn((self.a.keyring / (self.ia["room"] + ".key")).read_bytes(),
                             b"".join(archive.read(name) for name in names))
            self.assertEqual(archive.read("01-projektkarte.hlv"), self.data)
            self.assertIn(b"leviathan.sh", archive.read("START.sh"))
            archive.extractall(recipient)

        client = recipient / "nova/examples/leviathan/client.py"
        initial = recipient / "01-projektkarte.hlv"
        room = recipient / "room"
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        env.pop("HALVETH_NETZ_PUBLIC_INDEX", None)
        env["HALVETH_LEVIATHAN_KEYS"] = str(recipient / "keys")
        if os.name != "nt":
            shell_env = {**env, "HALVETH_LEVIATHAN_HOME": str(room)}
            launched = subprocess.run(["bash", str(recipient / "START.sh"), "drop", "inspect", str(initial)],
                                      cwd=recipient, env=shell_env, capture_output=True, text=True,
                                      encoding="utf-8", timeout=30)
            self.assertEqual(launched.returncode, 0, launched.stderr)
            self.assertEqual(json.loads(launched.stdout)["drop"], self.p.id)

        def run(*args):
            done = subprocess.run([sys.executable, "-X", "utf8", "-B", str(client),
                                   "--workspace", str(room), *map(str, args)], cwd=recipient,
                                  env=env, capture_output=True, text=True, encoding="utf-8", timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)

        inspected = run("drop", "inspect", initial)
        self.assertEqual((inspected["drop"], inspected["signature"], inspected["key"], inspected["state"]),
                         (self.p.id, "valid", "unassigned", "inspected"))
        status = run("netz", "status")
        self.assertEqual((status["state"], status["sourceMode"], status["liveComparison"]),
                         ("OK", "BUNDLED_SNAPSHOT", "NOT_PERFORMED"))
        self.assertEqual(status["indexSha256"], manifest["nova/src/halveth_nova/leviathan/data/search.json"]["sha256"])
        run("init", "--name", "Recipient")
        imported = run("drop", "import", initial)
        self.assertEqual((imported["drop"], imported["state"], imported["key"]),
                         (self.p.id, "received", "unassigned"))
        readback = run("read", self.p.id + "/" + self.sid)
        self.assertEqual((readback["available"], readback["encoding"], readback["content"]),
                         (True, "utf-8", "unique-text-591"))

    def test_shared_digest_does_not_implicitly_supply_another_publication(self):
        self.b.receive(self.data)
        self.b.stage("own", "note", "Same bytes, different grant", "separate terms", b"unique-text-591")
        own = packet.decode(self.b.make("own"))
        first = self.b.receive(packet.encode(own.raw, own.signature, {}))
        digest = next(iter(own.payloads))
        self.assertEqual(first["missing_payloads"], [digest])
        self.assertEqual(packet.decode(self.b.repack(own.id)).payloads, {})
        own_address = own.id + "/" + own.manifest["objects"][0]["id"]
        self.assertFalse(catalog.read_object(self.b, own_address)["available"])
        self.b.receive(packet.encode(own.raw, own.signature, own.payloads))
        self.assertTrue(catalog.read_object(self.b, own_address)["available"])
        self.assertFalse(catalog.read_object(self.b, own_address, first["receipt"])["available"])
        with self.b.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM blobs").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM members").fetchone()[0], 2)

    def test_offline_with_origin_and_transport_removed(self):
        self.b.receive(self.data)
        # Detach the source workspace. Restore it using the same API after the assertion.
        hidden=self.root/"detached-origin"
        self.a.store.root.rename(hidden)
        try:
            reloaded=Room(self.b.store.root)
            ref=self.p.id+"/"+self.sid
            self.assertEqual(catalog.read_object(reloaded,ref)["content"],"unique-text-591")
            reloaded.stage("reply","r","Offline answer","test",b"detached",links=["REFERENCES:"+ref])
            self.assertTrue(packet.decode(reloaded.make("reply")).manifest["relations"])
        finally:
            hidden.rename(self.a.store.root)

    def test_upgrade_only_recovers_witnessed_first_deliveries(self):
        self.b.receive(self.data)
        self.b.stage("reused","same","Same content","other terms",b"unique-text-591")
        other=packet.decode(self.b.make("reused"))
        self.b.receive(packet.encode(other.raw,other.signature,{}))
        before=catalog.search(self.b)
        with self.b.connect(writing=True) as db:db.execute("DROP TABLE members")
        self.b.init("Beta")
        self.assertEqual(before,catalog.search(self.b))
        self.assertEqual(packet.decode(self.b.repack(other.id)).payloads,{})

    def test_unselect_preserves_earlier_bytes_and_source_record(self):
        self.a.receive(self.data)
        self.assertTrue(self.a.unselect("demo", self.sid)["removed_from_selection"])
        self.assertFalse(self.a.unselect("demo", self.sid)["removed_from_selection"])
        with self.assertRaisesRegex(ValueError, "empty"):
            self.a.make("demo")
        self.assertEqual(self.a.store.source_by_id(self.sid)["source_id"], self.sid)
        self.assertEqual(packet.decode(self.a.repack(self.p.id)).payloads, self.p.payloads)

    def test_incomplete_parent_remains_visible_in_descendant(self):
        self.a.receive(self.data)
        self.a.stage("child", "child", "child", "local test", b"child")
        child = self.a.make("child", [self.p.id])
        cid = self.a.receive(child)["drop"]
        self.a.stage("grandchild", "next", "next", "local test", b"descendant")
        grandchild = self.a.make("grandchild", [cid])
        gid = self.b.receive(grandchild)["drop"]
        self.b.receive(child)
        states = {d["drop"]: d for d in catalog.search(self.b)["drops"]}
        self.assertEqual(states[gid]["incomplete_parents"], [cid])
        self.assertFalse(states[gid]["complete"])
        self.b.receive(self.data)
        self.assertTrue(all(d["complete"] for d in catalog.search(self.b)["drops"]))

    def test_foreign_code_is_text_and_local_resume_unchanged(self):
        from halveth_nova.engine import NovaEngine
        NovaEngine(self.b.store.root).run("local", mode="FLOW")
        original={p:p.read_bytes() for p in (self.b.store.ledger_path,self.b.store.resume_path)}
        sample=b"#!/bin/sh\nprintf 'fixture only\\n'\n"
        self.a.stage("code","sample","Shell text","test",sample,kind="text")
        self.b.receive(self.a.make("code"))
        h=catalog.search(self.b,"fixture only")["hits"][0]
        self.assertEqual(catalog.read_object(self.b,h["address"])["content"],sample.decode())
        self.assertTrue(all(p.read_bytes()==raw for p,raw in original.items()))
        self.assertFalse(self.b.store.sources())
        self.assertFalse(list(self.b.directory.glob("*.sh")))

    def test_concurrent_duplicate_and_transaction_rollback(self):
        with self.b.connect(writing=True) as db:
            db.execute("CREATE TRIGGER refusal BEFORE INSERT ON blobs BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
        import sqlite3
        with self.assertRaises(sqlite3.IntegrityError):
            self.b.receive(self.data)
        self.assertEqual(catalog.search(self.b)["snapshot"],0)
        with self.b.connect(writing=True) as db:db.execute("DROP TRIGGER refusal")
        with ThreadPoolExecutor(max_workers=4) as pool:
            states=[r["state"] for r in pool.map(self.b.receive,[self.data]*4)]
        self.assertEqual(sorted(states),["already-present"]*3+["received"])
        self.assertEqual(catalog.search(self.b)["snapshot"],1)

    def test_existing_output_and_missing_keys_are_preserved(self):
        out=self.root/"published.hlv"
        out.write_bytes(b"existing output")
        with self.assertRaises(FileExistsError):
            self.a.create("demo",out)
        self.assertEqual(out.read_bytes(),b"existing output")
        self.assertEqual(catalog.search(self.a)["snapshot"],0)
        with patch.object(self.a,"keyring",self.root/"missing"), self.assertRaises(FileNotFoundError):
            self.a.make("demo")

    def test_false_expected_id_and_historical_cutoff(self):
        with self.assertRaisesRegex(ValueError,"differs"):
            self.b.receive(self.data,expected="0"*64)
        for when in (-1,True,99):
            with self.subTest(when=when), self.assertRaises(ValueError):catalog.search(self.b,at=when)
        self.assertTrue(catalog.search(self.b,at=0)["hits"]==[])

    def test_local_api_matches_cli_catalog_and_checks_write_origin(self):
        self.b.receive(self.data)
        with portal.LocalServer(self.b,0) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                request=urllib.request.Request(server.origin+"/api/search?q=unique-text&at=1",
                                               headers={"X-Leviathan-Session":server.token})
                with urllib.request.urlopen(request) as res:
                    self.assertEqual(json.load(res), catalog.search(self.b,"unique-text",at=1))
                req=urllib.request.Request(server.origin+"/api/import",data=self.data,
                                            headers={"Content-Type":"application/octet-stream"})
                with self.assertRaises(urllib.error.HTTPError) as err:urllib.request.urlopen(req)
                self.assertEqual(err.exception.code,403)
                err.exception.close()
                self.assertEqual(catalog.search(self.b)["snapshot"],1)
            finally:
                server.shutdown();t.join()
