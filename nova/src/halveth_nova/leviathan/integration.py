"""Read one receiver catalogue and a saved public NETZ snapshot, independently."""
from __future__ import annotations

import os
import hashlib
import re
import sqlite3
from pathlib import Path

from ..network_search import MAX_INDEX_BYTES, _index, search_public_snapshot
from ..store import utc_now


def snapshot_path():
    configured = os.environ.get("HALVETH_NETZ_PUBLIC_INDEX")
    if configured is None:
        return Path(__file__).with_name("data") / "search.json"
    return Path(configured).absolute()


def snapshot_status():
    """Describe the selected saved index without contacting the public website."""
    source_mode = ("BUNDLED_SNAPSHOT" if os.environ.get("HALVETH_NETZ_PUBLIC_INDEX") is None
                   else "EXPLICIT_LOCAL_SNAPSHOT")
    result = {"schema": "halveth.local-netz-source-status.v1", "state": "OK",
              "sourceMode": source_mode, "source": "SAVED_PUBLIC_INDEX",
              "checkedAt": utc_now(), "liveComparison": "NOT_PERFORMED",
              "searchScope": "PUBLIC_INDEX_DESCRIPTIONS_ONLY_NOT_REPOSITORY_FULL_TEXT"}
    try:
        with snapshot_path().open("rb") as file:
            raw = file.read(MAX_INDEX_BYTES + 1)
        index = _index(raw)
        result.update(indexRevision=index["revision"], indexObservedAt=index["observedAt"],
                      indexSha256=hashlib.sha256(raw).hexdigest(), documents=len(index["documents"]))
    except (OSError, ValueError, UnicodeError, KeyError, TypeError, RecursionError) as exc:
        code = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r"[A-Z_]+", str(exc)) else type(exc).__name__
        result.update(state="ERROR", error=code)
    return result


def _public_group(path, query, historical, limit):
    if path is None:
        raise ValueError("PUBLIC_SNAPSHOT_MISSING")
    with Path(path).open("rb") as file:
        raw = file.read(MAX_INDEX_BYTES + 1)
    results, coverage = search_public_snapshot(raw, query, historical, limit)
    # A saved index describes editorial state at its observation time. It
    # cannot certify that a public entry is still current at query time.
    hits = [{**hit, "engineId": hit["id"], "id": hit["source_id"],
             "identityDomain": "public_network", "status_at_snapshot": hit["status"],
             "status_as_of": coverage["observedAt"], "status": "UNKNOWN_CURRENT_STATE",
             "usable_as_current": False} for hit in results]
    return {**coverage, "searchSemantics": "NOVA_PUBLIC_QUERY_AND_RANKING_OVER_SAVED_INDEX",
            "statusSemantics": "FILTER_AND_STATUS_AT_INDEX_OBSERVATION; CURRENT_STATE_UNKNOWN",
            "historicalEntriesIncluded": historical, "hits": hits, "relations": [],
            "relationCoverage": "SEARCH_SNAPSHOT_HAS_NO_EDGE_DATA"}


def _drop_group(room, query, room_scope, at, limit):
    from . import catalog
    from .room import Room

    if room is None:
        raise ValueError("RECEIVER_ROOM_MISSING")
    if isinstance(room, (str, Path)):
        room = Room(room)
    group = catalog.search(room, query, scope=room_scope, at=at, limit=limit)
    room_keys = {entry["address"]: entry["key"] for entry in group["rooms"]}
    visible = {hit["address"] for hit in group["hits"]}
    publications = {drop["drop"] for drop in group["drops"]}
    missing = {gap[10:] for drop in group["drops"] for gap in drop["missing"]
               if gap.startswith("reference:")}

    def endpoint(address):
        if address in visible:
            return "VISIBLE"
        if address in missing:
            return "MISSING_AT_RECEIPT"
        if address.split("/", 1)[0] in publications:
            return "OUTSIDE_QUERY_OR_LIMIT"
        return "OUTSIDE_SELECTED_ROOM_SCOPE"

    hits = [{**hit, "source_id": hit["id"], "id": "drop:" + hit["address"],
             "identityDomain": "leviathan_publication", "key": room_keys[hit["room"]]}
            for hit in group["hits"]]
    relations = [{**edge, "sourceState": endpoint(edge["source"]),
                  "targetState": endpoint(edge["target"])} for edge in group["relations"]]
    return {**group, "hits": hits, "relations": relations, "state": "OK",
            "coverage": "RECEIVED_PUBLICATIONS_AT_LOCAL_RECEIPT",
            "searchSemantics": "DROP1_CASEFOLD_SUBSTRING_METADATA_AND_AVAILABLE_UTF8",
            "returned": len(hits)}


def aggregate(query, *, room=None, public_index=None, source="all", room_scope="all",
              at=None, limit=80, include_historical=False):
    if not isinstance(query, str) or not query.strip() or len(query) > 220:
        raise ValueError("query requires 1..220 characters")
    if source not in ("all", "drops", "public"):
        raise ValueError("unknown source selection")
    if not isinstance(room_scope, str) or (room_scope not in ("all", "own", "peers")
            and not re.fullmatch(r"[a-f0-9]{64}/[a-f0-9]{32}", room_scope)):
        raise ValueError("invalid room scope")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be 1..100 per source")
    if at is not None and (type(at) is not int or at < 0):
        raise ValueError("invalid receipt position")
    if type(include_historical) is not bool:
        raise ValueError("invalid historical selection")
    context = dict(observerRoom=None, receiptPosition=None, publicIndexRevision=None,
                   publicObservedAt=None, publicSnapshotHash=None)
    groups = {}
    for name in (("drops", "public") if source == "all" else (source,)):
        try:
            if name == "drops":
                group = _drop_group(room, query, room_scope, at, limit)
                context.update(observerRoom=group["own_room"], receiptPosition=group["snapshot"])
            else:
                group = _public_group(public_index, query, include_historical, limit)
                context.update(publicIndexRevision=group["revision"], publicObservedAt=group["observedAt"],
                               publicSnapshotHash=group["index_sha256"])
            groups[name] = group
        except (OSError, ValueError, RuntimeError, sqlite3.Error, KeyError, TypeError, RecursionError) as exc:
            # Expose a diagnostic without echoing a filesystem path or bad input bytes.
            code = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r"[A-Z_]+", str(exc)) else type(exc).__name__
            groups[name] = {"state": "ERROR", "error": code, "coverage": "NOT_SEARCHED_SUCCESSFULLY",
                            "hits": [], "relations": []}
    return {"schema": "halveth.local-integration.v1", "audience": "LOCAL_ONLY",
            "publication": "NOT_A_PUBLIC_EXPORT", "query": query, "sourceSelection": source,
            "limitPerGroup": limit, "state": "OK" if all(g["state"] == "OK" for g in groups.values()) else "PARTIAL",
            "ranking": "SEPARATE_UPSTREAM_ORDERS", "context": context, "groups": groups}


def configure(parser):
    actions = parser.add_subparsers(dest="netz_action", required=True)
    actions.add_parser("status", help="show saved public index source, age and search scope without a live comparison")
    search = actions.add_parser("search")
    search.add_argument("query")
    search.add_argument("--source", choices=("all", "drops", "public"), default="all")
    search.add_argument("--room-scope", default="all")
    search.add_argument("--at", type=int, help="local receipt number")
    search.add_argument("--limit", type=int, default=80, help="maximum matches per source")
    search.add_argument("--include-historical", action="store_true", help="include historical public entries")


def run_cli(args):
    if args.netz_action == "status":
        return snapshot_status()
    return aggregate(args.query, room=args.workspace, public_index=snapshot_path(),
                     at=args.at, source=args.source, room_scope=args.room_scope,
                     limit=args.limit, include_historical=args.include_historical)
