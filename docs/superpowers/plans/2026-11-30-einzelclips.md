# Streamer-Clips Teil 1: Einzelclips Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Frische und alte Twitch-Clips automatisch finden, als 9:16-Clip nach der Vorlage bauen, per ntfy melden und nach Freigabe am Handy als Entwurf ins TikTok-Postfach laden.

**Architecture:** Python-Paket `clips/` mit kleinen, einzeln testbaren Modulen; vier GitHub-Actions-Workflows (Suche alle 15 Min, Archiv täglich, Upload auf Abruf, Abend täglich) im öffentlichen Repo `gunnarmech/streamer-clips`. Zustand als JSON auf dem Branch `zustand`, fertige Clips als Assets einer Release `clips`. Ein Cloudflare Worker nimmt die Freigabe-Tipps an und startet den Upload-Workflow.

**Tech Stack:** Python 3.12, requests, PyYAML, faster-whisper, cryptography (Fernet), yt-dlp, ffmpeg; pytest, responses. Worker: JavaScript (Cloudflare Workers), Tests mit `node --test`.

**Spec:** `docs/superpowers/specs/2026-11-30-streamer-clips-design.md`. Rankings (Ziel 8, 9, Kategorien, Kurztitel-Seite) sind NICHT Teil dieses Plans, sondern von Teil 2.

## Global Constraints

- Kein Geheimnis in Repo, Logs oder ntfy-Nachrichten. Geheimnisse nur aus Umgebungsvariablen (Actions-Secrets). Nie `print` oder Log eines Tokens.
- Nichts wird ohne Freigabe zu TikTok hochgeladen. Upload nur im Workflow `upload.yml`, nur über Inbox (Entwurf), nie Direct Post.
- Keine laufenden Kosten: nur Actions (öffentliches Repo), ntfy.sh, Cloudflare-Gratiskontingent.
- Ausgabeformat 1080x1920, H.264, AAC, `+faststart`, unter 64 MB.
- TikTok-Limit: höchstens 5 Uploads in rollierenden 24 Stunden (`tiktok_limit_24h: 5`).
- Höchstens 10 Meldungen je Streamer und Tag (`max_meldungen_pro_tag: 10`), Archiv 3 je Streamer und Tag (`archiv_pro_tag: 3`).
- Tagesgrenzen und Uhrzeiten in `Europe/Berlin`.
- Texte an Gunnar auf Deutsch, ohne Gedankenstriche (weder lang noch kurz als Einschub).
- Derselbe Twitch-Clip wird nie zweimal gemeldet oder hochgeladen.

## Review Focus

- Twitch liefert `vod_offset: null` (VOD noch nicht verarbeitet oder gelöscht): Clip wird als eigener Moment behandelt, kein Absturz. Test in Task 3.
- yt-dlp scheitert (Clip gelöscht, Twitch drosselt): genau eine Hinweis-Meldung, Clip bekommt Status `fehler` und wird nie wieder versucht. Test in Task 7.
- Gunnar tippt "Freigeben" zweimal oder auf eine alte Nachricht: nur ein Upload, zweiter Lauf meldet "schon im Postfach". Test in Task 8.
- TikTok-Limit erreicht: kein Upload, Meldung "Limit erreicht, ab HH:MM wieder frei", Clip bleibt freigebbar. Test in Task 8.
- Clip ohne Sprache (nur Spielgeräusche) oder Whisper liefert nichts: Clip wird ohne Untertitel gebaut. Test in Task 4 und 5.

---

### Task 1: Gerüst, Konfiguration, Datenmodell

**Files:**
- Create: `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` (nur `[tool.pytest.ini_options] testpaths=["tests"]`), `streamers.yml`, `clips/__init__.py`, `clips/modell.py`, `clips/config.py`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `clips.modell.Clip` (dataclass, frozen): `id: str, url: str, broadcaster_login: str, title: str, view_count: int, created_at: datetime (UTC, aware), duration: float, video_id: str | None, vod_offset: int | None, thumbnail_url: str`
  - `clips.config.Streamer` (dataclass): `login: str, name: str, min_views_per_minute: float, min_views: int, max_meldungen_pro_tag: int = 10`
  - `clips.config.Config` (dataclass): `streamers: list[Streamer], archiv_pro_tag: int = 3, tiktok_limit_24h: int = 5, live_nachlauf_min: int = 120, fenster_stunden: int = 6`
  - `clips.config.load_config(pfad: str | Path) -> Config`

- [ ] **Step 1:** `requirements.txt`: `requests`, `PyYAML`, `faster-whisper`, `cryptography`, `yt-dlp`. `requirements-dev.txt`: `-r requirements.txt`, `pytest`, `responses`.
- [ ] **Step 2:** `streamers.yml` mit Startwerten:

```yaml
archiv_pro_tag: 3
tiktok_limit_24h: 5
streamers:
  - login: trymacs
    name: Trymacs
    min_views_per_minute: 30
    min_views: 1500
```

- [ ] **Step 3: Failing test** `tests/test_config.py`:
  - `test_laedt_startwerte`: `load_config("streamers.yml")` liefert einen Streamer `trymacs`, `name == "Trymacs"`, `max_meldungen_pro_tag == 10`, `cfg.tiktok_limit_24h == 5`, `cfg.fenster_stunden == 6`.
  - `test_fehlendes_pflichtfeld`: YAML ohne `min_views` in `tmp_path` wirft `ValueError` mit `"min_views"` in der Meldung.
- [ ] **Step 4:** `pytest tests/test_config.py -v` → FAIL (Modul fehlt).
- [ ] **Step 5:** `clips/modell.py` und `clips/config.py` implementieren.
- [ ] **Step 6:** `pytest -v` → PASS.
- [ ] **Step 7:** Commit `feat: Konfiguration und Datenmodell`.

---

### Task 2: Twitch-Client

**Files:**
- Create: `clips/twitch.py`
- Test: `tests/test_twitch.py`

**Interfaces:**
- Consumes: `Clip`
- Produces: `class Twitch(client_id: str, client_secret: str, session: requests.Session | None = None)` mit
  - `user_id(login: str) -> str` (Helix `GET /users?login=`)
  - `is_live(login: str) -> bool` (Helix `GET /streams?user_login=`, live wenn `data` nicht leer)
  - `clips(broadcaster_id: str, login: str, start: datetime, ende: datetime, limit: int = 100) -> list[Clip]` (Helix `GET /clips`, `first=100`, folgt `pagination.cursor` bis `limit`)

App-Token per `POST https://id.twitch.tv/oauth2/token` mit `grant_type=client_credentials`, einmal je Instanz geholt; bei HTTP 401 einmal neu holen und Anfrage wiederholen. Header `Client-Id` und `Authorization: Bearer`. Zeitstempel als RFC3339 `...Z`.

- [ ] **Step 1: Failing tests** mit `responses`:
  - `test_clips_mappt_felder`: Antwort mit einem Clip (`vod_offset: null`, `video_id: ""`) → `Clip.vod_offset is None`, `Clip.video_id is None`, `created_at.tzinfo` gesetzt, `broadcaster_login == "trymacs"`.
  - `test_clips_folgt_cursor`: zwei Seiten zu je 100, `limit=150` → genau 150 Clips, zweite Anfrage enthält `after=<cursor>`.
  - `test_is_live`: `data: []` → False; ein Eintrag → True.
  - `test_token_wird_bei_401_erneuert`: erster `/streams`-Aufruf 401, zweiter 200 → Ergebnis korrekt, Token-Endpunkt zweimal aufgerufen.
- [ ] **Step 2:** `pytest tests/test_twitch.py -v` → FAIL.
- [ ] **Step 3:** Implementieren.
- [ ] **Step 4:** `pytest -v` → PASS.
- [ ] **Step 5:** Commit `feat: Twitch-Client`.

---

### Task 3: Zustand und Auswahl

**Files:**
- Create: `clips/zustand.py`, `clips/auswahl.py`
- Test: `tests/test_zustand.py`, `tests/test_auswahl.py`

**Interfaces:**
- Consumes: `Clip`, `Streamer`, `Config`
- Produces:
  - `clips.zustand.Zustand` (dataclass): `clips: dict[str, dict]` (Clip-ID → `{"status": "gemeldet"|"fehler"|"hochgeladen", "art": "frisch"|"archiv", "login", "titel", "views", "erstellt", "gemeldet_am", "heiss": bool, "moment": str, "asset_url": str | None}`), `live_zuletzt: dict[str, str]` (login → ISO), `meldungen: dict[str, int]` (Schlüssel `"login|YYYY-MM-DD"`), `archiv_bis: dict[str, str]` (login → ISO; obere Grenze des nächsten Archivfensters), `uploads: list[str]` (ISO-Zeitpunkte)
  - `clips.zustand.laden(ordner: Path) -> Zustand` (liest `clips.json` und `uploads.json`; fehlende Dateien → leer)
  - `clips.zustand.speichern(z: Zustand, ordner: Path) -> None` (schreibt beide Dateien, UTF-8, `ensure_ascii=False`, sortierte Schlüssel)
  - `clips.zustand.tag(now: datetime) -> str` (Datum in Europe/Berlin, `YYYY-MM-DD`)
  - `clips.auswahl.views_pro_minute(clip: Clip, now: datetime) -> float` = `view_count / max(Minuten seit created_at, 5)`
  - `clips.auswahl.moment_schluessel(clip: Clip) -> str` = `f"{video_id}@{vod_offset // 30}"` wenn beide gesetzt, sonst `f"clip:{id}"`
  - `clips.auswahl.Treffer` (dataclass): `clip: Clip, clips_im_moment: int, heiss: bool`
  - `clips.auswahl.frische_auswahl(clips: list[Clip], s: Streamer, z: Zustand, now: datetime) -> list[Treffer]`
  - `clips.auswahl.archiv_auswahl(clips: list[Clip], z: Zustand, anzahl: int) -> list[Clip]`

Regeln `frische_auswahl`: Clips nach `moment_schluessel` gruppieren, je Gruppe der Clip mit den meisten Views vertritt den Moment. Überspringen, wenn eine Clip-ID der Gruppe oder der Moment-Schlüssel schon im Zustand steht. Treffer, wenn `views_pro_minute >= s.min_views_per_minute` oder `view_count >= s.min_views`. `heiss = clips_im_moment >= 3 or views_pro_minute >= 3 * s.min_views_per_minute`. Sortiert nach `views_pro_minute` absteigend, gekürzt auf das Restkontingent `s.max_meldungen_pro_tag - z.meldungen["login|tag"]`.
Regeln `archiv_auswahl`: ungesehene Clips (ID und Moment) nach `view_count` absteigend, höchstens `anzahl`.

- [ ] **Step 1: Failing tests** `tests/test_zustand.py`:
  - `test_rundreise`: Zustand mit Umlaut im Titel speichern und laden → gleich; Datei enthält `ü` unescaped.
  - `test_leerer_ordner`: `laden(tmp_path)` → leerer Zustand.
  - `test_tag_berlin`: `datetime(2026,11,30,23,30,tzinfo=UTC)` → `"2026-12-01"`.
- [ ] **Step 2: Failing tests** `tests/test_auswahl.py` (Fabrikfunktion `clip(**overrides)` im Test):
  - `test_vpm_mindestens_5_minuten`: Clip 1 Minute alt, 100 Views → 20.0.
  - `test_null_offset_eigener_moment`: zwei Clips mit `vod_offset=None` → zwei Treffer, kein Fehler.
  - `test_gleicher_moment_ein_treffer`: drei Clips, gleiche `video_id`, Offsets 100, 110, 115 → ein Treffer, Vertreter mit den meisten Views, `clips_im_moment == 3`, `heiss is True`.
  - `test_schwelle`: Clip mit 10 vpm und 500 Views bei Schwellen 30/1500 → kein Treffer.
  - `test_bekannt_wird_uebersprungen`: Clip-ID im Zustand → kein Treffer; anderer Clip mit gleichem Moment-Schlüssel im Zustand → kein Treffer.
  - `test_tageskontingent`: `meldungen["trymacs|2026-11-30"] = 9`, drei Treffer möglich → genau einer.
  - `test_archiv_top_views_ungesehen`: fünf Clips, einer gesehen, `anzahl=3` → die drei meistgesehenen ungesehenen.
- [ ] **Step 3:** `pytest tests/test_zustand.py tests/test_auswahl.py -v` → FAIL.
- [ ] **Step 4:** Implementieren.
- [ ] **Step 5:** `pytest -v` → PASS.
- [ ] **Step 6:** Commit `feat: Zustand und Clip-Auswahl`.

---

### Task 4: Untertitel

**Files:**
- Create: `clips/untertitel.py`
- Test: `tests/test_untertitel.py`

**Interfaces:**
- Produces:
  - `clips.untertitel.Wort` (dataclass): `text: str, start: float, ende: float`
  - `clips.untertitel.transkribieren(pfad: Path) -> list[Wort]`: faster-whisper Modell `small`, `device="cpu"`, `compute_type="int8"`, `language="de"`, `word_timestamps=True`, `vad_filter=True`. Modell einmal je Prozess laden (Modulvariable).
  - `clips.untertitel.ass_text(woerter: list[Wort], max_woerter: int = 3, y_mitte: int = 1500) -> str | None`: `None` bei leerer Liste. ASS mit `PlayResX: 1080`, `PlayResY: 1920`, ein Stil `Clip`: Schrift `Montserrat ExtraBold`, Größe 80, weiß, Kontur 6 schwarz, Ausrichtung 5 (Mitte) mit `\pos(540,y_mitte)`. Wörter in Gruppen zu höchstens `max_woerter`, eine Gruppe endet auch vor einer Pause > 0,6 s. Zeitformat `H:MM:SS.cc`. Text in Großbuchstaben. ASS-Sonderzeichen `{`, `}` und `\` aus dem Text entfernen.

- [ ] **Step 1: Failing tests**:
  - `test_leer_ergibt_none`: `ass_text([]) is None`.
  - `test_gruppen_zu_drei`: fünf Wörter ohne Pausen → zwei `Dialogue`-Zeilen, erste `0:00:00.00` bis Ende des dritten Worts, Text `"ICH SCHWÖRE WALLAH"`.
  - `test_pause_trennt`: Wörter bei 0,0/0,3 und 1,5 s → zwei Gruppen.
  - `test_sonderzeichen`: Wort `"{test}\\"` → Text `"TEST"`.
  - `test_kopf`: enthält `PlayResX: 1080` und `Montserrat ExtraBold`.
  - `transkribieren` wird nicht im Unit-Test geprüft (Modell-Download); es wird in Task 7 im Workflow benutzt.
- [ ] **Step 2:** → FAIL. **Step 3:** Implementieren. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat: Untertitel als ASS`.

---

### Task 5: Schnitt nach Vorlage

**Files:**
- Create: `clips/schnitt.py`, `assets/fonts/Montserrat-ExtraBold.ttf` (von `https://github.com/JulietaUla/Montserrat/raw/master/fonts/ttf/Montserrat-ExtraBold.ttf`, OFL), `assets/fonts/OFL.txt`
- Test: `tests/test_schnitt.py`

**Interfaces:**
- Produces:
  - `clips.schnitt.titel_zeilen(text: str, max_zeichen: int = 22) -> list[str]`: an Wortgrenzen umbrechen, höchstens 2 Zeilen, Rest mit `…` abschneiden.
  - `clips.schnitt.filtergraph(zeilen: list[str], ass_pfad: Path | None, fonts_dir: Path) -> str`
  - `clips.schnitt.rendern(quelle: Path, ziel: Path, titel: str, ass_pfad: Path | None, ffmpeg: str = "ffmpeg") -> None`

Vorlage (Spec "Formate und Vorlage"): `[0:v]split[a][b]`; `[a]` auf Höhe 1920 skalieren, mittig auf 1080 croppen, `boxblur=40:3`, `eq=brightness=-0.08`; `[b]` auf Breite 1080 skalieren; overlay mittig bei y=`(1920-h)/2`. Titelzeilen per `drawtext` mit `fontfile` Montserrat ExtraBold, Größe 78, weiß, `borderw=6`, schwarz, zentriert, erste Zeile y=150, zweite y=245. Untertitel per `subtitles=<ass>:fontsdir=<fonts_dir>`, nur wenn `ass_pfad`. Ausgabe `-c:v libx264 -preset veryfast -crf 21 -c:a aac -b:a 160k -movflags +faststart -r 30`. Pfade im Filter für ffmpeg escapen (`:` und `'`). Text für `drawtext` per `textfile=` übergeben, nicht inline (Umlaute, Emojis, Doppelpunkte).

- [ ] **Step 1: Failing tests**:
  - `test_titel_umbruch`: `"Trymacs rastet komplett aus wegen Eli"` → `["Trymacs rastet", "komplett aus wegen Eli"]`; sehr langer Text → zweite Zeile endet auf `…`.
  - `test_filter_ohne_untertitel`: `filtergraph(["A"], None, p)` enthält `boxblur` und kein `subtitles`.
  - `test_rendern_echt` (übersprungen, wenn `shutil.which("ffmpeg")` fehlt): Quelle per `ffmpeg -f lavfi -i testsrc=size=1920x1080:rate=30 -f lavfi -i sine -t 3` erzeugen, rendern mit ASS aus Task 4 → Ausgabe existiert, `ffprobe` meldet 1080x1920 und einen Audiostream.
  - `test_rendern_ohne_ton` (übersprungen ohne ffmpeg): Quelle ohne Audiospur → Rendern gelingt (Audio optional mappen mit `-map 0:a?`).
- [ ] **Step 2:** → FAIL. **Step 3:** Implementieren. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat: Schnitt nach Vorlage`. (Sichtprüfung am echten Clip macht der Controller in Task 11.)

---

### Task 6: Signatur, ntfy, Speicher

**Files:**
- Create: `clips/signatur.py`, `clips/ntfy.py`, `clips/speicher.py`
- Test: `tests/test_signatur.py`, `tests/test_ntfy.py`, `tests/test_speicher.py`

**Interfaces:**
- Produces:
  - `clips.signatur.signieren(zweck: str, wert: str, geheimnis: str) -> str` = erste 32 Hex-Zeichen von HMAC-SHA256(`geheimnis`, `f"{zweck}:{wert}"`)
  - `clips.signatur.freigabe_url(basis: str, clip_id: str, geheimnis: str) -> str` = `f"{basis}/freigabe?clip={clip_id}&sig={sig}"`
  - `clips.signatur.heute_url(basis: str, datum: str, geheimnis: str) -> str` = `f"{basis}/heute?d={datum}&sig={sig}"`
  - `clips.ntfy.senden(kanal: str, titel: str, text: str, *, klick: str | None = None, anhang: str | None = None, knopf: tuple[str, str] | None = None, session=None) -> None`: `POST https://ntfy.sh` mit JSON `{"topic","title","message","click","attach","actions":[{"action":"http","label","url","method":"POST","clear":true}]}`; leere Felder weglassen; HTTP-Fehler werfen `RuntimeError` ohne Kanalnamen im Text.
  - `clips.speicher.hochladen(pfad: Path, repo: str, tag: str = "clips") -> str` (via `gh release upload <tag> <pfad> --clobber --repo <repo>`, legt Release an, falls fehlt; gibt `https://github.com/<repo>/releases/download/<tag>/<name>` zurück)
  - `clips.speicher.aufraeumen(repo: str, tage: int = 4, tag: str = "clips", jetzt: datetime | None = None) -> list[str]` (löscht Assets älter als `tage`, gibt gelöschte Namen zurück)

- [ ] **Step 1: Failing tests**:
  - `test_signatur_vektoren`: `signieren("freigabe", "AwkwardHelplessSalamanderSwiftRage", "geheim") == "8ba0e98d770ca14436ffdaa5a1321077"`; `signieren("heute", "2026-11-30", "geheim") == "f10f12f1aae27fed6ed9bf97f850b935"`. (Dieselben Vektoren prüft Task 9 im Worker.)
  - `test_ntfy_json`: mit `responses` → Body ist JSON, `actions[0].method == "POST"`, Umlaut und Emoji im `title` unverändert; ohne `knopf` kein `actions`-Feld.
  - `test_ntfy_fehler_ohne_kanal`: 500 → `RuntimeError`, Meldung enthält den Kanalnamen nicht.
  - `test_aufraeumen` mit gepatchtem `subprocess.run` (gh liefert JSON-Liste mit `name`, `created_at`) → nur das alte Asset wird gelöscht.
- [ ] **Step 2:** → FAIL. **Step 3:** Implementieren (`gh api` für Asset-Liste und Löschen). **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat: Signatur, ntfy und Clip-Speicher`.

---

### Task 7: Suche und Archiv mit Workflows

**Files:**
- Create: `clips/bauen.py`, `clips/suche.py`, `clips/archiv.py`, `tools/zustand_push.sh`, `.github/workflows/suche.yml`, `.github/workflows/archiv.yml`
- Test: `tests/test_suche.py`, `tests/test_archiv.py`

**Interfaces:**
- Consumes: Tasks 1 bis 6.
- Produces:
  - `clips.bauen.laden(clip: Clip, ordner: Path) -> Path` (yt-dlp `https://clips.twitch.tv/<id>`, Format `best[ext=mp4]/best`; Fehler → `DownloadFehler`)
  - `clips.bauen.bauen(clip: Clip, ordner: Path) -> Path` (laden, transkribieren, ASS schreiben, rendern; gibt fertige MP4 zurück)
  - `clips.suche.lauf(cfg: Config, twitch, z: Zustand, now: datetime, bauen: Callable[[Clip], Path], hochladen: Callable[[Path], str], melden: Callable[[Treffer, str], None], hinweis: Callable[[str, str], None]) -> Zustand`
  - `clips.archiv.lauf(cfg, twitch, z, now, bauen, hochladen, melden_archiv: Callable[[Clip, str], None], hinweis) -> Zustand`
  - `python -m clips.suche` und `python -m clips.archiv` als Einstieg: lesen Env `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `NTFY_KANAL`, `FREIGABE_SECRET`, `WORKER_URL`, `GITHUB_REPOSITORY`, `ZUSTAND_DIR`; verdrahten echte Funktionen.

Regeln `suche.lauf`: je Streamer `is_live`; wenn live, `live_zuletzt[login] = now`. Arbeiten nur, wenn live oder `now - live_zuletzt <= live_nachlauf_min`. Clips im Fenster `now - fenster_stunden` bis `now`. Für jeden Treffer: bauen → hochladen → melden; Zustand-Eintrag mit `status="gemeldet"`, `art="frisch"`, `asset_url`, `heiss`, `moment`; `meldungen` hochzählen. `DownloadFehler` oder jeder andere Fehler beim Bauen: Eintrag `status="fehler"`, genau ein `hinweis`, weiter mit dem nächsten Clip.
Meldungstext frisch: Titel `"<Name>: <Clip-Titel>"`, Text `"<views> Views in <min> Min"` plus `" | HEISS, schnell sein"` wenn `heiss`; `anhang` = Asset-URL, `klick` = Asset-URL, Knopf `("Freigeben", freigabe_url)`.
Regeln `archiv.lauf`: je Streamer Fenster von 30 Tagen, beginnend bei `archiv_bis[login]` (Start: `now - 30 Tage`) rückwärts; Clips des Fensters holen (`limit=100`), `archiv_auswahl(..., cfg.archiv_pro_tag)`; reichen sie nicht, nächstes älteres Fenster, höchstens 6 Fenster je Lauf, nicht vor `2016-01-01`. `archiv_bis` auf das Ende des zuletzt vollständig verbrauchten Fensters setzen. Meldungstext archiv: Titel `"Vergessen: <Name>: <Clip-Titel>"`, Text `"<views> Views, vom <TT.MM.JJJJ>"`.

Workflows: `suche.yml` mit `schedule: cron "*/15 * * * *"` und `workflow_dispatch`; `archiv.yml` mit `cron "0 9 * * *"` und `workflow_dispatch`. Beide: `concurrency: group: zustand-${{ github.workflow }}`, `permissions: contents: write`, Python 3.12, `apt-get install -y ffmpeg`, Cache für pip und für `~/.cache/huggingface`, Checkout des Branches `zustand` nach `./zustand` (`actions/checkout` mit `ref: zustand`, `path: zustand`; der Branch wird in Task 11 angelegt), Lauf, dann `tools/zustand_push.sh zustand "<Nachricht>"`. Am Ende von `archiv.yml` zusätzlich `python -c "from clips.speicher import aufraeumen; ..."`.
`tools/zustand_push.sh <ordner> <nachricht>`: `git add -A`, Commit nur bei Änderungen, `git push`; bei Ablehnung bis zu 5 Mal `git pull --rebase` und erneut pushen. Bot-Identität `github-actions[bot]`.

- [ ] **Step 1: Failing tests** `tests/test_suche.py` mit Fake-Twitch (Klasse im Test) und Listen als Fake-Callables:
  - `test_nicht_live_kein_abruf`: Streamer offline, `live_zuletzt` leer → `clips` nie aufgerufen.
  - `test_nachlauf`: offline, `live_zuletzt` vor 60 Min → `clips` aufgerufen; vor 180 Min → nicht.
  - `test_treffer_wird_gemeldet`: ein Treffer → `bauen`, `hochladen`, `melden` je einmal; Zustand `status == "gemeldet"`, `meldungen["trymacs|<tag>"] == 1`.
  - `test_download_fehler_einmal_hinweis`: `bauen` wirft `DownloadFehler` → ein `hinweis`, Status `fehler`; zweiter `lauf` mit gleichem Zustand → kein weiterer `bauen`, kein `hinweis`.
  - `test_zweiter_lauf_meldet_nicht_doppelt`: zwei Läufe hintereinander mit denselben Clips → `melden` insgesamt einmal.
- [ ] **Step 2: Failing tests** `tests/test_archiv.py`:
  - `test_drei_pro_tag`: Fenster mit 10 Clips → 3 gemeldet, `art == "archiv"`.
  - `test_naechstes_fenster`: erstes Fenster liefert nur 1 ungesehenen Clip → zweites Fenster wird abgefragt, insgesamt 3 gemeldet, `archiv_bis` rückt zurück.
  - `test_untergrenze_2016`: `archiv_bis` = 2016-01-10 → kein Fenster vor 2016-01-01 abgefragt, kein Fehler.
- [ ] **Step 3:** → FAIL. **Step 4:** Implementieren. **Step 5:** `pytest -v` → PASS.
- [ ] **Step 6:** Workflows und Skript schreiben; `python -m clips.suche --help` darf ohne Env nicht abstürzen, sondern meldet fehlende Variablen beim Namen (ohne Werte).
- [ ] **Step 7:** Commit `feat: Suche und Archiv mit Workflows`.

---

### Task 8: TikTok-Upload

**Files:**
- Create: `clips/tiktok.py`, `clips/tokenablage.py`, `clips/upload.py`, `tools/tiktok_login.py`, `.github/workflows/upload.yml`
- Test: `tests/test_tiktok.py`, `tests/test_upload.py`

**Interfaces:**
- Produces:
  - `clips.tiktok.erneuern(client_key: str, client_secret: str, refresh_token: str, session=None) -> dict` (`POST https://open.tiktokapis.com/v2/oauth/token/`, form `grant_type=refresh_token`; fehlt `access_token` → `RuntimeError` ohne Tokenwerte im Text)
  - `clips.tiktok.inbox_upload(access_token: str, pfad: Path, session=None) -> str` (`POST /v2/post/publish/inbox/video/init/` mit `{"source_info":{"source":"FILE_UPLOAD","video_size":n,"chunk_size":n,"total_chunk_count":1}}`, dann `PUT upload_url` mit `Content-Type: video/mp4`, `Content-Range: bytes 0-{n-1}/{n}`; gibt `publish_id` zurück; `error.code != "ok"` → `RuntimeError` mit Code und Meldung)
  - `clips.tokenablage.schreiben(daten: dict, pfad: Path, schluessel: str) -> None`, `lesen(pfad: Path, schluessel: str) -> dict | None` (Fernet; Datei fehlt → `None`)
  - `clips.upload.lauf(clip_id: str, z: Zustand, now: datetime, cfg: Config, token_holen: Callable[[], str], laden: Callable[[str], Path], upload: Callable[[str, Path], str], hinweis: Callable[[str, str], None]) -> Zustand`
  - `python -m clips.upload <clip_id>`: Env `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REFRESH_START`, `ZUSTAND_KEY`, `NTFY_KANAL`, `ZUSTAND_DIR`.

Regeln `upload.lauf`: Clip unbekannt → Hinweis "Clip nicht gefunden". Status `hochgeladen` → Hinweis "Schon im Postfach", kein Upload. Uploads der letzten 24 h `>= cfg.tiktok_limit_24h` → Hinweis `"Limit erreicht, ab HH:MM wieder frei"` (ältester Upload + 24 h, Berliner Zeit), kein Upload, Status unverändert. Sonst Asset laden, hochladen, `status="hochgeladen"`, `uploads.append(now)`, Hinweis `"Im TikTok-Postfach: <Titel>"`. Upload-Fehler → Hinweis mit Fehlertext, Status unverändert.
Token: `token_holen` liest `zustand/token.enc` (Fernet mit `ZUSTAND_KEY`); fehlt die Datei, `TIKTOK_REFRESH_START` nutzen. Immer erneuern und das neue Paar sofort zurückschreiben, bevor hochgeladen wird.
`tools/tiktok_login.py`: lokaler Einmal-Login wie `C:\Users\gunna\projects\tiktok-slides\tools\tiktok.mjs` (Desktop-Flow, Port 8723, Redirect `http://localhost:8723/callback/`, PKCE mit Hex-SHA256 des Verifiers, Scopes `user.info.basic,video.upload`). Liest Client-Key und Secret aus `.env` im Projekt (in `.gitignore`). Den erhaltenen Refresh-Token NIE ausgeben, sondern per `subprocess.run(["gh","secret","set","TIKTOK_REFRESH_START","--repo",REPO], input=token)` setzen und nur "gesetzt" melden.
`upload.yml`: `workflow_dispatch` mit Input `clip_id` (Pflicht, Muster prüfen: nur `[A-Za-z0-9_-]`, sonst Abbruch), `concurrency: group: upload` (nicht abbrechen), Checkout `zustand`, Lauf, Push mit `tools/zustand_push.sh`.

- [ ] **Step 1: Failing tests** `tests/test_tiktok.py` mit `responses`:
  - `test_inbox_upload_ein_stueck`: Init-Antwort mit `upload_url` und `publish_id` → PUT mit korrektem `Content-Range`, Rückgabe `publish_id`.
  - `test_inbox_fehler`: `error.code = "spam_risk_too_many_pending_share"` → `RuntimeError` enthält den Code.
  - `test_erneuern_ohne_token_im_fehler`: Antwort ohne `access_token` → `RuntimeError`, Meldung enthält das übergebene Refresh-Token nicht.
  - `test_tokenablage_rundreise`: schreiben, lesen → gleich; falscher Schlüssel → Fehler; fehlende Datei → `None`.
- [ ] **Step 2: Failing tests** `tests/test_upload.py`:
  - `test_normaler_upload`: Status wird `hochgeladen`, `uploads` hat einen Eintrag, ein Hinweis.
  - `test_doppelt_getippt`: zweiter Lauf → kein `upload`-Aufruf, Hinweis enthält `"Schon im Postfach"`.
  - `test_limit`: fünf Uploads in den letzten 24 h → kein Upload, Hinweis enthält `"Limit erreicht"` und die Uhrzeit, Status bleibt `gemeldet`.
  - `test_upload_fehler_status_bleibt`: `upload` wirft → Status `gemeldet`, Hinweis mit Fehlertext.
- [ ] **Step 3:** → FAIL. **Step 4:** Implementieren. **Step 5:** `pytest -v` → PASS.
- [ ] **Step 6:** Commit `feat: TikTok-Upload nach Freigabe`.

---

### Task 9: Cloudflare Worker

**Files:**
- Create: `worker/src/index.js`, `worker/src/signatur.js`, `worker/test/worker.test.mjs`, `worker/wrangler.toml`, `worker/package.json`

**Interfaces:**
- Consumes: Signaturschema aus Task 6; Zustandsdatei `https://raw.githubusercontent.com/gunnarmech/streamer-clips/zustand/clips.json`.
- Produces: Worker mit Env `FREIGABE_SECRET`, `GITHUB_TOKEN` (fine-grained, nur dieses Repo, `actions: write`), `REPO` = `gunnarmech/streamer-clips`.
  - `signieren(zweck, wert, geheimnis) -> Promise<string>` (Web Crypto HMAC-SHA256, erste 32 Hex-Zeichen)
  - `POST|GET /freigabe?clip=<id>&sig=<sig>`: Signatur prüfen (zeitkonstant), `clip` gegen `^[A-Za-z0-9_-]+$`; dann `POST https://api.github.com/repos/<REPO>/actions/workflows/upload.yml/dispatches` mit `{"ref":"main","inputs":{"clip_id":id}}`, Header `Authorization: Bearer`, `Accept: application/vnd.github+json`, `User-Agent: streamer-clips`. Antwort: kurze HTML-Seite "Freigegeben, kommt in 2 bis 3 Minuten ins Postfach". Falsche Signatur → 403 ohne Details.
  - `GET /heute?d=YYYY-MM-DD&sig=<sig>`: Zustand laden, alle Clips mit `gemeldet_am` an diesem Tag (Berlin) nach `views` absteigend; je Clip Titel, Views, Alter, "HEISS" falls `heiss`, Link zum Video (`asset_url`) und Formular-Knopf "Freigeben" (POST auf die signierte `/freigabe`-URL); bereits `hochgeladen` als "im Postfach" ohne Knopf. Schlichtes HTML, mobil lesbar, kein Framework.

- [ ] **Step 1: Failing tests** `worker/test/worker.test.mjs` (`node --test`, `fetch` per Stub ersetzen):
  - `signatur-vektoren`: dieselben zwei Vektoren wie Task 6.
  - `falsche-signatur-403`: kein Aufruf an GitHub.
  - `freigabe-dispatch`: korrekte Signatur → genau ein Aufruf an `.../workflows/upload.yml/dispatches` mit `inputs.clip_id`.
  - `ungueltige-clip-id`: `clip=a/b` mit gültiger Signatur → 400.
  - `heute-liste`: Stub-Zustand mit drei Clips, einer davon an einem anderen Tag, einer `hochgeladen` → HTML enthält zwei Einträge des Tages, nur ein Freigabe-Knopf.
- [ ] **Step 2:** `cd worker && node --test` → FAIL. **Step 3:** Implementieren. **Step 4:** → PASS.
- [ ] **Step 5:** `wrangler.toml` mit `name = "streamer-clips"`, `main = "src/index.js"`, `compatibility_date = "2026-11-01"`, `[vars] REPO = "gunnarmech/streamer-clips"`. Deploy passiert in Task 11.
- [ ] **Step 6:** Commit `feat: Freigabe-Worker`.

---

### Task 10: Abendübersicht

**Files:**
- Create: `clips/abend.py`, `.github/workflows/abend.yml`
- Test: `tests/test_abend.py`

**Interfaces:**
- Consumes: `Zustand`, `heute_url`, `ntfy.senden`
- Produces: `clips.abend.text(z: Zustand, datum: str) -> str | None` und `python -m clips.abend`.

Regeln: `None`, wenn am Tag nichts gemeldet wurde (dann keine Nachricht). Sonst eine Zeile Zusammenfassung `"<n> Clips heute, <h> heiß, <u> im Postfach"` und darunter die fünf meistgesehenen noch nicht hochgeladenen mit `"<Name>: <Titel> (<views>)"`. ntfy mit Titel `"Clips des Tages"` und `klick` = `heute_url(WORKER_URL, datum, FREIGABE_SECRET)`. `abend.yml`: `cron "0 21 * * *"` (22 Uhr Winterzeit; Sommerzeit 23 Uhr, hingenommen) plus `workflow_dispatch`; liest nur, schreibt keinen Zustand.

- [ ] **Step 1: Failing tests**: `test_kein_tag_keine_nachricht`; `test_zusammenfassung` (sechs Clips, zwei heiß, einer hochgeladen → Zeile `"6 Clips heute, 2 heiß, 1 im Postfach"`, darunter genau fünf Einträge ohne den hochgeladenen).
- [ ] **Step 2:** → FAIL. **Step 3:** Implementieren. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat: Abendübersicht`.

---

### Task 11: Einrichtung und Live-Test (Controller mit Gunnar, kein Subagent)

Kein Code. Der Hauptthread erledigt das im Browser über `~/.claude/chrome/dienst.sh`; Gunnar meldet sich nur an. Geheimnisse werden nie ausgelesen oder angezeigt; sie gehen per Zwischenablage oder `gh secret set` aus Standardeingabe direkt an ihr Ziel.

- [ ] Repo `gunnarmech/streamer-clips` öffentlich anlegen, `main` pushen, Branch `zustand` anlegen.
- [ ] Twitch-Entwickler-App anlegen (Kategorie "Application Integration", Redirect `http://localhost`), Secrets `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`.
- [ ] ntfy-Kanal mit zufälligem Namen, Secret `NTFY_KANAL`; Gunnar abonniert ihn in der ntfy-App.
- [ ] `FREIGABE_SECRET` und `ZUSTAND_KEY` (Fernet) zufällig erzeugen und direkt als Secrets setzen.
- [ ] Neuer TikTok-Account (Gunnar am Handy). Private TikTok-Entwickler-App mit Login Kit (Desktop, Redirect `http://localhost:8723/callback/`) und Content Posting API, Sandbox, Clip-Account als Target User. Secrets `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`; `python tools/tiktok_login.py` setzt `TIKTOK_REFRESH_START`.
- [ ] Cloudflare-Konto, `wrangler deploy` im Ordner `worker/`, Worker-Secrets `FREIGABE_SECRET`, `GITHUB_TOKEN`; Repo-Variable `WORKER_URL`.
- [ ] `archiv.yml` per Hand starten → drei Meldungen kommen aufs Handy; ein Video im Browser ansehen (Vorlage, Untertitel, Ton).
- [ ] Bei einem Trymacs-Stream `suche.yml` laufen lassen → Meldung binnen 30 Min nach Clip-Erstellung.
- [ ] "Freigeben" tippen → Entwurf binnen 2 bis 3 Min im TikTok-Postfach; zweiter Tipp → "Schon im Postfach".
- [ ] Abendübersicht per Hand auslösen → Seite `/heute` öffnet sich und listet die Clips.
- [ ] Memory `streamer-clips-stand` anlegen.
