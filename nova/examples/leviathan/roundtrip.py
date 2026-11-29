"""Build a fresh two-participant demonstration with separate, short-lived CLI processes."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

NOVA = Path(__file__).resolve().parents[2] / "nova.py"
RIGHTS = "HALVETH demonstration; local evaluation and file exchange for this exercise."


def demonstrate(root: Path):
    root.mkdir(parents=True, exist_ok=False)
    exchange = root / "exchange"
    exchange.mkdir()
    material = root / "authoring"
    material.mkdir()
    steps = []

    def nova(who, *args, classic=False):
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1",
               "HALVETH_LEVIATHAN_KEYS": str(root / who / "private-keys")}
        start = time.monotonic()
        cmd = [sys.executable, "-B", str(NOVA), "--workspace", str(root / who / "workspace")]
        proc = subprocess.run(cmd + ([] if classic else ["leviathan"]) + list(map(str, args)),
                              check=True, env=env, capture_output=True, encoding="utf-8", timeout=30)
        steps.append({"participant": who, "command": args[0], "elapsed_ms": round((time.monotonic()-start)*1000, 2)})
        return json.loads(proc.stdout)

    def add(who, collection, slot, title, text, *refs, kind="note"):
        path = material / (slot + ".txt")
        path.write_bytes(text.encode("utf-8"))
        links = [arg for ref in refs for arg in ("--link", ref)]
        return nova(who, "add", path, "--slot", slot, "--title", title, "--kind", kind,
                    "--collection", collection, "--rights", RIGHTS, *links)["id"]

    def release(who, name, collection, *parents):
        refs = [arg for parent in parents for arg in ("--parent", parent)]
        return nova(who, "drop", "create", "--collection", collection, "--out", exchange/(name+".hlv"), *refs)["drop"]

    def receive(who, name):
        return nova(who, "drop", "import", exchange/(name+".hlv"))

    a = nova("A", "init", "--name", "Juri · Demonstrationsraum")
    b = nova("B", "init", "--name", "Labor B · lokaler Testteilnehmer")
    add("A", "public-demo", "project-map", "Öffentliche HALVETH-Projektkarte",
        "NOVA bewahrt Quellenbytes und Herkunft. QUASAR zeigt Ansichten. LEVIATHAN verbindet die freigegebenen Räume.\n"
        "https://github.com/Juri-Halveth/lucinet-seedspace/tree/6534f581d53aca723aaa8d04cafc902e3125bb99/nova\n"
        "https://github.com/Juri-Halveth/leviathan-wallet-portal\n", kind="map")
    base_model = add("A", "public-demo", "model", "Kopplung · synthetische Messreihe",
                     "step,dimensionless_value\n0,0.0\n1,0.2\n2,0.4\n3,0.6\n", kind="dataset")
    base_note = add("A", "public-demo", "funding", "Förderfall · Taiwan Hypercerts Dashboard",
                    "Arbeitsnotiz zu GG24. In Pool 178 lässt sich Antrag 7 einer Zahlung von 2.000 DAI auf OP Mainnet zuordnen. "
                    "Die Auszahlung allein belegt keine spätere Nutzung.\n"
                    "https://optimism.blockscout.com/tx/0x03c236561bf1cb5a88c14170478735dd0fd640c02debf3015430b13774022e35\n")
    private = material / "private-control-7b21.txt"
    private.write_bytes(b"PRIVATE-CONTROL-NOT-FOR-PUBLICATION-7b21")
    private_id = nova("A", "ingest", private, classic=True)[0]["source_id"]
    base = release("A", "01-projektkarte", "public-demo")
    first = exchange / "01-projektkarte.hlv"
    inspection = nova("B", "drop", "inspect", first)
    assert inspection["key"] == "unassigned"
    nova("B", "trust", a["publisher"])
    nova("A", "trust", b["publisher"])
    assert receive("B", "01-projektkarte")["key"] == "known"
    # Independent local changes, with explicit relations to the same prior publication.
    update = add("A", "modell-v2", "model-v2", "Kopplung · zweite Modellversion",
                 "Synthetische Variante: Der Messwert steigt pro Schritt um 0,3. Ein zweiter Lauf soll den Unterschied prüfen.",
                 f"DERIVED_FROM:{base}/{base_model}", kind="model")
    left = release("A", "02-modellversion", "modell-v2", base)
    addition = add("B", "gegenlesung", "report", "Förderfall · Quelle der Gegenlesung",
                   "Die GG24-Retrospektive beschreibt die Piloten.\n"
                   "https://gov.gitcoin.co/t/gg24-public-goods-tooling-development-round-full-retrospective/25276/1\n",
                   f"REFERENCES:{base}/{base_note}", kind="source")
    interpretation = add("B", "gegenlesung", "interpretation", "Kopplung · alternative Interpretation",
                         "Die Steigung ist eine gesetzte Rechenregel. Aus diesen vier Werten folgt keine gemessene Kopplung.",
                         f"CONTRADICTS:{base}/{base_model}")
    right = release("B", "03-gegenlesung", "gegenlesung", base)
    receive("B", "02-modellversion")
    receive("A", "03-gegenlesung")
    joint = add("A", "auswertung", "joint-review", "Gemeinsame Auswertung · Modell und Gegenlesung",
                "Die zweite Modellversion und die unabhängige Interpretation werden gemeinsam gelesen. "
                "Die Parameter bleiben synthetisch. Die offene Methodenfrage bleibt sichtbar.",
                f"REFERENCES:{left}/{update}", f"REFERENCES:{right}/{interpretation}")
    final = release("A", "04-auswertung", "auswertung", left, right)
    receive("B", "04-auswertung")
    snapshots = [nova(who, "search", "", "--limit", 256) for who in ("A","B")]
    def inventory(s):
        return [(h["address"], h["sha256"], h["status"], h["available"]) for h in s["hits"]]
    assert inventory(snapshots[0]) == inventory(snapshots[1])
    assert snapshots[0]["relations"] == snapshots[1]["relations"]
    assert snapshots[0]["parallel_successors"] == snapshots[1]["parallel_successors"] == {base: sorted([left,right])}
    assert all(d["complete"] for s in snapshots for d in s["drops"])
    # No origin process or exchange file is needed in order to read locally.
    offline = nova("B", "read", base + "/" + base_model)
    assert offline["available"] and "dimensionless_value" in offline["content"]
    again = receive("B", "01-projektkarte")
    assert again["state"] == "already-present"
    import zipfile
    for f in exchange.glob("*.hlv"):
        with zipfile.ZipFile(f) as archive:
            body = b"\n".join(archive.read(n) for n in archive.namelist())
            for needle in [private.name.encode(), private.read_bytes(), private_id.encode(),
                           hashlib.sha256(private.read_bytes()).hexdigest().encode(), str(root).encode()]:
                assert needle not in body
    report = {"contract":"halveth.leviathan.local-run.v1", "scope":"two local workspaces, separate processes on one host",
              "participants":[a,b], "base":base, "left":left, "right":right, "joint":final, "joint_source":joint,
              "extra_source":addition, "snapshots":[s["snapshot"] for s in snapshots], "objects":len(snapshots[0]["hits"]),
              "relations":len(snapshots[0]["relations"]), "parallel_successors":snapshots[0]["parallel_successors"],
              "offline_read":hashlib.sha256(offline["content"].encode()).hexdigest(), "private_control":"excluded",
              "steps":steps, "archives":[{"file":f.name,"bytes":f.stat().st_size,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()}
                                         for f in sorted(exchange.glob("*.hlv"))]}
    (root/"RUN.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("fresh_directory", type=Path)
    print(json.dumps(demonstrate(parser.parse_args().fresh_directory), ensure_ascii=True, indent=2))
