"""Local publication selection and transactional receipt of peer data."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from ..jsonutil import canonical_json, sha256_bytes, strict_load_bytes, strict_loads
from ..model import RELATION_TYPES
from ..store import NovaStore, utc_now
from . import packet as wire

SCHEMA = """
CREATE TABLE IF NOT EXISTS identity(room TEXT PRIMARY KEY, name TEXT NOT NULL, public_key TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS selection(collection TEXT, source TEXT, metadata TEXT NOT NULL,
    PRIMARY KEY(collection,source));
CREATE TABLE IF NOT EXISTS receipts(seq INTEGER PRIMARY KEY, at TEXT NOT NULL, action TEXT NOT NULL,
    subject TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS drops(id TEXT PRIMARY KEY, manifest BLOB NOT NULL, signature BLOB NOT NULL,
    seq INTEGER NOT NULL REFERENCES receipts(seq));
CREATE TABLE IF NOT EXISTS blobs(id TEXT PRIMARY KEY, data BLOB NOT NULL, seq INTEGER NOT NULL REFERENCES receipts(seq));
CREATE TABLE IF NOT EXISTS members(drop_id TEXT NOT NULL REFERENCES drops(id), digest TEXT NOT NULL REFERENCES blobs(id),
    seq INTEGER NOT NULL REFERENCES receipts(seq), PRIMARY KEY(drop_id,digest));
CREATE TABLE IF NOT EXISTS pins(fingerprint TEXT PRIMARY KEY, seq INTEGER NOT NULL REFERENCES receipts(seq));
"""


def save_new(target: Path, data: bytes):
    """Publish a complete file under a fresh name on the same filesystem."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        if os.name == "nt":
            os.rename(tmp, target)  # Windows rename fails when the destination exists.
        else:
            os.link(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)


def record(db, action, subject):
    return db.execute("INSERT INTO receipts(at,action,subject) VALUES(?,?,?)",
                      (utc_now(), action, subject)).lastrowid


class Room:
    def __init__(self, root):
        self.store = NovaStore(root)
        self.directory = self.store.root / ".leviathan"
        self.database = self.directory / "room.sqlite3"
        self.keyring = Path(os.environ.get("HALVETH_LEVIATHAN_KEYS") or Path.home() / ".halveth-leviathan-keys")

    @contextmanager
    def connect(self, *, writing=False, init=False):
        mode = "rwc" if init else ("rw" if writing else "ro")
        wire.require(init or self.database.is_file(), "initialise the room first: leviathan init --name NAME")
        with closing(sqlite3.connect(self.database.as_uri() + "?mode=" + mode, uri=True,
                                     timeout=10, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            if init:
                db.executescript(SCHEMA)
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if writing or init else "BEGIN")
            try:
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise

    def init(self, name):
        wire.require(wire.label(name, 72), "invalid room alias")
        wire.require(not self.keyring.resolve().is_relative_to(self.store.root), "key directory must be outside the workspace")
        self.store.init(name)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        with self.connect(init=True) as db:
            # Early local prototypes recorded the first delivery of each blob in its receipt.
            # A shared digest alone cannot reconstruct its delivery in any other publication.
            db.execute("""INSERT OR IGNORE INTO members(drop_id,digest,seq)
                SELECT d.id,b.id,r.seq FROM blobs b JOIN receipts r ON r.seq=b.seq
                JOIN drops d ON d.id=r.subject WHERE r.action IN ('received','supplemented')""")
            row = db.execute("SELECT * FROM identity").fetchone()
            if row:
                wire.require(row["name"] == name, "this directory already belongs to another room")
            else:
                room = uuid.uuid4().hex
                key = Ed25519PrivateKey.generate()
                self.keyring.mkdir(mode=0o700, parents=True, exist_ok=True)
                save_new(self.keyring / (room + ".key"), key.private_bytes_raw())
                db.execute("INSERT INTO identity VALUES(?,?,?)", (room, name, key.public_key().public_bytes_raw().hex()))
            return self.identity(db)

    @staticmethod
    def identity(db):
        row = db.execute("SELECT * FROM identity").fetchone()
        wire.require(row, "room identity is missing")
        return {**dict(row), "publisher": sha256_bytes(bytes.fromhex(row["public_key"]))}

    def pin(self, fingerprint):
        wire.require(wire.match(fingerprint, wire.HEX), "invalid key fingerprint")
        with self.connect(writing=True) as db:
            if not db.execute("SELECT 1 FROM pins WHERE fingerprint=?", (fingerprint,)).fetchone():
                seq = record(db, "pin", fingerprint)
                db.execute("INSERT INTO pins VALUES(?,?)", (fingerprint, seq))
        return {"pinned": fingerprint}

    def stage(self, collection, slot, title, rights, content, *, kind="note", links=(),
              event_time=None, valid_from=None, valid_until=None):
        wire.require(wire.match(collection, wire.SLUG) and wire.match(slot, wire.SLUG), "invalid collection or slot")
        wire.require(wire.label(title, 180) and wire.label(rights, 256) and wire.match(kind, wire.SLUG),
                     "invalid public title, rights or kind")
        wire.require(len(content) <= wire.MAX_FILE, "object size limit")
        for stamp in (event_time, valid_from, valid_until):
            if stamp is not None:
                wire.timestamp(stamp)
        if valid_from and valid_until:
            wire.require(wire.timestamp(valid_from) <= wire.timestamp(valid_until), "invalid validity interval")
        wire.require(len(links) <= 32, "too many references")
        edges = []
        with self.connect(writing=True) as db:
            for link in links:
                predicate, sep, address = link.partition(":")
                if address.startswith("@"):
                    target = address[1:]
                    wire.require(sep and predicate in RELATION_TYPES and wire.match(target, wire.SOURCE),
                                 "expected TYPE:@source_id for an in-publication link")
                    edges.append({"predicate": predicate, "target_drop": None, "target": target})
                    continue
                drop, slash, target = address.partition("/")
                wire.require(sep and slash and predicate in RELATION_TYPES and wire.match(drop, wire.HEX)
                             and wire.match(target, wire.SOURCE), "expected TYPE:drop/source")
                parent = db.execute("SELECT manifest FROM drops WHERE id=?", (drop,)).fetchone()
                wire.require(parent and any(o["id"] == target for o in strict_load_bytes(parent[0])["objects"]),
                             "target must be in a locally received publication")
                edges.append({"predicate": predicate, "target_drop": drop, "target": target})
            metadata = dict(slot=slot, title=title, rights=rights, kind=kind, links=edges,
                            event_time=event_time, valid_from=valid_from, valid_until=valid_until)
            # Never pass local filenames, source notes or arbitrary NOVA metadata into the wire format.
            source = self.store.ingest_bytes(f"shared/{collection}/{slot}", content, tags=["leviathan-selection"])
            db.execute("INSERT INTO selection VALUES(?,?,?) ON CONFLICT(collection,source) DO UPDATE SET metadata=excluded.metadata",
                       (collection, source["source_id"], canonical_json(metadata)))
        return {"collection": collection, "id": source["source_id"], "sha256": source["digest"], "bytes": len(content)}

    def unselect(self, collection, source):
        wire.require(wire.match(collection, wire.SLUG) and wire.match(source, wire.SOURCE), "invalid selection")
        with self.connect(writing=True) as db:
            removed = db.execute("DELETE FROM selection WHERE collection=? AND source=?", (collection, source)).rowcount
        return {"collection": collection, "source": source, "removed_from_selection": bool(removed)}

    def make(self, collection, parents=()):
        wire.require(wire.match(collection, wire.SLUG), "invalid collection")
        parents = set(parents)
        with self.connect() as db:
            own = self.identity(db)
            selected = db.execute("SELECT source,metadata FROM selection WHERE collection=? ORDER BY source",
                                  (collection,)).fetchall()
            wire.require(0 < len(selected) <= wire.MAX_OBJECTS, "empty or oversized explicit selection")
            objects, edges, payloads = [], [], {}
            with self.store.write_lock():
                sources = {s["source_id"]: s for s in self.store.sources()}
                statuses = self.store.status_map()
                total = 0
                for item in selected:
                    sid = item["source"]
                    source = sources[sid]
                    digest = source["digest"]
                    wire.require(wire.match(digest, wire.HEX), "invalid NOVA object digest")
                    meta = strict_loads(item["metadata"])
                    for edge in meta.pop("links"):
                        if edge["target_drop"] is not None:
                            parents.add(edge["target_drop"])
                        edges.append({"source": sid, **edge})
                    if digest not in payloads:
                        total += source["byte_length"]
                        wire.require(total <= wire.MAX_CONTENT, "collection exceeds byte limit")
                        content = wire.read_limited(self.store.objects / digest, wire.MAX_FILE)
                        wire.require(sha256_bytes(content) == digest and len(content) == source["byte_length"], "NOVA source mismatch")
                        payloads[digest] = content
                    objects.append({**meta, "id": sid, "status": statuses[sid]["status"],
                                    "sha256": digest, "bytes": source["byte_length"]})
            for parent in parents:
                wire.require(wire.match(parent, wire.HEX) and
                             db.execute("SELECT 1 FROM drops WHERE id=?", (parent,)).fetchone(), "unknown parent")
        key = Ed25519PrivateKey.from_private_bytes(wire.read_limited(self.keyring / (own["room"] + ".key"), 32))
        wire.require(key.public_key().public_bytes_raw().hex() == own["public_key"], "signing key differs from identity")
        manifest = dict(contract=wire.CONTRACT, type="publication", room=own["room"], public_key=own["public_key"],
                        name=own["name"], collection=collection, authored_at=utc_now(), parents=sorted(parents),
                        objects=objects, relations=edges)
        return wire.signed(manifest, key, payloads)

    def receive(self, data, *, inspect=False, expected=None):
        p = wire.decode(data)
        wire.require(expected is None or p.id == expected, "drop differs from inspected manifest")
        with self.connect(writing=not inspect) as db:
            own = self.identity(db)
            known = own["publisher"] == p.publisher or bool(db.execute("SELECT 1 FROM pins WHERE fingerprint=?", (p.publisher,)).fetchone())
            exists = db.execute("SELECT seq FROM drops WHERE id=?", (p.id,)).fetchone()
            present = {}
            for row in db.execute("SELECT m.digest,b.data FROM members m JOIN blobs b ON b.id=m.digest WHERE m.drop_id=?", (p.id,)):
                wire.require(sha256_bytes(row["data"]) == row["digest"], "stored object integrity failure")
                present[row["digest"]] = len(row["data"])
            stored_payloads = set()
            for digest in p.payloads:
                row = db.execute("SELECT data FROM blobs WHERE id=?", (digest,)).fetchone()
                if row is not None:
                    wire.require(sha256_bytes(row[0]) == digest, "stored object integrity failure")
                    stored_payloads.add(digest)
            added_members = [d for d in p.payloads if d not in present]
            missing = sorted({o["sha256"] for o in p.manifest["objects"] if o["sha256"] not in p.payloads
                              and present.get(o["sha256"]) != o["bytes"]})
            missing_parents = [v for v in p.manifest["parents"] if not db.execute("SELECT 1 FROM drops WHERE id=?", (v,)).fetchone()]
            seq = exists[0] if exists else None
            state = "inspected" if inspect else "already-present"
            if not inspect and (not exists or added_members):
                new = {d: p.payloads[d] for d in added_members if d not in stored_payloads}
                stored_size = db.execute("SELECT coalesce(sum(length(data)),0) FROM blobs").fetchone()[0]
                wire.require(stored_size + sum(map(len,new.values())) <= 64 * 1024**2, "room payload limit")
                wire.require(exists or db.execute("SELECT count(*) FROM drops").fetchone()[0] < 256, "room publication limit")
                state = "supplemented" if exists else "received"
                seq = record(db, state, p.id)
                if not exists:
                    db.execute("INSERT INTO drops VALUES(?,?,?,?)", (p.id, p.raw, p.signature, seq))
                db.executemany("INSERT INTO blobs VALUES(?,?,?)", [(d, b, seq) for d, b in new.items()])
                db.executemany("INSERT INTO members VALUES(?,?,?)", [(p.id, d, seq) for d in added_members])
            return {"drop": p.id, "room": p.manifest["room"], "name": p.manifest["name"],
                    "collection": p.manifest["collection"], "authored_at": p.manifest["authored_at"],
                    "parents": p.manifest["parents"], "previously_received": bool(exists),
                    "publisher": p.publisher, "signature": "valid", "supplied_bytes": "matched",
                    "key": "known" if known else "unassigned", "state": state, "receipt": seq,
                    "direct_missing_parents": missing_parents, "missing_payloads": missing,
                    "objects": p.manifest["objects"], "relations": p.manifest["relations"]}

    def repack(self, drop):
        wire.require(wire.match(drop, wire.HEX), "invalid drop ID")
        with self.connect() as db:
            row = db.execute("SELECT manifest,signature FROM drops WHERE id=?", (drop,)).fetchone()
            wire.require(row and sha256_bytes(row[0]) == drop, "unknown or damaged publication")
            payloads = {}
            for obj in strict_load_bytes(row[0])["objects"]:
                digest = obj["sha256"]
                found = db.execute("SELECT b.data FROM blobs b JOIN members m ON m.digest=b.id WHERE m.drop_id=? AND m.digest=?",
                                   (drop, digest)).fetchone()
                if found and len(found[0]) == obj["bytes"]:
                    payloads[digest] = found[0]
            data = wire.encode(row[0], row[1], payloads)
            wire.decode(data)
            return data

    def create(self, collection, target, parents=()):
        data = self.make(collection, parents)
        wire.decode(data)
        save_new(Path(target), data)
        # If indexing fails after file delivery, import this exact file to finish the receipt.
        return self.receive(data)
