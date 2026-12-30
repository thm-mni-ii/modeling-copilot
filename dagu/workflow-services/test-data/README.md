# test-data

Zwei Aufgaben für Sprachmodelle auf dem KI-Server (OpenAI-kompatibel), lokal läuft keines:

| Anfrage | Workflow | Ergebnis |
| --- | --- | --- |
| `test-data-request/v2` | `generate-test-data` | `test-data/v2`: `tables` mit Zeilen in Einfügereihenfolge, `trials` (Verdachtsfälle, die die API in der Datenbank ausprobiert), `dropped` (Angaben mit Verweis ins Leere) |
| `design-evidence-request/v1` | `word-design-evidence` | `design-evidence/v1`: `texts` je `id` mit `question`, `learning`, `accident`; `refused` nennt verworfene Texte mit Grund |

Beide Ergebnisse enthalten `usage` (Anfragen, Tokens, Antwortzeiten, Wiederholungen) und `producer` (Modell und Version).

## Schonender Umgang mit dem KI-Server

- Der Server bekommt immer nur eine Anfrage zur Zeit. Dafür sorgen genau ein Pod (`replicas: 1`, `Recreate`) und die
  Abarbeitung der Läufe nacheinander. Mehr Replikate würden parallele Anfragen erzeugen.
- Ein ganzer Durchlauf braucht in der Regel zwei Anfragen: eine für die Zeilen aller Tabellen, eine für alle Texte.
- Lädt der Server ein Modell oder ist er überlastet (auch 400), wartet der Dienst 10, 30, 60 und 120 Sekunden und gibt nach dem
  fünften Versuch auf. Danach ist das nächste Modell der Liste `models` an der Reihe, falls es eines gibt.
  Auf eine Antwort wartet er höchstens 2,5 Minuten. Bei 401, 403 und 404 fragt er nicht noch einmal.
- Der Server schreibt die Felder einer Antwort in alphabetischer Reihenfolge. Der Dienst nummeriert sie deshalb.

## Zeilen (`generator.py`)

Grundsatz: Die Daten folgen dem Entwurf, wie er ist, auch wenn er falsch ist. Überflüssige Spalten werden gefüllt, unpassende
Typen nicht umgangen. Die Fehler, die daraus entstehen, sollen sichtbar werden.

1. Das Modell bekommt alle Tabellen, die ungefähre Zeilenzahl und, falls vorhanden, Aufgabentext, Anweisung und vorhandene Zeilen.
   Es schreibt die Zeilen als Listen in fester Spaltenreihenfolge. Erst ab etwa 500 Werten werden daraus mehrere Anfragen.
2. Mit `critical` soll es Fälle einbauen, an denen ein schwacher Entwurf scheitert, und Werte so wiederholen, dass Verstöße
   gegen 2NF und 3NF sichtbar werden. Jede Art hat ein eigenes Feld (`KINDS`): Wiederholung, gleicher Tag, gleicher Name,
   mehrere Werte, fehlende Angabe. In einem gemeinsamen Feld wiederholte das Modell fast nur denselben Fall.
   Die Verdachtsfälle der Strukturprüfung bekommt es dazu. `null` schaltet das ab, `many` lässt mehr solcher Fälle zu.
3. Zu jeder Spalte mit engem Typ nennt das Modell zusätzlich Werte, wie Menschen sie wirklich schreiben (`as people write it`),
   ohne dass der Typ genannt oder erzwungen wird. `misfit()` vergleicht sie mit dem Typ. Lehnt PostgreSQL einen Wert ab
   (`12a` als `integer`), entsteht eine eigene Zeile, die beim Einfügen scheitert. Nimmt es ihn verändert an (`01067` wird
   `1067`, `+490283737` wird `490283737`), kommt er in eine vorhandene Zeile. Dezimalkomma, Währung und Einheit zählen nicht.
4. Das Modell nennt berechenbare Spalten (Alter, Gesamtpreis) und Einträge mit mehreren Partnern (`TRIALS`).
5. Der Code vergibt künstliche Schlüssel, setzt die Werte hinter Verweisen ein und verwirft vollständige Wiederholungen.

Das Modell erfährt nicht, welche Spalten der Primärschlüssel sind. Sonst vermeidet es die Fälle, an denen ein
schwacher Entwurf scheitert, etwa zwei Personen mit gleichem Namen.

## Texte (`evidence.py`)

Was geschehen ist und warum, steht vorher fest. Das Modell formuliert es. Bei unsicheren Befunden schickt die API unter `doubt`
eine Frage mit zwei benannten Antworten mit. Wählt das Modell die Antwort `accident`, entfällt der Eintrag. Nach 60 Sekunden bricht
der Dienst ab. Ein Text, der keine Frage ist, zu lang ist oder zu einem
anderen Eintrag gehört, wird verworfen. Dann zeigt die API ihren eigenen einfachen Satz.

Schnelle Prüfung der Regeln: `python src/generator.py` und `python src/evidence.py`

## Einstellungen

| Variable | Bedeutung |
|---|---|
| `AI_SERVER_URL` | Adresse des KI-Servers bis einschließlich `/v1` |
| `AI_SERVER_TOKEN` | Token, nur aus einem Secret |

Die API braucht beide Werte ebenfalls. Sie fragt höchstens einmal pro Minute ab, welche Modelle der Server anbietet, und schickt
aus `TEST_DATA_MODELS` und `DESIGN_EVIDENCE_MODELS` (durch Komma getrennt) die angebotenen mit. Lokal steht der Token in der
ignorierten Datei `.local/secrets/ai-server.env` (`AI_SERVER_TOKEN=…`). Compose liest sie für die API, für den Dienst entsteht daraus ein
Secret:

```bash
kubectl -n workflow-runtime create secret generic ai-server --from-env-file=.local/secrets/ai-server.env
```

Auf dem Server gehört der Token in die Secrets `modeling-copilot-api-secrets` und `ai-server`, siehe `k3s-portainer.yaml`.

## Gemessen

Stand 24.12.2026, je Entwurf eine Anfrage, 1 bis 4 Tabellen:

| Modell | Zeilen | Texte | Eindruck |
|---|---|---|---|
| `Qwen/Qwen3.8-27B` | 26 bis 59 s | 11 bis 27 s | sofort bereit, für beide Aufgaben gewählt |
| `google/gemma-4-31B-it` | 194 und 337 s, mit Wartezeit | 10 bis 22 s, sobald geladen | setzt kritische Fälle zuverlässig um, Ersatzmodell |
| `Qwen/Qwen3.5-35B-A3B` | 592 s, fast nur Ladezeit | nicht geprüft | für den Unterricht zu lange nicht bereit |
| `Qwen/Qwen3-30B-A3B-Instruct-2507` | keine Antwort (400) | nicht geprüft | nicht verfügbar |

Getrennte Anfragen für gewöhnliche und kritische Zeilen fanden bei gleichen Regeln 19 statt 21 von 24 bekannten Schwächen und
dauerten länger. Mit eingeschaltetem Nachdenken brauchte die zweite Anfrage rund 5 Minuten oder brach ab.
