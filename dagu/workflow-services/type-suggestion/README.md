# type-suggestion

Schlägt Datentypen für Spalten vor, zu denen das Diagramm keinen Typ nennt. Der Workflow `model-to-database`
ruft den Dienst nach `relational-schema` auf. Eine Person prüft die Vorschläge, bevor SQL entsteht.

Im Image läuft Gemma 4 E2B (Q4_0, 2,8 GB) mit llama.cpp. Es braucht kein Netz und keine Grafikkarte, aber gut 4 GB
Arbeitsspeicher.

## Ablauf

1. Je Tabelle eine Frage nach den Typen aller offenen Spalten (`typeSource: open`). Das Antwortformat lässt nur die
   bekannten Typen zu. Typen aus dem Diagramm fragt der Dienst nicht ab.
2. Für Textspalten schreibt das Modell je drei Beispielwerte. Sind alle gleich lang, wird daraus `char(n)`, sonst
   `varchar(255)`.
3. `check` markiert, was eine Person prüfen soll: Modellsicherheit unter 0,9, jeder `char`-Vorschlag und jede
   Spalte ohne Antwort des Modells.

Fällt das Modell aus, liefert der Dienst trotzdem ein Ergebnis: alle offenen Spalten als `varchar(255)` mit `check`.
Nach 240 Sekunden entfällt Schritt 2 für die restlichen Tabellen.

## Ergebnis (`column-types/v1`)

`columns` enthält je Spalte `table`, `column`, `type`, `length`, `confidence` und `check`.
`confidence` ist die Wahrscheinlichkeit, die das Modell seiner Antwort gibt, und keine Trefferquote.

## Gemessen

- Typen: 567 von 585 Spalten richtig. Markiert waren 96 Spalten, darunter 12 der 18 Fehler.
- Feste Längen: 9 von 13 erkannt. Von 15 `char`-Vorschlägen hatten 6 eine falsche Länge, daher die Markierung.
- Bei jeder Wiederholung kamen dieselben Antworten, auch in anderer Reihenfolge und mit anderer Kernzahl.
- Mehr als zwei Kerne machen den Dienst kaum schneller. `TYPE_MODEL_THREADS` ändert die Zahl.

Anweisung, Modell, Laufzeitversion und Schwellwert gehören zusammen. Wer eines davon ändert, muss neu messen.

## Lokal bauen

Der Build lädt das Modell von Hugging Face und prüft dessen Prüfsumme. Mit einer vorhandenen Datei `model.gguf`:

```bash
docker build -f type-suggestion/Dockerfile --build-context model=<Ordner> -t modeling-copilot/type-suggestion:v2 .
```
