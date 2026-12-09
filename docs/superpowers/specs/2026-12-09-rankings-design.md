# Streamer-Clips Teil 2: Top-5-Rankings

Stand 09.12.2026. Baut auf `2026-11-30-streamer-clips-design.md` auf (im
Folgenden "Spec Teil 1"). Was dort zu Rankings steht, gilt weiter, soweit
dieses Dokument es nicht ändert. Teil 1 (Einzelclips, Freigabe, Upload ins
TikTok-Postfach) ist gebaut und läuft seit 09.12.2026 live.

## Absicht

Rankings sind jetzt der Kern des Projekts. Grund ist Geld: Im TikTok Creator
Rewards Program zählen nur Videos über einer Minute. Einzelclips (30 bis 45 s)
bringen dort nichts, ein Top-5-Ranking mit gut einer Minute schon. Einzelclips
bleiben als Zubringer für Reichweite (Einstieg ins Programm erst ab 10.000
Followern und 100.000 Aufrufen in 30 Tagen).

Gunnar will Reihen wie "Top 5 Trymacs Momente", "Top 5 Trymacs Rage Momente",
"Top 5 meistgesehene Trymacs Clips", "Top 5 vergessene Trymacs Clips".
Das System schlägt Clips und Kurztitel vor, Gunnar gibt nur frei
(Gunnar, 09.12.2026: "ja mach das" auf die Frage, ob das System vorschlagen
soll).

## Vorbild

Gunnars Vorbild ist "Top 5 Trymacs Momente" von @topmomentsmemes
(https://vm.tiktok.com/ZGd4HkXGm/): 59 s, 494.600 Aufrufe, 55.000 Likes bei
nur 3.412 Followern. Am 09.12.2026 Bild für Bild ausgewertet:

- **Titel** ganz oben, klein, gelb, fett, eine Zeile, bleibt das ganze Video.
- **Liste** links unter dem Titel, über dem Clip. Sie wächst von unten nach
  oben: Startet Platz 5, erscheint "5. ..." ; startet Platz 4, kommt "4. ..."
  darüber; am Ende steht "1. ..." oben und "5. ..." unten. Weiße Schrift mit
  schwarzem Rand, alle Einträge gleich (keine Hervorhebung des laufenden).
- **Kurztitel** sind witzige Stichworte zwei bis vier Wörter, keine
  Beschreibungen: "Koffeinfreier Kaffee", "Pizza Ananas", "Kein Spotify
  Premium", "Still Dre?", "Kleine Trinkpause".
- **Clip** in der unteren gut halben Bildhöhe, darüber unscharfer, leicht
  abgedunkelter Hintergrund aus demselben Clip. Der Clip ist nicht das volle
  16:9, sondern fast quadratisch zugeschnitten. Bei Reaktionen zoomt das Bild
  deutlich auf das Gesicht (dort bei etwa 40 s und 48 s).
- **Untertitel** in der Mitte des Clipbereichs, weiß mit schwarzem Rand,
  zwei bis drei Wörter je Einblendung.
- **Längen je Platz frei:** Platz 3 läuft dort fast 30 s, Platz 1 nur 4 s.
  Es werden die guten Stellen ausgeschnitten, harte Schnitte, kein Intro,
  kein Outro.

Auswertung der Vorschaubilder von sieben deutschen Clip-Accounts am selben
Tag: Kein erfolgreiches Video zeigt einfach das volle Querformat. Das gilt
für Einzelclips wie Rankings.

## Ziele

1. Rankings im Look des Vorbilds, 1080x1920, **Gesamtlänge 61 bis 90 s**
   (ändert "45 bis 90 Sekunden" aus Spec Teil 1; unter 61 s zählt das Video
   nicht für Creator Rewards).
2. Formate wie Spec Teil 1, Ziel 8: "Momente" (beste Clips gemischt, neu),
   "Meistgesehene Clips", "Vergessene Clips" und Kategorien Rage, Lost,
   Lachflash, Fails. Titel je Format, eine Zeile, zum Beispiel
   "Top 5 Trymacs Momente", "Top 5 Trymacs Rage Momente".
3. Zuschnitt fast quadratisch mit dem Gesicht im Bild und Zoom aufs Gesicht
   bei Reaktionen (Lachen, Schreien, Ausrasten).
4. Je Platz wird der Kern des Clips geschnitten, so dass die Gesamtlänge
   im Ziel liegt und kein Platz mit Leerlauf beginnt oder endet.
5. Vorschlag statt Handarbeit: Das System stellt fünf Clips, Reihenfolge und
   Kurztitel zusammen. Gunnar sieht den Vorschlag vor dem Rendern auf einer
   Seite des Cloudflare Workers (wie Spec Teil 1, "Kurztitel und Freigabe
   beim Ranking"), kann Kurztitel ändern, Reihenfolge ändern und einen Clip
   gegen einen anderen Kandidaten tauschen, und tippt "Rendern". Danach die
   normale Meldung mit Vorschau und "Freigeben" wie bei Einzelclips.
6. Ein Ranking-Vorschlag kommt per ntfy mit Link auf diese Seite, höchstens
   einer pro Tag und Streamer (wie Spec Teil 1).
7. Jeder Clip höchstens in einem Ranking (wie Spec Teil 1).

## Nicht-Ziele

- Keine anderen Quellen als Twitch-Clips (das Vorbild nutzt auch YouTube und
  fremde Videos; wir nicht).
- Kein automatisches Posten, kein Text für Beschreibung oder Hook außer den
  Kurztiteln und dem Formattitel.
- Kein Umbau der Einzelclips in diesem Vorhaben (siehe "Einzelclips" unten).
- Keine Wochenrückblicke (Gunnar hat sie in Teil 1 abgelehnt).

## Anti-Ziele

Alle aus Spec Teil 1, besonders: keine Kosten, keine Geheimnisse in Repo,
Logs oder ntfy, nichts ohne Freigabe zu TikTok, kein Bedarf an Gunnars PC.
Zusätzlich:

- Ein Zoom, der das Gesicht abschneidet oder ins Leere zoomt (zum Beispiel
  auf ein Gesicht im Spiel statt auf den Streamer), ist schlimmer als gar
  kein Zoom.
- Kurztitel, die nur den Twitch-Titel wiederholen ("o7") oder den Clip
  nüchtern beschreiben. Gunnar fand "o7" als Titel "sehr random und nicht
  witzig".

## Rahmen

- Laufzeit wie Teil 1: GitHub Actions im öffentlichen Repo
  gunnarmech/streamer-clips, Python, ffmpeg, faster-whisper, Zustand im
  Branch `zustand`, fertige Videos als Release-Assets, Cloudflare Worker für
  Seiten und Freigabe.
- Gesichtserkennung kostenlos und lokal im Runner (zum Beispiel OpenCV mit
  einem kleinen Gesichtsmodell). Kein bezahlter Dienst.
- Kurztitel und Kategorien über kostenlose Sprachmodelle (OpenRouter-
  Gratismodelle wie in Spec Teil 1). Rückfall, wenn das Modell ausfällt:
  Kategorie nur über Schlüsselwörter, Kurztitel als gekürzter Twitch-Titel,
  den Gunnar auf der Vorschlagsseite überschreiben kann. Der OpenRouter-
  Schlüssel ist seit 09.12.2026 als Actions-Secret `OPENROUTER_API_KEY`
  gesetzt (Gunnar erlaubt, derselbe Schlüssel wie beim Council).
- TikTok-Sandbox: etwa 5 offene Entwürfe je 24 h, gemeinsam mit den
  Einzelclips. Das bestehende Limit (`tiktok_limit_24h`) gilt für beide.
- Fertige Datei unter 64 MB (bestehende Grenze im Upload).

## Von Claude entschieden

- **Liste ohne Hervorhebung des laufenden Eintrags**, wie im Vorbild. Ändert
  die Vorlage aus Spec Teil 1 (dort war der laufende Eintrag gelb).
- **Titel oben gelb, eine Zeile**, wie im Vorbild, statt zwei Zeilen weiß
  aus Spec Teil 1.
- **Neues Format "Momente"** als gemischte Bestenliste ohne Kategorie, weil
  Gunnars Vorbild genau das ist.
- **Zoom-Auslöser:** Lautstärkespitzen im Ton (Lachen, Schreien) innerhalb
  des geschnittenen Kerns; dort für etwa 1 bis 2 s auf das Gesicht des
  Streamers heranzoomen und wieder zurück. Ohne erkanntes Gesicht kein Zoom.
- **Grundzuschnitt:** fast quadratisch so gelegt, dass das Gesicht des
  Streamers im Bild bleibt. Liegt die Facecam in einer Ecke eines
  Spielbildes, darf der Zuschnitt dorthin verschoben werden. Ohne erkanntes
  Gesicht Mitte des Bildes.
- **Länge je Platz:** höchstens etwa 25 s, mindestens etwa 4 s; der Kern
  wird um die lauteste beziehungsweise dichteste Stelle gelegt und an
  Satzgrenzen aus dem Whisper-Transkript ausgerichtet.
- **Kandidaten:** Clips aus dem Zustand (frisch und Archiv, schon gebaut oder
  nicht) plus bei Bedarf Abruf weiterer Top-Clips über die Twitch-API.
  Die Vorschlagsseite zeigt zu jedem Platz zwei, drei Ersatzkandidaten.
- **Whisper-Modell für Rankings `medium`**, weil nur wenige Rankings am Tag
  entstehen und falsche Untertitel Gunnar gestört haben. Für Einzelclips
  bleibt `small`, bis die Laufzeit von `medium` am echten Runner gemessen ist.

- **Folgen und Titel, wenn Top-Clips verbraucht sind (nach Builder Check):**
  "Momente" und die Kategorie-Formate dürfen unter demselben Titel immer
  wieder erscheinen, jeweils mit neuen Clips; ab der zweiten Folge mit
  "Teil N" am Titelende (zum Beispiel "Top 5 Trymacs Rage Momente Teil 2").
  "Meistgesehene" und "Vergessene" bekommen einen Zeitraum in den Titel
  ("Top 5 meistgesehene Trymacs Clips 2023", "Top 5 vergessene Trymacs
  Clips 2021"), damit der Titel stimmt; der Zeitraum ist ein Kalenderjahr
  und rückt nach hinten, wenn ein Jahr verbraucht ist. "Momente" heißt
  "beste nach Views und Wachstum, ohne Kategorie, beliebiger Zeitraum";
  Überschneidung mit "Meistgesehene" ist erlaubt, ein Clip landet trotzdem
  nur in einem Ranking.
- **Welches Format an einem Tag:** reihum unter den Formaten, die gerade
  fünf passende, unverbrauchte Kandidaten haben; Kategorien zuerst, weil sie
  am meisten Reichweite versprechen.
- **Gesicht beim Vorschlag (nach Builder Check):** Die Gesichtserkennung
  läuft schon beim Zusammenstellen des Vorschlags auf den Kandidaten. Clips
  mit gut erkennbarem Streamer-Gesicht werden bevorzugt; ein Ranking darf
  einzelne Plätze ohne Zoom haben, aber mindestens ein Platz soll einen Zoom
  bekommen, wenn unter den Kandidaten einer mit Gesicht und Reaktion ist.

## Einzelclips

Seit 09.12.2026 haben Einzelclips keinen Titel mehr im Bild (Gunnar setzt
ihn in der TikTok-App). Ein neues Einzelclip-Format (bildfüllend oder
Facecam oben, Spiel unten) ist zurückgestellt, bis die Rankings laufen.
Zuschnitt und Zoom aus diesem Vorhaben sollen so gebaut sein, dass
Einzelclips sie später nutzen können.

**Untertitel neu, für Rankings und Einzelclips (Gunnar, 09.12.2026: "ja
passt"):** Stil wie im Vorbild und bei den großen Accounts: ein bis drei
Wörter je Einblendung, mittig im Clipbereich, weiß, fett, schwarzer Rand,
normale Groß- und Kleinschreibung statt alles groß. Whisper `medium` auch
für Einzelclips, sofern ein Einzelclip im Runner damit nicht länger als
etwa 5 Minuten braucht; sonst bleibt `small` für Einzelclips und das wird
gemeldet. Trymacs' eigene eingebrannte Untertitel bleiben im Bild, unsere
liegen groß darüber.

## Dem Bauenden überlassen

- Wie Gesicht und Lautstärkespitzen genau erkannt werden, solange es
  kostenlos im Runner läuft und die Anti-Ziele hält.
- Datenmodell für Vorschläge und Rankings im Zustand.
- Gestaltung der Vorschlagsseite im Worker, solange Kurztitel, Reihenfolge
  und Tausch am Handy mit wenigen Tipps gehen.
- Wann genau ein Vorschlag entsteht (Workflow-Zeitpunkt), solange höchstens
  einer pro Tag und Streamer kommt.
- Schriften und genaue Größen, solange es dem Vorbild nahekommt.

## Woran Erfolg gemessen wird

- Ein fertiges Ranking ist 61 bis 90 s lang und sieht neben dem Vorbild
  gleichwertig aus: Titel, wachsende Liste, Clip mit Gesicht im Bild,
  mindestens ein Zoom auf eine Reaktion (sofern ein Kandidat mit Gesicht
  und Reaktion dabei ist), lesbare Untertitel.
- Gunnar muss pro Ranking höchstens Kurztitel anpassen und auf "Rendern"
  und "Freigeben" tippen.
- Das erste Ranking liegt als Entwurf im TikTok-Postfach.
