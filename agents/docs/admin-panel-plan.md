# Plan: Admin-Panel für Agentensitzungen

Stand: 18.12.2026 · Status: Entwurf zur Freigabe

Grundlage: Kennzahlen aus `observability-evaluation.md` (Abschnitt 6) und die
Entscheidung aus B4 (Abschnitt 9). Zuständigkeiten wie in der Baseline: Der
Orchestrator verwaltet und berechnet, die API prüft Rechte und reicht weiter,
das Web zeigt an.

## 1. Ziel

Admins sehen alle Sitzungen mit Kennzahlen. In der Detailansicht verfolgen sie
eine Sitzung live und nur lesend: Verlauf, Läufe, Schritte und den Graphen des
Agenten mit dem aktiven Knoten.

Nicht Teil dieses Plans:
- Vergleichsstatistik (Mittelwert, Median, p95)
- Nutzung durch Staff oder Moderatoren
- Löschen von Sitzungen
- Produktionsbetrieb von Phoenix und Langfuse

## 2. Entscheidungen

| Nr. | Entscheidung | Herkunft |
|---|---|---|
| A-E1 | Zugriff nur mit globaler Rolle `ADMIN` | Nutzer |
| A-E2 | Aktionen über die API-Einstellung `AGENTS_ADMIN_ACTIONS`: `operate` (Standard, Produktion) erlaubt Ansehen, Stoppen und Neustarten. `full` (lokal per Compose) erlaubt zusätzlich Archivieren, Wiederherstellen und das Schreiben in der Live-Ansicht | Nutzer |
| A-E3 | Live-Ansicht nur lesend. Der Admin hängt sich als Beobachter an. Beobachter zählen nicht als Aktivität für den Leerlauf-Stopp, und ihre Eingaben verwirft die Runtime (außer im Modus `full`) | Nutzer, Absicherung in Runtime und API |
| A-E4 | Inhalte (Fragen, Antworten, Werkzeugergebnisse) nur in der Detailansicht, die Liste zeigt nur Kennzahlen | B0 |
| A-E5 | Kennzahlen berechnet der Orchestrator aus `agent_sessions`, `agent_events` und der neuen Statushistorie. Die API liest die Agenten-Datenbank nicht selbst | Baseline-Zuständigkeit |
| A-E6 | Kennzahlen pro Seite werden beim Abruf aggregiert (Index `session_id, seq` vorhanden). Wird das zu langsam, schreibt die Runtime eine Zusammenfassung je Sitzung | Abkürzung, als `shortcut:` markieren |
| A-E7 | Graph über `@maxgraph/core`, das der Modellierungseditor schon nutzt. Keine neue Bibliothek, auch kein Mermaid im Web | AGENTS.md |
| A-E8 | Graphstruktur liefert die Runtime beim Start aus `get_graph()`, gespeichert je `definition_hash` | B3 |
| A-E9 | Admin-Aktionen landen mit Admin-ID und Grund in der Statushistorie | Nachvollziehbarkeit |
| A-E10 | Links nach Phoenix und Langfuse nur, wenn `VITE_PHOENIX_URL` bzw. `VITE_LANGFUSE_URL` gesetzt sind (Entwicklung) | B4 |

## 3. Ergänzungen in der Erfassung

| Was | Wo | Form |
|---|---|---|
| Statuswechsel | Orchestrator, neue Sammlung `agent_session_history` | `{session_id, ts, from, to, reason, actor}`. Grund: `user`, `admin`, `idle`, `crash`, `drain`, `reconcile` |
| Schritte | Runtime, Stream-Modus `tasks` | Flüchtig `step_started {run_id, task_id, node}` für die Live-Markierung, gespeichert `step {run_id, task_id, node, started_at, duration_ms, error}`. Keine Zustandsdaten |
| Modellaufruf | Runtime, `context_snapshot` erweitert | `started_at`, `duration_ms`, `first_chunk_at`, `first_output_at` (erster Text- oder Tool-Call-Chunk) |
| Graph | Runtime beim Start, Sammlung `agent_graphs` | `{_id: definition_hash, nodes, edges}` aus `get_graph().to_json()`, Upsert |
| Beobachter | Runtime-WebSocket `?observer=1` | zählt nicht in `connections`, Eingaben nur im Modus `full` |

Die laufende Nummer `seq` vergibt weiter nur die Runtime. Die Statushistorie
liegt deshalb in einer eigenen Sammlung und nicht in `agent_events`.

## 4. Stufen

| Stufe | Inhalt | Abnahme |
|---|---|---|
| A1 | Erfassung nach Abschnitt 3 in Runtime und Orchestrator, Image `agents:v5` | Ein `local`-Lauf hat `step`-Ereignisse mit Dauer und beide Zeiten bis zum ersten Token. Start, Stopp und Leerlauf-Stopp stehen in der Historie. Der Graph ist gespeichert. Ein Beobachter verhindert keinen Leerlauf-Stopp |
| A2 | Admin-Endpunkte im Orchestrator: Liste über alle Nutzer mit Filtern (Status, Modell, Definition und Version, Nutzer, Zeitraum), Seiten, Sortierung und Kennzahlen je Sitzung; Detail mit Läufen und Schritten; Graph; Aktionen mit `actor` und `reason`. Indizes dazu | REST-Prüfung mit zwei Nutzern, die Kennzahlen stimmen mit den Ereignissen überein |
| A3 | API: `/v1/admin/agent-sessions` (nur `is_admin`), `AGENTS_ADMIN_ACTIONS`, Beobachter-WebSocket | Ein Nicht-Admin bekommt 403, `operate` blockiert Archivieren und Senden, `full` erlaubt beides |
| A4 | Web: Route `/admin/agents`, Eintrag in `administrationItems`, Liste mit `v-data-table-server` und Filtern nach dem Muster von `ViewAnalyticsPlatformPeople.vue` | Lint auf den geänderten Dateien, Ablauf durch den Nutzer |
| A5 | Web: Detailansicht `/admin/agents/:id` mit Kennzahlen (`KpiTiles`), Läufen, Schritten und Verlauf live. Die Verlaufsdarstellung wird aus `AgentSidebar.vue` als Komponente herausgelöst und dort weiterverwendet | wie A4, der Agent-Tab funktioniert unverändert |
| A6 | Web: Graph mit maxGraph, Layout aus maxGraph (vorher prüfen, ob ein eingebautes hierarchisches Layout reicht), aktiver Knoten aus `step_started`; Links nach Phoenix und Langfuse (URL-Format vorher prüfen) | wie A4 |
| A7 | Gesamtabnahme, Doku, Obsidian-Notiz 09 | Ablauf vom Start einer Sitzung bis zum Admin-Stopp |

Arbeitsweise wie bei der Baseline: Je Stufe ein Auftrag an einen Subagenten,
danach Review des Diffs und eine unabhängige Abnahme. Keine Tests im
Repository. Jedes geänderte Image bekommt einen neuen Tag. Die nächste Stufe
beginnt erst nach Freigabe.

## 5. Kennzahlen je Ansicht

Liste (je Sitzung):
- Nutzer, Status, Modell, Definition und Version
- Anlage und letzte Aktivität
- Dauer und aktive Zeit
- Fragen
- Läufe nach Ergebnis
- Token ein und aus
- Kontextspitze
- Agent-Aktivzeit

Detail:
- Kennzahlen wie in der Liste, dazu Neustarts, Leerlauf-Stopps und Abstürze
- Je Lauf: Antwortzeit, erster Chunk und erste sichtbare Ausgabe, Modell- und
  Werkzeugaufrufe, Token, Ergebnis mit Fehler
- Je Schritt: Knoten, Dauer, Fehler, bei Modellaufrufen Token pro Sekunde

## 6. Risiken und offene Punkte

- Bestehende Sitzungen haben keine Historie und keine Schritte. Ihre Werte
  bleiben leer und werden nicht nachberechnet.
- Leistung der Aggregation bei vielen Ereignissen (A-E6).
- maxGraph-Layout ohne Layout-Bibliothek ist noch nicht geprüft (A6).
- Live-Beobachtung von Lernenden ist datenschutzrechtlich zu begründen und
  gehört vor dem Produktivbetrieb in die Datenschutzinformation.
