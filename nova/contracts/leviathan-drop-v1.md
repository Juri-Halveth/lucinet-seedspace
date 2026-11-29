# LEVIATHAN Drop 1 · Austauschvertrag

Der Vertrag `halveth.leviathan.drop.v1` dient dem lokalen Austausch freigegebener NOVA-Quellen. Zwei Teilnehmer können unabhängig publizieren. Der Empfänger entscheidet für seinen Raum, welches Paket er übernimmt. Transport ist eine einzelne Datei mit der empfohlenen Endung `.hlv`.

## Bytes prüfen

1. Lies ein klassisches ZIP aus genau einem Datenträger mit höchstens 4 MiB. Erlaubt sind gespeicherte oder mit Deflate komprimierte reguläre Dateien. Der Vertrag verwendet eine klassische Schlussstruktur ohne Archivkommentar und ohne ZIP64. Das zentrale Verzeichnis hat höchstens 16 KiB. Es gibt höchstens 66 Einträge. Lokale Mitglieder und zentrales Verzeichnis müssen die Datei lückenlos belegen; zusätzliche Bytes und nicht verwendete ZIP-Kommentare oder Extra-Felder sind unzulässig.
2. Erwarte genau einmal `manifest.json` und `ed25519.sig`. Weitere Einträge dürfen nur `objects/<64 kleingeschriebene Hexziffern>` heißen. Verzeichnisse, Links und mehrdeutige Namen werden zurückgewiesen. Der Referenzclient liest Mitglieder begrenzt in den Speicher.
3. Prüfe das höchstens 96 KiB große UTF-8-Manifest gegen die geschlossene Feldstruktur. Doppelte JSON-Schlüssel führen zur Ablehnung. Die Drop-ID ist SHA-256 der **exakten Manifestbytes**. Prüfe die abgetrennte, 64 Byte lange Ed25519-Signatur über dieselben Bytes. Das Manifest trägt den 32-Byte-Rohschlüssel in Hex. Sein Fingerabdruck ist SHA-256 der 32 dekodierten Bytes.
4. Prüfe Größe und SHA-256 jedes mitgelieferten Objekts. Jeder mitgelieferte Digest muss im Manifest stehen. Erlaubt sind höchstens 256 KiB pro Objekt und 3 MiB über die verschiedenen deklarierten Digests. Versionsgleiche Teilpakete dürfen deklarierte Nutzdaten auslassen.
5. Erst nach der vollständigen Prüfung darf der Empfänger den Vorgang in einer Transaktion übernehmen. Ein abgelehnter Import schreibt keinen Empfangsstand. Im lokalen Referenzclient gelten 256 Publikationen und insgesamt 64 MiB deduplizierte Nutzdaten pro Raum.

## Manifest

| Feld | Bedeutung |
|---|---|
| `contract`, `type` | Exakt `halveth.leviathan.drop.v1` und `publication`. |
| `public_key`, `room`, `name` | Roher öffentlicher Ed25519-Schlüssel, persistente Raum-ID aus 32 kleinen Hexziffern und Anzeigename. Der Namensraum ist das Paar aus Fingerabdruck und Raum-ID. |
| `collection`, `authored_at` | Ausdrücklich gewählte Sammlung und erklärte Autorenzeit in UTC. |
| `parents` | Bis zu 32 verschiedene Manifestdigests als kausale Vorgänger. |
| `objects` | 1 bis 64 signierte Quellbeschreibungen mit je einer innerhalb dieses Manifests eindeutigen Quell-ID. |
| `relations` | Bis zu 256 gerichtete, vom Herausgeber erklärte Beziehungen. |

Eine Quellbeschreibung enthält genau `id`, `slot`, `kind`, `title`, `rights`, `status`, `sha256`, `bytes`, `event_time`, `valid_from` und `valid_until`. Der lokale NOVA-Identifier hat die Form `src_` gefolgt von 20 kleinen Hexziffern. Sammlung, Slot und Art bestehen aus 1 bis 64 kleinen ASCII-Buchstaben, Ziffern oder Bindestrichen, beginnend mit einem Buchstaben oder einer Ziffer. Anzeigename, Titel und Rechteangabe sind druckbarer Text mit maximal 72, 180 bzw. 256 Zeichen. Für Status gilt das NOVA-Vokabular `active`, `historical`, `superseded`, `retracted`.

Zeitangaben verwenden das UTC-Format `YYYY-MM-DDTHH:MM:SS[.ffffff]Z` mit optional 1 bis 6 Nachkommastellen. Ereigniszeit und Geltungsgrenzen dürfen `null` sein. `bytes` ist eine nichtnegative Ganzzahl. Das Manifest kann unterschiedliche Aussagen zu denselben Nutzdaten enthalten. Eine konkrete signierte Aussage ist über `<drop>/<source_id>` adressierbar.

Jede Beziehung hat genau `source`, `predicate`, `target_drop` und `target`. Die Quelle gehört zur aktuellen Publikation. Mit `target_drop=null` steht auch das Ziel im aktuellen Manifest. Sonst ist `target_drop` eine ausdrücklich aufgeführte Vorgänger-ID. Das Prädikat stammt aus NOVAs `RELATION_TYPES`. Ein explizites `CONTRADICTS` bleibt im Suchgraphen sichtbar. Ein gemeinsamer Vorgänger mit mehreren Nachfolgern zeigt parallele Entwicklung an. Eine spätere Uhrzeit erteilt keiner Aussage Vorrang. Eine neue Auswertung kann auf mehrere Aussagen verweisen. Die Rückführung auf eine einzige gültige Fassung benötigt eine gesonderte fachliche Entscheidung.

Beim Zusammenstellen per Bash verweist `--link DERIVED_FROM:@src_…` auf eine Quell-ID derselben Auswahl. `leviathan add` gibt die Quell-ID zurück. Beim Erstellen müssen alle so adressierten Ziele in der Ausgabe enthalten sein. Für einen Bezug zu einer älteren Ausgabe gilt `--link REFERENCES:<drop>/<source_id>`. Beide Formen ergeben reguläre Beziehungen im signierten V1-Manifest.

## Lokaler Empfang und Suche

Der Referenzclient behält signierte Manifestbytes, Originalsignatur und eigene Empfangsschritte außerhalb der lokalen NOVA-Receipt-Kette. Nutzdaten werden nach Digest dedupliziert. Pro Publikation hält eine eigene Zuordnung den tatsächlichen Empfang des jeweiligen Objekts fest. Beim Weitergeben sind nur die für genau diese Publikation empfangenen Bytes enthalten. Ein identisches Paket erzeugt keinen zweiten Empfangsschritt. Neue Nutzdaten zum selben Manifest erzeugen einen Ergänzungsschritt. Eine andere ZIP-Kompression kann dieselbe Publikation transportieren. Ein Teilnehmer kann sie aus seinem eigenen Bestand wieder exportieren.

Der erste Empfang einer Publikation, die erste lokale Verfügbarkeit jedes Objekts und die Fingerabdruck-Zuordnung haben lokale Receiptpositionen. `search --at N` rekonstruiert den Wissensstand an Position N anhand der erhaltenen Receipts und der aktuell intakten gespeicherten Bytes. Eine spätere Beschädigung wird bei der Suche als fehlende Verfügbarkeit sichtbar und bei erneutem Empfang ausdrücklich abgewiesen; eine Reparatur benötigt einen gesonderten, nachvollziehbaren Schritt. Fehlende Eltern, fehlende Zielquellen und fehlende Bytes sind konkret aufgeführt. Ein unvollständiger Vorfahr begrenzt auch die Vollständigkeit seiner Nachfolger. Eine Auswahl nach Raum ist eine lokale Sichtentscheidung.

`search` zeigt publizierte eigene und übernommene fremde Quellen. Der Treffer enthält den Raum, Herausgeber, Quell-ID, Digest, signierten Quellstatus, Referenz auf die Publikation, Empfangsstand und Verfügbarkeit. `limit` begrenzt Trefferzeilen. Die Gesamtzahl und eine etwaige Kürzung stehen im Ergebnis. Für Textsuche werden Titel, ausgewählte Metadaten und UTF-8-Inhalte durchsucht. Andere Bytes lassen sich kontrolliert als Base64 lesen. Die private Arbeitsauswahl bleibt in der bestehenden lokalen NOVA-Suche.

## Nutzung und Wiederherstellung

`add` wählt eine Datei, einen öffentlichen Titel und die Nutzungsangabe bewusst für eine Sammlung aus. `unselect` nimmt sie aus der künftigen Auswahl. Bereits ausgegebene Pakete bleiben lesbar. Ein freigegebener Text kann selbst sensible Angaben enthalten. Die inhaltliche Auswahl trifft der Herausgeber. Lokale Pfade, ungewählte Quellen, Arbeitsnotizen, Resume und private Schlüssel gehören nicht zur Veröffentlichung.

Der Browser bindet IPv4-Loopback. Sein Portal lädt genau die Suchantworten des gewählten Raums. Alle Portal-API-Aufrufe benötigen ein Laufzeit-Token; schreibende Browseraktionen zusätzlich denselben Ursprung. `leviathan open` übergibt das Token ausschließlich als URL-Fragment an den bewusst geöffneten Browser; die Seite entfernt es sofort aus der Adresszeile und hält es im Tab-Sitzungsspeicher für ein Neuladen bereit. Ein bloßer lokaler HTTP-Aufruf erhält es nicht. Wer das Start-URL samt Fragment besitzt, kann den Portalzugang nutzen; das Token ist keine Authentisierung eines Betriebssystemkontos. Bei belegtem Port wird kein fremder Dienst wiederverwendet; `open --port 0` startet eine frische Vorschau. Private Schlüssel bleiben außerhalb des Arbeitsraums. Bei einem Schreibfehler nach dem Erstellen einer Paketdatei zuerst die Datei inspizieren und gegebenenfalls dieselbe Datei importieren.

Die neue Implementierung liegt unter der vorhandenen NOVA-Dateizuordnung in `LICENSES.md`. Rechteangaben für Nutzdaten stammen jeweils aus den signierten Objektbeschreibungen. Eine weitergehende Erlaubnis zur kommerziellen Integration ist eine gesonderte Lizenzentscheidung.
