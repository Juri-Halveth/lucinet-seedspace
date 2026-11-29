"""On-demand local QUASAR portal. Its search is the same function as the CLI."""
from __future__ import annotations

import hmac
import hashlib
import json
import os
import secrets
import sqlite3
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ..jsonutil import strict_load_bytes
from . import catalog, integration, packet

PAGE = "/quasar/raeume/"
NETZ_CONTRACT = "halveth.local-integration.v1"
WEB = Path(__file__).parent / "web"
ASSETS = {PAGE: ("index.html", "text/html; charset=utf-8"),
          PAGE+"room.css": ("room.css", "text/css; charset=utf-8"),
          PAGE+"room.js": ("room.js", "text/javascript; charset=utf-8"),
          PAGE+"projection.js": ("projection.js", "text/javascript; charset=utf-8")}


def configuration_digest(room, public_index):
    # A backup may have the same signed room identity and a different receipt history.
    paths = [os.path.normcase(os.path.realpath(path))
             for path in (room.database, room.keyring, public_index)]
    return hashlib.sha256(json.dumps(paths).encode("ascii")).hexdigest()


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, room, port, public_index=None):
        packet.require(type(port) is int and 0 <= port <= 65535, "invalid port")
        self.room = room
        self.public_index = integration.snapshot_path() if public_index is None else Path(public_index)
        self.config_digest = configuration_digest(room, self.public_index)
        self.token = secrets.token_urlsafe(32)
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(10)
        return sock, addr


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Searches and contents stay out of request logs.

    def reply(self, code, data, kind="application/json; charset=utf-8", attachment=None):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if self.path == "/api/identity" and code == 200:
            self.send_header("X-Leviathan-Search", NETZ_CONTRACT)
            self.send_header("X-Leviathan-Configuration", self.server.config_digest)
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if attachment:
            self.send_header("Content-Disposition", f'attachment; filename="{attachment}"')
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def route(self, post=False):
        server = self.server
        room = server.room
        if self.headers.get_all("Host") != [server.origin[7:]] or (
                self.headers.get("Origin") not in (None, server.origin)):
            return self.reply(403, {"error": "local origin required"})
        split = urlsplit(self.path)
        path = split.path
        args = parse_qs(split.query, keep_blank_values=True, max_num_fields=8)
        packet.require(all(len(v) == 1 for v in args.values()), "repeated query parameter")
        params = {k: v[0] for k, v in args.items()}
        if post:
            if (self.headers.get_all("Origin") != [server.origin] or
                    not hmac.compare_digest(self.headers.get("X-Leviathan-Session", ""), server.token)):
                return self.reply(403, {"error": "missing local authorisation"})
            packet.require(not params and path in ("/api/inspect","/api/import","/api/create"), "unknown action")
            size = self.headers.get_all("Content-Length", [])
            packet.require(len(size) == 1 and size[0].isascii() and size[0].isdecimal()
                           and len(size[0]) <= 8 and not self.headers.get("Transfer-Encoding"), "invalid request length")
            length = int(size[0])
            limit = 8192 if path == "/api/create" else packet.MAX_PACKET
            packet.require(0 < length <= limit, "request size limit")
            expected_type = "application/json" if path == "/api/create" else "application/octet-stream"
            packet.require(self.headers.get_content_type() == expected_type, "invalid media type")
            data = self.rfile.read(length)
            packet.require(len(data) == length, "incomplete upload")
            if path == "/api/inspect":
                return self.reply(200, room.receive(data, inspect=True))
            if path == "/api/import":
                expected = self.headers.get("X-Reviewed-Drop", "")
                packet.require(packet.match(expected, packet.HEX), "inspect the drop first")
                return self.reply(200, room.receive(data, expected=expected))
            spec = strict_load_bytes(data)
            packet.keys(spec, "collection parents")
            packet.array(spec["parents"], 32)
            data = room.make(spec["collection"], spec["parents"])
            result = room.receive(data)
            return self.reply(200, {"drop": result["drop"], "receipt": result["receipt"]})
        if path in ASSETS or path == "/":
            name, kind = ASSETS[PAGE if path == "/" else path]
            if path == "/":
                self.send_response(302)
                self.send_header("Location", PAGE)
                self.end_headers()
                return
            return self.reply(200, (WEB/name).read_bytes(), kind)
        if path == "/api/head":
            with room.connect() as db:
                return self.reply(200, {"receipt": catalog.cutoff(db, None)[0]})
        if path == "/api/identity":
            with room.connect() as db:
                return self.reply(200, {"contract": "halveth.leviathan.portal.v1", "identity": room.identity(db)})
        if path == "/api/status":
            with room.connect() as db:
                return self.reply(200, {"identity": room.identity(db), "session": server.token,
                            "receipts": [dict(r) for r in db.execute("SELECT * FROM receipts ORDER BY seq DESC")],
                            "collections": [r[0] for r in db.execute("SELECT DISTINCT collection FROM selection ORDER BY collection")]})
        if path == "/api/netz/search":
            packet.require(not params.keys() - {"q", "source", "room_scope", "at", "limit", "include_historical"},
                           "unknown query parameter")
            history = params.get("include_historical", "false")
            packet.require(history in ("true", "false"), "include_historical must be true or false")
            result = integration.aggregate(
                params.get("q", ""), room=room, public_index=server.public_index,
                source=params.get("source", "all"), room_scope=params.get("room_scope", "all"),
                at=int(params["at"]) if "at" in params else None, limit=int(params.get("limit", "80")),
                include_historical=history == "true")
            return self.reply(200, result)
        if path == "/api/search":
            packet.require(not params.keys() - {"q","at","limit","scope"}, "unknown query parameter")
            return self.reply(200, catalog.search(room, params.get("q",""), scope=params.get("scope","all"),
                              limit=int(params.get("limit","80")), at=int(params["at"]) if "at" in params else None))
        if path == "/api/object":
            return self.reply(200, catalog.read_object(room, params.get("address",""), int(params["at"]) if "at" in params else None))
        if path == "/api/drop":
            mid = params.get("id","")
            return self.reply(200, room.repack(mid), "application/octet-stream", mid+".hlv")
        self.reply(HTTPStatus.NOT_FOUND, {"error":"not found"})

    def handle_route(self, post=False):
        try:
            self.route(post)
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            self.reply(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (OSError, RuntimeError, sqlite3.Error) as exc:
            self.reply(409, {"error": str(exc)})

    do_GET = do_HEAD = handle_route

    def do_POST(self):
        self.handle_route(True)


def serve(room, port, launch):
    with room.connect() as db:
        identity = room.identity(db)
    try:
        instance = LocalServer(room, port)
    except OSError as error:
        import errno
        if not launch or error.errno not in (errno.EADDRINUSE, 10048):
            raise
        origin = f"http://127.0.0.1:{port}"
        # Do not follow redirects or use a proxy to identify an existing local preview.
        from http.client import HTTPConnection
        conn = HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/api/identity")
            response = conn.getresponse()
            ok = response.status == 200 and strict_load_bytes(response.read(4097)) == {
                "contract": "halveth.leviathan.portal.v1", "identity": identity}
            compatible = response.getheader("X-Leviathan-Search") == NETZ_CONTRACT
            same_config = response.getheader("X-Leviathan-Configuration") == configuration_digest(room, integration.snapshot_path())
        except (OSError, ValueError):
            ok = False
        finally:
            conn.close()
        if not ok:
            raise RuntimeError("Port is in use by a different service or room. Use open --port 0.") from error
        if not compatible:
            raise RuntimeError("Hier läuft eine ältere Raumvorschau. Öffne die neue mit open --port 0.") from error
        if not same_config:
            raise RuntimeError("Der laufende Raum verwendet eine andere lokale Konfiguration. Verwende open --port 0.") from error
        webbrowser.open(origin + PAGE)
        return {"state": "existing-local-preview", "url": origin + PAGE}
    with instance as server:
        url = server.origin + PAGE
        print(url, flush=True)
        if launch:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return {"state": "closed"}
