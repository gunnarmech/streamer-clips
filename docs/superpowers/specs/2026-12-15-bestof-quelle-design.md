# Best-of-Quelle für Rankings (Design)

Stand 15.12.2026. Baut auf dem Zweig `rankings-ueberarbeiten` auf (Spec
`2026-12-09-rankings-ueberarbeiten-design.md`, Plan dazu, alle Tasks umgesetzt, Schluss-Review
und zwei Fix-Runden durch, nicht in `main`). Was dort gilt, gilt hier weiter, soweit dieses
Dokument nichts anderes sagt. Gunnar hat die Rückfragen übersprungen ("gleich loslegen").
Alles, was nicht wörtlich von ihm stammt, ist als **Entscheidung Claude** markiert.

## Warum

Die Rankings aus Twitch-Clips treffen die witzigen Momente nicht. Gunnar, 15.12.2026:

> du hast auch die lustigen Momente nicht gefunden. Deswegen, glaube ich, musst du die
> Inspiration direkt von TikTok holen, um zu erkennen, was witzig ist und was nicht ... du musst
> wissen, genau was geschnitten werden muss.

Und nach den Tests:

> diese Lost Moments sind doch schon witzige Clips, die kann man doch einfach so nehmen und dann
> in den Best-of zusammenschneiden, also in den Top 5 Moments, weißt du?

Auf YouTube gibt es Best-of- und Fail-Zusammenschnitte, die Menschen schon von Hand ausgewählt
haben. Ein Mensch hat dort also bereits entschieden, was witzig ist. Diese Videos werden die
Quelle: in Momente zerlegen, die stärksten wählen, als eigene Top 5 schneiden.

### Was die Tests am 15.12. ergeben haben (Zweig `test/quellen`)

- TikTok-Clips von Clip-Accounts lassen sich in GitHub Actions per yt-dlp auslesen (6 von 7
  Profilen). Den Moment auf Twitch wiederzufinden klappt aber kaum: 1 von 5, weil die Clips
  aus dem VOD stammen. **Kein Teil dieses Vorhabens.**
- Best-of "Best of Trymacs | Januar | Lost Moments" (YouTube `8PO0IrU_hHI`, 13:20 min):
  - harte Schnitte per ffmpeg `select='gt(scene,0.4)'`: 51 Schnitte, 40 Segmente, im Mittel
    etwa 20 s, Whisper small lokal 2:52 min;
  - Bild sauber: reines Stream-Bild in 1080p mit Facecam, kein Logo, kein eingeblendeter Text
    (zwei Standbilder gesichtet);
  - nur 6 von 36 Segmenten stammen aus den 100 meistgesehenen Twitch-Clips des Monats. Das
    Material muss also aus dem Best-of selbst kommen.
- Die YouTube-Kurve "Meistgesehen" (yt-dlp-Feld `heatmap`, 100 Punkte je Video) ist da. Beim
  Januar-Video liegen die Spitzen bei 272 s und 504 s, auf zwei verschiedenen Momenten.
- Umfang: Der Kanal Lost Moments (`https://www.youtube.com/@LostMoments/videos`) hat 168 Videos
  mit zusammen 28 Stunden. Seit 2023 kommt nichts Neues mehr. Monats- und Jahres-Best-ofs gibt
  es ebenso wie Themenschnitte ("Craft Attack 11 Fails", "Rocket League Fails").
- Lokal braucht yt-dlp für YouTube `--js-runtimes node`. YouTube liefert Bild und Ton getrennt,
  deshalb ist ein Zusammenführen mit ffmpeg nötig.

## Ziele

1. **Neue Quelle "bestof":** Je Streamer lassen sich YouTube-Kanäle oder Playlists mit
   Zusammenschnitten eintragen. Die Pipeline nimmt sich daraus Videos, die sie noch nicht
   verwendet hat.
2. **Zerlegen:** Jedes Quellvideo wird an harten Schnitten in Segmente geteilt, also in die
   einzelnen Momente. Intro und Outro fallen weg, ebenso Segmente unter 4 s oder über 45 s
   (**Entscheidung Claude**, Werte im Plan einstellbar).
3. **Die 5 stärksten Momente wählen:** Grundlage ist die "Meistgesehen"-Kurve, also der
   mittlere Heatmap-Wert über das Segment. Bei Gleichstand oder fehlender Kurve entscheidet die
   vorhandene Bewertung durch das Sprachmodell (`moment.bewerten`, Punkte). Platz 1 ist der
   stärkste Moment.
4. **Ein Ranking pro Quellvideo** (**Entscheidung Claude**). So bleibt das Thema
   zusammenhängend, und der Titel lässt sich aus dem Videotitel ableiten, zum Beispiel "Top 5
   Trymacs Craft Attack Fails". Das Sprachmodell schreibt den Titel nach dem vorhandenen Muster
   für Formattitel. Gelingt das nicht, gilt "Top 5 {Name} Momente".
5. **Schnitt und Bild wie auf dem Zweig `rankings-ueberarbeiten`:** Kurztitel, Kopfband und
   Facecam-Layout werden je Segment erkannt. Die Gesamtlänge liegt bei 61 bis 90 s,
   umgesetzt über das vorhandene `einpassen` beziehungsweise `laengen_verteilen`. Ein Segment
   darf gekürzt werden. Es beginnt aber nie vor seinem Schnitt und endet nie nach dem nächsten,
   damit kein fremder Moment hineinrutscht.
6. **Ablauf wie heute:** Vorschlag auf die Worker-Seite `/ranking`, Gunnar tauscht dort
   gegebenenfalls aus (die Ersatzplätze sind die nächstbesten Segmente desselben Videos), dann
   `/rendern`, Meldung per ntfy mit Freigabe-Knopf, Upload nur als Entwurf.
7. **Nichts doppelt:** Ein verwendetes Segment wird nicht noch einmal verwendet. Ein Quellvideo,
   aus dem schon ein Ranking gerendert wurde, wird nicht erneut vorgeschlagen.

## Nicht-Ziele

- TikTok auslesen, Twitch-Abgleich, Dreimacs-Filter (Gunnar: "das ist scheiße").
- Einzelclips aus Best-of-Segmenten (später möglich, nicht jetzt).
- Eigene Untertitel (bleiben aus, wie bisher).
- Kanäle automatisch entdecken. Die Quellen trägt Gunnar beziehungsweise Claude in
  `streamers.yml` ein.

## Anti-Ziele (wäre ein Fehlschlag, selbst wenn es technisch läuft)

- Fremde Logos, Wasserzeichen oder eingeblendete Reaktionen im fertigen Video. Kanäle mit
  Overlay (zum Beispiel TryReact, dort reagiert Trymacs mit eingeblendeter Kamera) kommen nicht
  in die Quellenliste. Die Pipeline muss das nicht selbst erkennen, die Liste wird von Hand
  gepflegt (**Entscheidung Claude**).
- Ein Platz, der zwei Momente enthält oder mitten im Satz in einen anderen Clip springt.
- Upload ohne Gunnars Freigabe.
- Gemeldete Videos, die Claude vorher nicht selbst Bild für Bild gesichtet hat (Kontaktbogen je
  Platz, Lehre aus dem Ledger vom 10.12.).

## Rahmen

- Nur kostenlose Dienste. Es gibt kein Budget, Apify ist am Monatslimit.
- Läuft in GitHub Actions wie der Rest. **Größtes Risiko:** YouTube blockt Rechenzentrums-IPs
  manchmal mit "Sign in to confirm you're not a bot". Das wurde noch nicht geprüft, weil alle
  YouTube-Tests bisher lokal liefen. Die erste Plan-Aufgabe ist deshalb ein Nachweis in
  Actions:
  - Metadaten mit Heatmap holen;
  - einen Abschnitt per `--download-sections` laden.

  Scheitert das, wird die Rückfalllösung gebaut, bevor irgendetwas anderes entsteht: Zerlegen
  und Laden der Abschnitte laufen dann auf Gunnars PC als geplante Aufgabe, und die Abschnitte
  gehen als Release-Asset nach GitHub. Diese Entscheidung bringt Claude dann mit Messwerten
  an Gunnar.
- TikTok ist am PC gesperrt, YouTube nicht. Shorts sind gesperrt, für dieses Vorhaben aber
  irrelevant.
- Geheimnisse nie anzeigen. Twitch-Schlüssel gibt es nur als GitHub-Secret.
- Das Datenformat im Zustand bleibt kompatibel. Die Worker-Seite muss Best-of-Rankings ohne
  Sonderfall anzeigen können. Sie nutzt `id`, `titel`, `views` und `thumbnail_url`, dazu
  `kurztitel`, `worum` und `punkte`.

### Entschieden am 15.12. nach dem Nachweis in Actions

GitHub Actions wird von YouTube gesperrt (Lauf 49565853156, "Sign in to confirm you're not a
bot"). Lokal funktioniert alles: Heatmap mit 100 Punkten, Abschnitt genau 10,00 s. Gunnar hat
den Vorschlag bestätigt, mit den Worten: "ja es kann auch auf meinem pc laufen". Daraus folgt:

- **Der Best-of-Vorschlag läuft auf Gunnars PC** als geplante Windows-Aufgabe, einmal täglich um
  14:00 Uhr (Uhrzeit **Entscheidung Claude**, wie bisher `ranking_vorschlag`). Der Ablauf:
  1. den Zustand-Branch holen;
  2. zerlegen und auswählen;
  3. die Abschnitte aller Plätze und Ersatzplätze (bis 8) laden und als Release-Assets
     hochladen;
  4. Zustand pushen und per ntfy melden.

  Der PC muss dafür an sein. Ist er es nicht, gibt es an diesem Tag keinen Vorschlag und keinen
  Fehler.
- **Gerendert wird weiter in Actions** (`ranking.yml`, ausgelöst über `/rendern`). Best-of-Plätze
  lädt der Lauf aus dem Release-Asset, nicht von YouTube.
- Schlüssel liegen lokal in der `.env` des Projekts. `OPENROUTER_API_KEY` trägt Gunnar selbst ein.
  Claude liest und zeigt keine Schlüssel.
- Für Best-of entfällt die Best-of-Quelle in `ranking_vorschlag.yml` (Actions). `ranking_quelle`
  steuert dort nur noch Twitch. Bei `bestof` macht der Actions-Lauf nichts für diesen Streamer.

## Wie (festgelegt)

- **Index je Quellvideo im Zustand** (neue Datei auf dem Zweig `zustand`, Name im Plan): Video-ID,
  Titel, Kanal, Upload-Datum, Status (`offen`, `vorgeschlagen`, `verwendet`) und Segmente. Ein
  Segment hat `start`, `ende`, `heat`, `text` und `woerter` mit Zeiten. Das Video selbst wird
  nicht gespeichert. Beim Rendern lädt die Pipeline nur die nötigen Abschnitte mit etwa 1 s
  Puffer neu (**Entscheidung Claude**).
- **Kandidaten-ID** `yt-<videoid>-<start in ms>`. Sie passt zum vorhandenen `ID_MUSTER`
  `[A-Za-z0-9_-]+`, prüfen.
- **Laden:** `bauen.laden` beziehungsweise `ranking.teile_bauen` dürfen nicht mehr fest
  `clips.twitch.tv/{id}` voraussetzen. Der Kandidat trägt `quelle`, `url` und `offset`. Für
  YouTube ist das ein Ausschnitt aus dem langen Video, Zeiten relativ zum Ausschnitt plus
  Offset. Twitch-Rankings laufen unverändert weiter.
- **Anzeige auf der Worker-Seite:** Als `views` steht der Heatmap-Wert, skaliert auf ganze
  Zahlen. Die Seite zeigt ihn also als Zahl, die Beschriftung im Plan klären (zum Beispiel
  "Wiederholungen"). `thumbnail_url` ist ein Standbild aus der Mitte des Segments,
  hochgeladen als Release-Asset. YouTubes eigenes Vorschaubild zeigt nicht das Segment.
  (**Entscheidung Claude**)
- **Zeitplan:** `ranking_vorschlag.yml` bekommt die Quelle per Einstellung
  (`ranking_quelle: bestof | twitch | beide`, Standard `bestof`, **Entscheidung Claude**).
  Der Lauf ist seit dem 09.12. abgeschaltet. Gunnar schaltet ihn ein, nachdem er das erste
  Ergebnis gesehen hat.
- **Abnahme durch einen Probelauf:**
  - ein echtes Best-of von Lost Moments wird zum Ranking (lokal oder in Actions);
  - Claude sichtet einen Kontaktbogen je Platz, bevor Gunnar das Video bekommt;
  - Gunnar beurteilt, ob die 5 Momente witzig sind und sauber geschnitten.

## Entscheidungen nach dem Builder Check (alle Entscheidung Claude)

1. **Kürzen:** Für die besten Segmente eines Videos (nach Heatmap, bis 10) läuft
   `moment.bewerten` wie bei Twitch. Es setzt `kontext_start`, `moment` und `reaktion_ende`
   relativ zum Segment, damit `einpassen` beim Kürzen die Pointe behält. `MAX_TEIL_S` bleibt 25.
   Ist ein Segment länger, kürzt das Bewertungsfenster es. Die Schwelle `SCHWELLE = 7` gilt für
   Best-of **nicht**, denn die Auswahl hat schon ein Mensch getroffen. Die Punkte entscheiden nur
   bei Gleichstand der Heatmap. Gibt es keine Bewertung (Modellausfall), wird nur am Segmentrand
   hinten gekürzt, auf höchstens 25 s.
2. **Sichtung durch Claude:** gilt für den Probelauf zur Abnahme und für jeden Lauf, den Claude
   von Hand anstößt. Der automatische Tageslauf meldet wie bisher direkt. Gebaut wird ein
   Werkzeug, das zu einem fertigen Ranking einen Kontaktbogen erzeugt (Standbilder je Platz),
   aber kein neuer Halt im Ablauf.
3. **Doppelte Momente über Videos hinweg:** Lost Moments hat Monats- und Jahres-Best-ofs mit
   gleichen Momenten. Ein Segment gilt als schon verwendet, wenn sein Transkript mit einem
   verwendeten Segment aus irgendeinem Quellvideo 6 oder mehr Wörter am Stück gemeinsam hat.
   Das ist dieselbe Methode wie im Test (`SequenceMatcher`, `bestof_test.abgleich`). Segmente
   mit weniger als 6 Wörtern prüft diese Regel nicht. Sie gelten nur über ihre ID als verwendet.
4. **`ranking_quelle: beide`:** Die Quellen wechseln sich täglich ab. Die Ranking-ID bleibt
   `login-datum`, und das Schema im Zustand ändert sich nicht.

## Dem Builder überlassen

- Welche Funktionen aus `bestof_test.py` übernommen werden, und die Modulgrenzen.
- Die Schwelle für die Schnitterkennung (0,4 war im Test brauchbar) und wie man mit
  Überblendungen umgeht.
- Wie Intro und Outro erkannt werden: erstes und letztes Segment, Kanal-Jingle, Segmente ohne
  Sprache.
- Whisper-Modell für das Zerlegen: im Test small, in der Pipeline medium, Laufzeit abwägen.
- Wie viele Quellvideos je Lauf zerlegt werden (Laufzeit in Actions).
- Ob die Bildprüfung vom Zweig `rankings-ueberarbeiten` (Standbilder ans Bildmodell) auf
  Best-of-Segmente sinnvoll ist oder ob die Heatmap reicht.
