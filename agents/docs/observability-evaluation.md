# Vergleich: Beobachtung und Tracing (self-hosted)

Stand: 18.12.2026 · Status: B0–B4 erledigt, Entscheidung für die Entwicklung getroffen

Ziel: Klären, ob ein selbst gehostetes Werkzeug Tracing und Laufansicht übernimmt
oder ob Admin-Panel und Detailansicht alles aus den eigenen Ereignissen
(`agent_events`) bauen. Vorgabe: Alles läuft selbst gehostet, keine Daten
verlassen das Netz, kein SaaS, keine Lizenzpflicht.

## 1. Vorauswahl

| Kandidat | Ergebnis | Grund |
|---|---|---|
| LangSmith self-hosted | scheidet aus | Self-Hosting nur mit Enterprise-Plan und Lizenzschlüssel ([Doku](https://docs.langchain.com/langsmith/deploy-to-self-hosted-overview)) |
| LangGraph Studio | scheidet aus | braucht einen LangSmith-API-Key und den Agent Server (`langgraph-api`), passt nicht zur eigenen Runtime ([Doku](https://docs.langchain.com/oss/python/langgraph/studio)) |
| Jaeger oder Tempo mit OTel | nur Rückfall | Spans gehen hin (`LANGSMITH_OTEL_ENABLED`, `LANGSMITH_OTEL_ONLY`), aber die Oberflächen kennen weder Token noch Agent-Graph |
| **Langfuse** | Praxistest | Kernfunktionen ohne Lizenzschlüssel. Sessions, Nutzer, Token, Latenz, Agent-Graph. Schwere Infrastruktur: Web, Worker, Postgres, ClickHouse, Redis, S3/MinIO ([Doku](https://langfuse.com/self-hosting)) |
| **Arize Phoenix** | Praxistest | ein Container mit SQLite oder Postgres. Sessions über `thread_id` automatisch. Lizenz Elastic 2.0: Eigenbetrieb erlaubt, Angebot als Dienst für Dritte nicht ([Lizenz](https://raw.githubusercontent.com/Arize-ai/phoenix/main/LICENSE)) |
| **Eigener Weg** | Vergleichsbasis | `get_graph().draw_mermaid()` für den Graphen, Stream-Modus `tasks` für Start und Ende jedes Schritts, Kennzahlen aus `agent_events` |

Noch zu bestätigen: die Lizenz von Langfuse im Repository (MIT außerhalb von
`ee/`) und ob Phoenix eine eigene Graph-Ansicht hat.

## 2. Kriterien

1. **Datenhoheit:** keine ausgehenden Verbindungen bei abgeschalteter
   Telemetrie, im Netzwerk-Log des Containers geprüft.
2. **Inhalt:** Zyklen (Modellaufruf, Werkzeug, Middleware), Token je Aufruf,
   Latenz je Schritt und Lauf, Zeit bis zum ersten Token, Gruppierung nach
   Sitzung und Nutzer, Graph des Agenten.
3. **Anbindung:** Aufwand in der Runtime, Abhängigkeiten im Image, Verhalten
   bei ausgefallenem Backend (der Agent muss weiterlaufen).
4. **Betrieb:** Komponenten, Ressourcen, Weg nach K3s (Helm-Chart, Speicher).
5. **Datenschutz:** Nutzer nur pseudonym (ID, kein Name), Löschung je Sitzung.
6. **Zusammenspiel:** Was übernimmt das Werkzeug, was bleibt im Admin-Panel
   (Verwaltung, Kennzahlen für die Auswertung)?

## 3. Stufen

| Stufe | Inhalt | Abnahme |
|---|---|---|
| B0 | Kennzahlen mit dem Nutzer festlegen (Dauer, Fragen, Token, Antwortzeit, Zeit bis zum ersten Token, Werkzeugaufrufe) | Liste in diesem Dokument |
| B1 | Phoenix lokal per Compose-Profil `observability`, Anbindung über `openinference-instrumentation-langchain`, nur aktiv mit gesetzter Umgebungsvariable | ein `local`-Lauf mit Werkzeug ist als Trace mit Sitzung sichtbar |
| B2 | Langfuse lokal per offiziellem Compose-Setup im selben Profil, Anbindung über `langfuse.langchain.CallbackHandler` mit `langfuse_session_id` und `langfuse_user_id` | derselbe Lauf in Langfuse, Agent-Graph sichtbar |
| B3 | eigener Weg als Skizze: Mermaid-Graph und `tasks`-Ereignisse aus einem Lauf ausgeben | Ausgabe liegt vor, kein UI |
| B4 | Bewertung nach Abschnitt 2, Entscheidung | Ergebnis hier und in Obsidian-Notiz 09 |

Rahmen für B1 und B2:
- Die Backends laufen auf dem Host per Compose, nicht im Cluster. Pods
  erreichen sie wie MongoDB über `host.docker.internal`. Für K3s wird erst
  nach der Entscheidung geplant.
- Die Anbindung im Runtime-Image bekommt einen eigenen Tag. Ohne gesetzte
  Variable läuft die Runtime unverändert. Fällt der Kandidat weg, entfernen wir
  die Abhängigkeit wieder.
- Für beide Backends wird die Telemetrie abgeschaltet und vor dem ersten Lauf
  geprüft.
- Keine Tests im Repository, Abnahme wie bei der Baseline.

## 4. Downloads (Freigabe nötig)

- Phoenix: Image `arizephoenix/phoenix`.
- Langfuse: Images `langfuse/langfuse`, `langfuse/langfuse-worker`,
  `postgres`, `clickhouse/clickhouse-server`, `redis` oder `valkey`, `minio`.
- Python-Pakete im Runtime-Image: `openinference-instrumentation-langchain`,
  `opentelemetry-sdk`, `opentelemetry-exporter-otlp`, `langfuse`.

Größen und genaue Versionen werden vor dem Download ermittelt und genannt.

## 5. Ergebnis B1: Phoenix (18.12.2026)

- Image `arizephoenix/phoenix:version-23.0.0` (334 MB komprimiert), Compose-Profil
  `observability`, nur auf 127.0.0.1:6006, SQLite im Volume `phoenix-data`.
- Runtime `agents:v3`: `tracing.py` schaltet OpenInference nur mit
  `PHOENIX_COLLECTOR_ENDPOINT` ein. Der Wert kommt über `agent-secrets` und
  ist in Produktion nicht gesetzt. Pakete: `openinference-instrumentation-langchain==0.1.94`,
  `opentelemetry-sdk==1.46.2`, `opentelemetry-exporter-otlp-proto-http==1.46.2`.
- Ein Lauf mit `local` und Werkzeugaufruf ergab 11 Spans: Wurzel `LangGraph`,
  Knoten `model` und `tools`, die Middleware-Haken, zwei LLM-Spans mit Token
  (267/115 und 460/246) und den Werkzeug-Span. Jeder Span trägt `session.id`
  (= `thread_id`) und `user.id`.
- Latenzen kommen aus den Span-Zeiten. Die Zeit bis zum ersten Token liefert
  Phoenix nicht direkt.
- Einen Agent-Graphen zeigt Phoenix nicht, nur den Trace-Baum.
- Datenhoheit: Zusätzlich zur Telemetrie mussten `PHOENIX_DISABLE_AGENT_ASSISTANT`
  (sonst dauerhafte Verbindung zu `*.mintlify.app`) und für den lokalen
  Betrieb `PHOENIX_ENABLE_AUTH=false` gesetzt werden. Danach gab es keine
  ausgehenden Verbindungen mehr. Für K3s braucht es Auth.
- Ist das Backend nicht erreichbar, laufen die Agenten ungebremst weiter, der
  Exporter protokolliert nur einen Fehler.
- Lizenz Elastic 2.0, Eigenbetrieb erlaubt.
- Unabhängig nachgeprüft (18.12.2026):
  - Code im Orchestrator-Pod gleich der Quelle (bis auf Zeilenenden).
  - Session-Pods laufen auf `agents:v3`.
  - Ein Session-Pod ohne `PHOENIX_COLLECTOR_ENDPOINT` startet und läuft normal und erzeugt keine Spans.
  - Die Token in Phoenix stimmen mit `context_snapshot` überein (152/117 und 214/260).
  - Aus dem Phoenix-Container gehen keine Verbindungen nach außen.
  - Die Testdaten (Nutzer `b1-check`) sind aus MongoDB und Phoenix gelöscht.

## 6. Kennzahlen (B0, 18.12.2026)

Mit dem Nutzer festgelegt:
- **Umfang der ersten Version:** Kennzahlen je Sitzung, je Lauf und je Schritt.
- **Achsen:** Modell, Definition mit Version, Nutzer (pseudonyme ID) und
  Zeitraum (Tag, Woche). In der ersten Version dienen sie zum Filtern und
  Gruppieren der Listen.
- **Später:** Vergleichsstatistik (Mittelwert, Median, p95, Fehlerquote).
- **Inhalte:** Die Liste zeigt nur Kennzahlen. Fragen, Antworten und
  Werkzeugergebnisse sehen nur Admins in der Detailansicht einer Sitzung.

Quelle „Ereignisse“ heißt: aus `agent_sessions` und `agent_events` ableitbar,
ohne Änderung an der Runtime.

| Ebene | Kennzahl | Quelle heute | Lücke |
|---|---|---|---|
| Sitzung | Dauer (Anlage bis Archivierung oder jetzt) | `agent_sessions.created_at`, `updated_at` | Archivierungszeitpunkt nicht eigens gespeichert |
| Sitzung | Aktive Zeit (Summe der Phasen im Status `active`) | – | Statuswechsel mit Zeitstempel fehlen |
| Sitzung | Neustarts, Leerlauf-Stopps, Abstürze | – | dito, mit Grund (`user`, `idle`, `crash`, `drain`) |
| Sitzung | Fragen | Anzahl `user_message` | – |
| Sitzung | Läufe nach Ergebnis (fertig, abgebrochen, fehlgeschlagen) | `run_completed`, `run_cancelled`, `run_failed` | – |
| Sitzung | Token ein und aus gesamt | Summe der exakten `context_snapshot` | nur bei Modellen mit `usage` |
| Sitzung | Kontextspitze (`used` / `context_window`) | Maximum über `context_snapshot` | – |
| Sitzung | Agent-Aktivzeit (Summe der Laufdauern) | Laufdauern, siehe unten | – |
| Lauf | Antwortzeit | `ts` von `run_started` bis Laufende | – |
| Lauf | Zeit bis zum ersten Token | – | `message_delta` wird nicht gespeichert; Zeitpunkt des ersten Deltas ins Laufende-Ereignis schreiben |
| Lauf | Modellaufrufe, Werkzeugaufrufe nach Name | `run_completed.model_calls`, `tool_call` | – |
| Lauf | Token ein und aus | `run_completed` | – |
| Lauf | Ergebnis mit Fehlertext | Laufende-Ereignis | – |
| Schritt | Dauer je Modellaufruf | näherungsweise: `ts` des vorigen Ereignisses bis `context_snapshot` | genau nur mit Startzeit im Snapshot oder aus Spans (B1) |
| Schritt | Dauer je Werkzeugaufruf | näherungsweise: `tool_call` bis `tool_result` | dito |
| Schritt | Token pro Sekunde | `output_tokens` / Dauer des Modellaufrufs | erbt die Genauigkeit der Dauer |

Für die Achsen ist alles vorhanden: `definition.model`, `definition.id` und
`version`, `definition_hash`, `owner_id` und die Zeitstempel.

Zu erfassen bleiben drei Dinge. Wo sie erfasst werden, wird in B4
entschieden, denn ein Tracing-Werkzeug liefert einen Teil davon mit:
1. Statuswechsel einer Sitzung mit Zeitstempel und Grund. Das gehört in den
   Orchestrator und ist unabhängig vom Werkzeug.
2. Zeit bis zum ersten Token. Phoenix liefert sie nicht direkt.
3. Genaue Dauer je Schritt. Phoenix liefert sie aus den Spans, der eigene Weg
   bräuchte eine Startzeit im Snapshot.

## 7. Ergebnis B2: Langfuse (18.12.2026)

- **Aufbau:** Sechs Dienste im Compose-Profil `observability`, ohne das
  KI-Gateway: `langfuse-web` und `langfuse-worker` 4.101.0, ClickHouse
  26.3.62.3, Postgres 17, Redis 7 und MinIO von Chainguard (per Digest
  gepinnt). Images von Docker Hub statt `docker.langfuse.com`, zusammen etwa
  970 MB komprimiert. Nur die Oberfläche ist veröffentlicht
  (127.0.0.1:3000). Organisation, Projekt, API-Schlüssel und lokales Login
  legt die Headless-Init an, mit festen Entwicklungswerten in
  `docker-compose.yaml`.
- **Ressourcen:** im Leerlauf etwa 2,1 GB RAM, davon Web 0,9 GB und Worker
  0,7 GB. Phoenix braucht einen Container.
- **Runtime `agents:v4`:** `langfuse==5.3.0`. Ist `LANGFUSE_BASE_URL`
  gesetzt, bekommt jeder Lauf den `CallbackHandler`. Über die Metadaten
  kommen `langfuse_session_id` und `langfuse_user_id` dazu. Ohne die
  Variable ändert sich nichts. Die Werte kommen über `agent-secrets`.
- **Inhalt:** Der Lauf mit `local` und Werkzeug ergab 11 Beobachtungen in
  derselben Struktur wie in Phoenix, jede mit Sitzung und Nutzer.
  - Die Generations tragen Token und `completionStartTime`, damit gibt es die
    **Zeit bis zum ersten Token**: 4,6 s und 2,3 s.
  - Das Eingabe-Token teilt Langfuse in neu und Cache (1 + 151, 62 + 152).
    Zusammen stimmen sie mit `context_snapshot` überein, die Ausgabe ebenso.
  - Jede Beobachtung trägt `langgraph_node` und `langgraph_step`. Daraus baut
    Langfuse den Agent-Graphen. Die Ansicht selbst ist noch nicht im Browser
    angesehen.
- **API:** Langfuse 4 läuft im Modus `events_only`. Die alten Endpunkte
  (`/api/public/traces`, `/sessions`, `/observations`) antworten mit 404,
  Lesen geht über `/api/public/v2/observations` mit `fields=`. Löschen je
  Trace geht über `DELETE /api/public/traces`.
- **Datenhoheit:**
  - Die Telemetrie ist aus (`TELEMETRY_ENABLED=false`).
  - Laut Doku fragt die Oberfläche beim Öffnen die neueste Version bei
    `langfuse.com` ab. Das ist nicht abschaltbar, enthält keine Trace-Daten
    und ist vom Nutzer akzeptiert.
  - Bei der Momentaufnahme liefen alle Verbindungen der sechs Container und
    des Session-Pods ins Compose-Netz, ins Cluster oder zu
    `host.docker.internal`. Nach außen ging keine.
- **Ausfall:** Bei gestopptem `langfuse-web` läuft eine Sitzung normal. Ihre
  Spans gehen dabei verloren, es gibt keinen Puffer über den Batch hinaus.
  Das gilt genauso für Phoenix.
- **Lizenz:** MIT außerhalb von `ee/`. Der Compose-Betrieb ist laut Doku nur
  für lokale Nutzung und eine Test-VM gedacht. Die Doku empfiehlt mindestens
  4 Kerne und 16 GiB, für K3s gibt es ein Helm-Chart.
- **Testdaten** (Nutzer `b2-check`) sind aus MongoDB und Langfuse gelöscht.
  Stand danach: Die Runtime exportiert nach Langfuse, Phoenix ist nicht
  gesetzt.

## 8. Ergebnis B3: eigener Weg (18.12.2026)

Wegwerf-Skript im Image `agents:v4`, ohne Änderung an der Runtime:
`agent.get_graph().draw_mermaid()`, dann ein Lauf mit
`stream_mode=["tasks", "messages"]`, `version="v2"` und `InMemorySaver`.

Graph der Definition `baseline-assistant` (Ausgabe gekürzt um Kopf und
Styles):

```mermaid
graph TD;
	__start__([<p>__start__</p>]):::first
	model(model)
	tools(tools<hr/><small><em>__tools = get_current_time</em></small>)
	ModelCallLimitMiddleware\2ebefore_model(ModelCallLimitMiddleware.before_model)
	ModelCallLimitMiddleware\2eafter_model(ModelCallLimitMiddleware.after_model)
	__end__([<p>__end__</p>]):::last
	ModelCallLimitMiddleware\2eafter_model -.-> ModelCallLimitMiddleware\2ebefore_model;
	ModelCallLimitMiddleware\2eafter_model -.-> __end__;
	ModelCallLimitMiddleware\2eafter_model -.-> tools;
	ModelCallLimitMiddleware\2ebefore_model -.-> __end__;
	ModelCallLimitMiddleware\2ebefore_model -.-> model;
	__start__ --> ModelCallLimitMiddleware\2ebefore_model;
	model --> ModelCallLimitMiddleware\2eafter_model;
	tools -.-> ModelCallLimitMiddleware\2ebefore_model;
```

Lauf mit `local` und Werkzeug (Auszug aus den `tasks`-Ereignissen):

| Zeit | Ereignis | Dauer |
|---|---|---|
| 0,006 s | Start `model` | |
| 15,822 s | Ende `model` | 15,8 s |
| 15,82 s | Start und Ende `tools` | 2,7 ms (anderer Lauf, gleiche Größenordnung) |
| 15,831 s | Start `model` | |
| 55,912 s | Ende `model` | 40,1 s |

Gesamtdauer 55,9 s. Erste sichtbare Modellausgabe (Text oder Tool-Call-Chunk):
15,5 s nach Start des ersten Aufrufs und 34,5 s nach Start des zweiten.

Befunde:
- **Graph:** Die Struktur liefert LangGraph selbst, mit Middleware-Knoten und
  bedingten Kanten (gestrichelt). `ContextStatsMiddleware` erscheint nicht, da
  sie nur den Modellaufruf umhüllt und kein eigener Knoten ist. Der Graph
  ändert sich nur mit der Definition und kann je `definition_hash` einmal
  erzeugt werden.
- **Live-Markierung:** Jedes `tasks`-Ereignis nennt Knotenname, Task-ID,
  Auslöser und am Ende den Fehler. Ein Start markiert den aktiven Knoten im
  Graphen, das Ende gibt die genaue Dauer je Schritt. Es braucht keine neue
  Abhängigkeit, nur einen weiteren Stream-Modus in der Runtime. Der
  Checkpointer, den `tasks` voraussetzt, ist schon da.
- **Zeit bis zum ersten Token** lässt sich aus dem bereits genutzten
  `messages`-Stream je Modellaufruf messen: erster `AIMessageChunk` mit Text
  oder Tool-Call. Achtung, der Stream enthält auch Werkzeugergebnisse.
- **Definition offen:** Langfuse maß für einen ähnlichen Lauf 4,6 s und 2,3 s,
  das eigene Skript 15,5 s und 34,5 s. Vermutlich zählt Langfuse jeden Chunk,
  auch die leeren aus der Denkphase von `qwen3`, das Skript dagegen nur
  sichtbare Ausgabe. Nicht geprüft. Für die Auswertung muss festgelegt
  werden, welche Zeit gemeint ist.
- **Datenmenge:** Die Ergebnisse der Tasks enthalten die vollständigen
  Zustandsänderungen mit Nachrichten. Gespeichert werden dürften nur Name,
  ID, Zeiten und Fehler.
- Damit wären die Lücken 2 und 3 aus Abschnitt 6 mit wenig Code im eigenen
  Ereignisstrom zu schließen. Lücke 1 (Statuswechsel) gehört ohnehin in den
  Orchestrator.

## 9. Ergebnis B4: Bewertung und Entscheidung (18.12.2026)

| Kriterium | Phoenix | Langfuse | Eigener Weg |
|---|---|---|---|
| 1 Datenhoheit | keine ausgehenden Verbindungen nach zwei Schaltern | Telemetrie aus. Update-Check ohne Trace-Daten bleibt, ist akzeptiert | nur eigene Datenbank |
| 2 Zyklen, Token, Latenz je Schritt | ja | ja | ja, mit `tasks` |
| 2 Zeit bis zum ersten Token | nein | ja (erster Chunk) | ja (frei wählbar) |
| 2 Sitzung und Nutzer | ja | ja | ja |
| 2 Agent-Graph | nein, nur Trace-Baum | ja, aus `langgraph_node` (Ansicht nicht gesichtet) | Mermaid aus der Definition plus Live-Markierung |
| 3 Anbindung | 3 Pakete, Instrumentierung | 1 Paket, Callback | kein Paket, ein Stream-Modus mehr |
| 3 Backend fällt aus | Agent läuft weiter, Spans verloren | Agent läuft weiter, Spans verloren | entfällt |
| 4 Betrieb | 1 Container | 6 Dienste, etwa 2,1 GB RAM im Leerlauf | keiner |
| 5 Datenschutz | zweite Kopie von Prompts und Antworten, Löschen je Trace | zweite Kopie, Löschen je Trace | nur `agent_events`, Löschen je Sitzung |
| 6 Rolle | Fehlersuche an Prompts | Fehlersuche, Graph, Zeit bis zum ersten Token | Admin-Panel, Kennzahlen, Detailansicht |

**Entscheidung des Nutzers:** In der Entwicklung bleiben alle drei Wege
erhalten und werden als Ansicht angeboten. Für Produktion wird später
entschieden. Bei der Zeit bis zum ersten Token werden beide Zeitpunkte
erfasst: der erste Chunk überhaupt und die erste sichtbare Ausgabe (Text oder
Tool-Call, je Lauf und je Modellaufruf).

Geprüft: Mit beiden Variablen gesetzt kam ein Lauf in Phoenix und in Langfuse
mit je 11 Einträgen an, ohne Dopplung. Stand danach: `agent-secrets` enthält
die Werte für beide Backends, die Testdaten (`b4-check`) sind gelöscht.

Folgen für die Planung von Admin-Panel und Detailansicht:
1. Der Orchestrator schreibt Statuswechsel mit Zeitstempel und Grund.
2. Die Runtime nimmt `tasks` in den Stream auf und speichert Schrittereignisse
   nur mit Name, ID, Zeiten und Fehler.
3. Die Runtime speichert je Modellaufruf den ersten Chunk und die erste
   sichtbare Ausgabe.
4. Die Detailansicht zeigt den Mermaid-Graphen je `definition_hash` mit dem
   aktiven Knoten. In der Entwicklung verlinkt sie die Sitzung zusätzlich in
   Phoenix und Langfuse.
5. Für Produktion offen: ob ein Werkzeug mitläuft, und wenn ja, welche
   Aufbewahrung und Löschung dort gilt.
