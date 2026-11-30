"""The wire contract. Parse bounded ZIP members into memory, never extract paths."""
from __future__ import annotations

import io
import re
import stat
import struct
import zipfile
import zlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from ..jsonutil import canonical_json, sha256_bytes, strict_load_bytes
from ..model import RELATION_TYPES, SOURCE_STATUSES

CONTRACT = "halveth.leviathan.drop.v1"
MAX_PACKET = 4 * 1024 * 1024
MAX_CONTENT = 3 * 1024 * 1024
MAX_FILE = 256 * 1024
MAX_MANIFEST = 96 * 1024
MAX_OBJECTS = 64
HEX = r"[a-f0-9]{64}"
SLUG = r"[a-z0-9][a-z0-9-]{0,63}"
ROOM = r"[a-f0-9]{32}"
SOURCE = r"src_[a-f0-9]{20}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def match(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def label(value, maximum):
    return (isinstance(value, str) and 0 < len(value) <= maximum and value.isprintable()
            and value.strip() == value)


def keys(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names.split()), "unexpected or missing fields")


def array(value, maximum):
    require(isinstance(value, list) and len(value) <= maximum, "invalid list or collection limit")


def timestamp(value):
    require(match(value, r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z"), "expected UTC timestamp")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def read_limited(path: Path, maximum: int) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(maximum + 1)
    require(len(data) <= maximum, "input exceeds byte limit")
    return data


def check_manifest(m):
    keys(m, "contract type public_key room name collection authored_at parents objects relations")
    require(m["contract"] == CONTRACT and m["type"] == "publication", "unknown drop contract or type")
    require(match(m["public_key"], HEX) and match(m["room"], ROOM), "invalid public key or room")
    require(label(m["name"], 72) and match(m["collection"], SLUG), "invalid alias or collection")
    timestamp(m["authored_at"])
    parents = m["parents"]
    array(parents, 32)
    require(all(match(p, HEX) for p in parents) and len(set(parents)) == len(parents), "invalid parents")
    array(m["objects"], MAX_OBJECTS)
    require(m["objects"], "empty publication")
    sizes, ids = {}, set()
    for o in m["objects"]:
        keys(o, "id slot kind title rights status sha256 bytes event_time valid_from valid_until")
        require(match(o["id"], SOURCE) and o["id"] not in ids, "invalid or duplicate source ID")
        require(match(o["slot"], SLUG) and match(o["sha256"], HEX), "invalid slot or digest")
        require(match(o["kind"], SLUG) and label(o["title"], 180) and label(o["rights"], 256),
                "invalid kind, title or rights")
        require(o["status"] in SOURCE_STATUSES, "invalid source status")
        require(type(o["bytes"]) is int and 0 <= o["bytes"] <= MAX_FILE, "object size limit")
        require(sizes.setdefault(o["sha256"], o["bytes"]) == o["bytes"], "conflicting length for identical digest")
        for field in ("event_time", "valid_from", "valid_until"):
            if o[field] is not None:
                timestamp(o[field])
        if o["valid_from"] and o["valid_until"]:
            require(timestamp(o["valid_from"]) <= timestamp(o["valid_until"]), "invalid validity interval")
        ids.add(o["id"])
    require(sum(sizes.values()) <= MAX_CONTENT, "unpacked payload limit")
    array(m["relations"], 256)
    for edge in m["relations"]:
        keys(edge, "source predicate target_drop target")
        require(edge["source"] in ids and edge["predicate"] in RELATION_TYPES, "invalid relation source or type")
        require(match(edge["target"], SOURCE), "invalid target")
        if edge["target_drop"] is None:
            require(edge["target"] in ids, "local target is absent")
        else:
            require(edge["target_drop"] in parents, "unbound external target")
    return sizes


@dataclass(frozen=True)
class Packet:
    raw: bytes
    signature: bytes
    manifest: dict
    payloads: dict[str, bytes]

    @property
    def id(self):
        return sha256_bytes(self.raw)

    @property
    def publisher(self):
        return sha256_bytes(bytes.fromhex(self.manifest["public_key"]))


def encode(raw, signature, payloads, compression=zipfile.ZIP_DEFLATED):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression, allowZip64=False) as archive:
        archive.writestr("manifest.json", raw)
        archive.writestr("ed25519.sig", signature)
        for digest, data in sorted(payloads.items()):
            archive.writestr("objects/" + digest, data)
    return output.getvalue()


def signed(manifest, key, payloads):
    check_manifest(manifest)
    raw = canonical_json(manifest).encode("utf-8")
    return encode(raw, key.sign(raw), payloads)


def check_zip_layout(data, infos, central_offset, central_size):
    """Account for every archive byte outside the declared member contents."""
    cursor = central_offset
    for info in infos:
        require(cursor + 46 <= central_offset + central_size and data[cursor:cursor+4] == b"PK\x01\x02",
                "unsupported ZIP central layout")
        name_size, extra_size, comment_size = struct.unpack_from("<3H", data, cursor + 28)
        local_offset = struct.unpack_from("<L", data, cursor + 42)[0]
        end = cursor + 46 + name_size + extra_size + comment_size
        require(end <= central_offset + central_size and extra_size == comment_size == 0 and
                data[cursor+46:cursor+46+name_size] == info.filename.encode("ascii") and
                local_offset == info.header_offset, "unsupported ZIP central layout")
        cursor = end
    require(cursor == central_offset + central_size, "unlisted ZIP central bytes")

    ordered = sorted(infos, key=lambda info: info.header_offset)
    cursor = 0
    compressed_ranges = {}
    for position, info in enumerate(ordered):
        if info.compress_type == zipfile.ZIP_STORED:
            require(info.compress_size == info.file_size, "inconsistent stored member sizes")
        require(info.header_offset == cursor and cursor + 30 <= central_offset,
                "unlisted ZIP local bytes")
        (magic, _version, flags, method, _time, _date, crc, compressed, unpacked,
         name_size, extra_size) = struct.unpack_from("<4s5H3L2H", data, cursor)
        start = cursor + 30
        require(magic == b"PK\x03\x04" and flags == info.flag_bits and method == info.compress_type and
                extra_size == 0 and data[start:start+name_size] == info.filename.encode("ascii"),
                "unsupported ZIP local layout")
        if flags & 8:
            require(crc in (0, info.CRC) and compressed in (0, info.compress_size) and
                    unpacked in (0, info.file_size), "inconsistent ZIP data descriptor")
        else:
            require((crc, compressed, unpacked) == (info.CRC, info.compress_size, info.file_size),
                    "inconsistent ZIP local sizes")
        compressed_start = start + name_size
        cursor = compressed_start + info.compress_size
        compressed_ranges[info.filename] = (compressed_start, cursor)
        next_offset = ordered[position+1].header_offset if position+1 < len(ordered) else central_offset
        require(cursor <= next_offset, "overlapping ZIP member")
        if flags & 8:
            descriptor = data[cursor:next_offset]
            if len(descriptor) == 16:
                require(descriptor[:4] == b"PK\x07\x08", "invalid ZIP data descriptor")
                descriptor = descriptor[4:]
            require(len(descriptor) == 12 and struct.unpack("<3L", descriptor) ==
                    (info.CRC, info.compress_size, info.file_size), "invalid ZIP data descriptor")
        else:
            require(cursor == next_offset, "unlisted ZIP local bytes")
        cursor = next_offset
    require(cursor == central_offset, "unlisted ZIP local bytes")
    return compressed_ranges


def decode(data):
    require(22 <= len(data) <= MAX_PACKET, "packet byte limit or truncated archive")
    # V1 has one classic directory, no ZIP64, attached programs, or archive comment.
    magic, disk, central_disk, local_n, count, size, offset, comment = struct.unpack("<4s4H2LH", data[-22:])
    require(magic == b"PK\x05\x06" and data.startswith(b"PK\x03\x04") and
            disk == central_disk == comment == 0 and local_n == count and 2 <= count <= MAX_OBJECTS + 2 and
            size <= 16384 and offset + size == len(data) - 22, "unsupported ZIP directory")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            require(len(infos) == count, "ZIP member count")
            compressed_ranges = check_zip_layout(data, infos, offset, size)
            members = {}
            for info in infos:
                name = info.orig_filename
                require(name == info.filename and name not in members and
                        (name in {"manifest.json", "ed25519.sig"} or match(name, "objects/" + HEX)),
                        "invalid or duplicate archive path")
                require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG) and
                        not (info.external_attr & 0x410) and not (info.flag_bits & ~0x80e) and
                        info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "unsupported member type")
                limit = {"manifest.json": MAX_MANIFEST, "ed25519.sig": 64}.get(name, MAX_FILE)
                require(0 <= info.file_size <= limit, "member size limit")
                members[name] = info
            require("manifest.json" in members and "ed25519.sig" in members, "missing signed envelope")
            def read_member(info):
                # Bound the actual decompressor read as well as the declared size.
                with archive.open(info) as member:
                    content = member.read(info.file_size + 1)
                require(len(content) == info.file_size, "truncated member")
                if info.compress_type == zipfile.ZIP_DEFLATED:
                    start, end = compressed_ranges[info.filename]
                    inflater = zlib.decompressobj(-15)
                    checked = inflater.decompress(data[start:end], info.file_size + 1)
                    require(inflater.eof and not inflater.unused_data and not inflater.unconsumed_tail and
                            checked == content, "unlisted compressed member bytes")
                return content

            raw = read_member(members.pop("manifest.json"))
            signature = read_member(members.pop("ed25519.sig"))
            manifest = strict_load_bytes(raw)
            sizes = check_manifest(manifest)
            require(len(signature) == 64, "invalid signature length")
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(manifest["public_key"])).verify(signature, raw)
            payloads = {}
            for name, info in members.items():
                digest = name[8:]
                require(digest in sizes and info.file_size == sizes[digest], "unexpected payload or wrong length")
                content = read_member(info)
                require(len(content) == sizes[digest] and sha256_bytes(content) == digest, "payload digest mismatch")
                payloads[digest] = content
            return Packet(raw, signature, manifest, payloads)
    except InvalidSignature as exc:
        raise ValueError("invalid Ed25519 signature") from exc
    except (zipfile.BadZipFile, UnicodeError, RecursionError, TypeError, struct.error, zlib.error) as exc:
        raise ValueError("invalid drop encoding or member") from exc
