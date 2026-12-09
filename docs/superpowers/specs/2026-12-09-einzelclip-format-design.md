# Einzelclip-Format wie andere Clipper (Design)

Stand 09.12.2026. Betrifft nur Einzelclips (frisch, heiss, archiv, klassiker), nicht Rankings.

## Warum

Gunnar hat die fertigen Einzelclips mit den TikTok-Kanaelen anderer Clipper verglichen
(Clips World 16, ruhige Twitch Clips, Aytotoro). Heute liegt bei uns das ganze Querbild als
schmales Band in der Mitte, oben und unten unscharfer Rand, kein Titel. Die anderen Clipper
fuellen den Hochkant-Bildschirm mit zwei uebereinander gestapelten Ausschnitten und setzen
eine kurze Ueberschrift mittig auf die Trennlinie. Eigene Untertitel blenden sie nicht ein,
die macht TikTok selbst (bei uns seit 8e2d8a6 schon aus).

Seine Beispiele, in seinen Worten zusammengefasst:

- "Trymacs Feinschmecker" (ruhige Twitch Clips): IRL am Tisch, auf der einen Seite Edi, auf der
  anderen Trymacs. Das Bild ist in der Mitte geteilt, oben Edi, unten Trymacs, dazwischen nur die
  Ueberschrift "Trymacs Feinschmecker".
- Reactions: oben Trymacs' Facecam, unten das Wichtigste von dem, worauf er reagiert. Der untere
  Ausschnitt ist praktisch immer die Mitte des Bildschirms.
- Gaming: genauso, oben Facecam, unten die Mitte seines Bildschirms.

Ausserdem hat Gunnar bemaengelt, dass das ganze breite Bild gezeigt wird, obwohl es eigentlich
nur um den Streamer geht. (Sein Satz "Chef Strobl wird nicht erkannt" betraf die Spracherkennung
und ist mit `whisper_begriffe` in a5c96bd erledigt; er gehoert nicht zu diesem Vorhaben.)

## Ziele

1. Einzelclips fuellen 1080x1920 ohne unscharfen Rand, sobald das Bild sicher eingeordnet ist.
2. Vier Layouts, je nach Clip automatisch gewaehlt:
   - **Facecam** (Gaming, Reaction, Just Chatting mit Spiel oder Video): oben die Facecam,
     unten ein Ausschnitt aus der Bildmitte.
   - **Zwei Personen** (IRL, zwei Gesichter gross im Bild): oben die eine Person, unten die
     andere, jede auf ihren Platz zugeschnitten. Reihenfolge: die links sitzende Person oben
     (Entscheidung Claude; Gunnar hat keine Reihenfolge vorgegeben).
   - **Eine Person** (IRL oder Kamera ohne Facecam-Fenster, ein Gesicht gross im Bild): kein
     Teilen, das ganze Hochkantbild ist auf die Person zugeschnitten (Vermutung Claude, von
     Gunnar nicht widersprochen).
   - **Breit** (nichts sicher erkannt): das heutige Band mit unscharfem Rand bleibt, damit nichts
     Wichtiges abgeschnitten wird.
3. Eine Ueberschrift im Bild: kurz (2 bis 4 Woerter, wie "Trymacs Feinschmecker"), gross, mittig
   auf der Trennlinie zwischen den Haelften. Bei "Eine Person" und "Breit" gibt es keine
   Trennlinie; dort steht sie an der Stelle, an der sie bei den geteilten Layouts steht (Mitte
   des Bildes, y um 960), damit alle Clips gleich aussehen (Entscheidung Claude). Ausnahme
   "Breit": dort laege y 960 mitten im Querbild-Band (656 bis 1264), und weil nichts erkannt ist,
   koennen Gesichter nicht ausgespart werden. Dort steht die Ueberschrift im unscharfen Rand
   direkt oberhalb des Bands (Entscheidung Claude).
4. Die Ueberschrift schlaegt das Sprachmodell vor. Gunnar: "kann das Sprachmodell vorschlagen,
   ich guck erstmal wie gut das ist." Sie steht auch in der ntfy-Meldung, damit er sie beim
   Ansehen beurteilen kann.
5. Eine Gesichtserkennung fuer Einzelclips, die auch schwierige Gesichter findet (Seitenansicht,
   Bart, Kappe, schlechtes Licht) und zwei Gesichter zuverlaessig trennt. Sie ist ein eigener Weg
   fuer Einzelclips; `gesicht.finden` mit der Haar-Kaskade bleibt fuer die Rankings unveraendert,
   damit sich Ranking-Vorschlaege und Zooms nicht verschieben (Entscheidung Claude). Gemeinsame
   Teile wie `Box` und die Gruppierung in `stabile_box` duerfen geteilt werden, solange das
   Ranking-Verhalten gleich bleibt.
6. Damit das Sprachmodell eine brauchbare Ueberschrift findet, bekommt es wie beim Ranking den
   Twitch-Titel plus Transkript. Whisper laeuft deshalb bei jedem Einzelclip wieder mit (Modell
   wie bisher ueber `WHISPER_MODELL`, Standard medium, Cache in den Workflows vorhanden), auch wenn
   `untertitel_einblenden` aus ist (Entscheidung Claude). Gemessen: archiv mit medium 3 Clips in
   4:23 min. Der Bauende prueft, dass suche, abend und archiv in ihren Zeitgrenzen bleiben, und
   passt diese sonst an.

## Nicht-Ziele

- Rankings bleiben wie sie sind (eigenes Layout mit Liste, gelbem Titel, Zoom auf Spitzen).
- Keine eigenen Untertitel (Schalter `untertitel_einblenden` bleibt, Standard aus).
- Die Ueberschrift beim Freigeben am Handy aendern: vorerst nicht. Gunnar will erst sehen, wie gut
  die Vorschlaege sind. Ist das spaeter noetig, wird es ein eigenes Vorhaben (heisst dann
  neu rendern).
- Kein Zoom auf Lautstaerkespitzen in Einzelclips.
- Kein Layoutwechsel innerhalb eines Clips (ein Layout fuer den ganzen Clip). Twitch-Clips sind
  kurz (bis 60 s), Szenenwechsel darin sind selten.

## Anti-Ziele (was es trotz laufendem Code zum Fehlschlag macht)

- Ein Gesicht oder die Facecam wird angeschnitten, oder der untere Ausschnitt zeigt Leere statt
  des Geschehens.
- Ein falsch erkanntes Gesicht (Gesicht im Spiel, auf einem Plakat, im Video, auf das reagiert
  wird) bestimmt den Zuschnitt. Im Zweifel lieber "Breit" als ein falscher Zuschnitt.
- Die Ueberschrift ist der Twitch-Titel ("o7", "hahahah") oder nichtssagend. Dann lieber keine
  Ueberschrift als eine schlechte.
- Die Ueberschrift verdeckt Gesichter.
- Ein Fehler in Erkennung oder Sprachmodell laesst den Clip ausfallen. Rueckfall ist immer
  "Breit" ohne oder mit Rueckfall-Ueberschrift, der Clip wird trotzdem gemeldet.

## Rahmen

- Nur kostenlose Dienste. Sprachmodell ueber die bestehende OpenRouter-Kette (`llm_modelle` in
  streamers.yml, nur `:free`), Rueckfall ohne Modell wie in `clips/sprachmodell.py`.
- Laeuft in GitHub Actions (ubuntu-latest, CPU) innerhalb der heutigen Zeitlimits der Workflows
  suche, abend und archiv. Erkennung pro Clip darf hoechstens etwa eine Minute brauchen.
- Modelldateien fuer die Erkennung muessen frei lizenziert sein und entweder im Repo liegen
  (klein) oder beim Lauf geladen und gecacht werden.
- Ausgabe weiter unter 64 MB (heutige Regel in `clips/schnitt.py`), 1080x1920, 30 fps.
- Schrift wie bisher Montserrat ExtraBold aus `assets/fonts`, weiss mit schwarzem Rand
  (wie der heutige Titel-drawtext in `schnitt.py`; Entscheidung Claude, die Ueberschriften der
  anderen Clipper sind schlicht weiss oder schwarz auf weiss).
- Kein Upload ohne Freigabe, keine Aenderung am Freigabe- und Uploadweg.

## Was entschieden ist

- Layout-Regeln wie unter Ziele 2 (Facecam: oben Facecam, unten Bildmitte; zwei Personen: je
  eine Haelfte; Gunnar).
- Ueberschrift mittig auf der Trennlinie, keine eigenen Untertitel (Gunnar).
- Ueberschrift vom Sprachmodell, ohne Aenderungsmoeglichkeit vorerst (Gunnar).
- Haelften je 1080x960 (Entscheidung Claude; gleich gross wie bei den Vorbildern).
- Facecam-Haelfte: Ausschnitt um das stabile Facecam-Gesicht, im Seitenverhaeltnis 1080:960,
  so gross, dass das Gesicht etwa ein Drittel der Hoehe einnimmt, aber nicht ueber das
  Facecam-Fenster hinaus, wenn dessen Grenzen erkennbar sind (Entscheidung Claude).
- Bildmitte-Haelfte bei Facecam: Ausschnitt 1080:960 um die Bildmitte, Hoehe etwa 60 bis 70 %
  der Quellhoehe; liegt die Facecam darin, wird der Ausschnitt so verschoben, dass sie nicht
  doppelt zu sehen ist, soweit moeglich (Entscheidung Claude).
- Bestehende Bausteine weiterverwenden: `clips/gesicht.py` (Box, stabile_box),
  `clips/zuschnitt.py` (Ausschnittrechnung), `clips/schnitt.py` (Rendern, Groessengrenze),
  `clips/sprachmodell.py` (Modellkette, Rueckfall, `kurztitel_saeubern`).

## Was dem Bauenden ueberlassen ist

- Wahl des Gesichtsdetektors. Vorschlag: OpenCV `FaceDetectorYN` (YuNet, ONNX, klein, frei),
  der Profile und schwierige Gesichter deutlich besser findet als die heutige Haar-Kaskade.
  Muss an echten Trymacs-Clips belegt werden (Facecam, IRL zu zweit, IRL allein).
- Die genauen Schwellen fuer die Einordnung (Facecam vs. eine Person vs. zwei Personen vs.
  breit). Leitlinie: Facecam-Gesicht ist klein (deutlich unter einem Viertel der Bildhoehe),
  stabil und liegt nahe einem Bildrand oder einer Ecke; IRL-Gesichter sind groesser und liegen
  im Bildinneren; zwei Personen heisst zwei stabile, getrennte Gesichtsgruppen ueber den
  ganzen Clip. Unsicher heisst "Breit".
- Wie die Ueberschrift angefragt wird (eigener Prompt oder Erweiterung des bestehenden), solange
  die Modellkette und der Rueckfall genutzt werden. Rueckfall ohne Modell: keine Ueberschrift,
  wenn der Twitch-Titel nach `kurztitel_saeubern` nichtssagend ist, sonst der gesaeuberte Titel.
- Groesse und Zeilenumbruch der Ueberschrift (hoechstens zwei Zeilen, gut lesbar am Handy).
- Wo Layout und Ueberschrift im Zustand gespeichert werden (sinnvoll fuer spaetere Auswertung).
- Testaufbau: Einheitstests fuer Einordnung und Ausschnittrechnung mit erfundenen Boxen,
  ein echter Render-Test lokal (ffmpeg aus imageio-ffmpeg ist in der venv).

## Abnahme

- Pro Layout ein gerenderter Beispielclip aus echten Trymacs-Clips (Facecam/Gaming, IRL zu zweit,
  IRL allein, ein Rueckfall auf Breit), Standbilder davon fuer Gunnar.
- Alle bisherigen Tests gruen; Rankings unveraendert.
- ntfy-Meldung zeigt die Ueberschrift.
