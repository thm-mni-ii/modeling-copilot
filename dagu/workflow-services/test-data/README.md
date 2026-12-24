# test-data

Schreibt Testdaten für die Tabellen einer Datenbank. Der Workflow `generate-test-data` ruft den Dienst auf, danach
fügt die API jede Zeile einzeln ein. Was die Datenbank ablehnt, bleibt als Befund gespeichert.

Wer den Lauf startet, wählt das Modell:

- **KI-Server** (OpenAI-kompatibel): Die API fragt höchstens einmal pro Minute ab, welche Modelle er gerade anbietet.
- **Lokal:** Gemma 4 E4B (Q4_0, 5,2 GB) im Image, mit llama.cpp auf der CPU und ohne Netz. Es wird nur während eines
  Laufs geladen und braucht dann gut 5 GB Arbeitsspeicher.

Der Dienst wechselt nicht von selbst zum lokalen Modell. Antwortet der KI-Server nicht, endet der Lauf mit einem Hinweis.

## Schonender Umgang mit dem KI-Server

- Der Server bekommt immer nur eine Anfrage zur Zeit. Dafür sorgen genau ein Pod (`replicas: 1`, `Recreate`) und die
  Abarbeitung der Läufe nacheinander. Mehr Replikate würden parallele Anfragen erzeugen.
- Ist er beschäftigt oder lädt er ein Modell, wartet der Dienst 10, 30, 60 und 120 Sekunden und gibt nach dem fünften
  Versuch auf. Auf eine Antwort wartet er höchstens 5 Minuten. Bei 401, 403 und 404 fragt er nicht noch einmal.
- Der Server schreibt die Felder einer Antwort in alphabetischer Reihenfolge. Der Dienst nummeriert sie deshalb, damit
  die Gesamtzahl vor den Gruppen steht.

## Ablauf

1. Das Modell plant je Tabelle die Zeilenzahl und Gruppen gleichartiger Zeilen. Grundlage sind die Wünsche, die
   Zeilenzahl und, falls vorhanden, der Aufgabentext.
2. Es schreibt die Zeilen gruppenweise, in Portionen von höchstens 12.
3. Der Code gleicht die Anzahlen ab, vergibt künstliche Schlüssel und lässt bei Verweisen nur vorhandene Zeilen zu.
   Vollständige Wiederholungen verwirft er.

Das Modell erfährt nicht, welche Spalten der Primärschlüssel sind. Sonst vermeidet es die Fälle, an denen ein
schwacher Entwurf scheitert, etwa zwei Personen mit gleichem Namen.

## Aufgabe formulieren (`design-task-request/v1`)

Der Workflow `pose-design-task` nutzt denselben Dienst, damit der KI-Server weiterhin nur eine Anfrage zur Zeit bekommt.
Der Fall steht schon fest und ist in der Datenbank geprüft. Das Modell formuliert nur `situation`, `question` und
`reflection`. `design_task.py` verwirft Texte, die Regel oder Reparatur nennen, vor der Vorhersage das Ergebnis verraten
oder die Werte des Falls weglassen. Nach zwei unbrauchbaren Antworten ist `texts` leer, und die API nimmt ihre eigenen
schlichten Sätze. `attempts` enthält jeden Versuch mit den Gründen.

Schnelle Prüfung der Verbotsregeln: `python src/design_task.py`

## Ergebnis (`test-data/v1`)

`tables` enthält die Zeilen in Einfügereihenfolge, `plan` die Gruppen, `usage` Tokenzahlen, Antwortzeiten und Wiederholungen, `producer` Modell
und Version.

## Einstellungen

| Variable | Bedeutung |
|---|---|
| `TEST_DATA_MODEL_THREADS` | Threads des lokalen Modells |
| `TEST_DATA_MODEL_PATH` | Pfad zu einer anderen GGUF-Datei |
| `AI_SERVER_URL` | Adresse des KI-Servers bis einschließlich `/v1` |
| `AI_SERVER_TOKEN` | Token, nur aus einem Secret; ohne Token gibt es nur das lokale Modell |

Die API braucht beide `AI_SERVER_`-Werte ebenfalls. Lokal stehen sie in der ignorierten Datei
`.local/secrets/ai-server.env` (`AI_SERVER_TOKEN=…`). Compose liest sie für die API, für den Dienst entsteht daraus ein
Secret:

```bash
kubectl -n workflow-runtime create secret generic ai-server --from-env-file=.local/secrets/ai-server.env
```

Auf dem Server gehört der Token in die Secrets `modeling-copilot-api-secrets` und `ai-server`, siehe `k3s-portainer.yaml`.

## Gemessen

| Modell | 2 bis 4 Tabellen | 14 Tabellen mit Aufgabentext |
|---|---|---|
| Qwen3.8 27B, KI-Server | 1 bis 3 Minuten | knapp 4 Minuten |
| Gemma 4 E4B, lokal mit 4 Threads | 1 bis 2 Minuten (nur mit 2 Tabellen gemessen) | knapp 12 Minuten |

Zählwünsche halten die Modelle meist, aber nicht immer ein.

## Lokal bauen

Der Build lädt das Modell von Hugging Face und prüft dessen Prüfsumme. Mit einer vorhandenen Datei `model.gguf`:

```bash
docker build -f test-data/Dockerfile --build-context model=<Ordner> -t modeling-copilot/test-data:v9 .
```
