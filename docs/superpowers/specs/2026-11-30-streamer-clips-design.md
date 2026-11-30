# Streamer-Clips: Entwurf

Stand 30.11.2026. Privates Projekt von Gunnar, nichts mit CBD040 oder Rewake.

## Absicht

Gunnar will nebenbei Clips von Twitch-Streamern (zuerst Trymacs plus ein, zwei
mittelgroße deutsche Streamer) auf einem eigenen TikTok-Account posten und
damit Geld verdienen, vor allem über bezahlte Clipping-Kampagnen (Content
Rewards / Whop, Discords der Streamer), nachrangig über TikTok Creator
Rewards.

Bei Clips entscheidet Tempo: Die großen Momente, über die alle reden, gewinnt
der, der zuerst postet. Gunnar hat aber unregelmäßig Zeit, mal mehrmals am Tag,
mal nur abends. Deshalb soll die Vorbereitung komplett ohne ihn laufen, und
sein einziger Handgriff ist die Freigabe am Handy. Seine Verfügbarkeit darf
nur beim Freigeben der Engpass sein, nie beim Vorbereiten.

## Ziele

1. Während ein eingetragener Streamer live ist, findet die Pipeline neue,
   schnell wachsende Zuschauer-Clips auf Twitch.
2. Sie baut daraus ohne Zutun einen fertigen TikTok-Clip: 9:16 (1080x1920),
   Facecam oben, Gameplay unten, große eingebrannte deutsche Untertitel.
3. Gunnar bekommt pro fertigem Clip eine ntfy-Nachricht aufs Handy mit
   Videovorschau und einem Knopf "Freigeben".
4. Freigeben lädt den Clip als Entwurf in das Postfach des Clip-Accounts bei
   TikTok. Hook-Text, Beschreibung, Sound und das eigentliche Posten macht
   Gunnar in der TikTok-App.
5. Einmal am Abend kommt eine Tagesübersicht: alle vorbereiteten Clips des
   Tages, nach Views sortiert, mit Markierung, welche Momente "heiß" waren
   (also wahrscheinlich schon von anderen gepostet) und welche noch frisch
   wirken. Aus der Übersicht heraus kann er ebenfalls freigeben.
6. Ein neuer Streamer ist eine neue Zeile in einer Konfigurationsdatei
   (Twitch-Name, Lage der Facecam, Schwellenwerte).

## Nicht-Ziele (erste Version)

- Keine Auswertung ganzer VODs (Chat-Ausschläge, Audio-Peaks, LLM-Auswahl).
  Quelle sind nur die Clips, die Zuschauer auf Twitch schon erstellt haben.
- Kein Kick, kein YouTube als Quelle.
- Kein automatisches Posten. Es gibt nur Entwürfe.
- Keine Hook-Texte oder Beschreibungen durch eine KI.
- Kein Einreichen bei Kampagnen und kein View-Tracking; das macht Gunnar.
- Kein Mehr-Account-Betrieb.

## Anti-Ziele (wäre ein Fehlschlag, auch wenn es technisch läuft)

- Irgendein Geheimnis (Twitch-, TikTok-, GitHub-Token) landet im öffentlichen
  Repo, in Logs oder in einer ntfy-Nachricht. ntfy.sh-Kanäle sind öffentlich
  lesbar für jeden, der den Namen kennt.
- Etwas wird ohne Gunnars Freigabe zu TikTok hochgeladen oder gepostet.
- Die Pipeline braucht Gunnars PC. Sie muss laufen, wenn der PC aus ist.
- Laufende Kosten. Alles muss in kostenlosen Kontingenten bleiben.
- Dateien in Gunnars Benutzerordnern (Downloads, Dokumente).
- Derselbe Twitch-Clip wird zweimal gemeldet oder zweimal hochgeladen.
- Benachrichtigungsflut: Mehr als etwa 10 Nachrichten pro Streamer und Tag
  nerven und werden ignoriert.

## Rahmenbedingungen

- **Laufzeit:** GitHub Actions in einem neuen, öffentlichen Repo unter
  gunnarmech (öffentlich, weil private Repos bei einem Lauf alle 15 Minuten
  das Freikontingent sprengen). Vorbild ist das Repo nudie-waechter.
  Geheimnisse nur als Actions-Secrets.
- **Takt:** etwa alle 15 Minuten, und nur dann ernsthaft arbeiten, wenn
  mindestens ein eingetragener Streamer live ist oder vor kurzem war (Clips
  entstehen auch kurz nach Streamende noch). GitHub verzögert Cron-Läufe
  manchmal um Minuten; das ist hinnehmbar.
- **Twitch:** offizielle Helix-API mit eigener, privater Twitch-Entwickler-App
  (Client-Credentials). Clips eines Senders über "Get Clips" mit Zeitfenster.
- **TikTok:** eigene, private TikTok-Entwickler-App (nicht die App "CBD040")
  mit Content Posting API, Sandbox-Modus, der neue Clip-Account als Target
  User. Upload in das Postfach (Inbox/Entwurf), nicht Direct Post. In der
  Sandbox sind nur etwa 5 offene Entwürfe je 24 Stunden möglich; das ist die
  harte Obergrenze für Freigaben pro Tag, und die Pipeline muss sagen, wenn
  sie erreicht ist, statt still zu scheitern. Access-Token laufen nach 24 h
  ab, der Refresh-Token muss gepflegt werden, auch wenn TikTok ihn beim
  Erneuern austauscht.
- **ntfy:** ntfy.sh, Kanalname als Secret wie beim Nudie-Wächter.
  Anhänge auf ntfy.sh sind auf etwa 15 MB begrenzt und verfallen nach
  einigen Stunden.
- **Untertitel:** lokal im Action-Runner mit Whisper (zum Beispiel
  faster-whisper), Sprache Deutsch. Kein bezahlter Dienst.
- **Urheberrecht:** Die Pipeline lädt nichts ohne Freigabe hoch. Welche
  Streamer geclippt werden dürfen (Kampagne, Erlaubnis), entscheidet Gunnar.

## Ablauf

1. **Suchen.** Pro Streamer: ist er live? Dann die Clips der letzten Stunden
   holen. Ein Clip ist interessant, wenn er schnell wächst (Views pro Minute
   seit Erstellung über einem Schwellenwert je Streamer) oder absolut viele
   Views hat. Schon bearbeitete Clips werden übersprungen; dafür hält die
   Pipeline einen dauerhaften Zustand zwischen den Läufen.
   Ähnliche Clips desselben Moments (mehrere Zuschauer clippen dieselbe
   Szene) sollen nicht mehrfach gemeldet werden; ausreichend ist, Clips mit
   stark überlappendem Zeitpunkt im VOD als einen Moment zu behandeln, falls
   die API das hergibt.
2. **Bauen.** Clip laden, auf 9:16 bringen: oberes Drittel die Facecam
   (Ausschnitt fest je Streamer in der Konfiguration), darunter das Gameplay.
   Hat ein Streamer keine Facecam-Angabe, Gameplay mittig mit unscharf
   vergrößertem Hintergrund. Untertitel Wort für Wort oder in kurzen
   Gruppen, groß, gut lesbar, in der unteren Bildhälfte über dem Bereich,
   den die TikTok-Oberfläche verdeckt.
3. **Melden.** ntfy-Nachricht: Streamer, Clip-Titel, Views, Alter, Vorschau
   (Video oder Vorschaubild) und Knopf "Freigeben".
4. **Freigeben.** Der Knopf löst den Upload als Entwurf aus. Erfolg oder
   Fehler kommt als zweite kurze Nachricht.
5. **Abend.** Gegen 22 Uhr deutscher Zeit eine Übersicht des Tages mit
   Freigabemöglichkeit für jeden noch nicht freigegebenen Clip.

## Vom Entwurf entschieden (Claudes Wahl, von Gunnar nicht widersprochen)

- Eigenes Projekt `C:\Users\gunna\projects\streamer-clips`, eigenes Repo.
- Quelle sind Zuschauer-Clips, nicht VODs.
- Cloud statt PC.
- **Freigabe über Cloudflare Worker (Gunnar entschieden, 30.11.2026).** Der
  Knopf in der ntfy-Nachricht ruft einen kostenlosen Cloudflare Worker auf.
  Der Link enthält nur eine Kennung und eine Signatur für genau diesen Clip,
  keinen Token. Der Worker prüft die Signatur und startet sofort einen
  GitHub-Workflow, der den Clip zu TikTok hochlädt. Den GitHub-Token hält nur
  der Worker. Ziel: Clip binnen 2 bis 3 Minuten im TikTok-Postfach. Das
  Cloudflare-Konto ist neu und kommt zur Einrichtung dazu.
- Erste Streamer: Trymacs; ein, zwei mittelgroße deutsche Streamer wählt
  Gunnar später, die Pipeline ist streamerunabhängig.
- **Clip-Download über inoffiziellen Weg (Claudes Wahl nach Builder Check).**
  Helix liefert nur Metadaten; die Videodatei kommt über yt-dlp (oder
  Twitchs internes GraphQL als zweiten Weg). Ohne das trägt das Konzept
  nicht. Schlägt der Download fehl, meldet die Pipeline das einmal per ntfy
  und überspringt den Clip, statt still zu scheitern.
- **Layout je Twitch-Kategorie (Claudes Wahl nach Builder Check).** Der
  Facecam-Ausschnitt wird je Streamer und Kategorie (game_id) eingestellt.
  Kategorien ohne Eintrag (zum Beispiel Just Chatting) bekommen das Layout
  mit unscharf vergrößertem Hintergrund. Keine automatische Facecam-Erkennung
  in der ersten Version.
- **Sandbox-Upload ins Postfach ist erprobt.** Gunnars CBD040-App legt im
  Sandbox-Modus bereits Entwürfe ins Postfach des echten Kontos, und diese
  lassen sich posten. Für die neue App wird dasselbe erwartet. Falls es
  trotzdem nicht geht: Ersatzweg ist ein Download-Link zur fertigen Datei in
  der ntfy-Nachricht (kein Anhang, also keine 15-MB-Grenze), Gunnar lädt dann
  am Handy selbst hoch. Kein Audit-Antrag in der ersten Version.

## Dem Bauenden überlassen

- Programmiersprache (Node oder Python; Python liegt wegen Whisper nahe).
- Wo fertige Clips liegen, bis sie freigegeben oder verworfen sind (zum
  Beispiel Release-Assets im Repo), solange nichts Geheimes öffentlich wird
  und alte Clips nach einigen Tagen aufgeräumt werden.
- Wie der Zustand zwischen Läufen gespeichert wird.
- Die Einzelheiten des Freigabe-Wegs (siehe unten), solange kein Token in
  ntfy landet und die Freigabe am Handy mit höchstens zwei Tipps geht.
- Konkrete Schwellenwerte als Startwerte; sie werden nach den ersten Tagen
  angepasst.
- Form der Abendübersicht.

## Einrichtung, die Gunnars Konten braucht

Diese Schritte macht Claude im Browser, Gunnar meldet sich nur an:
neuer TikTok-Account für die Clips; TikTok-Entwickler-App mit Content Posting
API im Sandbox-Modus und dem Clip-Account als Target User; einmalige
TikTok-Autorisierung; Twitch-Entwickler-App; ntfy-Kanal; Cloudflare-Konto
mit Worker; GitHub-Repo und
Secrets.

## Woran Erfolg gemessen wird

- Bei einem Trymacs-Stream kommt die erste Meldung zu einem stark wachsenden
  Clip spätestens etwa 30 Minuten, nachdem der Clip auf Twitch entstanden ist.
- Ein freigegebener Clip liegt binnen weniger Minuten im TikTok-Postfach.
- Gunnar muss am Clip in CapCut nichts mehr nachschneiden, nur Hook-Text und
  Beschreibung setzen.
