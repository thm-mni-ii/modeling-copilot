# relational-schema

Leitet aus einem Modellgraphen (`graph-result/v1`) ein neutrales relationales Schema
ab und schreibt es als SQL für PostgreSQL und MySQL. Alles folgt festen Regeln;
Typen, die das Diagramm nicht nennt, schlägt danach der Dienst `type-suggestion` vor. Der Dienst verbessert das Modell nicht: Was im
Diagramm fehlt, meldet er, statt es zu raten.

Der Workflow `model-to-database` ruft den Dienst für das Schema auf. Hat eine Person das Schema bestätigt,
erzeugt `relational-schema-to-sql` daraus das SQL.

## Aufruf

Die Eingabe bestimmt den Schritt: Aus der unveränderten Ausgabe von `graph-parser` entsteht das
neutrale Schema, aus diesem Schema (`relational-schema/v1`) das SQL. Sie kommt über stdin, `--input` oder im
Workspace über `WORKFLOW_INPUT_PATH`. Das bestätigte Schema kommt mit der
Anfrage über `EVALUATION_INPUT_GZIP_BASE64` und enthält unter `review` alle Tabellen und Spalten mit den
bestätigten Werten. Ausgabe über stdout, `--output` oder
`WORKFLOW_OUTPUT_PATH`. Ungültige Eingaben enden mit Exitcode 1.

## Aufbau

| Datei | Aufgabe |
| --- | --- |
| `roles.json` | Bedeutung der Element- und Verbindungstypen je Sprache |
| `labels.py` | Namen, UML-Attributzeilen und Kardinalitäten aus Beschriftungen lesen |
| `mapping.py` | Graph auf Tabellen, Spalten, Schlüssel und Fremdschlüssel abbilden |
| `review.py` | bestätigte Namen, Typen und Schlüssel übernehmen, Verweise anpassen |
| `dialects.py` | SQL über SQLAlchemy Core erzeugen, Unterschiede der Datenbanken auflösen |

Eine neue Modellsprache braucht Einträge in `roles.json`. Ein neuer Dialekt braucht
einen Eintrag in `DIALECTS`, eigene Regeln für Schlüsseltypen und einen Lauf in der
echten Datenbank.

## Ergebnis (`relational-schema/v1`)

- `tables`: Name, Beschriftung, Rolle, Spalten, `primaryKey`, `foreignKeys`, `uniques`.
  Jede Tabelle, jede Spalte und jeder Fremdschlüssel nennt sein `elementId`.
- `typeSource` je Spalte: `diagram` (Typ steht im Diagramm), `reference` (folgt der referenzierten Spalte),
  `technical` (`row_id`) oder `open` (nicht angegeben, vorläufig `varchar(255)`).
- `notTransferred`: Elemente ohne Gegenstück im Schema, mit `code` und `reason`.
- `notes`: übertragene Elemente mit einer Besonderheit, etwa ein fehlender Schlüssel.

Der zweite Schritt liefert `relational-sql/v1`: `sql` enthält die Anweisungen je Dialekt in
Ausführungsreihenfolge, `tables` das bestätigte Schema.

## Regeln

| Im Modell | Im Schema |
| --- | --- |
| Entität, Klasse | Tabelle; ohne Schlüssel mit technischer Spalte `row_id` |
| schwache Entität | Schlüssel des Besitzers plus eigener Teilschlüssel |
| 1:N | Fremdschlüssel auf der N-Seite, `NOT NULL` nur bei angegebenem Minimum 1 |
| 1:1 | eindeutiger Fremdschlüssel auf der Seite, die den Partner braucht, sonst auf der zweiten |
| N:M, mehr als zwei Beteiligte | eigene Tabelle, Schlüssel aus allen Beteiligten |
| mehrwertiges Attribut | eigene Tabelle |
| Untertyp | teilt den Schlüssel des Obertyps, ein eigener Schlüssel bleibt eindeutig |
| zusammengesetztes Attribut | nur die Bestandteile werden Spalten |

Typen sind `varchar`, `char`, `integer`, `decimal`, `boolean`, `date`, `time` und `datetime`. Ohne Angabe gelten
`varchar(255)` und `decimal(10,2)`. PostgreSQL kennt kein `DATETIME`, dort steht `TIMESTAMP`.

In SERM gelten
unterstrichene Attribute als Schlüssel und kursive als Fremdschlüssel. Eingezeichnete
Fremdschlüssel werden übernommen und nicht doppelt angelegt.

Gelesene Kardinalitäten: `1`, `c`, `m`, `mc`, `n`, `*`, `0..1`, `1..*` und `(min,max)`.
`1:N` nennt nur Obergrenzen, daraus entsteht kein `NOT NULL`.

## Bestätigtes Schema

Ändern lassen sich Namen, Typen, Pflichtfelder und Primärschlüssel. Fremdschlüssel folgen dem neuen Namen und
Typ der Spalte, auf die sie zeigen. Wechselt der Primärschlüssel und verweisen andere Tabellen auf den alten,
bleibt dieser eindeutig. Eine unbenutzte `row_id` entfällt. Spalten hinzufügen oder entfernen geht noch nicht.

## Grenzen

- Die UML-Sprache hat kein Feld für Multiplizitäten. Gelesen wird nur eine
  Verbindungsbeschriftung wie `1 - 0..*` (Quelle zuerst). Fehlt sie, bleibt die
  Assoziation unübertragen.
- UML-Schlüssel brauchen eine Kennzeichnung wie `{id}` oder `<<PK>>`. Unterstreichung
  bedeutet in UML „statisch“ und zählt nicht.
- Der Graph enthält die gezeichnete Reihenfolge der Attribute nicht. Nach dem
  Schlüssel folgen die Spalten der Zell-ID.
- Mindestanzahlen, Obergrenzen über 1 und disjunkte oder vollständige Untertypen
  erzwingt die Datenbank nicht. Das steht in `notes`.

## Tests

Im Repository-Wurzelverzeichnis, mit installierter `requirements.txt`:

```bash
PYTHONPATH=dagu/workflow-services python -m unittest discover -s dagu/workflow-services/relational-schema/tests
```
