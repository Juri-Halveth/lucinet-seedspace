# LEVIATHAN · Ein eigener Raum

Dieses Paket enthält einen kleinen Teilnehmerclient, den Austauschvertrag und den ausdrücklich ausgewählten Start-Drop mit {count} Quellen. Du brauchst Git Bash oder Bash, Python ab 3.11 und das Python-Paket cryptography ab Version 40. Auf dem Erstellungsrechner lief Version {crypto_version}. Mit installierter Bibliothek funktionieren die folgenden Schritte offline.

## Auf einem weiteren Rechner

Entpacke das ZIP in einen eigenen Ordner und öffne dort Bash. Prüfe die Bibliothek mit `python -c "import cryptography; print(cryptography.__version__)"`. Falls sie fehlt, installiere sie einmal in deiner gewünschten Python-Umgebung, beispielsweise mit `python -m pip install "cryptography>=40"`.

```bash
bash START.sh drop inspect 01-projektkarte.hlv
bash START.sh init --name mein-labor
bash START.sh drop import 01-projektkarte.hlv
bash START.sh search "Förderfall"
bash START.sh netz search "GG24"
bash START.sh open
```

Der letzte Befehl öffnet den eigenen Loopback-Browser. Strg+C beendet die Vorschau. Mit `bash START.sh open --port 0` wählt das Betriebssystem einen freien Port. Der Datenraum liegt standardmäßig unter `~/.local/share/halveth/leviathan`, der Signierschlüssel separat unter `~/.halveth-leviathan-keys`. Diese Verzeichnisse bleiben auch dann erhalten, wenn du den Downloadordner leerst. Eigene Standorte kannst du vor dem ersten Start über `HALVETH_LEVIATHAN_HOME` und `HALVETH_LEVIATHAN_KEYS` setzen. Schütze das Schlüsselverzeichnis mit den Zugriffsrechten deines Benutzerkontos. Die Schlüsseldateien sind lokal unverschlüsselt. Sie gehören in keine Weitergabe.

Der Start-Drop heißt `{drop}`. Sein öffentlicher Schlüsselfingerabdruck lautet `{fingerprint}`. Vergleiche diesen Fingerabdruck persönlich oder über einen unabhängigen Kanal mit dem Herausgeber. Erst nach diesem Abgleich kannst du ihn mit `bash START.sh trust FINGERABDRUCK` zuordnen. Das Portal zeigt auch gültig signierte Pakete bislang unzugeordneter Schlüssel ausdrücklich an.

## Gemeinsame Suche

Der Teilnehmerclient enthält eine gespeicherte Kopie des öffentlichen Suchindex. Mit `bash START.sh netz search "GG24" --source public` kannst du sie bereits vor dem Anlegen deines Raums offline durchsuchen. Nach dem Import zeigt die gemeinsame Suche auch die passenden empfangenen Beiträge. Empfangsnummer und Beobachtungszeit des Index stehen in der Antwort. Für den Vergleich eines früheren Raumstands verwende zum Beispiel `--at 1`.

## Eigene Antwort zurückgeben

Schreibe deine Beobachtung in eine eigene Datei `meine-notiz.txt`. Wähle Titel und Nutzungsangabe, die für deine Datei zutreffen. Diese Befehle beziehen die Notiz auf den empfangenen Drop.

```bash
bash START.sh add meine-notiz.txt --collection antwort --slot notiz --title "Meine Beobachtung" --rights "Freigegeben für diesen Austausch"
bash START.sh drop create --collection antwort --parent {drop} --out meine-antwort.hlv
bash START.sh drop inspect meine-antwort.hlv
```

Gib nur die Datei `meine-antwort.hlv` an den anderen Teilnehmer. Er kann sie mit `halveth leviathan drop inspect meine-antwort.hlv` prüfen und mit `halveth leviathan drop import meine-antwort.hlv` übernehmen. Eine Verknüpfung mit einer bestimmten Quelle kannst du beim Auswählen als `--link REFERENCES:DROP_ID/QUELL_ID` angeben. Die IDs findest du in `search`.

Für eine wiederholte Gegenlesung nutze `search --at NUMMER`. `read DROP_ID/QUELL_ID` öffnet die übernommenen Bytes über ihre konkrete Veröffentlichung. Die Zahl ist ein lokaler Empfangsschritt. Jeder Teilnehmer führt eigene Empfangszeiten.

## Rechte und Integrität

Die mitgelieferten NOVA-Dateien sowie die neue Vertragsbeschreibung unterliegen der bestehenden Zuordnung in `nova/LICENSES.md`. Der kleine Client enthält den für den Dateiaustausch benötigten Ausschnitt. Die Lizenzkarte beschreibt auch Dateien der größeren NOVA-Distribution. Für die Objekte des Drops gelten die jeweiligen signierten Angaben unter `rights`. Eine eigene öffentliche Lizenzentscheidung für eine breitere externe Integration steht aus.

`MANIFEST.json` enthält Größe und SHA-256 der übrigen Paketdateien. Für einen Vergleich des vollständigen ZIPs erhältst du dessen Prüfsumme vom Absender.
