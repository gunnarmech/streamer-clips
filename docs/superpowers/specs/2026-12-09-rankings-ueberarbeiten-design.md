# Rankings überarbeiten (Design)

Stand 09.12.2026. Ändert `2026-12-09-rankings-design.md` (im Folgenden "Ranking-Spec"). Was
dort steht, gilt weiter, soweit dieses Dokument es nicht ändert. Gunnar hat auf die Frage nach
Rückfragen geantwortet: "mach direkt, schreib den Entwurf". Alles, was hier nicht von ihm
stammt, ist als Entscheidung Claude markiert.

## Warum

Das erste echte Ranking (r-trymacs-2026-12-09, "Top 5 Trymacs Momente", 62 s) war inhaltlich
schlecht. Gunnar hat es angesehen und nicht freigegeben. Seine Kritik, wörtlich:

> Also, den Zoom bei 5 verstehe ich überhaupt nicht. Warum wird aus deinem Gesicht der Zoom?
> Zweitens, es ist ja gar nicht drin, wie er das Mewtu zieht. Was ist das denn? 4. Trymacs sagte
> einfach nur, Korko zockt sich in Grund und Boden. Das ist doch erstens nicht witzig, zweitens,
> warum ist das Top 5 Trymacs-Momente? Das ist doch überhaupt nicht Top 5. Bei 3 verstehe ich
> auch nicht, worum es geht. Außerdem ... ich dachte, wir haben das immer mit Facecam und so.
> Weil jetzt sehe ich einfach nur die Facecam unten rechts, aber es ist einfach nur der normale
> Bildschirm, der abgeschnitten ist ... Das ist völlig aus dem Kontext. Es wird random
> herangezoomt. Bei 2. ist der Clip viel zu lang, weil da ... gar nichts mehr passiert. Also das
> Wichtige vom Clip passiert am Anfang und danach passiert nichts mehr und da wird einfach nur
> Trymacs' Reaktion gezeigt. ... nur die Reaktion direkt auf die Szene am Anfang ist witzig.

Ursachen im heutigen Code (von Gunnar als Vorhaben bestätigt):

1. **Zoom** (`clips/zuschnitt.py`, `crop_filter`): zoomt an Lautheitsspitzen aufs Facecam-Gesicht.
   Das wirkt willkürlich.
2. **Schnitt** (`clips/kern.py`, `kern_fenster`): legt das Fenster um die lauteste und
   wortreichste Stelle. Das trifft oft die Reaktion statt des Moments: Platz 5 (Mew ziehen,
   Clip 30 s, geschnitten 10,5 bis 22,6 s) schneidet das Ziehen ab, Platz 2 zeigt die lange
   Reaktion nach der eigentlichen Szene.
3. **Auswahl** (`clips/vorschlag.py`, `auswaehlen`): nach Views, Facecam bevorzugt. Niemand prüft,
   ob ein Clip witzig oder ohne Vorwissen verständlich ist. Kurztitel sind oft nur ein Zitat.
4. **Bild**: Rankings nutzen noch das alte Querbild-Band im unteren Bereich. Das neue
   Einzelclip-Layout (Facecam oben, Bildmitte unten; `clips/layout.py`, `clips/erkennung.py`)
   fehlt in Rankings.

Dazu ein Fehler im Einzelclip-Layout, der Rankings genauso träfe: Bei "facecam" weicht der untere
Ausschnitt der Facecam seitlich aus und rutscht dabei bis an den Bildrand. Beim Clip
"nooreax kommt" (SlickLittleSharkEleGiggle-8z9A-l-CJzAY6-Kj) zeigt er dann den Minecraft-Chat
statt des Geschehens.

Und bei Einzelclips dasselbe Problem am Anfang. Gunnar, 09.12.2026: "Also als Beispiel, der Clip
Man bremst nicht, der ist am Anfang ca. 8 Sekunden zu lang." Nachgesehen (Klassiker "nooreax
unfall", StormyGoldenPlumberKevinTurtle-9QYvT3DX5HapfnnM, 21 s): bis etwa 8 s fahren alle nur
Roller, dann "Wir sind wieder falsch ... Umdrehen!" (9,5 s), der Sturz bei etwa 10 s,
"Oh mein Gott!" (11,5 s). Der Moment ist ein Bildereignis, im Ton steht nur die Reaktion darauf.

## Ziele

1. **Kein Zoom mehr** in Rankings (Gunnars Punkt 1, von ihm bestätigt).
2. **Der Schnitt zeigt den Moment selbst und endet kurz nach der ersten Reaktion.** Was zum
   Verstehen nötig ist, bleibt drin (Anlauf, Ziehen, Szene); lange Nachreaktion ohne neues
   Geschehen fliegt raus.
3. **Nur Clips, die ein Top 5 tragen:** witzig oder stark, ohne Vorwissen verständlich, Moment im
   Clip enthalten. Ein Sprachmodell bewertet jeden Kandidaten, sortiert schwache aus und legt die
   Reihenfolge fest (Platz 1 der stärkste).
4. **Kurztitel benennen den Moment** witzig in 2 bis 4 Wörtern, nicht als nacktes Zitat aus dem
   Transkript, nicht als Twitch-Titel.
5. **Bild wie bei Einzelclips:** Facecam oben, Bildmitte unten (und die anderen Layouts
   "zwei", "eine", "breit" nach derselben Einordnung), dazu oben Titel und wachsende Liste.
6. **Unterer Ausschnitt bleibt in der Bildmitte** (Einzelclips und Rankings). Die Facecam darf
   darin noch einmal klein zu sehen sein.
7. Gunnar sieht auf der Vorschlagsseite zu jedem Platz in einem Satz, worum es im Clip geht.
8. **Einzelclips beginnen beim Moment:** Leerlauf am Anfang wird weggeschnitten (Gunnars
   Beispiel "Man bremst nicht"). Das Ende eines Einzelclips bleibt, wie es ist (Entscheidung
   Claude: Gunnar hat nur den Anfang bemängelt, und bei Einzelclips gehört die Unterhaltung nach
   dem Moment oft dazu).

## Nicht-Ziele

- Keine neuen Formate, keine neuen Quellen außer Twitch-Clips.
- Keine eigenen Untertitel (Schalter `untertitel_einblenden` bleibt, Standard aus).
- Keine Änderung an Freigabe, Upload und TikTok-Postfach.
- Keine Bildanalyse durch ein Sprachmodell als Pflicht (siehe "Dem Bauenden überlassen").
- Einzelclips bekommen außer Ziel 6 und 8 keine Änderung (Layout, Überschrift, Meldung bleiben).

## Anti-Ziele (Fehlschlag trotz laufendem Code)

- Ein Platz oder Einzelclip beginnt nach dem eigentlichen Moment oder schneidet ihn ab (wie Mew).
- Ein Platz oder Einzelclip beginnt mit Leerlauf (wie "Man bremst nicht", 8 s Rollerfahren).
- Ein Platz läuft mehrere Sekunden weiter, ohne dass etwas Neues passiert (wie Platz 2).
- Ein Platz, bei dem man ohne Vorwissen nicht versteht, worum es geht (wie Platz 3).
- Ein schwacher Clip füllt einen Platz auf, nur damit es fünf sind. **Lieber an diesem Tag kein
  Vorschlag als ein schwacher** (Entscheidung Claude, folgt aus Gunnars "das ist doch überhaupt
  nicht Top 5").
- Ein Zoom oder ein Ausschnitt, der den Kontext wegschneidet ("völlig aus dem Kontext").
- Ein Kurztitel, der nur ein Satzfetzen ist ("Kroko Grund") oder den Twitch-Titel wiederholt.
- Alle Anti-Ziele aus Ranking-Spec und Spec Teil 1 (keine Kosten, keine Geheimnisse, nichts
  ohne Freigabe zu TikTok).

## Rahmen

- Wie bisher: GitHub Actions, Python, ffmpeg, faster-whisper, Zustand im Branch `zustand`,
  Worker für Seiten und Freigabe, nur kostenlose Dienste (OpenRouter-Kette `llm_modelle`, nur
  `:free`), Ausgabe 1080x1920, 30 fps, unter 64 MB.
- Gesamtlänge 61 bis 90 s bleibt (Creator Rewards zählt erst über einer Minute).
- Je Platz höchstens 25 s, mindestens 4 s (wie bisher).
- Laufzeit des Vorschlags im Workflow `ranking_vorschlag` innerhalb seines Zeitlimits.

## Was entschieden ist

### Von Gunnar

- Zoom raus; Moment statt Reaktion schneiden; Sprachmodell bewertet und sortiert aus und
  beschreibt den Inhalt; Kurztitel nicht nur ein Zitat; neues Layout auch in Rankings
  (Gunnar: "ja" auf diese vier Punkte).
- Ranking-Vorschlag bleibt abgeschaltet, bis das hier gebaut ist (Workflow `ranking_vorschlag`
  seit 09.12.2026 per `gh workflow disable` aus).

### Von Claude

**Bewertung durch das Sprachmodell.** Je Kandidat bekommt das Modell Twitch-Titel, Dauer und das
Whisper-Transkript **mit Zeitstempeln** (Wortgruppen oder Sätze mit Startzeit in Sekunden).
Es liefert je Clip:

- `punkte`: 1 bis 10, wie gut der Clip in ein Top 5 dieses Streamers passt. Maßstab im Prompt:
  witzig oder stark, ohne Vorwissen verständlich, Höhepunkt klar erkennbar.
- `verstaendlich`: ja oder nein (ohne Vorwissen verständlich).
- `worum`: ein Satz, worum es im Clip geht (für die Vorschlagsseite).
- `kurztitel`: 2 bis 4 Wörter, benennt den Moment witzig, kein Zitat-Fetzen, nicht der
  Twitch-Titel. Beispiele aus dem Vorbild im Prompt ("Koffeinfreier Kaffee", "Pizza Ananas",
  "Kein Spotify Premium", "Kleine Trinkpause").
- `kategorie`: wie heute (rage, lost, lachflash, fails oder null).
- `kontext_start`, `moment`, `reaktion_ende`: Sekunden im Clip. `kontext_start` ist der früheste
  Punkt, ab dem man den Moment versteht; `moment` der Höhepunkt selbst (das Ereignis, bei "Man
  bremst nicht" der Sturz um 10 s, nicht erst die Reaktion "Oh mein Gott" um 11,5 s);
  `reaktion_ende` das Ende der ersten Reaktion darauf.
- `begruendung`: ein kurzer Satz, warum `kontext_start` so früh liegt, falls er mehr als 6 s vor
  `moment` liegt (siehe Leitplanke); sonst leer.

`punkte` bewertet die Stärke des Moments an sich, unabhängig vom Format: Ein starker
Rage-Moment ist ein starker Moment. Die Kategorie entscheidet nur, in welches Kategorie-Format
ein Clip passt (Entscheidung Claude nach Builder Check).

Es reicht ein Modellaufruf je Gruppe von Kandidaten (wie `einschaetzen` heute). Ungültige oder
widersprüchliche Werte (Zeiten außerhalb des Clips, nicht `kontext_start <= moment <=
reaktion_ende`) machen den Clip für dieses Ranking ungeeignet; die anderen Felder dürfen dann
nicht verwendet werden.

**Wer ins Ranking kommt.** Nur Kandidaten mit `punkte >= 7` und `verstaendlich = ja`. Die
Plätze werden nach Punkten vergeben (Platz 1 die meisten), bei Gleichstand nach Views. Ausnahme
Jahresformate: Bei "meistgesehen" und "vergessen" filtert die Schwelle nur, die Reihenfolge
bleibt nach Views (Platz 1 die meisten Views), sonst stimmt der Titel nicht. Ersatz
für die Vorschlagsseite sind die nächstbesten Kandidaten, die ebenfalls die Schwelle schaffen.
Die Bevorzugung von Clips mit Gesicht (`_zoomfaehig`, Gesicht zuerst bei "momente") entfällt.
Format-Reihum, Jahresformate, "Teil N" und "jeder Clip nur in einem Ranking" bleiben wie in der
Ranking-Spec. Kommen keine fünf geeigneten Kandidaten zusammen, gibt es für dieses Format keinen
Vorschlag; das nächste Format wird versucht, wie heute.

**Kandidatenpool (nach Builder Check).** Weil die Schwelle viele Clips aussortiert, wird in
Stufen nachgeladen: je Stufe etwa 10 unverbrauchte Clips analysieren und bewerten, bis das Format
fünf geeignete Kandidaten plus Ersatz hat oder höchstens 40 Clips je Lauf analysiert sind
(Bewertungen gelten für alle Formate desselben Laufs weiter). Das Zeitlimit des Workflows
`ranking_vorschlag` darf dafür auf bis zu 90 Minuten erhöht werden (öffentliches Repo, Actions
kostenlos). Analyse heißt: laden, Whisper, Lautheit, Layout-Einordnung, Modellbewertung.

**Rückfall ohne Modell.** Liefert keines der Modelle eine gültige Antwort, entsteht an diesem Tag
**kein** Vorschlag, und es kommt ein kurzer Hinweis per ntfy ("Ranking-Vorschlag ausgelassen:
Sprachmodell nicht erreichbar"). Ändert den Rückfall aus der Ranking-Spec (dort: Kategorie über
Schlüsselwörter, Kurztitel aus dem Twitch-Titel), weil ein unbewertetes Ranking genau das Ergebnis
vom 09.12. wiederholen würde.

**Schnittfenster je Platz.** Grundfenster ist `[kontext_start, reaktion_ende + 1,0 s]`, begrenzt
auf die echte Dateidauer und an Wortgrenzen aus dem Transkript ausgerichtet, ohne den Moment zu
verlieren (der Start darf nie hinter `kontext_start` rutschen, das Ende nie vor
`reaktion_ende`).

**Bildereignisse.** Die zwei Beispiele zeigen beide Fehlerrichtungen: beim Mew-Clip begann der
Schnitt zu spät, bei "Man bremst nicht" 8 s zu früh. In beiden Fällen ist der Moment etwas, das
man sieht (Karte ziehen, Sturz), und im Ton steht nur die Reaktion. Deshalb:

- Das Modell bekommt zusätzlich zum Transkript die Zeitpunkte der Lautheitsspitzen (aus
  `kern.lautheit`), damit es die Reaktion zeitlich findet.
- Der Prompt erklärt die Regel: Der sichtbare Auslöser liegt meist kurz vor der ersten lauten
  Reaktion; `kontext_start` beginnt dort, wo die Szene beginnt, die zum Moment führt (bei "Man
  bremst nicht" etwa bei "Wir sind wieder falsch", 7,5 s), und nicht beim Anfang des Clips, wenn
  davor nur Leerlauf ist. Die beiden Clips oben gehen als Beispiele in den Prompt.
- Wenn ein kostenloses Modell mit Bildeingabe in der OpenRouter-Kette verfügbar ist, bekommt es
  Standbilder im Abstand von etwa 1 s mit Zeitangabe dazu. Ob das die Fenster wirklich verbessert,
  entscheidet der Probelauf (Abnahme); ohne Verbesserung bleibt es bei Text und Spitzen.
- Leitplanke, falls das Modell trotzdem danebenliegt: `kontext_start` liegt höchstens 6 s vor
  `moment`, außer `begruendung` ist gefüllt (Anlauf, der im Transkript erzählt wird). Liegt er
  weiter vorn ohne Begründung, wird er auf `moment - 6 s` gesetzt. Der Bauende darf die Zahl am
  Probelauf anpassen.

**Einzelclips (Ziel 8).** Beim Bauen eines Einzelclips fragt `bauen` das Modell nach
`kontext_start` (gleiche Regeln wie oben, ein Clip je Aufruf, gern im selben Aufruf wie die
Überschrift). Der Clip beginnt dort, an einer Wortgrenze ausgerichtet; das Ende bleibt das
Clipende. Schnitte unter 1,5 s werden ausgelassen (Rauschen). Der geschnittene Clip muss
mindestens 8 s lang bleiben, sonst wird nicht geschnitten. Ohne gültige Modellantwort wird nicht
geschnitten (der Clip darf nie daran scheitern).

**Gesamtlänge einpassen.** Liegt die Summe der Grundfenster unter 61 s:

1. erst die Auswahl verbessern: unter den geeigneten Kandidaten werden die fünf so gewählt, dass
   die Summe 61 bis 90 s erreicht, mit möglichst wenig Verlust an Punkten (zum Beispiel einen
   kurzen Clip gegen den nächstbesten längeren tauschen);
2. dann je Platz den Kontext nach vorn verlängern, bis zum Clipanfang;
3. dann je Platz das Ende um höchstens 2 s über `reaktion_ende + 1,0 s` hinaus verlängern;
4. reicht das nicht, gibt es für dieses Format keinen Vorschlag.

Liegt die Summe über 90 s, wird erst der Kontext vorn gekürzt (nie hinter `kontext_start`), dann
werden die längsten Plätze hinten gekürzt (nie vor `reaktion_ende`); reicht das nicht, wird wie
in Schritt 1 ein kürzerer Kandidat gewählt. Die Grundfenster und ihre Grenzen (`kontext_start`,
`reaktion_ende`, Clipdauer) werden beim Vorschlag berechnet und im Zustand gespeichert, für
Plätze und Ersatz. Der Render-Lauf (`clips/ranking.py`, `teile_bauen`) bestimmt die Fenster nicht
neu aus Lautheit und Wörtern, sondern führt für die tatsächlich gewählten fünf (nach Tausch auf
der Vorschlagsseite) die Schritte 2 und 3 beziehungsweise das Kürzen innerhalb dieser Grenzen
erneut aus. Passt die Auswahl auch so nicht in 61 bis 90 s, wird nicht gerendert, das Ranking
bleibt "vorgeschlagen", und ein Hinweis per ntfy sagt "Auswahl passt nicht in 61 bis 90 s,
anderen Ersatz wählen" (Entscheidung Claude nach Builder Check; der Worker rechnet nichts). Die heutige Logik aus `kern_fenster`, `laengen_verteilen` und
`_gesamt_einpassen` darf dafür ersetzt werden.

**Bildaufbau des Rankings (1080x1920).**

- Kopfband oben 0 bis 480 px: unscharfer, leicht abgedunkelter Hintergrund aus demselben Clip,
  darauf Titel (gelb, eine Zeile) und die wachsende Liste wie heute (Platz 5 unten, wächst nach
  oben, weiß mit schwarzem Rand, keine Hervorhebung). Fünf Listenzeilen und der Titel müssen in
  das Band passen.
- Clipbereich 480 bis 1920 px (1080x1440), Inhalt je Layout aus der Einzelclip-Einordnung
  (`erkennung.finden`, `layout.einordnen`):
  - **facecam:** oben Facecam, unten Bildmitte, je 1080x720.
  - **zwei:** je Person eine Hälfte, je 1080x720, links sitzende Person oben.
  - **eine:** ein Ausschnitt 1080x1440 auf die Person.
  - **breit:** das ganze 16:9-Bild in voller Breite mittig im Clipbereich, darum unscharfer
    Hintergrund.
- Keine Überschrift wie bei Einzelclips (der Kurztitel steht in der Liste).
- Die Einordnung je Clip läuft beim Vorschlag mit (Ergebnis im Zustand, wie heute "gesicht"),
  damit der Render-Lauf sie nicht neu bestimmen muss. Die Gesichtserkennung mit der Haar-Kaskade
  (`gesicht.finden`) wird für Rankings nicht mehr gebraucht.

`layout.ausschnitte` rechnet heute für Hälften 1080x960. Für Rankings braucht es dieselbe
Rechnung mit 1080x720 beziehungsweise 1080x1440; Einzelclips bleiben bei 1080x960 und 1080x1920.

**Unterer Ausschnitt bei "facecam" (Einzelclips und Rankings).** Er sitzt immer um die
Bildmitte, auch wenn die Facecam darin liegt; das seitliche Ausweichen entfällt. Die Facecam ist
dann im unteren Teil noch einmal klein zu sehen. Das ist bei den Vorbildern üblich und besser als
ein Ausschnitt, der am Rand nur Chat oder Leere zeigt. Bereits gemeldete Einzelclips werden nicht
neu gebaut.

**Vorschlagsseite im Worker.** Zu jedem Platz und jedem Ersatz stehen zusätzlich `worum` und die
Punkte (zum Beispiel "8/10"). Tausch, Reihenfolge, Kurztitel ändern und "Rendern" bleiben wie
heute.

**Altes Ranking vom 09.12.** r-trymacs-2026-12-09 gilt als verworfen: Es darf nicht mehr
freigegeben werden können, und seine fünf Clips gelten nicht mehr als verbraucht, damit gute
davon in einem neuen Ranking wieder vorkommen dürfen.

**Wieder einschalten.** Nach dem Merge wird `ranking_vorschlag` einmal von Hand gestartet; Gunnar
sieht sich den Vorschlag und das gerenderte Video an. Der Workflow wird erst wieder auf Zeitplan
gestellt (`gh workflow enable`), wenn Gunnar das Ergebnis gut findet.

## Dem Bauenden überlassen

- Prompttext, Gruppengröße je Modellaufruf und wie das Transkript mit Zeitstempeln gekürzt wird
  (heute 600 Zeichen; mit Zeitstempeln braucht es mehr, das ganze Transkript eines Clips bis
  60 s sollte hineinpassen).
- Ob zusätzlich zwei, drei Standbilder je Clip an ein kostenloses Modell mit Bildeingabe gehen,
  damit Bildmomente (Karte ziehen) erkannt werden. Nur wenn die Kette dadurch nicht unzuverlässig
  wird; Pflicht ist es nicht.
- Datenmodell der neuen Felder im Zustand (Fenster, Punkte, worum, Layout und Ausschnitte).
  Alte Einträge ohne diese Felder dürfen den Worker und den Render-Lauf nicht zum Absturz bringen.
- Wie die Auswahl in "Gesamtlänge einpassen", Schritt 1, genau sucht (bei höchstens etwa 20
  geeigneten Kandidaten reicht eine einfache Suche).
- Ob `zuschnitt.py`, `gesicht.finden` und Teile von `kern.py` gelöscht werden, wenn nichts sie
  mehr nutzt.
- Schriftgrößen und Abstände im Kopfband, solange Titel und fünf Zeilen lesbar hineinpassen.

## Abnahme

- Alle Tests grün; neue Tests für Bewertung (gültige und ungültige Modellantworten), Auswahl mit
  Schwelle, Fenster und Einpassen der Gesamtlänge, Ausschnitte mit 1080x720 und 1080x1440,
  unterer facecam-Ausschnitt in der Bildmitte.
- Lokaler Probelauf mit echten Trymacs-Clips, darunter die fünf vom 09.12. ("Trymacs zieht RGB
  Mew", "Lob an Korko", "ich kauf mir doch nh ps5", "gta", "digger was"): Für jeden ist zu sehen,
  welche Punkte, welches `worum`, welcher Kurztitel und welches Fenster herauskommen. Erwartung:
  "Lob an Korko" fällt unter die Schwelle oder wird klar schwächer bewertet; beim Mew-Clip liegt
  das Ziehen im Fenster; bei "digger was" endet das Fenster kurz nach der ersten Reaktion.
- Ein lokal gerendertes Ranking aus echten Clips mit 61 bis 90 s; Standbilder je Platz für Gunnar
  (Kopfband mit Titel und Liste, darunter das Layout).
- Der Einzelclip "nooreax kommt" neu gerendert zeigt unten die Bildmitte statt des Chats.
- Der Einzelclip "Man bremst nicht" neu gerendert beginnt bei etwa 7 bis 9 s des Twitch-Clips
  (Sturz bei etwa 10 s im Bild); Standbild vom ersten Bild für Gunnar.
- Erst danach Merge in main (nach Frage an Gunnar) und der Live-Lauf aus "Wieder einschalten".
