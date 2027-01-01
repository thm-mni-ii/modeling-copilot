# Agent-System: Baseline-Plan

Stand: 17.12.2026 · Status: Baseline S0–S7 umgesetzt

Fortsetzung: Subagenten, Rückfragen, Freigaben und die Oberfläche für Definitionen
stehen in [definition-platform.md](definition-platform.md).

Dieser Plan legt fest, wie die Baseline des agentischen Systems als eigene
Subkomponente `agents/` entsteht. Er ist die Referenz für jede Stufe. Was hier
nicht steht, gehört nicht in die Baseline. Abweichungen werden erst hier
eingetragen und dann umgesetzt.

Fachlicher Hintergrund: Obsidian, `01 Projects/Modeling Copilot/Agentisches System`
(Notizen 01–08).

## 1. Ziel und Abgrenzung

Die Baseline ist fertig, wenn Folgendes funktioniert:

- Eine angemeldete Person startet im Modellierungstool eine Agentensitzung.
- Die Sitzung läuft in einem eigenen Pod mit einem LangGraph-Agenten. Das Modell
  kommt über eine konfigurierbare Quelle: Dynamic Router, lokales CPU-Modell oder
  ein Fake-Modell für die Entwicklung.
- Browser und Agent sprechen über einen WebSocket miteinander. Die Antworten
  streamen.
- Die Sitzung lässt sich starten, stoppen, archivieren und wieder starten. Der
  Verlauf bleibt dabei erhalten, weil er in MongoDB liegt und nicht im Pod.
- Kontextbelegung, Tokenverbrauch und Aufrufzahlen sind je Sitzung sichtbar,
  ähnlich wie `/context` in Claude Code.

Nicht Teil der Baseline: Subagenten, Rückfragen und Freigaben (HITL), die
Prüfpunkte K1–K8, eine Oberfläche für Agentendefinitionen, Produktionsmanifeste
(`k3s-portainer.yaml`) und Langzeit-Memory bzw. Learner Model. Für Subagenten und
Updates steht unten trotzdem schon fest, wie sie später eingebaut werden, damit
die Baseline ihnen nicht im Weg steht.

## 2. Zuständigkeiten

| Teil | Verantwortet | Verantwortet nicht |
|---|---|---|
| `agents/` Orchestrator | Sitzungen und ihren Lebenszyklus, Pods anlegen und löschen, Weiterleitung zum Pod, Leerlauf, Abgleich nach Neustart | Nutzerrechte, Login |
| `agents/` Runtime (Pod) | eine Sitzung ausführen: Agent bauen, Läufe, Streaming, Checkpoints, Ereignisse, Kontextstatistik | Lebenszyklus, andere Sitzungen |
| `api/` | Anmeldung, Rechteprüfung (Sitzung gehört der Person), Weiterleitung von REST und WebSocket | Sitzungszustand, Pods, Agentenlogik |
| `web/` | Panel unter `web/src/agents/`, Service `web/src/services/agents.ts` | Agentenlogik |
| `dagu/` | später fachliche Werkzeuge (Bewertung) | nichts in der Baseline |

Die API schreibt nie in die Datenbank des Agentensystems. Sie ruft den
Orchestrator auf und prüft vorher die Rechte.

## 3. Architektur

```mermaid
flowchart LR
    W["web/src/agents<br/>Panel"] -- "REST + WS" --> A["api<br/>Rechte, Weiterleitung"]
    A -- "REST + WS<br/>Service-Key" --> O["Orchestrator<br/>Deployment, 1 Replica"]
    O -- "Kubernetes-API" --> K[("Namespace<br/>agent-runtime")]
    O -- "WS" --> P1["Session-Pod<br/>LangGraph-Runtime"]
    O -- "WS" --> P2["Session-Pod"]
    P1 --> M[("MongoDB<br/>DB agents")]
    O --> M
    P1 --> R["Modellquelle<br/>Router | lokal | fake"]
```

- Ein Image `modeling-copilot/agents:vN` mit zwei Einstiegspunkten:
  `python -m modeling_agents.orchestrator` und `python -m modeling_agents.runtime`.
  Orchestrator und Pods laufen dadurch immer mit derselben Codeversion.
- Session-Pods sind einzelne Pods ohne Deployment. Der Orchestrator legt sie mit
  dem Label `agents.modeling-copilot/session=<id>` an und löscht sie wieder.
  Kubernetes startet sie nicht selbst neu, das entscheidet der Orchestrator.
- Der Orchestrator erreicht die Pods über ihre Pod-IP im Cluster. Von außen sind
  nur Orchestrator-Endpunkte erreichbar.
- Eigene Datenbank `agents` auf der vorhandenen MongoDB, getrennt von `modeling`.

## 4. Entscheidungen

| Nr. | Frage | Entscheidung | Begründung |
|---|---|---|---|
| E1 | Ort im Repo | Top-Level `agents/`, Paket `modeling_agents` | Subkomponente wie `dagu/`, nicht in `api/` oder `web/` |
| E2 | Agentenschleife | `langchain.agents.create_agent` | genügt für die Baseline. `create_deep_agent` erst mit Subagenten und Skills, der Builder kapselt den Wechsel |
| E3 | Persistenz | `MongoDBSaver` mit synchronem `MongoClient`, `thread_id = session_id` | Zustand unabhängig vom Pod. Version 0.5.1 hat keinen eigenen async-Saver, die async-Methoden laufen über einen Executor (S0) |
| E4 | Pod pro Sitzung | ja, der Orchestrator legt ihn an | Wunsch nach Pods und eigenem Lebenszyklus. Eine Sitzung ohne Pod kostet nur Speicherplatz |
| E5 | Modellquellen | Registry `agents/config/models.yaml`, Anbieter `openai_compatible` oder `fake`. Einträge: `router` (Token fehlt noch), `local` (Ollama im Cluster), `fake` | Router und Ollama sprechen beide die OpenAI-API, also ein Codepfad. Token nur aus Secrets |
| E6 | Agentendefinition | YAML unter `agents/definitions/`, die Sitzung speichert eine Kopie mit Hash | bindet Sitzungen an ihre Version, Grundlage für die spätere Definitionsplattform |
| E7 | Browser-Authentifizierung am WS | erste Nachricht `{"type": "auth", "token": …}`, Frist 5 s | Token nicht in URL und Logs, kein zusätzlicher Ticket-Endpunkt |
| E8 | API → Orchestrator | Bearer `AGENTS_SERVICE_KEY`, Eigentümer-ID im Aufruf | gleiches Muster wie `DAGU_API_KEY` |
| E9 | Ereignisse | versionierte JSON-Hülle, laufende Nummer `seq`, gespeichert in `agent_events` | Wiederaufnahme nach Verbindungsabbruch über `after_seq` |
| E10 | Subagenten (später) | im selben Pod, als Werkzeug mit eigenem Kontext | siehe Abschnitt 8 |
| E11 | Tests | keine neuen Testdateien ohne ausdrücklichen Auftrag (`AGENTS.md`) | Prüfung über Abnahmeskripte unter `.local/tmp/agents-baseline/`, siehe Abschnitt 10 |

## 5. Lebenszyklus

```mermaid
stateDiagram-v2
    [*] --> starting: create
    starting --> active: Pod bereit
    starting --> failed: Pod startet nicht
    active --> stopping: stop / Leerlauf / Update
    stopping --> stopped: Pod gelöscht
    stopped --> starting: start
    stopped --> archived: archive
    archived --> stopped: unarchive
    failed --> starting: start
```

- `active` hat einen Unterzustand `run_state`: `idle`, `running`, später
  `waiting_input`.
- `stop` während eines Laufs bricht den Lauf ab. Es gilt der letzte Checkpoint.
- Leerlauf: Nach `IDLE_TIMEOUT_MIN` ohne Verbindung und ohne Lauf stoppt der
  Orchestrator die Sitzung.
- Abgleich: Beim Start des Orchestrators werden Datenbank und vorhandene Pods
  verglichen. Ein Pod ohne aktive Sitzung wird gelöscht. Eine Sitzung `active`
  ohne Pod wird `stopped`.
- Archivierte Sitzungen sind nur lesbar und tauchen in der Standardliste nicht
  auf. Löschen gibt es in der Baseline nicht.

## 6. Datenmodell (Datenbank `agents`)

| Collection | Inhalt | Wichtige Felder |
|---|---|---|
| `agent_sessions` | eine Sitzung | `_id`, `owner_id`, `status`, `run_state`, `definition` (Kopie), `definition_hash`, `runtime_image`, `pod_name`, `error`, `created_at`, `updated_at`, `last_activity_at` |
| `agent_events` | Ereignisprotokoll | `session_id`, `seq`, `type`, `data`, `ts`; eindeutiger Index `(session_id, seq)` |
| `checkpoints`, `checkpoint_writes` | LangGraph-Checkpoints | Namen aus dem Paket |

`seq` vergibt nur die Runtime der laufenden Sitzung. Pro Sitzung läuft höchstens
ein Pod, das sichert der Orchestrator über den Status.

## 7. Protokoll

Hülle für jede Nachricht: `{"v": 1, "type": …, "seq": …, "ts": …, "data": {…}}`.
Client-Nachrichten haben kein `seq`.

| Richtung | Typen |
|---|---|
| Client → Server | `auth`, `message` (Text), `cancel`, `ping` |
| Server → Client | `ready` (Status und letzte `seq`), `user_message`, `session_status`, `run_started`, `message_delta`, `message`, `tool_call`, `tool_result`, `run_completed`, `run_cancelled`, `run_failed`, `context_snapshot`, `error`, `pong` |

`message_delta`, `ready`, `error` und `pong` sind flüchtig (`seq: null`) und
werden nicht gespeichert. Alle anderen Ereignisse bekommen eine lückenlose `seq`.

Beim Verbinden schickt der Client `after_seq` mit. Die Runtime sendet zuerst die
gespeicherten Ereignisse danach und dann die neuen. Eine Sperre sorgt dafür, dass
dabei kein Ereignis doppelt ankommt oder fehlt (S2, Abnahme Punkt 12).

REST am Orchestrator (intern, über die API erreichbar):
`POST /sessions`, `GET /sessions?owner_id=`, `GET /sessions/{id}`,
`POST /sessions/{id}/start|stop|archive|unarchive`, `GET /sessions/{id}/events?after_seq=`,
WebSocket `/sessions/{id}/ws`.

Die API spiegelt das unter `/v1/agent-sessions` und prüft vorher, ob die Sitzung
der angemeldeten Person gehört.

## 8. Kontextstatistik und Subagenten

### Kontextstatistik

- Die System-Middleware `ContextStatsMiddleware` (`wrap_model_call`) zerlegt jede
  Modellanfrage in Segmente: Systemprompt, Werkzeugdefinitionen, Verlauf und
  Werkzeugergebnisse. Für jedes Segment schätzt sie die Token.
- Nach der Antwort ersetzt sie die geschätzte Summe durch
  `usage_metadata.input_tokens`. Dafür braucht `ChatOpenAI` die Option
  `stream_usage=True`. Ob vLLM das unterstützt, ist ungeprüft (S1).
- Die Kontextlänge kommt aus der Modell-Registry.
- Ergebnis: Ereignis `context_snapshot` mit Segmenten, Summe, Kontextlänge und
  freiem Rest. Summen je Sitzung und Lauf leitet das Web aus diesen Ereignissen
  ab, ein eigenes Statistikfeld in `agent_sessions` gibt es nicht (S7).
- Die Middleware fügt der Builder immer hinzu. Eine Definition kann sie nicht
  abschalten.

### Subagenten (nicht in der Baseline, Entscheidung jetzt)

- Subagenten laufen im selben Pod wie der Hauptagent: als Werkzeug mit eigener
  Schleife, eigenem Kontext und eigenem Checkpoint-Namespace.
- Gründe: Kein zusätzlicher Pod-Start pro Aufruf, also keine Sekunden Latenz.
  Checkpointer und Ereignisstrom werden gemeinsam genutzt, und LangGraph liefert
  Ereignisse aus Subgraphen über `ns` im selben Strom. Ein Subagent-Aufruf ist
  ohnehin nur ein Modellaufruf beim Router und rechnet nicht im Pod.
- Ein eigener Pod lohnt sich erst bei Isolationsbedarf (Codeausführung,
  Dateisystem) oder einem anderen Ressourcenprofil. Dann würde ein vom
  Orchestrator gestarteter Pod mit Agent-Protocol-Schnittstelle als
  `AsyncSubAgent` angebunden. Das ist eine spätere Erweiterung.
- Die Kontextstatistik weist Subagenten getrennt aus (über `ns`).

## 9. Updates und Versionen

- Jede Codeänderung bekommt einen neuen Image-Tag. Der Orchestrator gibt seinen
  eigenen Tag als `RUNTIME_IMAGE` an neue Pods weiter.
- Beim Rollout eines neuen Orchestrators laufen alte Pods weiter, bis sie im
  Leerlauf stoppen. Der nächste Start nutzt das neue Image und setzt am
  Checkpoint fort. Ein Stopp aller Sitzungen ist als Endpunkt vorgesehen
  (`POST /sessions/drain`, S4).
- Regeln für den Code:
  - Das Zustandsschema nur um Felder mit Standardwert erweitern.
  - Knoten und Werkzeuge nicht umbenennen oder entfernen, solange noch
    Sitzungen darauf warten.
  - Nebenwirkungen erst nach einer Freigabe ausführen, weil ein Knoten nach
    `interrupt()` neu startet.
- Die Sitzung speichert ihre Definition als Kopie. Eine geänderte
  Definitionsdatei wirkt nur auf neue Sitzungen.

## 10. Stufen

Jede Stufe endet mit einem lauffähigen, geprüften Stand und einer Freigabe. Die
nächste Stufe beginnt erst danach.

| Stufe | Inhalt | Abnahme |
|---|---|---|
| S0 Klärung | Versionen festlegen. Prüfen, ob `AsyncMongoDBSaver` mit MongoDB 4.4 läuft, ob Pods in kind die MongoDB erreichen und ob ein Router-Token bereitsteht | Ergebnisse in diesem Plan eingetragen, kein Produktcode |
| S1 Agent-Kern | Paketgerüst, Einstellungen, Modell-Registry, Definitionsladen, `build_agent`, Checkpointer, `ContextStatsMiddleware`, CLI-Runner | Gespräch mit Fake-Modell, Prozess beenden, neuer Prozess setzt fort. Mit Token zusätzlich gegen den Router |
| S2 Runtime-Prozess | WebSocket-Server einer Sitzung, Protokoll, Streaming, Abbruch, Ereignisse in `agent_events`, Wiederaufnahme | lokales WS-Skript: Nachricht, Stream, Abbruch, Neuverbindung mit `after_seq` |
| S3 Bereitstellung | Dockerfile, Manifeste (Namespace, ServiceAccount, Role nur für Pods, Orchestrator-Deployment, Service, Dev-NodePort, Secret), Sync-Skript und Compose-Dienst `agents-sync`, MongoDB-Anbindung. Dazu ein Ollama-Deployment `agent-models` mit PVC und kleinem tool-fähigem Modell (Image und Modell erst nach Freigabe des Downloads) | Orchestrator läuft im Cluster, `/healthz` erreichbar, richtiger Image-Tag. Modell `local` antwortet mit Tool Call |
| S4 Orchestrator | Sitzungsspeicher, Zustandsautomat, REST, Pod-Treiber, WS-Weiterleitung, Leerlauf, Abgleich, `drain` | im Cluster: anlegen, chatten, stoppen (Pod weg), starten (Verlauf da), archivieren, Orchestrator neu starten (Abgleich) |
| S5 API | `routes/agent_sessions.py`, `services/agents.py`, Eigentümerprüfung, WS-Weiterleitung mit Auth-Nachricht, API im `kind`-Netz | fremde Sitzung → 404, eigene funktioniert, WS über die API |
| S6 Web | `web/src/agents/` Panel mit Start, Stopp, Archiv, Chat und Status; Vite-Proxy mit `ws: true` | Ablauf im Modellierungstool, Lint der geänderten Dateien |
| S7 Kontextansicht | Panel für `context_snapshot` und Statistik | Werte stimmen mit `usage` überein |

Danach, jeweils mit eigener Planung: Subagenten, HITL mit `interrupt()`, K1–K8,
Werkzeuge aus Dagu, Definitionsplattform, Produktionsmanifeste.

## 11. Arbeitsweise

- Vor jeder Stufe: Auftrag mit Dateien, Schnittstellen und Abnahme aus diesem Plan.
- Umsetzung: Subagent je abgegrenztem Paket. Kern- und Designentscheidungen
  bleiben im Hauptverlauf.
- Prüfung: ein zweiter Subagent führt die Abnahme aus und prüft den Diff gegen
  diesen Plan und die Projektkonventionen. Danach ein Review im Hauptverlauf.
- Abschluss: Ergebnis, Prüfungen und offene Punkte melden, Freigabe der nächsten
  Stufe. Ein Commit pro Stufe, nur auf Anweisung.
- Abhängigkeiten in `agents/requirements.txt` mit festen Versionen pinnen. Nur
  `langgraph`, `langchain`, `langchain-openai`, `langgraph-checkpoint-mongodb`,
  `pymongo`, `fastapi`, `uvicorn[standard]`, `kubernetes`, `pyyaml`.

## 12. Ergebnisse S0 (16.12.2026)

- Python 3.12 (Image `python:3.12-slim`). Gepinnt: `langgraph==1.3.3`,
  `langchain==1.7.0`, `langchain-openai==1.8.10`,
  `langgraph-checkpoint-mongodb==0.5.1`, `pymongo==4.20.3`, `fastapi==0.168.1`,
  `uvicorn[standard]==0.58.0`, `kubernetes==37.0.3`, `PyYAML==6.0.5`.
- `create_agent` nimmt `checkpointer`, `store`, `context_schema` und `middleware`
  an (Signatur geprüft).
- `MongoDBSaver` läuft mit der vorhandenen MongoDB 4.4.29 ohne Replica Set. Ein
  zweiter Prozess setzt denselben Thread fort (Spike mit Fake-Modell).
- Pods in kind erreichen die MongoDB lokal über `host.docker.internal:27222`.
  Containernamen werden im Cluster nicht aufgelöst. In Produktion gilt die
  Cluster-interne Adresse. `MONGODB_URI` ist deshalb je Umgebung gesetzt.
- Router-Token gibt es noch nicht. Bis dahin laufen die Prüfungen mit `fake`
  und `local`, der Router-Pfad bleibt ungeprüft.
- Tests: keine Testdateien, nur Abnahmeskripte (Entscheidung 16.12.2026).

## 12a. Ergebnisse S3 (17.12.2026)

- `docker compose up agents-sync` baut `modeling-copilot/agents:v1`, importiert es
  in kind, wendet die Manifeste und das Secret an und lädt das Modell einmalig.
  Ein zweiter Lauf ändert nichts.
- `local` ist `qwen3:1.7b` über Ollama 0.40.23 im Cluster. Werkzeugaufrufe
  funktionieren. Ollama liefert `usage` im Stream, `context_snapshot.exact` ist
  also echt. Ein Lauf mit zwei Modellaufrufen dauerte auf der CPU knapp 60 s.
- Die NetworkPolicy greift in kind: Session-Pods sind nur vom Orchestrator aus
  erreichbar.
- Für S4: Session-Pods brauchen eine Readiness-Probe auf `/healthz`, weil der
  Pod sonst als bereit gilt, bevor uvicorn lauscht.

## 12b. Ergebnisse S4 (17.12.2026)

- Der Orchestrator (`modeling-copilot/agents:v2`) verwaltet Sitzungen über
  `agent_sessions`. Jeder Übergang ist ein bedingtes Update, gleichzeitige Starts
  ergeben genau einen Pod.
- Abgenommen im Cluster: Anlegen, Chat über das Gateway, Stopp (Pod weg,
  Ereignisse lesbar), Neustart mit erhaltenem Verlauf, Archivieren und
  Wiederherstellen, Leerlauf-Stopp, verwaiste Pods, Absturz (`failed`), `drain`.
- Das Gateway nimmt die Verbindung erst an und schließt sie dann mit 4401, 4404
  oder 4409. Ohne Annahme sähe der Client nur ein HTTP 403.
- Leerlauf: Eine offene Verbindung zählt als Aktivität. Die Frist läuft ab dem
  Trennen.
- Ungeprüft: Löschen eines Session-Pods von außen (`kubectl delete pod`); die
  Prüfung war in der automatischen Ausführung gesperrt. Bekannte Lücke: Ein
  Stopp während des Pod-Anlegens kann kurz einen verwaisten Pod hinterlassen,
  die Wartung räumt ihn auf.

## 12c. Ergebnisse S5 (17.12.2026)

- API: `services/agents.py` (Adapter) und `routes/agent_sessions.py`.
  REST unter `/v1/agent-sessions` mit Eigentümerprüfung. Eine fremde Sitzung
  liefert immer 404. `pod_name` und `runtime_image` bleiben intern.
- WebSocket `/v1/agent-sessions/{id}/ws?after_seq=`: erste Nachricht
  `{"type": "auth", "token": …}` innerhalb von 5 s, sonst 4401. Fremd oder
  unbekannt 4404, Orchestrator nicht erreichbar 1011. Den Schließcode des
  Orchestrators (z. B. 4409) gibt die API an den Browser weiter.
- Die API hängt lokal im `kind`-Netz und erreicht den Orchestrator über
  `desktop-control-plane:30089`. Produktionswerte fehlen noch.
- Abgenommen mit einem temporären API-Container und HS256-Tokens. Mit echten
  RS256-Tokens des lokalen Feedbacksystems ist der Ablauf noch nicht geprüft.

## 12d. Ergebnisse S6 (17.12.2026)

- Tab „Agent“ in der rechten Seitenleiste des Editors (nur freies Modellieren).
  Code unter `web/src/agents/` (`AgentSidebar.vue`, `useAgentSession.ts`) und
  `web/src/services/agents.ts`. Der Container bekommt nur Tab und Import.
- Verbindung: Auth-Nachricht mit dem aktuellen Token. Bei 4401 wird der Token
  einmal erneuert, bei 4404 oder 4409 neu geladen statt neu verbunden, sonst
  bis zu drei Wiederverbindungen. Doppelte Ereignisse fallen über `seq` weg.
- Vite-Proxy mit `ws: true`. Für Produktion muss der Reverse Proxy vor `/api`
  WebSocket-Upgrades durchlassen (liegt außerhalb von `web/`).
- Geprüft: Lint und `vue-tsc` ohne Fehler, Ablauf im Modellierungstool mit
  echtem Login vom Nutzer bestätigt.

## 12e. Ergebnisse S7 (17.12.2026)

- Knopf „Kontext“ im Agent-Tab öffnet `AgentContextPanel.vue`: belegte Token
  gegenüber Kontextlänge (exakt oder geschätzt), gestapelter Balken mit System,
  Werkzeuge, Verlauf, Werkzeugergebnisse und Frei, dazu Summen je Sitzung und
  letztem Lauf.
- Bei exakter Summe werden die geschätzten Segmente auf die Summe skaliert.
- Damit ist die Baseline (S0–S7) umgesetzt. Nächste Themen laut Abschnitt 10:
  Subagenten, HITL, K1–K8, Werkzeuge aus Dagu, Definitionsplattform,
  Produktionsmanifeste.

## 13. Offene Punkte

- Router: Token, Basis-URL und tool-fähige Modelle.
- vLLM: Liefert der Router `usage` im Stream (`stream_usage=True`)?
- Lokale Antwortzeiten: `qwen3:1.7b` auf der CPU ist für die Entwicklung gedacht,
  nicht für den Lehrbetrieb.
