"""The shared, as-received search surface for the CLI, HTTP and QUASAR."""
from __future__ import annotations

from base64 import b64encode
from collections import defaultdict

from ..jsonutil import sha256_bytes, strict_load_bytes
from . import packet as wire


def cutoff(db, at):
    last = db.execute("SELECT coalesce(max(seq),0) FROM receipts").fetchone()[0]
    wire.require(at is None or type(at) is int and 0 <= at <= last, "unknown receipt position")
    return last if at is None else at, last


def search(room, query="", *, at=None, scope="all", limit=80):
    wire.require(isinstance(query, str) and len(query) <= 220, "search query limit")
    wire.require(type(limit) is int and 1 <= limit <= 256, "search limit 1..256")
    wire.require(scope in ("all", "own", "peers") or wire.match(scope, wire.HEX + "/" + wire.ROOM), "invalid room scope")
    with room.connect() as db:
        seq, _ = cutoff(db, at)
        own = room.identity(db)
        own_address = own["publisher"] + "/" + own["room"]
        pins = {r[0] for r in db.execute("SELECT fingerprint FROM pins WHERE seq<=?", (seq,))}
        manifests, origins, received = {}, {}, {}
        for row in db.execute("SELECT d.*,r.at FROM drops d JOIN receipts r ON r.seq=d.seq WHERE d.seq<=? ORDER BY d.id", (seq,)):
            mid = row["id"]
            m = manifests[mid] = strict_load_bytes(row["manifest"])
            publisher = sha256_bytes(bytes.fromhex(m["public_key"]))
            origins[mid] = publisher + "/" + m["room"]
            received[mid] = (row["seq"], row["at"])
        # A member is available only when its stored bytes still match the signed digest.
        # Check each shared blob once; a same-length mutation must never enter search text.
        valid_blobs = {r["id"]: sha256_bytes(r["data"]) == r["id"] for r in db.execute(
            "SELECT b.id,b.data FROM blobs b WHERE EXISTS "
            "(SELECT 1 FROM members m WHERE m.digest=b.id AND m.seq<=?)", (seq,))}
        sizes = {(r[0], r[1]): r[2] for r in db.execute(
            "SELECT m.drop_id,m.digest,length(b.data) FROM members m JOIN blobs b ON b.id=m.digest WHERE m.seq<=?", (seq,))}
        available = {mid: {o["id"] for o in m["objects"]} for mid, m in manifests.items()}
        records, spaces, gaps, branches, edges, drops = [], {}, {}, defaultdict(list), [], []
        q = query.casefold().strip()
        count = 0
        source_keys = set()
        content_matches = {}
        for mid, m in manifests.items():
            address = origins[mid]
            is_own = address == own_address
            included = scope in ("all", address) or (scope == "own" if is_own else scope == "peers")
            publisher = address.split("/")[0]
            spaces[address] = {"address": address, "alias": m["name"], "own": is_own, "included": included,
                               "key": "known" if publisher in pins or publisher == own["publisher"] else "unassigned"}
            missing = set()
            for parent in m["parents"]:
                branches[parent].append(mid)
                if parent not in manifests:
                    missing.add("drop:" + parent)
            for e in m["relations"]:
                target_drop = e["target_drop"] or mid
                target = target_drop + "/" + e["target"]
                if e["target"] not in available.get(target_drop, ()):
                    missing.add("reference:" + target)
                if included:
                    edges.append({"source": mid + "/" + e["source"], "predicate": e["predicate"], "target": target})
            if included:
                drops.append({"drop": mid, "room": address, "collection": m["collection"],
                              "authored_at": m["authored_at"], "parents": m["parents"],
                              "receipt": received[mid][0], "received_at": received[mid][1]})
            for o in m["objects"]:
                present = (sizes.get((mid, o["sha256"])) == o["bytes"]
                           and valid_blobs.get(o["sha256"], False))
                if not present:
                    missing.add("object:" + o["sha256"])
                if not included:
                    continue
                source_key = address + "/" + o["id"]
                source_keys.add(source_key)
                haystack = " ".join([o["title"], o["slot"], o["kind"], m["collection"], m["name"], o["id"], o["sha256"]])
                if q and q not in haystack.casefold():
                    if not present:
                        continue
                    digest = o["sha256"]
                    if digest not in content_matches:
                        content = db.execute("SELECT data FROM blobs WHERE id=?", (digest,)).fetchone()[0]
                        try:
                            content_matches[digest] = q in content.decode("utf-8").casefold()
                        except UnicodeDecodeError:
                            content_matches[digest] = False
                    if not content_matches[digest]:
                        continue
                count += 1
                if len(records) < limit:
                    records.append({**o, "address": mid + "/" + o["id"], "origin": source_key,
                                    "room": address, "publisher": publisher, "alias": m["name"], "drop": mid,
                                    "available": present, "receipt": received[mid][0], "received_at": received[mid][1]})
            gaps[mid] = missing
        # Missing ancestors remain visible even when a directly referenced manifest is available.
        incomplete = {mid for mid, missing in gaps.items() if missing}
        queue = list(incomplete)
        while queue:
            for child in branches.get(queue.pop(), ()):
                if child not in incomplete:
                    incomplete.add(child)
                    queue.append(child)
        for d in drops:
            d["missing"] = sorted(gaps[d["drop"]])
            d["incomplete_parents"] = [p for p in d["parents"] if p in incomplete]
            d["complete"] = d["drop"] not in incomplete
        included_ids = {d["drop"] for d in drops}
        forks = {parent: sorted(mid for mid in children if mid in included_ids)
                 for parent, children in sorted(branches.items()) if sum(mid in included_ids for mid in children) > 1}
        return {"snapshot": seq, "own_room": own_address, "scope": scope, "query": query, "limit": limit,
                "rooms": [spaces[k] for k in sorted(spaces)], "drops": drops, "relations": edges,
                "parallel_successors": forks, "source_count": len(source_keys), "matched": count,
                "truncated": count > limit, "hits": records}


def read_object(room, address, at=None):
    mid, _, sid = address.partition("/")
    wire.require(wire.match(mid, wire.HEX) and wire.match(sid, wire.SOURCE), "invalid object address")
    with room.connect() as db:
        seq, _ = cutoff(db, at)
        row = db.execute("SELECT manifest FROM drops WHERE id=? AND seq<=?", (mid, seq)).fetchone()
        wire.require(row, "publication absent at this receipt")
        m = strict_load_bytes(row[0])
        obj = next((o for o in m["objects"] if o["id"] == sid), None)
        wire.require(obj, "source absent in this publication")
        row = db.execute("SELECT b.data FROM members m JOIN blobs b ON b.id=m.digest WHERE m.drop_id=? AND m.digest=? AND m.seq<=?",
                         (mid, obj["sha256"], seq)).fetchone()
        result = {"address": address, "object": obj, "snapshot": seq, "available": False}
        if row is None or len(row[0]) != obj["bytes"]:
            return result
        data = row[0]
        wire.require(sha256_bytes(data) == obj["sha256"], "stored object integrity failure")
        try:
            text, encoding = data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            text, encoding = b64encode(data).decode("ascii"), "base64"
        return {**result, "available": True, "encoding": encoding, "content": text}
