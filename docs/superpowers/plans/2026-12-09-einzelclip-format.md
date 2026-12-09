# Einzelclip-Format Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Einzelclips fuellen das Hochkantbild mit einem von vier Layouts (Facecam, zwei Personen, eine Person, breit) und tragen eine vom Sprachmodell vorgeschlagene Ueberschrift.

**Architecture:** Neue Erkennung mit YuNet (`clips/erkennung.py`) liefert stabile Gesichtsgruppen ueber den ganzen Clip. `clips/layout.py` ordnet daraus ein Layout ein und rechnet die Quellausschnitte. `clips/schnitt.py` bekommt einen zweiten Filtergraphen fuer die gestapelten Haelften und die Ueberschrift. `clips/sprachmodell.py` bekommt eine Ueberschrift-Anfrage mit Rueckfall. `clips/bauen.py` verdrahtet alles und gibt Layout und Ueberschrift an suche/archiv weiter, die sie melden und im Zustand ablegen.

**Tech Stack:** Python 3.12, OpenCV 4.x (`cv2.FaceDetectorYN`, schon installiert, 4.14.0), PyAV, ffmpeg-Filtergraphen, faster-whisper, OpenRouter (`:free`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-09-einzelclip-format-design.md`

## Global Constraints

- Nur Einzelclips aendern; Rankings (`clips/ranking.py`, `clips/ranking_render.py`, `clips/vorschlag.py`, `gesicht.finden`, `gesicht.stabile_box`) verhalten sich unveraendert; ihre Tests bleiben unveraendert gruen.
- Ausgabe 1080x1920, 30 fps, unter 64 MB (bestehende Regel `MAX_BYTES` mit Wiederholung bei crf 26).
- Haelften je 1080x960.
- Schrift Montserrat ExtraBold aus `assets/fonts`, weiss, schwarzer Rand `borderw=6`, hoechstens zwei Zeilen.
- Keine eigenen Untertitel ausser `untertitel_einblenden: true` (Schalter bleibt, Standard aus).
- Nur kostenlose Modelle (`llm_modelle` aus streamers.yml), Schluessel aus Umgebung `OPENROUTER_API_KEY`, nie Antwort- oder Anfragetext loggen.
- Jeder Fehler in Erkennung, Whisper oder Sprachmodell faellt zurueck (Layout "breit", Rueckfall-Ueberschrift oder keine); der Clip wird trotzdem gebaut.
- Keine Aenderung an Freigabe, Upload, Worker.
- Texte, Kommentare, Commits auf Deutsch, ohne Gedankenstriche. Commits enden mit `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` und `Claude-Session: https://claude.ai/code/session_01Teb8gxhHdvFZwAgWBmc28Q`.
- Tests: `.venv/Scripts/python.exe -m pytest -q` aus `C:\Users\gunna\projects\streamer-clips`.

## Review Focus

1. Quellen mit anderer Aufloesung (1280x720, 1920x1080, seltener 1080x1920 hochkant): alle Ausschnitte liegen ganz im Bild und haben gerade Masse. Test in Task 2 (`test_ausschnitte_im_bild_und_gerade` ueber mehrere Aufloesungen).
2. Gesicht so gross, dass der gewuenschte Ausschnitt groesser als das Quellbild waere: Ausschnitt wird auf das Bild begrenzt, Seitenverhaeltnis bleibt. Test in Task 2 (`test_riesiges_gesicht_begrenzt`).
3. Ueberschrift mit Doppelpunkt, Apostroph, Emoji, Umlauten: rendert ohne ffmpeg-Fehler (textfile statt text). Test in Task 3 (`test_layout_render_sonderzeichen`).
4. Clip ohne Tonspur oder Whisper-Fehler: Clip wird gebaut, Ueberschrift aus Rueckfall. Test in Task 5 (`test_bauen_whisper_fehler`).
5. Facecam liegt in der Bildmitte-Haelfte: unterer Ausschnitt wird von der Facecam weg verschoben. Test in Task 2 (`test_mitte_weicht_facecam_aus`).

---

### Task 1: YuNet-Erkennung und Gesichtsgruppen

**Files:**
- Create: `clips/erkennung.py`
- Create: `assets/modelle/face_detection_yunet_2023mar.onnx` (aus opencv_zoo, `models/face_detection_yunet/face_detection_yunet_2023mar.onnx`, MIT-Lizenz; Lizenzhinweis als `assets/modelle/LIZENZ.txt`)
- Modify: `clips/gesicht.py` (Gruppierung aus `stabile_box` als `gruppieren` herausziehen, Verhalten gleich)
- Test: `tests/test_erkennung.py`

**Interfaces:**
- Consumes: `clips.gesicht.Box`
- Produces:
  - `clips.gesicht.gruppieren(boxen: list[list[Box]]) -> list[list[tuple[int, Box]]]` (genau die heutige Gruppierungsschleife; `stabile_box` nutzt sie)
  - `clips.erkennung.Gruppe` (frozen dataclass): `box: Box` (Median), `anteil: float` (Anteil der Bilder mit diesem Gesicht, 0..1)
  - `clips.erkennung.gruppen(boxen: list[list[Box]], breite: int, hoehe: int, min_anteil: float = 0.4, min_groesse: float = 0.06) -> list[Gruppe]`, nach `anteil` absteigend
  - `clips.erkennung.erkennen(pfad: Path, takt: float = 0.5) -> tuple[list[list[Box]], int, int]` ueber den ganzen Clip
  - `clips.erkennung.finden(pfad: Path) -> tuple[list[Gruppe], int, int]`; bei jedem Fehler `([], 0, 0)`

- [ ] **Step 1: Tests schreiben**

```python
def test_gruppen_zwei_personen():
    bilder = [[Box(400, 300, 160, 160), Box(1400, 320, 150, 150)] for _ in range(10)]
    g = gruppen(bilder, 1920, 1080)
    assert len(g) == 2 and all(x.anteil == 1.0 for x in g)

def test_gruppen_filtert_selten_und_klein():
    bilder = [[Box(400, 300, 160, 160)] if i < 3 else [Box(1600, 800, 30, 30)] for i in range(10)]
    assert gruppen(bilder, 1920, 1080) == []

def test_gruppen_leer():
    assert gruppen([], 1920, 1080) == []

def test_finden_fehler_gibt_leer(tmp_path):
    assert finden(tmp_path / "fehlt.mp4") == ([], 0, 0)

def test_erkennen_leeres_video(tmp_path):
    # 2 s schwarzes Video 1280x720 per imageio-ffmpeg erzeugen (wie die Echt-Tests in test_schnitt.py)
    boxen, b, h = erkennen(video)
    assert (b, h) == (1280, 720) and len(boxen) >= 3 and all(bild == [] for bild in boxen)
```

Die bestehenden Tests in `tests/test_gesicht.py` bleiben unveraendert und muessen weiter gruen sein. Ob YuNet echte Gesichter findet, belegt Task 6 an echten Clips.

- [ ] **Step 2: Tests laufen lassen, sie schlagen fehl**

Run: `.venv/Scripts/python.exe -m pytest tests/test_erkennung.py -q`
Expected: FAIL (Modul fehlt)

- [ ] **Step 3: Umsetzen**

`gruppieren` aus `stabile_box` herausziehen. `gruppen` nutzt `gruppieren` und filtert wie `stabile_box` (Anteil, Mediangroesse), liefert aber alle passenden Gruppen. `erkennen` liest Bilder alle `takt` s mit PyAV, skaliert auf hoechstens 640 px Breite fuer den Detektor (`cv2.FaceDetectorYN.create(modell, "", (w, h), score_threshold=0.6)`, `setInputSize` je Groesse) und rechnet die Boxen auf Quellpixel zurueck. `finden` faengt jede Ausnahme ab.

- [ ] **Step 4: Tests gruen**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: alle gruen

- [ ] **Step 5: Commit** (`feat: YuNet-Erkennung fuer Einzelclips`)

### Task 2: Layout einordnen und Ausschnitte rechnen

**Files:**
- Create: `clips/layout.py`
- Test: `tests/test_layout.py`

**Interfaces:**
- Consumes: `clips.erkennung.Gruppe`, `clips.gesicht.Box`
- Produces:
  - `clips.layout.Layout` (frozen dataclass): `art: str` (eines von `"facecam"`, `"zwei"`, `"eine"`, `"breit"`), `gesichter: tuple[Box, ...]` (facecam/eine: 1, zwei: 2 in Reihenfolge oben, unten; breit: leer)
  - `clips.layout.einordnen(gruppen: list[Gruppe], breite: int, hoehe: int) -> Layout`
  - `clips.layout.ausschnitte(layout: Layout, breite: int, hoehe: int) -> list[Box]`: facecam und zwei je 2 Boxen (oben, unten) im Verhaeltnis 1080:960; eine: 1 Box im Verhaeltnis 1080:1920; breit: `[]`

Einordnung (feste Werte, Reihenfolge der Regeln gilt):
1. Mehr als zwei Gruppen: `breit`.
2. Genau zwei Gruppen, beide `box.h >= 0.10 * hoehe`, kleinere Hoehe mindestens halb so gross wie die groessere, Mittelpunkte waagerecht mindestens `0.25 * breite` auseinander: `zwei`, die mit kleinerem Mittelpunkt-x oben.
3. Genau eine Gruppe (bei zwei Gruppen, die Regel 2 nicht erfuellen: die mit hoeherem `anteil`, wenn die andere unter `0.6` liegt, sonst `breit`):
   - `box.h < 0.20 * hoehe` und Mittelpunkt im Randbereich (`cx < 0.30 * breite` oder `cx > 0.70 * breite` oder `cy < 0.30 * hoehe` oder `cy > 0.70 * hoehe`): `facecam`
   - sonst `box.h >= 0.12 * hoehe`: `eine`
   - sonst `breit`
4. Keine Gruppe: `breit`.

Ausschnitte (alle Werte gerade, ganz im Bild; ist der Wunsch groesser als das Bild, wird bei gleichem Verhaeltnis auf das Bild verkleinert):
- facecam oben: Hoehe `3.0 * gesicht.h`, Breite `Hoehe * 1080/960`, Gesicht mittig.
- facecam unten: Hoehe `0.65 * hoehe`, gleiches Verhaeltnis, um die Bildmitte; ueberlappt er den oberen Ausschnitt, waagerecht von der Facecam weg verschieben, bis kein Ueberlappen mehr oder Bildrand erreicht.
- zwei: je Person Hoehe `4.0 * gesicht.h`, Verhaeltnis 1080:960, Gesicht waagerecht mittig und senkrecht bei 40 % der Ausschnitthoehe.
- eine: groesste Hoehe (bis `hoehe`), Breite `Hoehe * 1080/1920`, waagerecht aufs Gesicht.

- [ ] **Step 1: Tests schreiben**

```python
def g(x, y, w, h, anteil=1.0): return Gruppe(Box(x, y, w, h), anteil)

def test_facecam_ecke():
    l = einordnen([g(1600, 750, 140, 140)], 1920, 1080)
    assert l.art == "facecam"

def test_zwei_personen_links_oben():
    l = einordnen([g(1300, 300, 170, 170), g(350, 320, 160, 160)], 1920, 1080)
    assert l.art == "zwei" and l.gesichter[0].x == 350

def test_eine_person_mitte():
    assert einordnen([g(860, 300, 260, 260)], 1920, 1080).art == "eine"

def test_kleines_gesicht_mitte_breit():
    assert einordnen([g(900, 500, 90, 90)], 1920, 1080).art == "breit"

def test_drei_gruppen_breit():
    assert einordnen([g(100, 100, 150, 150), g(800, 100, 150, 150), g(1500, 100, 150, 150)], 1920, 1080).art == "breit"

def test_keine_gruppe_breit():
    assert einordnen([], 1920, 1080) == Layout("breit", ())

@pytest.mark.parametrize("b,h", [(1920, 1080), (1280, 720), (1080, 1920)])
def test_ausschnitte_im_bild_und_gerade(b, h):
    for gr in ([g(int(b*.83), int(h*.7), int(h*.13), int(h*.13))],
               [g(int(b*.2), int(h*.3), int(h*.15), int(h*.15)), g(int(b*.7), int(h*.3), int(h*.15), int(h*.15))],
               [g(int(b*.45), int(h*.3), int(h*.25), int(h*.25))]):
        l = einordnen(gr, b, h)
        for a in ausschnitte(l, b, h):
            assert a.x >= 0 and a.y >= 0 and a.x + a.w <= b and a.y + a.h <= h
            assert a.w % 2 == 0 and a.h % 2 == 0

def test_verhaeltnisse():
    o, u = ausschnitte(einordnen([g(1600, 750, 140, 140)], 1920, 1080), 1920, 1080)
    assert abs(o.w / o.h - 1080 / 960) < 0.02 and abs(u.w / u.h - 1080 / 960) < 0.02
    (e,) = ausschnitte(einordnen([g(860, 300, 260, 260)], 1920, 1080), 1920, 1080)
    assert abs(e.w / e.h - 1080 / 1920) < 0.02 and e.h == 1080

def test_riesiges_gesicht_begrenzt():
    l = Layout("zwei", (Box(100, 50, 600, 600), Box(1200, 50, 600, 600)))
    for a in ausschnitte(l, 1920, 1080):
        assert a.h <= 1080 and abs(a.w / a.h - 1080 / 960) < 0.02

def test_mitte_weicht_facecam_aus():
    l = Layout("facecam", (Box(1100, 500, 150, 150),))
    o, u = ausschnitte(l, 1920, 1080)
    assert u.x + u.w <= o.x or u.x == 0

def test_breit_keine_ausschnitte():
    assert ausschnitte(Layout("breit", ()), 1920, 1080) == []
```

- [ ] **Step 2: Tests schlagen fehl** (`.venv/Scripts/python.exe -m pytest tests/test_layout.py -q`)
- [ ] **Step 3: Umsetzen** nach den Regeln oben.
- [ ] **Step 4: Alle Tests gruen** (`.venv/Scripts/python.exe -m pytest -q`)
- [ ] **Step 5: Commit** (`feat: Layout-Einordnung und Ausschnitte fuer Einzelclips`)

### Task 3: Rendern mit Layout und Ueberschrift

**Files:**
- Modify: `clips/schnitt.py`
- Test: `tests/test_schnitt.py` (neue Tests anhaengen, bestehende unveraendert)

**Interfaces:**
- Consumes: `clips.layout.Layout`, `clips.gesicht.Box`
- Produces:
  - `clips.schnitt.UEBERSCHRIFT_MITTE = 960` (senkrechte Mitte des Ueberschriftblocks bei facecam, zwei, eine)
  - `clips.schnitt.UEBERSCHRIFT_BREIT_UNTEN = 630` (Unterkante des Blocks bei breit, oberhalb des Bands)
  - `clips.schnitt.filtergraph_layout(art: str, ausschnitte: list[Box], zeilen: list[str], ass_pfad: Path | None, fonts_dir: Path, textdir: Path) -> str`, Ausgabe-Label `[out]`
  - `clips.schnitt.rendern(quelle: Path, ziel: Path, titel: str | None, ass_pfad: Path | None, ffmpeg: str = "ffmpeg", art: str = "breit", ausschnitte: list[Box] | None = None, ueberschrift: str | None = None) -> None`. Bisherige Aufrufe ohne die neuen Argumente verhalten sich exakt wie heute (Rankings rufen `rendern` nicht, Einzelclips schon).

Graph: facecam/zwei: `split=2`, je `crop=w:h:x:y,scale=1080:960,setsar=1`, `vstack`. eine: `crop`, `scale=1080:1920,setsar=1`. breit: der heutige `filtergraph`-Aufbau. Ueberschrift: Zeilen aus `titel_zeilen(ueberschrift)`, Groesse je Zeile aus `passende_groesse`, Text per `textfile` mit `expansion=none`, `fontcolor=white:borderw=6:bordercolor=black`, Zeilenabstand 1.15 mal Schriftgroesse, Block senkrecht um `UEBERSCHRIFT_MITTE` zentriert bzw. bei breit mit Unterkante bei `UEBERSCHRIFT_BREIT_UNTEN`. Untertitel-ASS wie bisher am Ende anhaengen, wenn uebergeben. Die Groessenpruefung mit crf-Wiederholung gilt fuer beide Graphen.

- [ ] **Step 1: Tests schreiben**

```python
def test_layout_graph_facecam(tmp_path):
    gr = filtergraph_layout("facecam", [Box(1500, 600, 480, 426), Box(400, 190, 1080, 960)], ["Trymacs Feinschmecker"], None, FONTS, tmp_path)
    assert "vstack" in gr and "crop=480:426:1500:600" in gr and gr.endswith("[out]")
    assert "textfile=" in gr and "expansion=none" in gr

def test_layout_graph_eine_ohne_titel(tmp_path):
    gr = filtergraph_layout("eine", [Box(600, 0, 608, 1080)], [], None, FONTS, tmp_path)
    assert "scale=1080:1920" in gr and "drawtext" not in gr

def test_layout_graph_breit_ueberschrift_oberhalb(tmp_path):
    gr = filtergraph_layout("breit", [], ["Kroko Grund"], None, FONTS, tmp_path)
    assert "boxblur" in gr and "drawtext" in gr

def test_layout_render_echt(tmp_path):  # wie test_rendern_echt, mit Testvideo 1920x1080
    rendern(quelle, ziel, None, None, ffmpeg=FFMPEG, art="zwei",
            ausschnitte=[Box(100, 100, 540, 480), Box(1200, 100, 540, 480)], ueberschrift="Stilles Hallo")
    assert aufloesung(ziel) == (1080, 1920)

def test_layout_render_sonderzeichen(tmp_path):
    rendern(..., art="eine", ausschnitte=[Box(656, 0, 608, 1080)], ueberschrift="Max' Plan: 100% 😂 Übel")
    assert ziel.exists()
```

(`FONTS`, `FFMPEG`, Testvideo und `aufloesung` wie in den bestehenden Echt-Tests von `tests/test_schnitt.py` bauen.)

- [ ] **Step 2: Tests schlagen fehl**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Alle Tests gruen**
- [ ] **Step 5: Commit** (`feat: Einzelclip-Render mit Layout und Ueberschrift`)

### Task 4: Ueberschrift vom Sprachmodell

**Files:**
- Modify: `clips/sprachmodell.py`
- Test: `tests/test_sprachmodell.py` (anhaengen)

**Interfaces:**
- Consumes: bestehende `_json_lesen`, `URL`, `ZEITLIMIT_S`, `kurztitel_saeubern`
- Produces:
  - `clips.sprachmodell.ueberschrift_rueckfall(titel: str) -> str | None`: `_lesbar`-gesaeuberter Titel; `None`, wenn leer, laenger als 32 Zeichen oder weniger als 2 Woerter mit mindestens 3 Buchstaben
  - `clips.sprachmodell.ueberschrift(titel: str, text: str, name: str, modelle: list[str], schluessel: str | None, session=None) -> str | None`: Modelle der Reihe nach; erste gueltige Antwort gewinnt; sonst `ueberschrift_rueckfall(titel)`

Prompt (deutsch): TikTok-Ueberschrift fuer einen Clip von `name`, 2 bis 4 Woerter, witzig und konkret wie "Trymacs Feinschmecker", "Kein Spotify Premium", nicht der Twitch-Titel, Antwort nur JSON `{"ueberschrift": "<text>"}`; dazu Twitch-Titel und Transkript (erste 600 Zeichen). Gueltig: nach `kurztitel_saeubern` nicht `"Moment"`, 1 bis 5 Woerter, hoechstens 32 Zeichen, ohne "…", ungleich Twitch-Titel (Gross-/Kleinschreibung egal). Fehler: wie `_anfrage` nur Fehlertyp loggen.

- [ ] **Step 1: Tests schreiben** (mit `responses` wie die bestehenden Sprachmodell-Tests)

```python
def test_rueckfall_nichtssagend():
    assert ueberschrift_rueckfall("o7") is None
    assert ueberschrift_rueckfall("hahahah") is None
    assert ueberschrift_rueckfall("Ronaldo") is None
    assert ueberschrift_rueckfall("Nici wird auf der Bühne geschlagen") is None  # 34 Zeichen
    assert ueberschrift_rueckfall("Flugschule mit Trymacs") == "Flugschule mit Trymacs"

def test_ueberschrift_erstes_modell(...):  # Antwort {"ueberschrift": "Trymacs Feinschmecker"}
    assert ueberschrift("o7", "lecker", "Trymacs", ["a", "b"], "k") == "Trymacs Feinschmecker"

def test_ueberschrift_naechstes_modell_bei_ungueltig(...):  # a: HTTP 429, b: Twitch-Titel, c: gueltig
    assert ueberschrift("Arschcrafter", "", "Trymacs", ["a", "b", "c"], "k") == "Kroko Grund"

def test_ueberschrift_ohne_schluessel_rueckfall():
    assert ueberschrift("Flugschule mit Trymacs", "", "Trymacs", ["a"], None) == "Flugschule mit Trymacs"

def test_ueberschrift_zu_lang_verworfen(...):  # Modell liefert 6 Woerter, kein weiteres Modell
    assert ueberschrift("o7", "", "Trymacs", ["a"], "k") is None
```

- [ ] **Step 2: Tests schlagen fehl**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Alle Tests gruen**
- [ ] **Step 5: Commit** (`feat: Ueberschrift fuer Einzelclips vom Sprachmodell`)

### Task 5: Verdrahten: bauen, Meldung, Zustand, Workflows

**Files:**
- Modify: `clips/bauen.py`, `clips/suche.py`, `clips/archiv.py`, `.github/workflows/suche.yml`, `.github/workflows/archiv.yml`
- Test: `tests/test_bauen.py`, `tests/test_suche.py`, `tests/test_archiv.py` (anhaengen und bestehende Aufrufe von `bauen` anpassen)

**Interfaces:**
- Consumes: Task 1 `erkennung.finden`, Task 2 `layout.einordnen`, `layout.ausschnitte`, Task 3 `schnitt.rendern`, Task 4 `sprachmodell.ueberschrift`, `untertitel.transkribieren`, `untertitel.einblenden`, `config.load_config` (fuer `llm_modelle`)
- Produces:
  - `clips.bauen.Gebaut` (frozen dataclass): `pfad: Path`, `layout: str`, `ueberschrift: str | None`
  - `clips.bauen.bauen(clip: Clip, ordner: Path, name: str | None = None, modelle: list[str] | None = None, schluessel: str | None = None) -> Gebaut` (`name` Standard `clip.broadcaster_login`)
  - `meldung_frisch(treffer, name, now, ueberschrift: str | None = None)` und `meldung_archiv(clip, name, art="archiv", ueberschrift: str | None = None)`: mit Ueberschrift wird an den Text `"\nÜberschrift: <ueberschrift>"` angehaengt, Titel unveraendert

Ablauf in `bauen`: laden; Whisper (`transkribieren`) immer, bei Ausnahme leere Wortliste; `erkennung.finden` (bei leerem Ergebnis Breite/Hoehe egal, Layout breit); `einordnen`, `ausschnitte`; `ueberschrift(clip.title, transkripttext, name, modelle or [], schluessel)` in try, Ausnahme ergibt `ueberschrift_rueckfall(clip.title)`; ASS nur wenn `einblenden()`; `rendern(..., art=..., ausschnitte=..., ueberschrift=...)`. Schlaegt das Rendern mit Layout fehl, einmal als `breit` ohne Ausschnitte neu rendern, bevor der Fehler weitergeht.

In `suche.main` und `archiv.main`: `schluessel = os.environ.get("OPENROUTER_API_KEY") or None`, `cfg.llm_modelle`; ein Dict `gebaut: dict[str, Gebaut]` im main; die bauen-Lambda speichert das Ergebnis und gibt `pfad` zurueck; die melden-Closure uebergibt `gebaut[c.id].ueberschrift` an die Meldungsfunktion und ergaenzt nach dem Melden `z.clips[c.id]` um `"layout"` und `"ueberschrift"`. `lauf`-Signaturen bleiben unveraendert. In beiden Workflows `OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}` im env des Laufschritts ergaenzen (Secret existiert schon, ranking_vorschlag nutzt es).

- [ ] **Step 1: Tests schreiben**

```python
def test_bauen_facecam(monkeypatch, tmp_path):
    # laden, transkribieren, erkennung.finden, ueberschrift, rendern per monkeypatch ersetzen
    # finden -> ([Gruppe(Box(1600, 750, 140, 140), 1.0)], 1920, 1080)
    g = bauen.bauen(CLIP, tmp_path, "Trymacs", ["m"], "k")
    assert g.layout == "facecam" and g.ueberschrift == "Trymacs Feinschmecker"
    assert gerendert["art"] == "facecam" and len(gerendert["ausschnitte"]) == 2
    assert gerendert["ass_pfad"] is None

def test_bauen_whisper_fehler(...):  # transkribieren wirft RuntimeError, ueberschrift bekommt text ""
    assert bauen.bauen(CLIP, tmp_path).pfad.name == "abc.mp4"

def test_bauen_erkennung_leer_breit(...):  # finden -> ([], 0, 0)
    assert bauen.bauen(CLIP, tmp_path).layout == "breit"

def test_bauen_render_fehler_faellt_auf_breit(...):  # rendern wirft beim ersten Aufruf mit art != "breit"
    assert aufrufe[-1]["art"] == "breit"

def test_meldung_frisch_mit_ueberschrift():
    titel, text = meldung_frisch(treffer, "Trymacs", now, "Kroko Grund")
    assert text.endswith("\nÜberschrift: Kroko Grund")

def test_meldung_archiv_ohne_ueberschrift_wie_bisher():
    assert meldung_archiv(clip, "Trymacs") == meldung_archiv(clip, "Trymacs", ueberschrift=None)
```

Ausserdem pruefen, dass `OPENROUTER_API_KEY` in `suche.yml` und `archiv.yml` steht (wie `tests/test_workflow_ranking.py` YAML liest).

- [ ] **Step 2: Tests schlagen fehl**
- [ ] **Step 3: Umsetzen**
- [ ] **Step 4: Alle Tests gruen**
- [ ] **Step 5: Commit** (`feat: Einzelclips mit Layout und Ueberschrift bauen und melden`)

### Task 6: Abnahme an echten Clips

**Files:**
- Create: `tools/beispiele.py` (Aufruf `python tools/beispiele.py <ausgabeordner> <clip_id>...`: baut jeden Clip mit `bauen.bauen`, schreibt je Clip das MP4 und ein Standbild aus der Clipmitte als PNG und gibt `clip_id, layout, ueberschrift` aus)

**Interfaces:**
- Consumes: `clips.bauen.bauen`, `clips.bauen.Gebaut`

- [ ] **Step 1: Clip-IDs waehlen.** Kandidaten aus dem Zustand: `git fetch origin zustand; git show origin/zustand:rankings.json` und `git show origin/zustand:clips.json` (Dateinamen dort pruefen). Gesucht: mindestens ein Gaming- oder Reaction-Clip mit Facecam, ein IRL-Clip zu zweit, ein IRL-Clip allein, und einer, der auf breit faellt. Titel und Twitch-Vorschaubilder (`thumbnail_url`) helfen bei der Wahl.
- [ ] **Step 2: Laufen lassen** mit `OPENROUTER_API_KEY` aus `C:\Users\gunna\.claude\skills\council\.env` (in die Umgebung laden, nie ausgeben) und Ausgabeordner im Scratchpad.
Expected: je Layout mindestens ein Clip mit dem erwarteten Layout; Standbilder zeigen Gesichter ungeschnitten, Ueberschrift lesbar auf der Trennlinie.
- [ ] **Step 3: Faellt ein Clip falsch aus**, die Schwelle in `clips/layout.py` anpassen, Test in `tests/test_layout.py` ergaenzen, der den Fall mit den gemessenen Boxen festhaelt, erneut laufen lassen.
- [ ] **Step 4: Bericht** mit Pfaden der Standbilder, Layout und Ueberschrift je Clip, Laufzeit je Clip (Erkennung, Whisper, Render getrennt).
- [ ] **Step 5: Commit** (`chore: Beispiel-Render fuer Einzelclip-Layouts`)
