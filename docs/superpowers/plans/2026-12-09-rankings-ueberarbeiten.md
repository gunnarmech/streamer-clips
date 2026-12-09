# Rankings überarbeiten Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rankings zeigen nur starke, verständliche Momente, geschnitten vom Moment bis kurz nach der ersten Reaktion, im Einzelclip-Layout ohne Zoom; Einzelclips beginnen ohne Leerlauf, der untere Facecam-Ausschnitt bleibt in der Bildmitte.

**Architecture:** Ein neues Modul `clips/moment.py` fragt das Sprachmodell nach Bewertung und Zeitpunkten und prüft die Antwort. `clips/fenster.py` macht daraus Schnittfenster und passt die Gesamtlänge ein. Vorschlag (`clips/vorschlag.py`) lädt Kandidaten stufenweise, bewertet sie und speichert Fenstergrenzen und Layout im Zustand; der Render-Lauf (`clips/ranking.py`, `clips/ranking_render.py`) nimmt beides und rendert Kopfband plus Layout. Einzelclips (`clips/bauen.py`) nutzen `moment.py` nur für den Startpunkt.

**Tech Stack:** Python 3.12, pytest, ffmpeg (imageio-ffmpeg lokal), faster-whisper, OpenCV (YuNet über `clips/erkennung.py`), OpenRouter `:free`, Cloudflare Worker (JS, `node --test`).

**Spec:** `docs/superpowers/specs/2026-12-09-rankings-ueberarbeiten-design.md` (baut auf `docs/superpowers/specs/2026-12-09-rankings-design.md` auf).

## Global Constraints

- Nur kostenlose Dienste: Modellkette `cfg.llm_modelle` (nur `:free`), keine neuen bezahlten Abhängigkeiten.
- Keine Geheimnisse in Logs, ntfy oder Repo; Fehlerzeilen nennen nur den Fehlertyp (wie `sprachmodell._anfrage_prompt`).
- Ausgabe 1080x1920, 30 fps, unter 64 MB (`schnitt.MAX_BYTES`), Ranking-Gesamtlänge 61 bis 90 s, je Platz 4 bis 25 s.
- Schwelle für Ranking-Plätze: `punkte >= 7` und `verstaendlich` wahr.
- Grundfenster je Platz: `[kontext_start, reaktion_ende + 1.0]`; Verlängerung hinten höchstens 2 s darüber; Leitplanke `kontext_start >= moment - 6.0`, außer `begruendung` gefüllt.
- Kopfband 0 bis 480 px, Clipbereich 480 bis 1920 px (1080x1440); Hälften im Ranking 1080x720.
- Einzelclip-Anfang: Schnitt nur, wenn er mindestens 1,5 s wegnimmt und mindestens 8 s Clip übrig bleiben; ohne gültige Modellantwort kein Schnitt.
- Kein Zoom in Rankings. Keine eigenen Untertitel (Schalter `untertitel_einblenden` bleibt, Standard aus; wenn an, müssen Zeiten zum Schnitt passen).
- Texte, Kommentare, Commits auf Deutsch, ohne Gedankenstriche (— und – als Einschub). Commits enden mit
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` und `Claude-Session: https://claude.ai/code/session_01Teb8gxiNt3GxgFXaQ4Zt1J`.
- Tests: `.venv/Scripts/python.exe -m pytest -q` (heute 309 grün) und im Worker `node --test` (in `worker/`).

## Review Focus

1. Modell antwortet mit Zeiten als Strings, Komma-Dezimalen oder Werten außerhalb des Clips: der Clip fällt aus dem Ranking, nichts stürzt ab (Test in Task 2).
2. Alte Zustandseinträge ohne die neuen Felder (das Ranking vom 09.12., alte Ersatzkandidaten): Worker-Seite und Render-Lauf stürzen nicht ab; der Render-Lauf meldet einen Hinweis und lässt das Ranking auf "vorgeschlagen" (Tests in Task 5 und Task 7).
3. Gunnar tauscht auf der Vorschlagsseite einen kurzen Ersatz ein, die Summe fällt unter 61 s: kein Render, Hinweis "Auswahl passt nicht in 61 bis 90 s, anderen Ersatz wählen", Status bleibt "vorgeschlagen" (Test in Task 5).
4. Twitch-Datei kürzer als die gemeldete Dauer: Fenster nie über das echte Dateiende (Test in Task 5).
5. Einzelclip mit Untertiteln an und Schnitt am Anfang: Untertitelzeiten verschoben, keine Einblendung vor Bildbeginn (Test in Task 6).

---

### Task 1: Layout-Ausschnitte für Rankinggrößen, unterer Facecam-Ausschnitt in der Mitte

**Files:**
- Modify: `clips/layout.py` (`ausschnitte`, `gesichtsbereiche`)
- Test: `tests/test_layout.py`

**Interfaces:**
- Produces: `ausschnitte(layout: Layout, breite: int, hoehe: int, halb: tuple[int, int] = HALB, voll: tuple[int, int] = VOLL) -> list[Box]` und Konstanten `RANKING_HALB = (1080, 720)`, `RANKING_VOLL = (1080, 1440)`. Einzelclips rufen weiter ohne die neuen Parameter auf.

- [ ] **Step 1: Failing tests schreiben**

```python
def test_facecam_unten_bleibt_in_der_mitte_auch_wenn_facecam_drin_liegt():
    # Facecam-Gesicht rechts unten nahe der Mitte, 1920x1080
    lay = Layout("facecam", (Box(1300, 700, 120, 120),), ((680, 840),))
    oben, unten = ausschnitte(lay, 1920, 1080)
    assert abs((unten.x + unten.w / 2) - 960) <= 2
    assert abs((unten.y + unten.h / 2) - 540) <= 2

def test_ranking_groessen_verhaeltnis():
    lay = Layout("facecam", (Box(1600, 800, 120, 120),), ((760, 940),))
    oben, unten = ausschnitte(lay, 1920, 1080, halb=RANKING_HALB, voll=RANKING_VOLL)
    assert abs(oben.w / oben.h - 1080 / 720) < 0.02
    assert abs(unten.w / unten.h - 1080 / 720) < 0.02
    eine = ausschnitte(Layout("eine", (Box(900, 300, 200, 200),), ((230, 520),)), 1920, 1080,
                       halb=RANKING_HALB, voll=RANKING_VOLL)[0]
    assert abs(eine.w / eine.h - 1080 / 1440) < 0.02

def test_einzelclip_standard_unveraendert():
    lay = Layout("zwei", (Box(300, 300, 200, 200), Box(1300, 300, 200, 200)), ((230, 520), (230, 520)))
    for k in ausschnitte(lay, 1920, 1080):
        assert abs(k.w / k.h - 1080 / 960) < 0.02
```

- [ ] **Step 2: Laufen lassen, FAIL erwartet**

Run: `.venv/Scripts/python.exe -m pytest tests/test_layout.py -q`
Expected: FAIL (RANKING_HALB fehlt, unterer Ausschnitt weicht aus)

- [ ] **Step 3: Implementieren**

Im facecam-Zweig den `_ueberlappt`-Block streichen; `halb` statt `HALB` und `voll` statt `VOLL` in allen Zweigen. Bestehende Tests, die das Ausweichen prüfen, an die neue Regel anpassen (Spec Ziel 6) und das im Commit nennen. `gesichtsbereiche` bleibt für Einzelclips mit den Standardgrößen.

- [ ] **Step 4: Alle Tests grün**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: alle PASS

- [ ] **Step 5: Commit** (`feat: Layout-Ausschnitte fuer Rankinggroessen, unterer Facecam-Ausschnitt bleibt in der Mitte`)

---

### Task 2: Bewertung durch das Sprachmodell (`clips/moment.py`)

**Files:**
- Create: `clips/moment.py`
- Test: `tests/test_moment.py`

**Interfaces:**
- Consumes: `sprachmodell._anfrage_prompt(modell, prompt, schluessel, http, timeout) -> dict | None`, `sprachmodell.KATEGORIEN`, `ranking_render.kurztitel_saeubern`, `untertitel.Wort`.
- Produces:
  - `@dataclass(frozen=True) class Bewertung: punkte: int; verstaendlich: bool; worum: str; kurztitel: str; kategorie: str | None; kontext_start: float; moment: float; reaktion_ende: float; begruendung: str`
  - `transkript_mit_zeiten(woerter: list[Wort], max_zeichen: int = 3000) -> str`: Zeilen `"[7.5] Wir sind wieder falsch, ich schwöre euch."`, neue Zeile bei Satzende oder Pause über 0,7 s.
  - `pruefen(roh: object, dauer: float, titel: str) -> Bewertung | None`
  - `bewerten(clips: list[dict], modelle: list[str], schluessel: str | None, session=None, frist_s: float | None = None, uhr=time.monotonic) -> dict[str, Bewertung] | None`. Jeder Eintrag in `clips` hat `id`, `titel`, `dauer`, `woerter: list[Wort]`, `spitzen: list[float]`. Rückgabe `None`, wenn kein Modell gültiges JSON lieferte (oder kein Schlüssel); sonst je gültigem Clip eine Bewertung (ungültige fehlen).
  - `GRUPPE = 5` Clips je Modellaufruf, `LEITPLANKE_S = 6.0`.

- [ ] **Step 1: Failing tests schreiben**

```python
def test_pruefen_gueltig():
    b = pruefen({"punkte": 8, "verstaendlich": True, "worum": "Max stürzt vom Roller",
                 "kurztitel": "Man bremst nicht", "kategorie": "fails",
                 "kontext_start": 7.5, "moment": 10.0, "reaktion_ende": 13.0, "begruendung": ""},
                21.0, "nooreax unfall")
    assert b == Bewertung(8, True, "Max stürzt vom Roller", "Man bremst nicht", "fails", 7.5, 10.0, 13.0, "")

@pytest.mark.parametrize("aenderung", [
    {"kontext_start": 11.0},            # nach dem Moment
    {"reaktion_ende": 25.0},            # hinter dem Clipende
    {"moment": "zehn"},                 # keine Zahl
    {"punkte": 11}, {"punkte": "8"},   # ausserhalb 1..10 / kein int
    {"kurztitel": "nooreax unfall"},    # Twitch-Titel
    {"kurztitel": "Ein viel zu langer Kurztitel hier"},  # mehr als 4 Woerter
])
def test_pruefen_ungueltig(aenderung):
    roh = {"punkte": 8, "verstaendlich": True, "worum": "x", "kurztitel": "Man bremst nicht",
           "kategorie": None, "kontext_start": 7.5, "moment": 10.0, "reaktion_ende": 13.0, "begruendung": ""}
    roh.update(aenderung)
    assert pruefen(roh, 21.0, "nooreax unfall") is None

def test_pruefen_komma_zahl_als_string_ungueltig():
    roh = {...gültig..., "moment": "10,0"}
    assert pruefen(roh, 21.0, "t") is None

def test_leitplanke_ohne_begruendung():
    b = pruefen({...gültig..., "kontext_start": 0.0, "moment": 10.0, "begruendung": ""}, 21.0, "t")
    assert b.kontext_start == 4.0

def test_leitplanke_mit_begruendung_bleibt():
    b = pruefen({...gültig..., "kontext_start": 0.0, "moment": 10.0, "begruendung": "Anlauf wird erzählt"}, 21.0, "t")
    assert b.kontext_start == 0.0

def test_unbekannte_kategorie_wird_none(): ...

def test_transkript_mit_zeiten_bricht_an_satzende_und_pause():
    w = [Wort("Ja,", 5.2, 5.4), Wort("ja.", 5.5, 5.7), Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    assert transkript_mit_zeiten(w) == "[5.2] Ja, ja.\n[7.5] Wir sind"

def test_bewerten_ohne_schluessel_none(): assert bewerten([clip], ["m:free"], None) is None

def test_bewerten_kette_naechstes_modell_bei_kaputtem_json(fake_http): ...
    # erstes Modell liefert Text ohne JSON, zweites gültig -> Bewertung vom zweiten

def test_bewerten_alle_modelle_kaputt_none(fake_http): ...

def test_bewerten_gruppen_zu_fuenft(fake_http):
    # 7 Clips -> 2 Anfragen; Antwort der zweiten Gruppe fehlt bei allen Modellen
    # -> Ergebnis enthaelt nur die 5 der ersten Gruppe (nicht None)

def test_prompt_enthaelt_zeiten_spitzen_und_beispiele(fake_http):
    # gesendeter Prompt enthaelt "[7.5]", die Spitzenzeiten, "Man bremst nicht" und "Mew"

def test_frist_abgelaufen_none(fake_http): # uhr springt hinter frist_s -> keine Anfrage, None
```

(`...gültig...` heißt das Wörterbuch aus `test_pruefen_gueltig`; der Implementierer legt es als Fixture an.)

- [ ] **Step 2: Laufen lassen, FAIL erwartet** (`pytest tests/test_moment.py -q`, ModuleNotFoundError)

- [ ] **Step 3: Implementieren**

Prompt-Inhalt (Text frei, diese Punkte Pflicht): Rolle Redakteur für "Top 5 {Streamer} Momente"; Maßstab für `punkte` (witzig oder stark, ohne Vorwissen verständlich, Höhepunkt klar; ein bloßer Satz wie "Korko zockt sich in Grund und Boden" ist schwach); Felder und Bedeutung wie in der Spec, Abschnitt "Bewertung durch das Sprachmodell"; Regel Bildereignisse (Auslöser kurz vor der ersten lauten Reaktion, `kontext_start` beim Beginn der Szene, nicht beim Clipanfang, wenn davor Leerlauf ist); die zwei Beispiele "Man bremst nicht" (Leerlauf bis 7,5 s, Sturz 10 s, Reaktion 11,5 s) und Mew (Ziehen ist im Bild, muss im Fenster liegen); Kurztitel 2 bis 4 Wörter, benennt den Moment, kein Zitatfetzen, nicht der Twitch-Titel, Beispiele "Koffeinfreier Kaffee", "Pizza Ananas", "Kein Spotify Premium", "Kleine Trinkpause"; Antwort nur JSON `{"<id>": {...}}`. Je Clip: Titel, Dauer, `transkript_mit_zeiten`, Spitzen als Liste in Sekunden. Zahlen nur als JSON-Zahlen akzeptieren (bool ist keine Zahl). Kurztitel über `kurztitel_saeubern`; ungültig, wenn "Moment", "…", nicht 2 bis 4 Wörter oder gleich dem Twitch-Titel (ohne Groß/Klein).

- [ ] **Step 4: Tests grün** (`pytest -q`)

- [ ] **Step 5: Commit** (`feat: Momentbewertung durch das Sprachmodell`)

---

### Task 3: Schnittfenster und Einpassen der Gesamtlänge (`clips/fenster.py`)

**Files:**
- Create: `clips/fenster.py`
- Test: `tests/test_fenster.py`

**Interfaces:**
- Consumes: `moment.Bewertung`, `untertitel.Wort`.
- Produces:
  - `@dataclass(frozen=True) class Grenzen: start: float; ende: float; kontext_start: float; reaktion_ende: float; dauer: float` (start/ende = Grundfenster).
  - `grundfenster(b: Bewertung, woerter: list[Wort], dauer: float) -> Grenzen | None`: Start = Beginn des Wortes, das bei `kontext_start` läuft oder als letztes davor beginnt (höchstens 1,0 s früher, sonst `kontext_start`); Ende = `min(dauer, reaktion_ende + 1.0)`, auf das Ende des dort laufenden Wortes verlängert (höchstens 1,0 s, nie über `dauer`). `None`, wenn das Fenster länger als 25 s wäre.
  - `einpassen(grenzen: list[Grenzen], min_gesamt: float = 61.5, max_gesamt: float = 89.8) -> list[tuple[float, float]] | None` nach Spec, Abschnitt "Gesamtlänge einpassen", Schritte 2 und 3 sowie Kürzen; Teil 4 bis 25 s; `None`, wenn das Ziel nicht erreichbar ist. (61,5 und 89,8 übernehmen den Puffer aus `ranking._gesamt_einpassen`.)

- [ ] **Step 1: Failing tests schreiben**

```python
def b(ks, m, re): return Bewertung(8, True, "x", "Kurz Titel", None, ks, m, re, "")

def test_grundfenster_an_wortgrenzen():
    w = [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0), Wort("Gott!", 11.9, 12.4), Wort("Was", 13.9, 14.2)]
    g = grundfenster(b(7.6, 10.0, 13.0), w, 21.0)
    assert (g.start, g.ende) == (7.5, 14.2)

def test_grundfenster_nie_ueber_dauer():
    g = grundfenster(b(2.0, 5.0, 20.5), [], 21.0)
    assert g.ende == 21.0

def test_grundfenster_zu_lang_none():
    assert grundfenster(b(0.0, 10.0, 26.0), [], 40.0) is None

def test_einpassen_schon_im_ziel_unveraendert(): ...

def test_einpassen_verlaengert_erst_vorn_dann_hinten():
    gs = [Grenzen(5.0, 15.0, 5.0, 14.0, 30.0)] * 5          # Summe 50
    f = einpassen(gs)
    assert 61.5 <= sum(e - s for s, e in f) <= 89.8
    assert all(e <= 15.0 + 1e-9 for _, e in f)               # 11,5 s fehlen, vorn reicht (5 x 5 s)

def test_einpassen_hinten_hoechstens_zwei_sekunden():
    gs = [Grenzen(0.0, 10.0, 0.0, 9.0, 30.0)] * 5          # vorn kein Platz, Summe 50
    assert einpassen(gs) is None                             # hinten nur 5 x 2 s = 60 < 61,5

def test_einpassen_kuerzt_nie_vor_reaktion_ende_und_nie_hinter_kontext_start():
    gs = [Grenzen(0.0, 22.0, 3.0, 20.0, 30.0)] * 5          # Summe 110
    f = einpassen(gs)
    assert all(s <= 3.0 + 1e-9 and e >= 20.0 - 1e-9 for s, e in f)
    assert sum(e - s for s, e in f) <= 89.8

def test_einpassen_zu_lang_unmoeglich_none():
    gs = [Grenzen(0.0, 21.0, 0.0, 20.0, 30.0)] * 5          # Kern schon 100 s
    assert einpassen(gs) is None
```

- [ ] **Step 2: FAIL** (`pytest tests/test_fenster.py -q`)
- [ ] **Step 3: Implementieren** (gleichmäßig auf offene Plätze verteilen wie `kern._angleichen`)
- [ ] **Step 4: Tests grün**
- [ ] **Step 5: Commit** (`feat: Schnittfenster aus Momentzeiten und Einpassen der Gesamtlaenge`)

---

### Task 4: Vorschlag mit Bewertung, Schwelle und stufenweisem Pool

**Files:**
- Modify: `clips/vorschlag.py` (`auswaehlen`, `lauf`, `analyse_echt`, `main`, `GESPEICHERT`, Konstanten)
- Modify: `.github/workflows/ranking_vorschlag.yml` (Job `timeout-minutes: 90`, Schritt `timeout-minutes: 85`)
- Test: `tests/test_vorschlag.py`, `tests/test_workflow_ranking.py` (falls dort Zeitlimits geprüft werden)

**Interfaces:**
- Consumes: `moment.bewerten`, `moment.Bewertung`, `fenster.grundfenster`, `fenster.einpassen`, `fenster.Grenzen`, `erkennung.finden`, `layout.einordnen`, `kern.lautheit`, `kern.spitzen`.
- Produces (für Task 5 und 7): Kandidaten im Zustand (`plaetze`, Index 0 = Platz 5, und `ersatz`) haben zusätzlich zu `id, titel, views, thumbnail_url, dauer, kurztitel, kategorie`:
  `punkte: int, worum: str, kontext_start: float, moment: float, reaktion_ende: float, start: float, ende: float` (Grundfenster) und `layout: {"art": str, "gesichter": [[x,y,w,h], ...], "spannen": [[y0,y1], ...]}`. Das Feld `spitzen` und `gesicht` entfallen.
  `auswaehlen(kandidaten: list[dict], format: str, jahr: int | None) -> tuple[list[dict], list[dict]] | None` (Plätze Index 0 = Platz 5).
  `lauf(cfg, twitch, z, now, analysieren: Callable[[Clip], dict | None], bewerten: Callable[[list[dict]], dict[str, Bewertung] | None], melden, hinweis) -> Zustand`.
  `analyse_echt(clip, ordner) -> dict | None` liefert `dauer, woerter, spitzen, layout` (Layout wie oben) und löscht die Datei.
  `STUFE = 10`, `POOL_MAX = 40`, `SCHWELLE = 7`, `SUCHE_MAX = 12` (Kandidaten, unter denen Fünferkombinationen gesucht werden).

- [ ] **Step 1: Failing tests schreiben** (bestehende Tests `test_auswahl_gesicht_pflicht`, `test_auswahl_momente_bevorzugt_gesicht`, `test_auswahl_reihenfolge`, `test_auswahl_laenge_unmoeglich` ersetzen; die übrigen an die neue Signatur anpassen)

```python
def test_auswahl_nur_ueber_schwelle_und_verstaendlich(): ...
    # 7 Kandidaten, zwei mit punkte 6, einer verstaendlich False -> genau die 4 anderen reichen nicht -> None

def test_auswahl_plaetze_nach_punkten_platz1_zuletzt():
    p, _ = auswaehlen(k_mit_punkten([9, 7, 8, 10, 7]), "momente", None)
    assert [k["punkte"] for k in p] == [7, 7, 8, 9, 10]      # Index 0 = Platz 5

def test_auswahl_gleichstand_nach_views(): ...

def test_auswahl_jahresformat_nach_views_trotz_punkten():
    p, _ = auswaehlen(..., "meistgesehen", 2023)
    assert [k["views"] for k in p] == sorted(views)            # Platz 1 die meisten Views

def test_auswahl_tauscht_kurzen_gegen_laengeren_wenn_summe_zu_klein():
    # Top 5 nach Punkten haben Grundfenster je 8 s (vorn/hinten kein Platz), Nr. 6 hat 20 s
    # -> Ergebnis enthaelt Nr. 6, Summe einpassbar

def test_auswahl_ersatz_nur_ueber_schwelle_hoechstens_drei(): ...

def test_lauf_ohne_modell_kein_vorschlag_mit_hinweis():
    # bewerten liefert None -> kein Eintrag in z.rankings, hinweis("Ranking-Vorschlag ausgelassen: trymacs",
    #   "Sprachmodell nicht erreichbar")

def test_lauf_laedt_in_stufen_bis_genug():
    # Twitch liefert 30 Clips; die ersten 10 haben nur 3 ueber der Schwelle, die naechsten 10 genug
    # -> analysieren genau 20-mal aufgerufen, Vorschlag entsteht

def test_lauf_hoechstens_pool_max_analysen(): ...   # nie mehr als 40 Aufrufe je Streamer und Lauf

def test_lauf_speichert_neue_felder():
    e = z.rankings["trymacs-2026-12-10"]["plaetze"][0]
    assert {"punkte", "worum", "kontext_start", "moment", "reaktion_ende", "start", "ende", "layout"} <= e.keys()
    assert "spitzen" not in e and "gesicht" not in e
```

- [ ] **Step 2: FAIL** (`pytest tests/test_vorschlag.py -q`)
- [ ] **Step 3: Implementieren**

`bereit` bewertet neue Clips über `bewerten` (Gruppen macht `moment.bewerten`), baut je gültiger Bewertung `grundfenster`; Clips ohne Bewertung oder ohne Grundfenster gelten als ungeeignet (bleiben in `bekannt` als None). `allgemeiner_pool` und `jahres_auswahl` laden in Stufen von `STUFE` nach, bis `auswaehlen` ein Ergebnis liefert oder `POOL_MAX` Analysen erreicht sind; Bewertungen gelten für alle Formate des Laufs. Liefert `bewerten` beim ersten Aufruf eines Streamers `None`, endet der Streamer mit dem Hinweis aus dem Test. `auswaehlen`: Pool filtern (Schwelle, Kategorie bzw. Jahr), sortieren (Punkte absteigend, dann Views; Jahresformate nur Views), Fünferkombinationen unter den ersten `SUCHE_MAX` in Reihenfolge absteigender Punktsumme (Jahresformate: Viewsumme) prüfen, erste mit `einpassen(...) is not None` nehmen; Plätze aufsteigend sortieren (Index 0 = Platz 5); Ersatz = nächste bis zu 3 geeignete. `analyse_echt` nutzt `erkennung.finden` und `layout.einordnen` statt `gesicht.finden`. In `main` wird `bewerten` mit `cfg.llm_modelle` und `OPENROUTER_API_KEY` gebunden.

- [ ] **Step 4: Tests grün** (`pytest -q`)
- [ ] **Step 5: Commit** (`feat: Ranking-Vorschlag mit Bewertung, Schwelle und stufenweisem Pool`)

---

### Task 5: Render-Lauf mit gespeicherten Fenstern und Layout im Kopfband-Bild

**Files:**
- Modify: `clips/ranking.py` (`teile_bauen`, `lauf`), `clips/ranking_render.py` (`Teil`, `segment_filter`, Konstanten)
- Delete, falls danach ungenutzt: `clips/zuschnitt.py`, `tests/test_zuschnitt.py`, `gesicht.finden`/`gesicht.erkennen` samt Tests, `kern.kern_fenster`, `kern.laengen_verteilen`, `ranking._gesamt_einpassen` samt Tests (mit `grep -rn` prüfen)
- Test: `tests/test_ranking.py`, `tests/test_ranking_render.py`

**Interfaces:**
- Consumes: Kandidatenfelder aus Task 4, `fenster.Grenzen`, `fenster.einpassen`, `layout.Layout`, `layout.ausschnitte(..., halb=RANKING_HALB, voll=RANKING_VOLL)`.
- Produces:
  - `Teil(platz: int, quelle: Path, start: float, ende: float, kurztitel: str, art: str, ausschnitte: list[Box], woerter: list[Wort])` (Feld `crop` entfällt).
  - `KOPF = 480`; Liste und Titel liegen ganz im Kopfband.
  - `class AuswahlPasstNicht(ValueError)`, geworfen von `teile_bauen`, wenn `einpassen` None liefert oder ein Kandidat die neuen Felder nicht hat.

- [ ] **Step 1: Failing tests schreiben**

```python
def test_segment_filter_facecam_haelften_720_unter_kopfband():
    g = segment_filter(teil(art="facecam", ausschnitte=[Box(1500,700,420,280), Box(480,270,960,640)]), ...)
    assert "scale=1080:720" in g and "vstack" in g and "overlay=0:480" in g
    assert "zoompan" not in g and "if(" not in g             # kein Zoom-Ausdruck mehr

def test_segment_filter_eine_1440(): assert "scale=1080:1440" in segment_filter(teil(art="eine", ...), ...)

def test_segment_filter_breit_band_mittig_im_clipbereich():
    g = segment_filter(teil(art="breit", ausschnitte=[]), ...)
    assert "scale=1080:-2" in g and "overlay=0:480+(1440-h)/2" in g

def test_liste_und_titel_im_kopfband():
    zeilen = listen_zeilen(fuenf_teile(), 1)
    assert all(y + LISTE_GROESSE <= KOPF for y, _ in zeilen) and TITEL_Y >= 20

def test_teile_bauen_nimmt_gespeicherte_fenster_und_rechnet_nicht_neu(monkeypatch):
    # laden/transkribieren gestubbt; Summe der Grundfenster 70 s -> Teile haben genau diese start/ende
    # kern.lautheit wird nicht aufgerufen

def test_teile_bauen_nach_tausch_passt_neu_ein(): ...   # Summe 58 s mit Spielraum vorn -> 61,5..89,8

def test_teile_bauen_datei_kuerzer_als_dauer(): ...      # dateidauer 18 s statt 30 s -> kein ende > 18

def test_teile_bauen_alter_eintrag_ohne_felder_wirft_auswahl_passt_nicht(): ...

def test_lauf_auswahl_passt_nicht_hinweis_und_bleibt_vorgeschlagen():
    # teile_bauen wirft AuswahlPasstNicht -> r["status"] == "vorgeschlagen", plaetze unveraendert,
    # hinweis-Text == "Auswahl passt nicht in 61 bis 90 s, anderen Ersatz wählen"
```

- [ ] **Step 2: FAIL**
- [ ] **Step 3: Implementieren**

`segment_filter`: Hintergrund wie heute (unscharf, abgedunkelt, 1080x1920), darauf der Clip je Art (facecam/zwei: zwei Crops auf 1080x720, `vstack`; eine: ein Crop auf 1080x1440; breit: ganzes Bild `scale=1080:-2` mittig im Clipbereich) bei y 480 überlagert, dann Titel und Liste per drawtext. Titel bei `TITEL_Y`, Listenzeilen so verteilt, dass fünf Zeilen samt Titel in 480 px passen (Größen frei, Spec "Dem Bauenden überlassen"). Untertitel (nur wenn `einblenden()`) in der Mitte des Clipbereichs. `teile_bauen`: je Kandidat laden, `transkribieren` (nur für Untertitel nötig: nur wenn `einblenden()`, sonst `[]`), echte Dauer messen, `Grenzen` aus gespeicherten Feldern mit `dauer=min(k["dauer"], dateidauer)` und Grundfenster auf diese Dauer begrenzt, `einpassen`, Layout aus `k["layout"]` zurückbauen, `ausschnitte` mit Rankinggrößen bei der echten Auflösung. `lauf`: `AuswahlPasstNicht` abfangen wie andere Fehler, aber mit dem festen Hinweistext.

- [ ] **Step 4: Tests grün** (`pytest -q`), danach toten Code entfernen und erneut `pytest -q`
- [ ] **Step 5: Commit** (`feat: Ranking-Render mit gespeicherten Fenstern, Kopfband und Einzelclip-Layout ohne Zoom`)

---

### Task 6: Einzelclips beginnen beim Moment

**Files:**
- Modify: `clips/bauen.py` (`bauen`, `Gebaut`), `clips/schnitt.py` (`rendern`, `_ffmpeg_befehl`-Aufruf)
- Test: `tests/test_bauen.py`, `tests/test_schnitt.py`

**Interfaces:**
- Consumes: `moment.bewerten(..., frist_s=EINZEL_FRIST_S)`, `kern.lautheit`, `kern.spitzen`.
- Produces: `rendern(..., start: float = 0.0)` schneidet mit `-ss start` vor dem Eingang; `Gebaut(pfad, layout, ueberschrift, start: float = 0.0)`; `einzel_start(b: Bewertung | None, woerter: list[Wort], dauer: float) -> float` in `clips/bauen.py`; `EINZEL_FRIST_S = 45`, `MIN_SCHNITT_S = 1.5`, `MIN_REST_S = 8.0`.

- [ ] **Step 1: Failing tests schreiben**

```python
def test_einzel_start_an_wortgrenze():
    w = [Wort("Wir", 7.5, 7.7), Wort("sind", 7.9, 8.0)]
    assert einzel_start(bew(kontext_start=7.6), w, 21.0) == 7.5

def test_einzel_start_kleiner_schnitt_entfaellt(): assert einzel_start(bew(kontext_start=1.2), [], 21.0) == 0.0
def test_einzel_start_rest_unter_acht_entfaellt(): assert einzel_start(bew(kontext_start=14.0), [], 21.0) == 0.0
def test_einzel_start_ohne_bewertung_null(): assert einzel_start(None, [], 21.0) == 0.0

def test_bauen_reicht_start_an_rendern(stuetzen, monkeypatch, tmp_path): ...   # fake bewerten -> rendern bekommt start=7.5
def test_bauen_bewerten_fehler_kein_schnitt_typ_auf_stderr(stuetzen, monkeypatch, tmp_path, capsys): ...
def test_bauen_untertitel_zeiten_um_start_verschoben(stuetzen, monkeypatch, tmp_path):
    # einblenden an, start 7.5 -> ass_text mit versatz=7.5 aufgerufen

def test_rendern_start_setzt_ss_vor_eingang(monkeypatch, tmp_path):
    # erster ffmpeg-Befehl enthaelt ["-ss", "7.500", "-i", ...] in dieser Reihenfolge
```

- [ ] **Step 2: FAIL**
- [ ] **Step 3: Implementieren** (Bewertung für einen Clip über `moment.bewerten([clip])`, Ausnahme abfangen wie bei der Überschrift; Layout-Erkennung bleibt auf dem ganzen Clip; Start im Zustand mitspeichern, wo `bauen`s Ergebnis heute in den Zustand geht, Feld `start`)
- [ ] **Step 4: Zeitlimits prüfen:** der zusätzliche Modellaufruf kostet je Einzelclip bis zu 45 s. `timeout-minutes` in `.github/workflows/suche.yml`, `abend.yml`, `archiv.yml` gegen die Zahl der Clips je Lauf rechnen und bei Bedarf um die Summe erhöhen; im Commit nennen.
- [ ] **Step 5: Tests grün** (`pytest -q`)
- [ ] **Step 6: Commit** (`feat: Einzelclips beginnen beim Moment`)

---

### Task 7: Vorschlagsseite zeigt Worum und Punkte, altes Ranking verwerfen

**Files:**
- Modify: `worker/src/index.js` (`zeile`, `statusSeite`), `clips/upload.py` (`lauf` je Clip), `clips/vorschlag.py` (`verbraucht` unverändert prüfen)
- Create: `tools/ranking_verwerfen.py`
- Test: `worker/test/worker.test.mjs`, `tests/test_upload.py`, `tests/test_ranking_verwerfen.py`

**Interfaces:**
- Produces: `verwerfen(z: Zustand, ranking_id: str) -> bool` in `tools/ranking_verwerfen.py` (setzt `z.rankings[id]["status"] = "verworfen"` und, falls vorhanden, `z.clips["r-" + id]["status"] = "verworfen"`; Rückgabe False, wenn die ID fehlt). Aufruf: `python tools/ranking_verwerfen.py <zustand_ordner> <ranking_id>`.

- [ ] **Step 1: Failing tests schreiben**

```js
test("Vorschlagsseite zeigt worum und Punkte je Platz und Ersatz", ...)
  // Ranking mit plaetze[0] = {worum: "Max stürzt vom Roller", punkte: 8, ...}
  // HTML enthaelt "Max stürzt vom Roller" und "8/10"; Ersatz-Option enthaelt "8/10"
test("alter Eintrag ohne worum und punkte rendert ohne undefined", ...)
test("verworfenes Ranking zeigt Hinweis statt Formular", ...)  // "Dieses Ranking wurde verworfen."
```

```python
def test_upload_verworfen_wird_nicht_hochgeladen():
    # z.clips["r-x"]["status"] = "verworfen" -> upload nie aufgerufen, hinweis("Verworfen", titel), "erledigt"

def test_verwerfen_setzt_status_und_gibt_clips_frei():
    assert verwerfen(z, "trymacs-2026-12-09") is True
    assert vorschlag.verbraucht(z) == set()
```

- [ ] **Step 2: FAIL** (`pytest -q`, `cd worker && node --test`)
- [ ] **Step 3: Implementieren** (Text zum Ersatz: `Ersatz: <kurztitel> (8/10, 1234 Views)`; Punkte nur anzeigen, wenn eine Zahl vorhanden ist; `esc` für `worum`)
- [ ] **Step 4: Tests grün** (beide Suiten)
- [ ] **Step 5: Commit** (`feat: Vorschlagsseite mit Worum und Punkten, Rankings verwerfen`)

---

### Task 8: Probelauf-Werkzeug für Rankings

**Files:**
- Create: `tools/ranking_probe.py`
- Test: `tests/test_ranking_probe.py` (nur die reinen Teile)

**Interfaces:**
- Consumes: `vorschlag.analyse_echt`, `moment.bewerten`, `fenster.grundfenster`, `fenster.einpassen`, `ranking.teile_bauen`, `ranking_render.rendern_ranking`, `tools/beispiele._ffmpeg_auf_pfad`.
- Produces: Aufruf `python tools/ranking_probe.py <ausgabeordner> <clip_id>...` (genau 5 IDs für ein Video, sonst nur Bewertung). Schreibt `bewertung.txt` (je Clip: Titel, Punkte, verständlich, worum, Kurztitel, kontext_start, moment, reaktion_ende, Grundfenster), bei 5 Clips `ranking.mp4` und je Platz ein Standbild `platz<N>.png` aus der Mitte des Teils. `bericht(zeilen: list[dict]) -> str` formatiert `bewertung.txt`.

- [ ] **Step 1: Failing test** (`test_bericht_enthaelt_alle_felder`)
- [ ] **Step 2: FAIL**
- [ ] **Step 3: Implementieren** (Clip-Daten über die Twitch-API wie `tools/beispiele.py`; Auswahl der fünf in der übergebenen Reihenfolge, Platz 5 zuerst; `OPENROUTER_API_KEY` aus der Umgebung, nie ausgeben)
- [ ] **Step 4: Tests grün** (`pytest -q`)
- [ ] **Step 5: Commit** (`chore: Probelauf-Werkzeug fuer Rankings`)

---

### Nach den Aufgaben (Controller, kein Subagent)

1. Probelauf lokal mit den fünf Clips vom 09.12. (IDs aus `rankings.json` im Zweig `zustand`, Ranking `trymacs-2026-12-09`) und "Man bremst nicht" (StormyGoldenPlumberKevinTurtle-9QYvT3DX5HapfnnM) sowie "nooreax kommt" (SlickLittleSharkEleGiggle-8z9A-l-CJzAY6-Kj) über `tools/beispiele.py`. Abnahme laut Spec prüfen (Lob an Korko schwach, Mew-Ziehen im Fenster, digger was endet kurz nach der Reaktion, Man bremst nicht beginnt bei 7 bis 9 s, nooreax unten Bildmitte). Liegt das Mew-Fenster trotz Prompt falsch, entscheidet der Controller über die optionale Bildeingabe (Spec, "Bildereignisse") als eigene Fix-Runde.
2. Standbilder an Gunnar (SendUserFile).
3. Schluss-Review (`architektur-review`) plus Codex `adversarial-review` gegen den Merge-Base.
4. Merge in main nur nach Frage an Gunnar; danach `tools/ranking_verwerfen.py` auf den Zustand für `trymacs-2026-12-09` anwenden und mit `tools/zustand_push.sh` pushen, `ranking_vorschlag` einmal von Hand starten (`gh workflow enable` erst nach Gunnars Urteil).
