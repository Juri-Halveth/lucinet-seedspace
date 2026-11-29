"""Package a deliberately small reader/writer and one explicitly supplied, complete starter drop."""
import argparse
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

NOVA = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(NOVA/"src"))
from cryptography import __version__ as crypto_version
from halveth_nova.leviathan import packet
from halveth_nova.leviathan.room import save_new

CORE = ["__init__.py","engine.py","search.py","network_search.py","model.py","store.py","jsonutil.py"]
PEER = ["__init__.py","arguments.py","commands.py","catalog.py","packet.py","room.py","portal.py","integration.py","data/search.json",
        "web/index.html","web/room.js","web/room.css","web/projection.js"]


def package(source: Path, destination: Path):
    data = packet.read_limited(source,packet.MAX_PACKET)
    p = packet.decode(data)
    packet.require(not p.manifest["parents"] and set(p.payloads) == {o["sha256"] for o in p.manifest["objects"]},
                   "select a complete initial publication")
    paths = ["LICENSES.md","LICENSE-HALVETH-PIRL-2.0.md","contracts/leviathan-drop-v1.md",
             "examples/leviathan/client.py","examples/leviathan/leviathan.sh"]
    paths += ["src/halveth_nova/"+name for name in CORE]
    paths += ["src/halveth_nova/leviathan/"+name for name in PEER]
    files = {"nova/"+name:(NOVA/name).read_bytes() for name in paths}
    files["01-projektkarte.hlv"] = data
    files["START.sh"] = b'#!/usr/bin/env bash\nset -euo pipefail\nhere=$(cd -- "$(dirname -- "$0")" && pwd)\nexec bash "$here/nova/examples/leviathan/leviathan.sh" "$@"\n'
    guide = (NOVA/"examples/leviathan/START_HIER.template.md").read_text(encoding="utf-8")
    files["START_HIER.md"] = guide.format(count=len(p.manifest["objects"]), drop=p.id,
                                          fingerprint=p.publisher, crypto_version=crypto_version).encode()
    files["MANIFEST.json"] = json.dumps({n:{"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
                                    for n,raw in sorted(files.items())},indent=2).encode()
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for n,raw in sorted(files.items()):
            item=zipfile.ZipInfo(n,(2026,1,1,0,0,0));item.compress_type=zipfile.ZIP_DEFLATED
            item.external_attr=(0o100755 if n.endswith(".sh") else 0o100644)<<16
            z.writestr(item,raw)
    save_new(destination,buf.getvalue())
    return {"file":destination.name,"bytes":len(buf.getvalue()),"sha256":hashlib.sha256(buf.getvalue()).hexdigest(),
            "members":len(files),"starter":p.id,"publisher":p.publisher}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("initial_drop",type=Path)
    parser.add_argument("new_output_zip",type=Path)
    args=parser.parse_args()
    print(json.dumps(package(args.initial_drop,args.new_output_zip),indent=2))
