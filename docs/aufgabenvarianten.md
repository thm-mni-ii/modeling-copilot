# Aufgabenvarianten und Startmodelle

Konzept, Plan und Grenzfälle zur Erweiterung der geführten Schritte.

## Grundsatz

Eine Aufgabe besteht immer aus einer vollständigen, schlichten Aufgabenstellung und einer vollständigen Musterlösung.
Wie Lernende an sie herangeführt werden, steht getrennt davon in **Varianten**. Eine Variante kann Begriffe im Text
hervorheben oder mit Modellelementen verknüpfen, den Text kürzen, ein Startmodell vorgeben und den Weg in Schritte
teilen. Alles davon lässt sich frei kombinieren, auch nur für einen Teil der Aufgabe. Eine Aufgabe darf beliebig viele Varianten
haben (höchstens 50) und kommt auch ohne aus; das ist die bisherige statische Aufgabe.

```text
TaskData
  contentHtml, sampleSolutions, evaluationWorkflows, …     vollständige Aufgabe
  variants[]
    id, name, learningGoal
    contentHtml          null = vollständiger Aufgabentext
    showText             false = Text erscheint erst nach den Schritten
    startModel           null = leere Fläche, sonst { xml, protected }
    referenceXml         alle Elemente, die in den Schritten vorkommen
    steps[]              leer = ohne Führung, geprüft wird gegen die Musterlösung
      cells[], allowExtras, feedback: "full" | "hidden", …
```

Musterlösung, Startmodell und Schritte benennen dasselbe Element mit derselben Zell-ID. Daraus ergibt sich ohne
weitere Angaben, was vorgegeben, zu ändern, zu ergänzen oder zu entfernen ist. Über die IDs lassen sich auch
zwei Varianten derselben Aufgabe vergleichen.

Eine Variante ist ein abgeschlossenes JSON-Objekt. Ein späterer Generator, der aus Aufgabentext, Musterlösung und
Lernziel eine Zerlegung ableitet, muss nur dieses Objekt liefern. Es durchläuft dann dieselbe Prüfung, denselben
Testlauf und dieselbe Bearbeitung wie eine Variante von Hand.

Varianten haben keine Art. Der Editor zeigt nur, was sich zählen lässt: verknüpfte Begriffe, vorgegebene Elemente,
Elemente zum Ergänzen, Ändern und Entfernen sowie die Zahl der Schritte. Worum es geht, sagen Name und Lernziel.

## Wo eine Variante gilt

- Eine Lernpfad-Station wählt Aufgabe, Release und Variante. Ohne Auswahl gilt die vollständige Aufgabe.
- Das Modell merkt sich `taskVariantId` beim Anlegen. Ein neues Release ändert begonnene Modelle nicht.
- Katalog und Gruppenarbeit verwenden die vollständige Aufgabe. Releases aus der Zeit vor den Varianten nennen in
  `defaultVariantId` die Variante mit ihrem bisherigen Text; dort gilt diese. Wird ein Modell aus einer Station geteilt, geht der
  Text der Variante in den Raum, damit weggelassene Sätze nicht sichtbar werden.
- Lernende erhalten Text und Startmodell ihrer Variante. Musterlösung, Referenz und die Liste der Varianten
  bleiben auf dem Server.

## Vorgegebene Elemente

Ein Element der Vorgabe hat gegenüber einem Schritt eine von vier Rollen:

| Rolle | Bedingung | Prüfung |
| --- | --- | --- |
| Behalten | steht unverändert im Ziel, auch in allen späteren Schritten | muss unverändert vorhanden sein |
| Ändern | steht mit anderem Inhalt im Ziel | offen, solange der alte Inhalt da ist |
| Entfernen | steht weder hier noch später im Ziel | offen, solange es unverändert vorhanden ist |
| Später | ändert sich erst in einem späteren Schritt | wird in diesem Schritt nicht bewertet |

Inhalt sind Elementtyp, Beschriftung, das umgebende Element (etwa die Klasse eines Attributs) und bei Verbindungen
Start, Ziel und Kardinalitäten. Lage, Größe und Format zählen nicht: Verschieben ist immer erlaubt.

Auf der Zeichenfläche ist Vorgegebenes markiert. Die Markierung unterscheidet unverändert und geändert, lässt
sich ausblenden und steht nicht im gespeicherten Modell. Sie verrät nicht, ob ein Element richtig ist.

- **Bearbeitbar** (Standard): Lernende dürfen alles ändern und können die Vorgabe wiederherstellen. Dabei kommen
  geänderte und gelöschte Elemente zurück, eigene Elemente bleiben.
- **Geschützt**: Vorgegebenes lässt sich verschieben und verbinden, aber nicht umbenennen, umhängen oder löschen.
  Das geht nur, wenn die Lösung keine Änderung an der Vorgabe verlangt.

## Schrittprüfung

- Ein unverändert übernommener Name erfüllt kein Ziel, auch wenn das Element an der richtigen Stelle steht.
- Unveränderte Vorgaben erkennt die Prüfung an der ID, nicht über den Vergleich von Beschriftungen.
- Ein Attribut in der falschen Klasse wird als solches gemeldet und gilt nicht als erfüllt.
- Rückmeldung `full` benennt wie bisher die Stelle. Bei `hidden` steht in der Antwort nur, dass im Modell noch
  mindestens ein Fehler steckt. Element, Art und Anzahl verlassen den Server nicht.
- Schritte mit `hidden` werden nur über „Prüfen“ geprüft, nicht laufend. Sonst ließe sich der Fehler durch
  Probieren finden.
- Automatische Prüfungen starten erst, wenn sich genug gegenüber der Vorgabe geändert hat.
- Eine Freigabe wird abgelehnt, wenn der erste geprüfte Schritt schon mit der Vorgabe erfüllt ist.
- Während die Schritte laufen, steht die Gesamtauswertung nicht zur Wahl. Sie würde sonst zeigen, was `hidden` verschweigt.

## Auswertung

Die Evaluation erhält je Referenz das Feld `given` mit den Rollen der Vorgabe. Der Dienst
`analytical-feedback` rechnet damit so:

- Unveränderte Vorgaben zählen weder als erwartet noch als erkannt.
- Geänderte oder gelöschte Vorgaben, die bleiben sollten, zählen als erwartet.
- Zu ändernde Elemente zählen erst, wenn sie nicht mehr den alten Inhalt haben.
- Zu entfernende Elemente bilden eine eigene Kategorie „Überzähliges entfernt“.

Endet eine Variante vor der vollständigen Lösung, ist ihr letzter geprüfter Schritt der Vergleichsmaßstab. Sonst
gelten die Musterlösungen der Aufgabe.

## Aufgabenkonfiguration

Die Reiter folgen der Reihenfolge der Arbeit:

1. **Task**: Sprachen, schlichter vollständiger Text und Modellierungshilfen.
2. **Solution**: Musterlösung direkt zeichnen oder freigegebene Modelle auswählen, dazu die Auswertung.
3. **Variants**: Tabelle mit der vollständigen Aufgabe und allen Varianten. Sie vergleicht Text, Vorgabe,
   offene Arbeit, Schritte und Freigabestand. Eine neue Variante beginnt leer.
4. **Publish**: Checkliste, Release, Sichtbarkeit und Versionen.

Für eine statische Aufgabe genügen der erste und der letzte Reiter.

Im Varianteneditor stehen Ziel und Text sowie das Startmodell über den Schritten. Das Startmodell entsteht als Kopie
der Musterlösung oder eines Schritts und wird auf der Zeichenfläche bearbeitet. Teile der Musterlösung lassen sich
einem Schritt per Liste zuordnen. Eine Zeile je Schritt zeigt, was hinzukommt, sich ändert und verschwindet. Dateien
werden nirgends ausgetauscht.

Eine im Reiter gezeichnete Musterlösung ist ein eigenes Modell der bearbeitenden Person mit einem Release. Fremde
Modelle und solche mit neuerem Stand werden nicht überschrieben, dann entsteht ein neues.

## Migration

| ID | Inhalt |
| --- | --- |
| `31_task_variants` | macht den schlichten Text zur Aufgabe, überführt `guide` in die Variante `guided` und hervorgehobene Texte in `highlighted`, leitet fehlende Musterlösungen aus geführten Schritten ab |
| `32_undirected_connections` | kennzeichnet Assoziationen in UML und ERM sowie Attributverbindungen in ERM als ungerichtet |
| `33_start_model_examples` | legt die Beispielvarianten für Urlaubsantrag (EPK) und Bestellverwaltung (UML) an und fasst die drei Fassungen der Bestellverwaltung zu einer Aufgabe zusammen |

Stationen, begonnene Modelle und ihre Auswertungen erhalten die Variante, die dem bisherigen Text entspricht. Lernende
sehen also dasselbe wie vorher. Der Fortschritt hängt an den IDs der Schritte und bleibt unverändert.

Eine Musterlösung entsteht nur, wenn der letzte geprüfte Schritt schon das vollständige Modell enthält (Schatzsuche).
Andere Aufgaben ohne Musterlösung bleiben ohne. Die Lösung steht in einem neuen Release. Das Release der Station bleibt
unverändert, sonst erhielten Lernende mitten in der Aufgabe eine Auswertung.

Wechselt eine Station auf ein neueres Release, behalten Lernende Zugriff auf das Release, mit dem sie begonnen haben.

## Grenzfälle

| Fall | Verhalten |
| --- | --- |
| Lernende löschen ein vorgegebenes Element und zeichnen es gleich neu | gilt, wenn der Abgleich es eindeutig zuordnet |
| Lernende zeichnen das richtige Element neu und lassen das falsche stehen | offen, bis das falsche entfernt ist |
| Lernende benennen eine Vorgabe um, die bleiben soll | gilt als geändert, Hinweis auf die Vorgabe |
| Lernende beheben früh einen Fehler, der erst später dran ist | Schritt bleibt erfüllbar, der spätere ist dann sofort gelöst |
| Neue Beschriftung ist falsch, aber die Lage passt | wird wie bisher angenommen (bekannte Schwäche des Abgleichs) |
| Aufgabe besteht nur aus Überzähligem | Ergebnis steht in der Kategorie „Überzähliges entfernt“ |
| Vorgabe ändert sich, nachdem Schritte angelegt sind | Schritte behalten ihr Ziel, der Editor meldet fehlende oder abweichende Teile |
| Startmodell ohne Schritte und ohne Musterlösung | Freigabe wird abgelehnt |
| Öffentliche Aufgabe mit hervorgehobenem Text | begonnene Modelle behalten ihn, neue aus dem Katalog zeigen den schlichten Text |
| Aufgabe aus der Produktion mit Schritten, aber ohne Musterlösung | bleibt gültig; neue Releases mit Varianten verlangen eine Musterlösung, außer der Vorgänger hatte schon keine |
| Station verweist auf eine Variante, die im neuen Release fehlt | der Editor zeigt es an, Speichern des Lernpfads wird abgelehnt |
| Musterlösung wird geändert, nachdem Varianten angelegt sind | Varianten behalten ihren Stand; die Tabelle nennt den Abstand zur vollständigen Lösung |
| Andere Formulierung eines englischen Attributs (etwa „amount“ statt „quantity“) | wird teils abgelehnt; „Any name“ lässt jeden Namen zu |
| Fehlersuche ohne Schritte | möglich, die Gesamtauswertung benennt dann die Fehler; für verdeckte Rückmeldung einen Schritt verwenden |
| Zell-ID einer gelöschten Vorgabe wird neu vergeben | ausgeschlossen, neue Elemente erhalten unbenutzte IDs |
