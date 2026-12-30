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

- Eine Lernpfad-Station wählt Aufgabe und Variante. Ohne Auswahl gilt die vollständige Aufgabe. Wer neu beginnt,
  erhält immer den veröffentlichten Stand.
- Das Modell merkt sich `taskVariantId` beim Anlegen. Was begonnene Modelle von einer Änderung übernehmen, steht unter
  [Veröffentlichen](#veröffentlichen).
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

## Veröffentlichen

Versionsnummern kommen in der Oberfläche nicht vor. Eine Aufgabe hat einen Entwurf und einen veröffentlichten Stand.
Katalog, Stationen, Gruppenarbeit und Abgaben verwenden für neue Modelle immer den veröffentlichten. Der Verlauf im
Reiter **Publish** zeigt frühere Stände mit Datum und nennt, wie viele begonnene Modelle auf ihnen beruhen.

Für begonnene Modelle fragt der Dialog beim Veröffentlichen nur nach den Teilen, die sich geändert haben:

| Teil | Begonnene Modelle |
| --- | --- |
| Aufgabentext | anbieten (Standard), ändern oder nur für neue Lernende |
| Musterlösung und Auswertung | auch für begonnene Modelle (Standard) oder nur für neue Lernende |
| Sprache, Startmodell, Schritte und alles Übrige | immer nur für neue Lernende |

Zeichnungen bestehen aus Elementen der Sprache, in der sie begonnen wurden, und werden nie umgestellt. Ändern sich Sprache und
Text zusammen, behält ein begonnenes Modell seine Sprache und erhält nur den neuen Text. Verweist der Text auf ein
Element, das es in der alten Sprache nicht gibt, bleibt für dieses Modell der bisherige Text. Der Dialog nennt Grund und
Anzahl vor dem Veröffentlichen.

Lernende sehen die Änderung beim nächsten Öffnen als Vergleich der Absätze. Ein Angebot können sie übernehmen
oder aufschieben. Über eine vorgegebene Änderung werden sie informiert. Dass sich die Musterlösung geändert hat, zeigt nur
der Hinweis auf eine neue Auswertung, nie ihr Inhalt. Zeichnung und Fortschritt bleiben gleich. Markierungen und
Kommentare bleiben in unveränderten Absätzen stehen, die übrigen sind weiter im Verlauf des Modells zu sehen.

Unverändert bleiben abgeschlossene Stationen, geteilte Modelle, Modelle aus dem Evaluationslabor und die Musterlösungen selbst.
Solange eine Hilfeanfrage offen ist, wartet die Änderung, weil sich markierte Textstellen auf den bisherigen Text beziehen.

### Prüfungen

- Musterlösungen, Startmodelle und Schritte müssen in genau den Sprachversionen der Aufgabe gezeichnet sein. Unpassende
  Modelle sind in der Auswahl ausgegraut und nennen den Grund. Der Server lehnt sie beim Veröffentlichen ab. Entwürfe
  lassen sich trotzdem speichern.
- Braucht eine Station etwas, das im neuen Stand fehlt (ihre Variante oder die Musterlösung für den
  Mindestwert), wird das Veröffentlichen mit dem Namen der Station abgelehnt.
- Hat eine Variante eigenen Text und nur der Haupttext wurde korrigiert, weist der Dialog darauf hin.

### Datenstruktur

Ein Modell verweist weiterhin auf genau einen vollständigen, unveränderlichen Stand. Für „alte Grundlage mit neuem Text“
legt der Server einen zusammengesetzten Stand an. Er nennt in `derivedFrom` das ursprüngliche Release und erscheint nicht
im Verlauf der Aufgabe. `task_updates` hält je Stand fest, wohin seine Modelle wechseln und ob sie gefragt werden. Das
Modell notiert frühere Stände in `taskStates`, damit alte Speicherstände lesbar bleiben. Synonymentscheidungen gehen
auf eine neue Fassung der Musterlösung über, soweit ihre Elemente noch vorkommen.

Neue Felder einer Aufgabe zählen ohne weitere Anpassung zur Grundlage und gelten damit nur für neue Lernende.

## Aufgabenkonfiguration

Die Reiter folgen der Reihenfolge der Arbeit:

1. **Task**: Sprachen, schlichter vollständiger Text und Modellierungshilfen.
2. **Solution**: Musterlösung direkt zeichnen oder eigene Modelle auswählen, dazu die Auswertung.
3. **Variants**: Tabelle mit der vollständigen Aufgabe und allen Varianten. Sie vergleicht Text, Vorgabe,
   offene Arbeit, Schritte und was zum Veröffentlichen fehlt. Eine neue Variante beginnt leer.
4. **Publish**: Checkliste, Veröffentlichen, Katalog und Verlauf.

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
| `34_current_task_releases` | stellt Stationen auf den veröffentlichten Stand ihrer Aufgabe um, sofern er zu ihren Einstellungen passt |

Stationen, begonnene Modelle und ihre Auswertungen erhalten die Variante, die dem bisherigen Text entspricht. Lernende
sehen also dasselbe wie vorher. Der Fortschritt hängt an den IDs der Schritte und bleibt unverändert.

Eine Musterlösung entsteht nur, wenn der letzte geprüfte Schritt schon das vollständige Modell enthält (Schatzsuche).
Andere Aufgaben ohne Musterlösung bleiben ohne. Die Lösung steht in einem neuen Release, das nur neue Lernende
erhalten. Begonnene Modelle bleiben auf ihrem Stand, sonst käme mitten in der Aufgabe eine Auswertung hinzu.

Lernende behalten Zugriff auf jeden Stand, auf dem ihr Modell war.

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
| Neuer Stand enthält die Variante einer Station nicht mehr | Veröffentlichen wird abgelehnt, die Meldung nennt Station und Lernpfad |
| Aufgabe ändert sich, während das Modell in einem Tab offen ist | Speichern geht weiter, der Stand der Aufgabe kommt vom Server |
| Lokaler Entwurf enthält Markierungen auf dem alten Text | sie wandern auf unveränderte Absätze, die Zeichnung wird vollständig wiederhergestellt |
| Mehrere Änderungen, bevor jemand das Modell öffnet | der Vergleich zeigt sie zusammen |
| Veröffentlichen bricht ab | begonnene Modelle bleiben nutzbar, erneutes Veröffentlichen vervollständigt den Vorgang |
| Übernehmen schlägt fehl | das Modell öffnet mit dem bisherigen Text, der nächste Aufruf versucht es wieder |
| Musterlösung wird geändert, nachdem Varianten angelegt sind | Varianten behalten ihren Stand; die Tabelle nennt den Abstand zur vollständigen Lösung |
| Andere Formulierung eines englischen Attributs (etwa „amount“ statt „quantity“) | wird teils abgelehnt; „Any name“ lässt jeden Namen zu |
| Fehlersuche ohne Schritte | möglich, die Gesamtauswertung benennt dann die Fehler; für verdeckte Rückmeldung einen Schritt verwenden |
| Zell-ID einer gelöschten Vorgabe wird neu vergeben | ausgeschlossen, neue Elemente erhalten unbenutzte IDs |
