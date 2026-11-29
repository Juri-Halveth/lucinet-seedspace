from . import catalog, packet
from .room import Room, save_new


def run(args):
    room = Room(args.workspace)
    if args.action == "init":
        return room.init(args.name)
    if args.action == "status":
        with room.connect() as db:
            return {"identity": room.identity(db),
                    "receipts": [dict(r) for r in db.execute("SELECT * FROM receipts ORDER BY seq")],
                    "collections": [r[0] for r in db.execute("SELECT DISTINCT collection FROM selection ORDER BY collection")]}
    if args.action == "trust":
        return room.pin(args.fingerprint)
    if args.action == "unselect":
        return room.unselect(args.collection, args.source)
    if args.action == "add":
        return room.stage(args.collection, args.slot, args.title, args.rights,
                          packet.read_limited(args.file, packet.MAX_FILE), kind=args.kind, links=args.link,
                          event_time=args.event_time, valid_from=args.valid_from, valid_until=args.valid_until)
    if args.action == "drop":
        if args.operation == "export":
            save_new(args.out, room.repack(args.id))
            return {"drop": args.id, "file": str(args.out)}
        if args.operation == "create":
            return room.create(args.collection, args.out, args.parent)
        data = packet.read_limited(args.file, packet.MAX_PACKET)
        if args.operation == "inspect" and not room.database.exists():
            p = packet.decode(data)
            return {"drop": p.id, "signature": "valid", "supplied_bytes": "matched", "key": "unassigned",
                    "room": p.manifest["room"], "publisher": p.publisher, "state": "inspected",
                    "missing_payloads": sorted({o["sha256"] for o in p.manifest["objects"]} - set(p.payloads)),
                    "direct_missing_parents": p.manifest["parents"], "manifest": p.manifest}
        return room.receive(data, inspect=args.operation == "inspect")
    if args.action == "search":
        return catalog.search(room, args.query, scope=args.scope, at=args.at, limit=args.limit)
    if args.action == "read":
        return catalog.read_object(room, args.address, args.at)
    if args.action == "open":
        from .portal import serve
        return serve(room, args.port, not args.no_browser)
    raise ValueError("unknown room operation")
