# design-check

Sucht nach festen Regeln Stellen, an denen ein Datenbankentwurf an Grenzen stößt. Der Workflow `check-design`
ruft den Dienst auf, `stage` in der Anfrage wählt die Prüfung:

- `structure`: nur die Tabellen, ohne Zeilen. Jeder Befund ist ein Verdacht.
- `data`: leitet denselben Verdacht noch einmal ab und prüft ihn an gespeicherten und abgelehnten Zeilen.

## Anfrage (`design-check-request/v1`)

`requestId`, `stage` und `tables` (Tabellen aus `relational-sql/v1`, mit den Schlüsseln, Typen und Spalten der
aktuellen Datenbank, falls es eine gibt). Bei `data` zusätzlich `rows` (Zeilen je Tabelle)
und `rejected` (`table`, `values`, `error` aus der Collection `test_data`). Die Anfrage kommt gepackt über
`EVALUATION_INPUT_GZIP_BASE64` oder als JSON über stdin und `--input`.

## Ergebnis (`design-check/v1`)

Jeder Eintrag in `findings` enthält:

| Feld | Bedeutung |
| --- | --- |
| `id` | Test, Tabelle und Spalten; in beiden Prüfungen gleich |
| `test` | `store_two_things`, `split_field`, `add_value`, `change_fact`, `store_alone`, `delete_one` |
| `origin` | Verdacht aus der Struktur (`structure`) oder erst aus den Zeilen (`data`) |
| `status` | `suspected`, `confirmed`, `not_observed` |
| `table`, `columns`, `elementIds` | Ort in der Datenbank und im Diagramm |
| `observation` | was auffällt, ohne Regel und Reparatur |
| `situation` | Alltagsfall, der die Folge zeigen würde; Vorschlag für die Testdaten |
| `evidence` | Zeilen und Nummern der abgelehnten Zeilen, die den Befund belegen |
| `basis` | wogegen der Befund verstößt (`violates`), warum (`reason`) und welches Verfahren ihn gefunden hat (`method`); `kind` unterscheidet berechnete Normalform, Ablehnung durch die Datenbank und eigene Faustregel |

`rejections` ordnet jede abgelehnte Zeile ein: Ursache, zugehöriger Befund (`findingId`) und die frühere Ablehnung, aus der
sie folgt (`followsFrom`). Ohne Befund und ohne Vorgänger muss ein Mensch entscheiden, ob die Zeile realistisch ist.

## Regeln

| Test | Verdacht aus der Struktur | Bestätigt, wenn |
| --- | --- | --- |
| `store_two_things` | Schlüssel ohne Nummer, Kennung oder Datum bzw. Zeitpunkt neben einem Fremdschlüssel; Beziehungstabelle mit eigenen Spalten, deren Schlüssel nur aus Fremdschlüsseln besteht | die Datenbank eine Zeile ablehnt, die sich von der gespeicherten unterscheidet |
| `split_field` | Name wie `Straße/Ort` oder `Teileliste` | ein Feld unterschiedlich viele, gleich geformte Werte enthält |
| `add_value` | nummerierte Spalten | eine Zeile alle Spalten belegt |
| `change_fact` | Spalten mit gemeinsamem Wortanfang oder mit dem Namen einer anderen Tabelle | ein mehrfach vorkommender Wert immer dieselben anderen Werte mitbringt |
| `store_alone` | dieselben Spalten ohne eigene Tabelle; Pflichtverweis einer Entität | die Abhängigkeit an den Zeilen gilt oder eine Zeile ohne diese Angabe abgelehnt wird |
| `delete_one` | wie `store_alone`, ohne Pflichtverweis | die Abhängigkeit gilt und ein Wert nur einmal vorkommt |

## Normalformen

`normalForms` enthält je Tabelle die höchste verbleibende Normalform, Schlüsselkandidaten, Abhängigkeiten und Verstöße.

1. Sicher sind nur Abhängigkeiten aus dem Primärschlüssel und aus Unique-Constraints ohne leere Werte (`origin: schema`).
2. Weitere Abhängigkeiten sucht `normal_forms.py` stufenweise in den Zeilen (`origin: rows`). Mindestens zwei Werte müssen
   sich wiederholen, keine Zeile darf widersprechen, und unabhängige Spalten dürften höchstens mit einer
   Wahrscheinlichkeit von 0,1 so übereinstimmen. Bei Spaltenpaaren wird die Schwelle durch die Zahl der Paare geteilt.
3. Aus der Attributhülle folgen die Schlüsselkandidaten, daraus 2NF, 3NF und BCNF. 1NF wird über Listen in Feldern angenähert.

Ohne Zeilen bleibt `highest` leer: Die Schlüssel allein verstoßen gegen nichts. Leer bleibt es auch, wenn kein Verstoß belegt
ist, eine einzelne Spalte aber eine andere bestimmen könnte und dafür zu wenige Wiederholungen da sind. `undecided` zählt Abhängigkeiten, die die
Zeilen weder zeigen noch widerlegen.

`basis` und `normalForms` nennen Regel und Verfahren. Wer die Schwäche selbst finden soll, darf beide Felder nicht sehen.
Alle anderen Felder kommen ohne sie aus.

## Grenzen

- Fehlende Werte zählen bei Abhängigkeiten nicht: Sie belegen nichts und widerlegen nichts.
- Eine Abhängigkeit aus den Zeilen kann Zufall sein. Sie kann die Normalform senken, aber auch anheben, wenn dadurch ein
  weiterer Schlüssel entsteht. Die Begründung nennt dann zusätzlich den Verstoß nach den festgelegten Schlüsseln.
- Links in einer Abhängigkeit stehen höchstens zwei Spalten, und zwar Text, ganze Zahlen oder Teile des Schlüssels.
- Die Struktur wird an Spaltennamen erkannt. Bei `kunde` und `ort` in einer Bestellung entsteht vorab kein Verdacht.
- Eine Abhängigkeit, die nur in den Zeilen auffällt, bleibt `suspected`. Sie kann Zufall sein.
- Ein abgelehntes Duplikat beweist nur, dass sich die Zeilen unterscheiden. Ob es zwei verschiedene Dinge sind, wäre erst
  mit einer verborgenen Kennung in den Testdaten sicher.
- `not_observed` heißt: in diesen Zeilen nicht gesehen.
- Die Ursache einer Ablehnung wird aus der englischen Meldung von PostgreSQL gelesen.
