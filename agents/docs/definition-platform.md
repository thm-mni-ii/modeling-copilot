# Definitionsplattform für Agenten

Stand: 01.01.2027 · Status: umgesetzt, nicht produktiv ausgerollt

Admins legen Agenten in der Weboberfläche an, testen sie und veröffentlichen sie.
Lernende wählen im Modellierungstool einen veröffentlichten Agenten. Dieses
Dokument beschreibt den umgesetzten Stand und die nächsten Schritte. Grundlage
ist der [Baseline-Plan](baseline-plan.md).

## 1. Drei Arten von Agenten

| Art | Technik | Wofür |
|---|---|---|
| Agent | LangChain `create_agent` | Ein Modell antwortet und nutzt Werkzeuge |
| Deep Agent | `deepagents` | Aufgaben, die das Modell selbst in Schritte und Subagenten zerlegt |
| Ablauf | LangGraph `StateGraph` | Schritte, Verzweigungen und Rückfragen sind festgelegt |

Ein Ablauf hat vier Arten von Schritten:

- **Agent**: eigene Anweisung, eigene Werkzeuge, wahlweise als Agent oder Deep
  Agent. Schreibt der Schritt in ein Zustandsfeld, bleibt das Ergebnis intern.
- **Werkzeug**: ruft ein Werkzeug ohne Modell auf. Die Argumente sind fest oder
  kommen aus dem Zustand.
- **Verzweigung**: Ein Modellaufruf oder eine Regel über den Zustand wählt einen
  Zweig. Passt keiner oder wurde die Verzweigung zu oft erreicht, gilt der Weg
  „Sonst“.
- **Rückfrage**: Der Lauf wartet auf eine Antwort und macht danach weiter.

Hat ein Schritt mehrere Nachfolger, laufen diese gleichzeitig.

### Standardparameter der Bibliotheken

Das Schema folgt den Parametern der drei Bibliotheken. Alle Werte der Tabelle
sind im Editor einstellbar und werden mit der Definition versioniert.

| Bibliothek | Parameter | Im Editor |
|---|---|---|
| LangChain | `model` und Modellparameter | Modell, Temperatur, Top P, Token, Zeitlimit, Wiederholungen, Seed, Stoppwörter |
| LangChain | `system_prompt`, `tools` | Anweisung, Werkzeuge |
| LangChain | `middleware` | 13 Bausteine, Reihenfolge wählbar |
| LangChain | `response_format` | Strukturierte Ausgabe als JSON-Schema |
| LangChain | `interrupt_on` | je Werkzeug: erlauben, Argumente ändern, ablehnen, selbst antworten |
| Deep Agents | `subagents`, `skills`, `memory` | Subagenten, Skills, Grundwissen, Notizen |
| Deep Agents | Dateiwerkzeuge, `permissions` | Auswahl der Werkzeuge, Dateirechte |
| LangGraph | `state_schema`, Reducer | Zustandsfelder mit Typ, „sammeln“ und „behalten“ |
| LangGraph | Kanten, parallele Schritte, `defer` | „Danach“, „Sonst“, „Auf alle parallelen Schritte warten“ |
| LangGraph | `retry_policy`, `timeout`, `error_handler` | Ausführung je Schritt |

Nicht einstellbar sind:

- Checkpointer und Store: Sie gehören zur Plattform.
- Zustands- und Kontextschemas als Python-Code: Definitionen bleiben Daten (D1).
- Haltepunkte und `debug`: Dafür gibt es Rückfragen, Freigaben und den Test.
- Node-Cache: Der Zustand ändert sich mit jeder Nachricht, und das Diagramm
  fehlt im Cache-Schlüssel.
- `Send`, Subgraphen und asynchrone Subagenten: bisher ohne Anwendungsfall.
- Middleware für Shell und Dateisuche: Sie würde auf den Pod zugreifen.

## 2. Entscheidungen

| Nr. | Entscheidung | Grund |
|---|---|---|
| D1 | Eine Definition besteht aus Daten ohne eigenen Code. Werkzeuge kommen aus `tools.py` oder von einem MCP-Server, den ein Admin verbunden hat | Was ein Agent darf, bleibt prüfbar |
| D2 | Editor, Orchestrator und Pod bauen Agenten mit derselben Funktion `build_agent` | Was die Prüfung besteht, startet auch im Pod |
| D3 | Ein Entwurf ist änderbar, eine veröffentlichte Version nicht. Zurückrollen heißt: ältere Version aktivieren | Laufende Sitzungen und Auswertungen behalten ihren Stand |
| D4 | `revision` schützt jede Änderung. Bei einem Konflikt antwortet die API mit 409 | Zwei offene Editoren überschreiben sich nicht |
| D5 | Aufruf- und Schrittgrenzen gelten immer. Die Definition setzt nur die Zahlen | Kein Agent läuft unbegrenzt |
| D6 | Aufgabe und Diagramm schickt der Browser mit jeder Nachricht. Das Modell bekommt sie erst, wenn es das Werkzeug aufruft | Ungespeicherte Änderungen sind sichtbar, der Kontext bleibt klein |
| D7 | Definitionen und Entwurfstests sind Admins vorbehalten. Lernende sehen nur Titel und Beschreibung | Anweisungen können Lösungshinweise enthalten |
| D8 | Die YAML-Dateien in `definitions/` legen nur Agenten an, die in der Datenbank fehlen | Änderungen aus dem Editor bleiben erhalten |

| D9 | Werkzeuge und Middleware haben dieselbe Form: Name, Texte, Konfigurationsschema und Funktion (`registry.py`) | Der Editor baut das Formular aus dem Schema. Ein neuer Baustein braucht keine UI-Änderung |
| D10 | MCP ist der Standard für Werkzeuge außerhalb dieses Repos | Andere Dienste lassen sich ohne neue Auslieferung anbinden |

## 3. Bausteine hinzufügen

### Werkzeug im Code

Ein Werkzeug ohne Einstellungen braucht eine Funktion und einen Aufruf von
`add_tool` in `agents/src/modeling_agents/tools.py`:

```python
@tool
def count_elements(runtime: ToolRuntime[RunContext]) -> int:
    """Return the number of elements in the user's diagram."""
    return len((runtime.context.diagram or {}).get("elements", []))

add_tool(count_elements, "Elemente zählen", "Anzahl der Elemente im Diagramm")
```

Soll der Editor Einstellungen anbieten, kommt eine Klasse mit `Config` als Basis
dazu, und `@tool_factory` ersetzt `add_tool`. `title` und `description` eines
Feldes erscheinen als Beschriftung und Hinweis. `get_current_time` ist das
Beispiel im Code.

Das Werkzeug steht nach der nächsten Auslieferung in Agenten, Subagenten und als
Schritt eines Ablaufs bereit.

### Middleware im Code

Middleware wird in `middleware/catalog.py` mit `@middleware(name, title,
summary, Config)` registriert. Die Funktion bekommt die geprüfte Konfiguration
und gibt ein `AgentMiddleware`-Objekt zurück.

### Werkzeuge von einem MCP-Server

Unter `/agents/tools` verbindet ein Admin einen Server über seine Adresse. Der
Orchestrator liest die Werkzeugliste und speichert sie. In Definitionen heißen
die Werkzeuge `<server>__<werkzeug>`.

- Zugangsdaten stehen nie in der Datenbank. Ein Header verweist auf ein Secret,
  zum Beispiel `Bearer ${MCP_TOKEN}`. Die Secrets legt der Betrieb an, siehe
  [README](../README.md#secrets-for-mcp-servers).
- „Werkzeuge neu laden“ übernimmt Änderungen des Servers. Fehlt danach ein
  Werkzeug oder ist der Server ausgeschaltet, meldet der Editor das in den
  betroffenen Agenten.
- Ein MCP-Server sieht die Argumente, die das Modell übergibt. Aufgabe und
  Diagramm erhält er nur, wenn sie darin stehen.
- Anders als bei Definitionen gibt es keine Versionen: Ändert der Server sein
  Werkzeug, gilt das auch für veröffentlichte Agenten.

## 4. Daten und Schnittstellen

| Collection | Inhalt |
|---|---|
| `agent_definitions` | je Agent: `draft`, `revision`, `active_version`, `archived`, letzte Änderung |
| `agent_definition_versions` | `_id` = `id@version`, `definition`, `hash`, `content_hash`, veröffentlicht von und am |
| `agent_mcp_servers` | Adresse, Verweise auf Secrets, geladene Werkzeuge, `revision` |
| `agent_notes` | Notizen eines Deep Agents je Person und Definition, nur mit „Notizen behalten“ |

Sitzungen haben zusätzlich das Feld `test`. Testsitzungen nutzen den Entwurf und
fehlen in der normalen Sitzungsliste.

Die API bietet `/v1/agent-definitions` und `/v1/agent-mcp-servers` an und leitet an den Orchestrator weiter.
Die Endpunkte stehen in der [README](../README.md).

Im Protokoll sind dazugekommen:

| Richtung | Typ | Bedeutung |
|---|---|---|
| Client → Server | `resume` | Antworten auf alle offenen Anfragen, in deren Reihenfolge. Freigaben enthalten `decision` und bei Bedarf `args` oder `text` |
| Server → Client | `input_requested`, `input_received` | Der Lauf wartet auf Fragen oder Freigaben bzw. läuft weiter |
| Server → Client | `step_started` (flüchtig), `step` | Beginn und Ende eines Schritts mit Dauer und Fehler. Im Test enthält `step` die geschriebenen Zustandsfelder |
| Server → Client | `structured_output` | Strukturierte Antwort |
| Server → Client | `evaluation` | Nur im Test: Urteil der Selbstprüfung |

`run_state` kennt jetzt auch `waiting_input`. Eine wartende Sitzung darf im
Leerlauf stoppen. Nach dem nächsten Start ist die Frage noch offen.

Lokale Modelle halten sich nicht immer an die strukturierte Ausgabe. Fehlt sie am
Ende eines Laufs, folgt ein weiterer Modellaufruf, der das Schema erzwingt.
Schlägt auch er fehl, endet der Lauf mit einem Fehler.

## 5. Oberfläche

- `/agents`: Übersicht mit Art, Version und offenen Angaben. Agenten lassen sich
  anlegen, kopieren und archivieren.
- `/agents/tools`: alle Werkzeuge und die verbundenen MCP-Server.
- `/agents/:id/edit`: oben der Aufbau als Graph, darunter Bestandteile und
  Einstellungen, rechts der Test. Während eines Laufs hebt der Graph die
  laufenden Schritte hervor.
- Fehlende Angaben prüft der Server und der Editor markiert sie im Graphen, in
  der Liste und am Eintrag. Testen und Veröffentlichen geht erst ohne offene
  Angaben.
- Der Testchat und der Agent-Tab im Modellierungstool verwenden dieselbe
  Komponente (`AgentChat.vue`).

## 6. Nächste Schritte

1. **Werkzeug für die Bewertung**: vorhandene Dagu-Workflows aufrufen, damit
   Hinweise auf geprüften Befunden beruhen.
2. **Hinweise am Diagramm**: ein Werkzeug, das Elemente markiert, statt sie nur
   zu benennen.
3. **Sitzungsübersicht für Admins**: Stufen A2–A6 im
   [Admin-Panel-Plan](admin-panel-plan.md). Die Schrittereignisse aus A1 sind
   vorhanden.
4. **Testfälle je Agent**: feste Eingaben vor dem Veröffentlichen gegen den
   Entwurf laufen lassen.
5. **Notizen über Lernende**: Die Funktion ist vorhanden und standardmäßig aus.
   Vor dem Einsatz ist zu klären, welche Daten gespeichert werden dürfen. Eine
   Oberfläche zum Ansehen und Löschen der Notizen fehlt noch.

Vorerst nicht geplant sind eigener Code in Definitionen und Verbindungen per
Ziehen im Graphen.
