# Best-of-Quelle für Rankings: Implementierungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Top-5-Rankings aus YouTube-Best-of-Zusammenschnitten bauen. Dazu werden die Videos an harten Schnitten in Momente zerlegt, nach der YouTube-Kurve "Meistgesehen" ausgewählt und mit der vorhandenen Ranking-Pipeline gerendert.

**Architecture:**
- `clips/youtube.py` kapselt yt-dlp für YouTube: Metadaten mit Heatmap, Kanalliste, Abschnitt laden.
- `clips/bestof.py` zerlegt ein Video zu einem Index-Eintrag und baut daraus Kandidaten und einen Vorschlag.
- Der Index liegt als `bestof.json` im Zustand.
- `vorschlag.lauf` wählt je nach `ranking_quelle` Twitch oder Best-of.
- `ranking.teile_bauen` lädt Best-of-Plätze als Abschnitt statt als Twitch-Clip.
- Worker, `/rendern`, Rendern und Freigabe bleiben gleich.

**Tech Stack:** Python 3.12, yt-dlp (`--js-runtimes node`), ffmpeg (imageio-ffmpeg lokal, apt in Actions), faster-whisper, YuNet (`clips/erkennung.py`), OpenRouter :free, GitHub Actions, Cloudflare Worker (JS).

**Spec:** `docs/superpowers/specs/2026-12-15-bestof-quelle-design.md`. Sie baut auf `docs/superpowers/specs/2026-12-09-rankings-ueberarbeiten-design.md` auf.

## Global Constraints

- Nur kostenlose Dienste. Kein Apify, kein TikTok.
- Kandidaten-ID `yt-<videoid>-<start in ms>`. Sie muss `ID_MUSTER` `[A-Za-z0-9_-]+` erfüllen.
- Segmente 4 bis 45 s. Erstes und letztes Segment eines Videos fallen weg (Intro/Outro).
- Gesamtlänge über das vorhandene `fenster.einpassen` (61,5 bis 89,8 s). `MAX_TEIL_S` bleibt 25.
- Reihenfolge der Plätze nach Heatmap-Mittelwert des Segments. Bei Gleichstand oder fehlender Kurve nach `Bewertung.punkte`. Platz 1 ist der stärkste.
- Für Best-of gilt `SCHWELLE` nicht.
- `moment.bewerten` läuft für die besten Segmente nach Heatmap, höchstens 10.
- Ohne Bewertung wird nur hinten am Segmentrand gekürzt, auf höchstens 25 s (`kontext_start=0`, `reaktion_ende=min(dauer, 25)`).
- Doppelt-Regel: Ein Segment gilt als verwendet, wenn seine ID verwendet ist oder sein Transkript mit einem verwendeten Segment 6 oder mehr Wörter am Stück teilt (`difflib.SequenceMatcher.find_longest_match` auf normalisierten Wörtern).
- Ein Ranking pro Quellvideo. Titel vom Sprachmodell, Rückfall `Top 5 {name} Momente`.
- `ranking_quelle: bestof | twitch | beide` mit Standard `bestof`. Bei `beide` wechselt die Quelle täglich, die Ranking-ID bleibt `login-datum`.
- Kein Upload ohne Freigabe. Geheimnisse nie ausgeben, auch nicht in Fehlermeldungen.
- Twitch-Rankings laufen unverändert weiter. Alle bestehenden Tests bleiben grün.
- Tests laufen lokal mit `C:/Users/gunna/projects/streamer-clips/.venv/Scripts/python -m pytest` im Worktree. Worker-Tests laufen mit `node --test worker/test`.

## Review Focus

1. **Video ohne Heatmap** (wenig Views, yt-dlp liefert kein `heatmap`). Die Plätze sollen dann nach Punkten geordnet werden, ohne Absturz. Test in Task 4.
2. **Segment ohne Sprache oder ohne gültige Bewertung.** Es bleibt Kandidat mit Rückfallgrenzen und wird nicht verworfen. Test in Task 4.
3. **Quellvideo mit weniger als 5 brauchbaren Segmenten**, oder keine Fünferkombination passt in `einpassen`. Das Video wird `ungeeignet` markiert, und im selben Lauf kommt das nächste dran. Höchstens 3 Videos je Lauf. Test in Task 6.
4. **Abschnitts-Download scheitert beim Rendern** (YouTube-Fehler). Das soll sich wie bei Twitch verhalten: `DownloadFehler`, Status `fehler`, Hinweis per ntfy, keine halbe Datei. Test in Task 5.
5. **Alle Videos aller Quellen verbraucht oder Kanal nicht erreichbar.** Dann gibt es einen Hinweis per ntfy und kein Ranking. Der Lauf endet sauber, und andere Streamer laufen weiter. Test in Task 6.

---

### Task 1: YouTube-Zugriff und Nachweis in Actions (Gate)

**Files:**
- Create: `clips/youtube.py`, `tools/youtube_probe.py`, `.github/workflows/youtube_probe.yml`
- Test: `tests/test_youtube.py`

**Interfaces:**
- Produces:
  - `class YoutubeFehler(RuntimeError)`
  - `info(video_id: str, lauf=subprocess.run) -> dict`. Das Ergebnis hat die Schlüssel `id, titel, kanal, hochgeladen (YYYY-MM-DD), dauer (float), heatmap (list[tuple[float, float, float]] als (start, ende, wert)), views (int)`. `heatmap` ist `[]`, wenn das Feld fehlt.
  - `kanal_videos(url: str, grenze: int = 400, lauf=subprocess.run) -> list[dict]` mit den Schlüsseln `id, titel, dauer, views`. Grundlage ist `--flat-playlist -J`.
  - `laden(video_id: str, ziel: Path, lauf=subprocess.run) -> Path` lädt das ganze Video, höchstens 720p, zusammengeführt als mp4.
  - `abschnitt_laden(video_id: str, start: float, ende: float, ziel: Path, lauf=subprocess.run) -> Path` lädt mit `--download-sections "*{start:.2f}-{ende:.2f}"` und `--force-keyframes-at-cuts`. Die Datei beginnt bei `start`.
  - Alle Aufrufe gehen über `sys.executable -m yt_dlp` mit `--js-runtimes node` und `--ffmpeg-location` (imageio-ffmpeg, falls vorhanden, sonst System-ffmpeg). Format `bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[height<=720]`, `--merge-output-format mp4`.

- [ ] **Step 1: Tests schreiben.** Die Tests übergeben einen Fake für `lauf` und prüfen damit Folgendes:
  - `test_info_liest_heatmap` übergibt JSON mit `heatmap: [{"start_time":0,"end_time":8,"value":0.5}]` und erwartet `heatmap == [(0.0, 8.0, 0.5)]`.
  - `test_info_ohne_heatmap` erwartet `heatmap == []`.
  - `test_abschnitt_kommando` prüft, dass das Kommando `--download-sections`, `*12.50-30.00`, `--force-keyframes-at-cuts` und `--js-runtimes` enthält.
  - `test_fehler_wirft` lässt `returncode=1` liefern und erwartet `YoutubeFehler`. Die Meldung enthält höchstens 300 Zeichen stderr.
  - `test_kanal_videos_ueberspringt_none` erwartet, dass leere Einträge fehlen.
- [ ] **Step 2: Laufen lassen, FAIL.** Befehl: `...python -m pytest tests/test_youtube.py -v`.
- [ ] **Step 3: `clips/youtube.py` umsetzen.**
- [ ] **Step 4: PASS.**
- [ ] **Step 5: Nachweis bauen.**
  - `tools/youtube_probe.py <video_id>` gibt die Länge der Heatmap aus, lädt den Abschnitt 60 bis 70 s und gibt dessen Dauer aus (ffprobe über imageio-ffmpeg oder `ffmpeg -i`). Exit 1 bei `YoutubeFehler`.
  - Workflow `youtube_probe.yml` (nur `workflow_dispatch`, Input `video_id`, Standard `8PO0IrU_hHI`): checkout, Python 3.12, apt ffmpeg, `pip install -r requirements.txt && pip install -U yt-dlp`, Probe.
- [ ] **Step 6: Commit, pushen, Workflow anstoßen.** Befehl: `gh workflow run youtube_probe.yml --ref bestof-quelle`. Erwartet wird eine Heatmap mit mehr als 0 Punkten und eine Abschnittsdauer von 9 bis 11 s.
- [ ] **Step 7: GATE.** Scheitert der Nachweis in Actions ("Sign in to confirm", 403), endet hier die Ausführung. Der Controller meldet Gunnar die Messwerte und die Rückfalllösung aus der Spec (Zerlegen und Laden auf seinem PC). Die Tasks 2 bis 7 laufen erst nach seiner Antwort.

### Task 2: Index im Zustand mit Merge

**Files:**
- Modify: `clips/zustand.py` (Feld `bestof: dict[str, dict]`, Datei `bestof.json`), `clips/zustand_merge.py`
- Test: `tests/test_zustand.py`, `tests/test_zustand_merge.py`

**Interfaces:**
- Produces: `Zustand.bestof` mit dem Aufbau `video_id -> {titel, kanal, hochgeladen, login, status, segmente: [ {id, start, ende, heat, text, woerter: [[wort, start_rel, ende_rel]], verwendet: bool} ], erstellt}`. `status` ist einer von `offen`, `vorgeschlagen`, `verwendet`, `ungeeignet`.
- `RANG_BESTOF = {"ungeeignet": 9, "verwendet": 4, "vorgeschlagen": 2, "offen": 1}`. Beim Zusammenführen gewinnt der höhere Status. `verwendet` je Segment wird per ODER zusammengeführt, Segmentlisten über `id`.

- [ ] **Step 1: Tests schreiben.**
  - `test_bestof_rundreise`: Speichern und Laden ergibt dasselbe.
  - `test_fehlende_datei_leer`: Ohne Datei ist der Index leer.
  - `test_merge_status_hoeher_gewinnt`
  - `test_merge_segment_verwendet_oder`: verwendet `True` in einer Seite ergibt `True`.
  - `test_merge_beide_richtungen`
- [ ] **Step 2: FAIL. Step 3: umsetzen. Step 4: PASS mit voller Suite. Step 5: Commit.**

### Task 3: Zerlegen eines Quellvideos

**Files:**
- Create: `clips/bestof.py` (Teil 1)
- Test: `tests/test_bestof.py`

**Interfaces:**
- Consumes: `youtube.info`, `youtube.laden`, `untertitel.transkribieren(pfad, modell)`, `untertitel.Wort(text, start, ende)`
- Produces:
  - `schnitte(pfad: Path, schwelle: float = 0.4) -> list[float]` arbeitet mit ffmpeg `select='gt(scene,schwelle)',showinfo` und liest `pts_time`.
  - `segmente(schnitte: list[float], dauer: float, woerter: list[Wort], heatmap: list[tuple[float, float, float]], video_id: str, min_s: float = 4.0, max_s: float = 45.0) -> list[dict]`. Das Ergebnis hat Felder wie im Index (Task 2), `woerter` relativ zum Segmentstart, `heat` als überlappungsgewichteter Mittelwert der Heatmap (ohne Heatmap `None`), `verwendet=False`. Erstes und letztes Segment fallen weg.
  - `zerlegen(video_id: str, login: str, ordner: Path, jetzt: datetime) -> dict` liefert den Index-Eintrag mit Status `offen` und löscht die Videodatei am Ende.

- [ ] **Step 1: Tests schreiben, reine Funktionen ohne Netz.**
  - `test_segmente_grenzen`: Schnitte `[10, 14, 30, 33.5, 80, 95]`, Dauer 100. Die Grenzen sind `0, 10, 14, 30, 33.5, 80, 95, 100`. Erstes `(0,10)` und letztes `(95,100)` Segment fallen weg, danach der Längenfilter 4 bis 45 s. Es bleiben genau `[(10,14),(14,30),(80,95)]`, denn `(30,33.5)` ist zu kurz und `(33.5,80)` zu lang.
  - `test_heat_gewichtet`: Heatmap `[(0,10,0.2),(10,20,1.0)]` mit Segment 5 bis 15 ergibt `heat == 0.6`.
  - `test_ohne_heatmap_none`
  - `test_woerter_relativ_und_zugeordnet`: Ein Wort bei 14,5 landet in Segment 14 bis 30 mit `start_rel 0.5`.
  - `test_id_format`: `yt-8PO0IrU_hHI-14000`, und `re.fullmatch(r"[A-Za-z0-9_-]+", id)` trifft.
  - `test_schnitte_parst_showinfo`: Fake-stderr mit zwei `pts_time:`-Zeilen ergibt zwei Floats.
- [ ] **Step 2: FAIL. Step 3: umsetzen.** Whisper-Modell aus `WHISPER_MODELL`, Standard `small` für das Zerlegen. Die Videodatei liegt in `ordner` und wird im `finally` gelöscht.
- [ ] **Step 4: PASS.**
- [ ] **Step 5: Lokaler Lauf.** `zerlegen("8PO0IrU_hHI", ...)` soll 25 bis 45 Segmente liefern, mehr als 20 davon mit Heat ungleich `None`. Die Zahlen gehören in den Bericht.
- [ ] **Step 6: Commit.**

### Task 4: Kandidaten und Auswahl aus einem Index-Eintrag

**Files:**
- Modify: `clips/bestof.py` (Teil 2), `clips/sprachmodell.py` (Titel)
- Test: `tests/test_bestof.py`, `tests/test_sprachmodell.py`

**Interfaces:**
- Consumes: `moment.bewerten(clips, modelle, schluessel, name=...) -> dict[str, Bewertung] | None` mit Clip-Dicts `{id, titel, dauer, woerter (Wort-Liste), spitzen: []}`, `fenster.grundfenster`, `fenster.einpassen`, `fenster.Grenzen`, `erkennung.finden`, `layout.einordnen`, `youtube.abschnitt_laden`, `speicher.hochladen`.
- Produces:
  - `verwendete_texte(index: dict) -> list[list[str]]`
  - `doppelt(segment: dict, verwendet: list[list[str]], belegt: set[str]) -> bool` nach der 6-Wörter-Regel und über die ID.
  - `kandidaten(eintrag: dict, video_id: str, bewertungen: dict[str, Bewertung] | None, analysen: dict[str, dict]) -> list[dict]`. Jeder Kandidat hat alle Felder aus `vorschlag.GESPEICHERT` plus `quelle="youtube"`, `video=video_id`, `offset=segment.start`, `heat`. Weitere Festlegungen:
    - `titel = f"{eintrag['titel']} ab {mm:ss}"`
    - `views = round((heat or 0) * 1000)`
    - `dauer = ende - start`
    - `punkte` aus der Bewertung oder 0
    - `layout` aus `analysen[id]["layout"]`
    - `thumbnail_url` aus `analysen[id]["thumbnail_url"]`
    - Grenzen aus `grundfenster`, Rückfall siehe Global Constraints.
  - `auswaehlen_bestof(kandidaten: list[dict]) -> tuple[list[dict], list[dict]] | None`. Rang ist `(-(heat or 0), -punkte)`. Gesucht wird unter den ersten 12, die erste Fünferkombination nach Summe des Rangs, die in `einpassen` passt. Die Plätze sind aufsteigend sortiert (Index 0 ist Platz 5), dazu bis zu 3 Ersatz.
  - `sprachmodell.bestof_titel(videotitel: str, name: str, modelle: list[str], schluessel: str | None) -> str | None`. Erwartet wird ein Titel der Form `Top 5 {name} ...`, höchstens 60 Zeichen, sonst `None`.

- [ ] **Step 1: Tests schreiben.**
  - `test_doppelt_sechs_woerter`: 6 gleiche Wörter am Stück ergeben `True`, 5 ergeben `False`.
  - `test_doppelt_id`
  - `test_rang_nach_heat_dann_punkte`
  - `test_ohne_heatmap_nach_punkten` (Review Focus 1)
  - `test_ohne_bewertung_rueckfallgrenzen`: Segment von 40 s ergibt `kontext_start 0`, `reaktion_ende 25` (Review Focus 2).
  - `test_schwelle_gilt_nicht`: Kandidaten mit Punkten 2 werden genommen.
  - `test_plaetze_aufsteigend_platz1_hoechster_heat`
  - `test_zu_wenig_kandidaten_none`
  - `test_bestof_titel_ungueltig_none`: Antwort ohne "Top 5" ergibt `None`.
- [ ] **Step 2: FAIL. Step 3: umsetzen.** Pro Kandidat für die Analyse: `abschnitt_laden` des Segments, dann `erkennung.finden` und `layout.einordnen`, ein Standbild aus der Mitte als JPEG, `speicher.hochladen`, Datei löschen. Die Analyse liegt als Funktion `analysieren(segment, video_id, ordner, repo) -> dict | None` in `bestof.py`. Bei `YoutubeFehler` gibt sie `None` zurück, und das Segment entfällt.
- [ ] **Step 4: PASS mit voller Suite. Step 5: Commit.**

### Task 5: Best-of-Plätze rendern

**Files:**
- Modify: `clips/vorschlag.py` (`GESPEICHERT` um `quelle`, `video`, `offset`, `heat` erweitern), `clips/ranking.py` (`teile_bauen`, Statuswechsel)
- Test: `tests/test_ranking.py`

**Interfaces:**
- Consumes: `youtube.abschnitt_laden`, `youtube.YoutubeFehler`
- Produces:
  - `teile_bauen` lädt bei `k.get("quelle") == "youtube"` den Abschnitt `[offset, offset + dauer]`. Die Zeiten im Kandidaten sind schon relativ zum Segment, deshalb bleibt die Grenzlogik unverändert.
  - `YoutubeFehler` wird als `bauen_modul.DownloadFehler` weitergereicht. Damit greift die vorhandene Fehlerbehandlung.
  - In `ranking.lauf` wird beim Status `fertig` jedes Segment mit `id` aus den Plätzen in `z.bestof[...]` auf `verwendet=True` gesetzt und das Video auf `verwendet`.
  - Ohne `quelle` gilt Twitch wie bisher.

- [ ] **Step 1: Tests schreiben.**
  - `test_youtube_platz_laedt_abschnitt`: Ein Fake-Laden wird mit `(video, 120.0, 138.5)` aufgerufen.
  - `test_twitch_unveraendert`
  - `test_youtube_fehler_wird_downloadfehler` (Review Focus 4): Status `fehler`, Hinweis gesendet, keine Datei im Ordner.
  - `test_fertig_markiert_segmente_verwendet`
- [ ] **Step 2: FAIL. Step 3: umsetzen. Step 4: PASS mit voller Suite. Step 5: Commit.**

### Task 6: Lauf, Einstellungen, Workflow, Worker

**Files:**
- Modify: `clips/config.py` (`Streamer.bestof_quellen: list[str] = []`, `Config.ranking_quelle: str = "bestof"`, Validierung), `streamers.yml` (Trymacs: `bestof_quellen: ["https://www.youtube.com/@LostMoments/videos"]`, `ranking_quelle: bestof`), `clips/vorschlag.py` (`lauf` verzweigt), `.github/workflows/ranking_vorschlag.yml` (node ist auf ubuntu-latest vorhanden, Zeitlimit prüfen und je nach Messung anheben), `worker/src/index.js` (Beschriftung)
- Test: `tests/test_config.py`, `tests/test_vorschlag.py`, `worker/test/worker.test.mjs`

**Interfaces:**
- Consumes: alle Funktionen aus den Tasks 1 bis 5
- Produces:
  - `vorschlag.quelle_heute(cfg: Config, z: Zustand, login: str) -> str` liefert `"bestof"` oder `"twitch"`. Bei `beide` gilt das Gegenteil der Quelle des letzten Rankings dieses Streamers (Feld `quelle` im Ranking-Eintrag, fehlt es, gilt `twitch`).
  - Der Ranking-Eintrag bekommt `quelle` und bei Best-of `video`.
  - Best-of-Zweig in `fuer_streamer`:
    1. Ein `offen`-Video aus `z.bestof` dieses Logins nehmen, sonst das meistgesehene noch nicht indizierte aus `kanal_videos` aller Quellen.
    2. `zerlegen`.
    3. Analysen der besten 10 Segmente ohne Doppelte, dann `bewerten`, `kandidaten`, `auswaehlen_bestof` und `bestof_titel`.
    4. Scheitert das, wird das Video `ungeeignet` und das nächste kommt dran, höchstens 3 Videos je Lauf.
    5. Bei Erfolg wird das Video `vorgeschlagen`, und `melden` läuft wie bisher.
  - Der Worker zeigt für IDs mit `yt-` "Wiederholungen" statt "Views".

- [ ] **Step 1: Tests schreiben.**
  - `test_quelle_heute_beide_wechselt`
  - `test_config_ranking_quelle_ungueltig_fehler`
  - `test_bestof_lauf_schreibt_ranking` mit Fakes für youtube, bewerten und analysieren: Das Ranking hat 5 Plätze, `quelle` ist `bestof`, das Video ist `vorgeschlagen`.
  - `test_bestof_ungeeignet_naechstes_video` (Review Focus 3)
  - `test_bestof_alles_verbraucht_hinweis` (Review Focus 5): Es kommt ein Hinweis, kein Ranking, und der andere Streamer läuft.
  - Worker: `yt-`-Kandidat zeigt "Wiederholungen".
- [ ] **Step 2: FAIL. Step 3: umsetzen. Step 4: PASS mit voller Suite und Worker-Tests. Step 5: Commit.**

### Task 7: Probewerkzeug und Kontaktbogen (Abnahme)

**Files:**
- Create: `tools/bestof_probe.py`, `tools/kontaktbogen.py`
- Test: `tests/test_kontaktbogen.py`

**Interfaces:**
- Consumes: `bestof.zerlegen`, `bestof.analysieren`, `bestof.kandidaten`, `bestof.auswaehlen_bestof`, `ranking.teile_bauen`, `ranking_render.rendern_ranking`
- Produces:
  - `tools/bestof_probe.py <video_id> --name Trymacs --ziel <ordner>` baut lokal ohne Zustand, ohne ntfy und ohne Upload ein Ranking-MP4. Standbilder gehen ins lokale Verzeichnis statt als Release-Asset. Ausgegeben werden Titel, Plätze (Kurztitel, Segmentzeit, Heat, Punkte), Laufzeit und Dauer.
  - `kontaktbogen.bauen(video: Path, ziel: Path, alle_s: float = 2.0) -> Path` legt ein Raster aus Standbildern alle 2 s mit Zeitstempel als PNG an.

- [ ] **Step 1: Test schreiben.** `test_kontaktbogen_raster`: Ein 10-s-Testvideo (ffmpeg `testsrc`) ergibt eine PNG-Datei mit 5 Kacheln. Geprüft werden die Bildmaße.
- [ ] **Step 2: FAIL. Step 3: umsetzen. Step 4: PASS. Step 5: Commit.**
- [ ] **Step 6: Probelauf** mit `8PO0IrU_hHI` und einem Themenvideo (`qbT1bMWnYWE`, Rocket League Fails).
  - Der Controller sichtet jeden Kontaktbogen selbst, bevor Gunnar das Video bekommt.
  - Geprüft wird: ein Moment je Platz, kein Sprung in einen anderen Clip, Pointe drin, kein fremdes Logo.
  - Laufzeiten und Befunde kommen in den Ledger.

---

## Änderung nach dem Gate (15.12., gilt vor dem Text der Tasks 4 bis 7)

Task 1 hat gezeigt: YouTube sperrt Actions. Gunnar hat entschieden, dass der Vorschlag auf seinem PC läuft und das Rendern in Actions bleibt (Spec, Abschnitt "Entschieden am 15.12."). Für die folgenden Tasks gilt deshalb:

- **Task 4:** `analysieren(segment, video_id, ordner, repo)` lädt den Abschnitt und lädt ihn **zusätzlich als Release-Asset** `bestof-<id>.mp4` per `speicher.hochladen` hoch. Das Standbild bleibt wie geplant. Das Ergebnis bekommt den Schlüssel `asset_url`. Jeder Kandidat trägt `asset_url`, und `GESPEICHERT` wird um `asset_url` erweitert. Weil `analysieren` für Ersatzplätze genauso läuft, haben alle bis zu 8 Kandidaten ein Asset. Der Test `test_kandidat_hat_asset_url` kommt dazu.
- **Task 5:** `teile_bauen` lädt Best-of-Plätze **aus `asset_url`** per HTTP (requests, Stream in eine Datei, Zeitlimit 60 s) statt per `youtube.abschnitt_laden`. Ein Fehler wird zu `bauen_modul.DownloadFehler`. Die Tests nutzen eine Fake-Ladefunktion. `test_youtube_platz_laedt_abschnitt` heißt dann `test_bestof_platz_laedt_asset` und prüft, dass `asset_url` geladen wird. Actions braucht für das Rendern kein YouTube.
- **Task 6:** Der Best-of-Zweig läuft nicht in `vorschlag.lauf` und nicht in Actions, sondern in einem eigenen Einstieg `clips/bestof_lauf.py` (`main()`), lokal auf dem PC:
  1. Zustand-Branch in einen lokalen Ordner holen. `git worktree` oder Klon unter `%LOCALAPPDATA%\streamer-clips\zustand`, Pfad per `ZUSTAND_DIR`.
  2. Best-of-Logik wie im Task-6-Text beschrieben.
  3. `tools/zustand_push.sh` aufrufen. Lokal mit Git-Bash, `bash` muss vorhanden sein, prüfen.
  4. ntfy-Meldung mit `ranking_url`.
  
  Die Umgebung kommt aus der `.env` des Projekts (vorhandene Lesefunktion verwenden, sonst `python-dotenv` nicht neu einführen, sondern einfache Zeilen `NAME=wert`).

  `tools/bestof_aufgabe.ps1 an|aus` legt die geplante Windows-Aufgabe "streamer-clips Best-of" täglich um 14:00 an beziehungsweise entfernt sie. Sie ruft die Python-Umgebung des Hauptordners (`C:\Users\gunna\projects\streamer-clips\.venv`) mit `-m clips.bestof_lauf` im Projektordner auf. Logs gehen nach `%LOCALAPPDATA%\streamer-clips\logs\bestof-<datum>.log`. Die Aufgabe startet nur, wenn ein Benutzer angemeldet ist, und holt einen verpassten Start nach (StartWhenAvailable).

  `vorschlag.lauf` in Actions überspringt Streamer, für die `quelle_heute` den Wert `bestof` liefert. `quelle_heute` bleibt wie geplant. Der lokale Lauf macht nur dann etwas, wenn `quelle_heute == "bestof"` ist.

  Die Tests für den Lauf (`test_bestof_lauf_schreibt_ranking`, `test_bestof_ungeeignet_naechstes_video`, `test_bestof_alles_verbraucht_hinweis`) richten sich gegen eine Funktion `bestof_lauf.lauf(cfg, z, now, youtube_modul, analysieren, bewerten, melden, hinweis)` mit Fakes. Dazu kommt `test_actions_lauf_ueberspringt_bestof` in `tests/test_vorschlag.py`.

  Der Push-Auslöser im `youtube_probe.yml` aus Task 1 wird entfernt, die Probe bleibt per `workflow_dispatch`.
- **Task 7:** Die Probe läuft wie geplant lokal. Danach legt Claude die geplante Aufgabe an (`tools/bestof_aufgabe.ps1 an`) und startet sie einmal von Hand (`Start-ScheduledTask`). Erwartet werden ein echter Vorschlag auf der Worker-Seite und ein Render-Lauf in Actions aus den Assets. Gunnar beurteilt das Video erst, nachdem Claude den Kontaktbogen selbst gesichtet hat.
