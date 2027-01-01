# LUCINET 2.1.2 · Research Workbench

The local [LEVIATHAN Drop 1 exchange](contracts/leviathan-drop-v1.md) publishes selected LUCINET sources, receives signed peer publications and searches both histories. Run `python nova.py --workspace ROOM leviathan --help` for the peer commands. Signing and verification use the optional `leviathan` dependency group.

Read a bounded source collection, recover earlier work, compare declared structures across names, run a countertest, and build a reusable program with a receipt. The continuity core remains available with its existing commands, including the published 1.2.1 integrity and locking fixes.

The [2.0.3 maintenance notes](MAINTENANCE_2_0_3.md) describe the combined
workbench repairs, legacy build verification and regression coverage.

LUCINET 2.1 adds source-bound association expansion and essence comparisons
while retaining those repairs. Version 2.1.2 recognizes explicitly validated
essence inputs by their bound contract/tag rather than requiring a particular
filename suffix, and invalidates pre-fix cached analyses so existing workspaces
receive the corrected classification automatically. Start with explicit source cards, inspect each
quoted reading and its differences, and preserve the next unanswered question:

```bash
python nova/nova.py --workspace ./essence-demo init --name essence-demo
python nova/nova.py --workspace ./essence-demo essence-farm nova/examples/essence-nova-reviewed.json
python nova/nova.py --workspace ./essence-demo verify
```

The example is an analyst-authored comparison. An optional, explicitly chosen
local model can propose its own readings from `essence-nova.json`; those outputs
remain separate. Role matches are analogy candidates, and source-card URLs are
declared pointers until separately checked. See [WORKBENCH.md](WORKBENCH.md#association-expansion-and-essence-farming).

```bash
# Python 3.11+, no package installation for the base workbench
python nova/nova.py --workspace ./demo demo
python nova/nova.py --workspace ./research init --name research
python nova/nova.py --workspace ./research index ./my-notes ./my-code
python nova/nova.py --workspace ./research work "What did we already find?" --mode ATLAS
python nova/nova.py --workspace ./research work "Build a reusable analysis" --mode BUILD
python nova/nova.py --workspace ./research verify
```

`demo` uses a **fresh** workspace and prints the generated offline viewer path. See [WORKBENCH.md](WORKBENCH.md) for local AI generation, actual image/video/speech consumers, GitHub input, the LAGEFADEN integration, value-flow inquiry and their measured scopes. `run` remains the original receipt writer; **`work` executes the new controllers**.

The 2.0.1 continuation patch admits declared value-inquiry questions into the
work controller. Current-task relevance precedes recurrence when selecting a
question; the selected question and next action enter the resume seed. LUCINET
2.0.2 additionally bounds index reads across size races, turns corrupt DOCX
parsing into an explicit failed derivation, rejects oversized model query
patterns before structural matching, binds the final BUILD manifest, and keeps
retained analysis-history bytes reachable through integrity-bound references.


## Bounty impact gate

`bounty-impact` separates a suspicious flag from a reproducible, impact-bound report
candidate without executing an exploit or touching a target network:

```bash
python nova/nova.py --workspace ./research bounty-impact nova/examples/bounty-impact-tron-synthetic.json
```

See [BOUNTY_IMPACT.md](BOUNTY_IMPACT.md) for the gates, duplicate model, safety boundary
and the synthetic TRON-policy-shaped example.

## Preserved continuity core

LUCINET Core is a small, dependency-free Python runtime for **finding sources, preserving their exact bytes and status, writing research receipts, and resuming later without silently rewriting history**.

It is intentionally narrower than an AI model. It does not decide truth, execute discovered code, crawl the internet, or merge unrelated sources. It gives an agent or human a durable provenance layer underneath those activities.

## What it gives you

- content-addressed source storage with SHA-256;
- version history when the same locator changes;
- `active`, `historical`, `superseded`, and `retracted` source states;
- Unicode-aware local search with source line spans;
- typed relations such as `SUPPORTS`, `CONTRADICTS`, `CORRECTS`, `MIRRORS`, `SEMIBRIDGES` and `FULLBRIDGES`;
- hash-chained Research Receipts;
- verified `RESUME` / next-seed state;
- stale predecessor rejection;
- strict JSON reading that rejects duplicate object keys;
- source/object/ledger/resume verification;
- reproducible ZIP export with a byte-and-hash manifest;
- no third-party Python runtime dependencies.

A retracted interpretation can still be found, but search marks it as **not current** and lowers its rank. A changed file becomes a new source record while the old one remains as a superseded predecessor.

If a locator later returns to an already stored superseded version, that version
becomes active again through new status events; the displaced version becomes
superseded. Source records and earlier receipts keep their original bytes.
Reingestion does not undo an explicit retraction.

## Run it

### Zero-install / offline

A repository checkout plus Python 3.11+ is enough:

```bash
python nova/nova.py --version
python nova/nova.py --workspace ./my-research init --name my-research
```

Windows also has:

```bat
nova\nova.cmd --version
```

Linux/macOS:

```bash
./nova/nova.sh --version
```

### Optional CLI installation

If normal Python package build tooling is available:

```bash
python -m pip install -e ./nova
nova --version
```

There are no third-party **runtime** dependencies. The zero-install launcher avoids package installation entirely.

## Five-minute workflow

```bash
mkdir my-research
cd my-research
nova init --name my-research

# Preserve files exactly. Nothing found here is executed.
nova ingest ./notes --tag research
nova ingest ./screenshots/red-star.png --tag ghost --meta description="red symbol candidate"

nova search "red thing with star"

# Keep a correction instead of deleting the old source.
nova source-status src_... retracted --note "later user correction"

# Add a typed relation with explicit source evidence.
nova relate "claim:pulsar-shield" CONTRADICTS "claim:pulsar-neutron-star" \
  --state historical --evidence src_...

# Search, bind the current hits, write a receipt and set the continuation seed.
nova run "find the old drone provenance work" \
  --mode ATLAS \
  --open "Where is the original C-DROHNE source?" \
  --next-seed "Reintegrate LAGEFADEN with the cUxS demonstration"

nova resume
nova verify
nova export nova-state.zip
```

## Eine Anfrage an lokale Quellen und das öffentliche Netz

Der lokale LEVIATHAN-Einstieg `netz` liest standardmäßig einen **mitgelieferten,
gespeicherten** Suchindex. `netz status` zeigt Quelle, Revision,
Beobachtungszeit, Dokumentzahl, Suchumfang und SHA-256. `liveComparison` bleibt
`NOT_PERFORMED`: Der Statusbefehl ruft die Website nicht ab. Für eine aktuelle
öffentliche HTTPS-Abfrage dient der separate LUCINET-Befehl `network-search`.
Auch ein im gespeicherten Index als `CURRENT` geführter Treffer erhält im
LEVIATHAN-NETZ-Ergebnis `status: UNKNOWN_CURRENT_STATE` und
`usable_as_current: false`; `status_at_snapshot` und `status_as_of` bewahren
die damalige Einordnung und ihren Zeitpunkt. Die historische Auswahl wird
weiterhin anhand des damaligen Indexzustands gefiltert.

```bash
python nova/nova.py --workspace ./research netz status
python nova/nova.py --workspace ./research netz search Fadennetz --source public --limit 3
```

In einem bereits initialisierten LUCINET-Workspace verbindet dieser ausdrücklich
gewählte Befehl die bestehende lokale Suche mit öffentlichen HALVETH-Beschreibungen:

```bash
python nova/nova.py --workspace ./research network-search "GG24"
python nova/nova.py --workspace ./research network-search "Inventar" --include-historical --limit 20
```

In Windows PowerShell, vom Repository-Hauptordner aus:

```powershell
python .\nova\nova.py --workspace .\research network-search "GG24"
python .\nova\nova.py --workspace .\research network-search "Inventar" --include-historical --limit 20
```

Der Befehl lädt ausschließlich
`https://juri-halveth.github.io/universum/api/search.json` per HTTPS-GET und
filtert beide Bereiche auf dem eigenen Rechner. Suchtext und lokale Quellen
werden nicht an den Server übertragen. Der Abruf verwendet keine Anmeldung
oder Cookies und folgt keinen Weiterleitungen. Es gibt keinen frei wählbaren
URL-Parameter. Der Workspace, Quellzustände und frühere Receipts bleiben unverändert.

Die JSON-Ausgabe trennt `local_source` und `public_description`. Jeder Treffer
enthält ID, Revision, Digest, Status und Beobachtungszeit. Bei lokalen Treffern
wird der Digest gegen die gespeicherten Quellbytes geprüft. Bei öffentlichen
Treffern bindet der Digest den Beschreibungseintrag; zusätzlich wird der gesamte
empfangene Index gehasht. Das prüft weder die vollständigen Originaldateien des
öffentlichen Projekts noch dessen Laufzeitverhalten. Öffentliche Quellen ohne
gebundene Revision behalten `revision: null`.

Standardmäßig erscheinen nur aktive lokale Quellen und die als aktuell
freigegeben markierten Einträge des abgerufenen öffentlichen Index.
`searchedAt` datiert die Abfrage; `observedAt` bleibt der jeweilige Quellenstand
und wird nicht auf den Abrufzeitpunkt gesetzt. `--include-historical` zeigt zusätzlich historische,
ersetzte und zurückgezogene Treffer mit ihrem jeweiligen Status. Ein datierter
18er-Bestand bleibt damit Geschichte, während ein aktiver 21er-Bestand als
aktuell erkennbar ist. Die bestehende Bedeutung von `search` bleibt erhalten.

Jeder Bereich meldet Trefferzahl, Rückgabelimit und Kürzung. Ein fehlgeschlagener
Bereich ergibt `state: PARTIAL`, einen benannten Scope-Fehler und Exitcode 2;
Treffer des anderen Bereichs bleiben verfügbar. Zwei erfolgreich durchsuchte
Bereiche ohne Treffer ergeben `state: OK`, eine leere Trefferliste und Exitcode 0.
`OK` bezeichnet den erfolgreichen Abruf und Suchlauf, keine vollständige Kenntnis
aller HALVETH-Dateien. Erfasst sind ausdrücklich eingelesene Workspace-Quellen
und die Beschreibungen im öffentlichen Index; unindexierte Dateien, private
Archive und vollständige öffentliche Repository-Inhalte werden nicht erschlossen.

Grenzen: 512 Zeichen Suchtext, 1–100 Treffer je Bereich (Standard 20), höchstens
2.000 lokale Quellrecords mit jeweils höchstens 8 MB sowie ein öffentlicher
Index mit höchstens 1 MB und 2.000 Beschreibungen. Der HTTPS-Abruf hat ein
Socket-Timeout von acht Sekunden. Größen-, Schema- und Integritätsfehler werden
als Fehler des betroffenen Bereichs ausgewiesen. Die Ausgabe bleibt lokal im
Terminal; der Befehl speichert oder veröffentlicht sie nicht automatisch.

### Einen Treffer gezielt lesen

`network-search --compact` liefert eine kleine Auswahlansicht mit derselben
Trefferreihenfolge, ID, Prüfsumme, Status und allen Scope-Fehlern. Mit der ID und
dem Digest eines Treffers lässt sich anschließend genau dieser Eintrag lesen:

```bash
python nova/nova.py --workspace ./research network-search "LUCINET" --compact --limit 5
python nova/nova.py --workspace ./research network-read '<id-aus-dem-treffer>' --expect-digest '<digest-aus-dem-treffer>' --max-chars 6000
python nova/nova.py source-tools
```

Die Platzhalter im zweiten Befehl werden durch die unveränderten Werte des
gewählten Treffers ersetzt. Der Leseweg prüft Bytes und aktuellen Status erneut;
bei lokalen Ableitungen berücksichtigt er auch den Status ihrer Ausgangsquelle.
Eine Rücknahme kann den Status ändern, obwohl die Prüfsumme gleich bleibt.
Ein öffentlicher Treffer enthält die Beschreibung aus dem Index. Seine
Prüfsumme bestätigt keine vollständige Repository-Datei.

Der Hostadapter `NovaSourceTools` stellt dafür zwei eng begrenzte Funktionen mit
strikten JSON-Schemata bereit. Er enthält keinen Modellclient und tätigt keinen
OpenAI-API-Aufruf. [Befehle, Ergebniszustände und Einbindung](SOURCE_TOOLS.md)
beschreiben den vollständigen Anschluss.

## Workspace format

LUCINET creates a `.nova/` directory inside the chosen workspace:

```text
.nova/
  config.json
  objects/<sha256>          exact source bytes
  sources.jsonl             immutable source records
  source-events.jsonl       status history, including retractions/supersession
  relations.jsonl           typed relations
  ledger.jsonl              hash-chained Research Receipts
  resume.json               verified latest continuation seed
  write.lock                persistent OS-lock anchor; omitted from exports
```

The source locator is descriptive provenance. The digest binds the bytes actually stored. A hash proves byte identity within the captured material; it does **not** authenticate an external publisher or physical observation.

## Research modes

The receipt records one of four explicit modes:

- `FLOW` — answer the current task with the smallest useful context;
- `ATLAS` — map the surrounding research space;
- `DEEP` — investigate one decisive question;
- `BUILD` — create or integrate a usable artifact.

For the preserved `run` command, the mode labels the receipt. The new `work` command executes distinct controllers: FLOW retrieves, ATLAS also compares structures and coverage, DEEP adds a selected unknown and countertest, BUILD also generates, compiles and checks an executable kit. Optional pure-function generation requires an explicit build specification and local model.

## Status and contradiction handling

LUCINET separates **retrieval** from **current interpretation**.

A historical, superseded or retracted source stays searchable because deleting it would destroy concept lineage. Only an `active` source has `usable_as_current: true`; the other statuses return `false` in both core search and the workbench. A historical inventory remains evidence for its dated snapshot, not the current total. Search returns:

```json
{
  "status": "retracted",
  "usable_as_current": false
}
```

That prevents a strong lexical match from silently reviving an interpretation that was later corrected.

`--exclude-retracted` removes only retracted hits. Historical hits remain visible
with their status, original bytes and earlier receipts preserved.

## Research Receipts

`nova run` writes a receipt containing:

- query and mode;
- exact source IDs, digests, status and hit spans used by the run;
- typed claims, when supplied;
- open questions;
- artifacts;
- visible relation IDs;
- predecessor run/hash;
- next seed.

The receipt is wrapped in a hash-chained ledger entry. `nova verify` recomputes the chain and refuses a stale `resume.json`.

Verification binds every resume field to the latest receipt and checks receipt
inputs, claim evidence and relation evidence against the retained source
inventory. Historical receipt statuses remain snapshots of their run; a later
retraction does not rewrite them. These checks establish internal consistency,
not authentication of an external publisher.

## Concurrent local work and exports

LUCINET 1.2.1 uses operating-system locks on a stable `write.lock` file: byte-range
locking on Windows and `flock` on Unix. A live writer keeps its lock regardless
of elapsed time; process exit releases the kernel lock automatically. The file
itself remains in place and must not be deleted while processes use the workspace.

Finish existing 1.2.0 writers before upgrading a workspace to 1.2.1. Concurrent
processes must all use the same locking protocol on the local filesystem; this
is not a distributed lock or a guarantee against direct file edits outside LUCINET.
Source, event and receipt formats remain unchanged.

Export holds this lock through verification and ZIP creation. Each archived
file is read once for both its manifest hash and ZIP entry, and the finished
archive atomically replaces its destination. The coordination lock is excluded.
Export destinations inside `.nova` are rejected. Repeated exports of unchanged
workspace data remain byte-identical.

## General-purpose integration

LUCINET Core is designed to sit underneath multiple HALVETH/LUCINET projects:

```text
LUCINET Core
  source continuity / receipts / resume
        ↓
LAGEFADEN
  source-time / coverage / decision-relevant gaps
        ↓
C-DROHNE / GUARDIAN
  multi-observer cUxS demonstration
```

Other projects can use only LUCINET Core without importing LAGEFADEN or drone concepts.

## Deliberate non-features

LUCINET Core does **not**:

- execute ingested Python, shell, JavaScript or binaries;
- infer that two sources describe the same real-world event;
- convert a citation or hash into authorization;
- treat a high search score as truth;
- call an LLM or external API by itself;
- claim operational, clinical, military, scientific or legal validity from a successful software test.

Those functions belong to explicit higher layers with their own contracts and tests.

## Tests

```bash
PYTHONPATH=nova/src python -m unittest discover -s nova/tests -v
python nova/nova.py --workspace /tmp/nova-demo init --name demo
python nova/nova.py --workspace /tmp/nova-demo verify
```

The regression suite covers source binding, Unicode search, binary metadata, retracted interpretations, version supersession, typed relations, receipt chaining, stale seeds, tamper detection, duplicate JSON keys and export integrity.

## License

Files under `nova/` are mapped in `nova/LICENSES.md`. The HALVETH Public-Interest Research License 2.0 text is included for the new original LUCINET Core material. Existing Seedspace files outside this path keep their pre-existing status and are not silently relicensed by this addition.
