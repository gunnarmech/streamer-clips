"""Taeglicher Ranking-Vorschlag: Kandidaten sammeln, analysieren, Format waehlen, melden."""

import os
import sys
import tempfile
from itertools import combinations
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from clips import bauen as bauen_modul
from clips import bild, erkennung, layout as layout_modul, moment, ntfy, sprachmodell, zustand
from clips.config import Config, load_config
from clips.fenster import Grenzen, einpassen, grundfenster
from clips.kern import lautheit, spitzen
from clips.modell import Clip
from clips.moment import Bewertung
from clips.signatur import ranking_url
from clips.suche import CONFIG_PFAD, ENV_NAMEN, hinweis_senden, umgebung_oder_ende
from clips.twitch import Twitch
from clips.untertitel import transkribieren
from clips.zustand import Zustand, tag

# Reihenfolge = Vorrang beim Reihum.
FORMATE = ("rage", "lost", "lachflash", "fails", "momente", "meistgesehen", "vergessen")
JAHRESFORMATE = ("meistgesehen", "vergessen")
UNTERGRENZE_JAHR = 2016
PLAETZE = 5
MAX_ERSATZ = 3
STUFE = 10  # so viele neue Clips werden je Stufe analysiert und bewertet
BILD_MAX = STUFE  # so viele der bewerteten Clips je Stufe werden per Bild geprueft (alle der Stufe)
POOL_MAX = 40  # hoechstens so viele Analysen je Streamer und Lauf
SCHWELLE = 7  # ab dieser Punktzahl kommt ein Clip in Frage
SUCHE_MAX = 12  # unter so vielen Kandidaten werden Fuenferkombinationen gesucht
GESPEICHERT = (
    "id", "titel", "views", "thumbnail_url", "dauer", "kurztitel", "kategorie",
    "punkte", "worum", "kontext_start", "moment", "reaktion_ende", "start", "ende", "layout",
    "quelle", "video", "offset", "heat", "asset_url",
)

_TITEL = {
    "rage": "Top 5 {name} Rage Momente",
    "lost": "Top 5 {name} Lost Momente",
    "lachflash": "Top 5 {name} Lachflash Momente",
    "fails": "Top 5 {name} Fails",
    "momente": "Top 5 {name} Momente",
    "meistgesehen": "Top 5 meistgesehene {name} Clips {jahr}",
    "vergessen": "Top 5 vergessene {name} Clips {jahr}",
}


def quelle_heute(cfg: Config, z: Zustand, login: str) -> str:
    """"bestof" oder "twitch". Bei "beide" gilt das Gegenteil der Quelle des letzten Rankings
    dieses Streamers (fehlt das Feld quelle, gilt twitch). Ohne Best-of-Quellen immer twitch."""
    streamer = next((s for s in cfg.streamers if s.login == login), None)
    if streamer is not None and not streamer.bestof_quellen:
        return "twitch"
    if cfg.ranking_quelle in ("bestof", "twitch"):
        return cfg.ranking_quelle
    eigene = [r for r in z.rankings.values() if r.get("login") == login]
    letzte = (max(eigene, key=lambda r: r.get("erstellt", "")).get("quelle") or "twitch") if eigene else "twitch"
    return "twitch" if letzte == "bestof" else "bestof"


def formattitel(format: str, name: str, teil: int, jahr: int | None) -> str:
    titel = _TITEL[format].format(name=name, jahr=jahr)
    if format not in JAHRESFORMATE and teil >= 2:
        titel += f" Teil {teil}"
    return titel


def verbraucht(z: Zustand) -> set[str]:
    """Clip-IDs aus Rankings, die gerendert werden oder schon gerendert sind."""
    ids: set[str] = set()
    for r in z.rankings.values():
        if r.get("status") in ("rendern", "fertig"):
            ids.update(k["id"] for k in r.get("plaetze", []) + r.get("ersatz", []))
    return ids


def _reihenfolge(z: Zustand, login: str) -> list[str]:
    """Alle Formate, beginnend nach dem zuletzt vorgeschlagenen dieses Streamers."""
    eigene = [r for r in z.rankings.values() if r.get("login") == login and r.get("format") in FORMATE]
    if not eigene:
        return list(FORMATE)
    letztes = max(eigene, key=lambda r: r.get("erstellt", ""))["format"]
    i = FORMATE.index(letztes)
    return list(FORMATE[i + 1:] + FORMATE[:i + 1])


def naechstes_format(z: Zustand, login: str, voll: dict[str, bool]) -> str | None:
    return next((f for f in _reihenfolge(z, login) if voll.get(f)), None)


def _grenzen(k: dict) -> Grenzen:
    return Grenzen(k["start"], k["ende"], k["kontext_start"], k["reaktion_ende"], k["dauer"])


def auswaehlen(
    kandidaten: list[dict], format: str, jahr: int | None
) -> tuple[list[dict], list[dict]] | None:
    """Fuenf Clips, deren Fenster sich auf die Rankinglaenge einpassen lassen, plus Ersatz.

    Plaetze aufsteigend: Index 0 ist Platz 5, der letzte Platz 1."""
    pool = [k for k in kandidaten if k["punkte"] >= SCHWELLE and k.get("verstaendlich", True)]
    if format in sprachmodell.KATEGORIEN:
        pool = [k for k in pool if k.get("kategorie") == format]
    elif format in JAHRESFORMATE:
        # "jahr" ist nur im Lauf gesetzt; ohne Angabe gilt der Kandidat als passend.
        pool = [k for k in pool if k.get("jahr", jahr) == jahr]
    nach_jahr = format in JAHRESFORMATE

    def rang(k: dict) -> tuple:
        return (-k["views"],) if nach_jahr else (-k["punkte"], -k["views"])

    pool.sort(key=rang)
    if len(pool) < PLAETZE:
        return None
    suche = pool[:SUCHE_MAX]

    def summe(kombi: tuple[int, ...]) -> tuple:
        views = sum(suche[i]["views"] for i in kombi)
        if nach_jahr:
            return (-views, kombi)
        return (-sum(suche[i]["punkte"] for i in kombi), -views, kombi)

    for kombi in sorted(combinations(range(len(suche)), PLAETZE), key=summe):
        if einpassen([_grenzen(suche[i]) for i in kombi]) is None:
            continue
        plaetze = sorted((suche[i] for i in kombi), key=rang, reverse=True)
        ersatz = [k for i, k in enumerate(pool) if i not in kombi][:MAX_ERSATZ]
        return plaetze, ersatz
    return None


def _gespeichert(k: dict) -> dict:
    return {feld: k.get(feld) for feld in GESPEICHERT}


def meldung_vorschlag(eintrag: dict) -> tuple[str, str]:
    text = "5 Clips, tippen zum Anpassen und Rendern"
    leer = sum(1 for k in eintrag.get("plaetze", []) if not k.get("kurztitel"))
    if leer:
        text += f", {leer} Plaetze ohne Kurztitel"
    return f"Ranking-Vorschlag: {eintrag['titel']}", text


def _bild_anwenden(
    bewertungen: dict[str, Bewertung], roh: dict[str, tuple[Clip, dict]],
    bildpruefen: Callable[[dict, Bewertung, object], Bewertung],
) -> dict[str, Bewertung]:
    """Prueft die besten BILD_MAX bewerteten Clips einzeln per Bild und verrechnet das Ergebnis.
    Eine Stufe hat hoechstens STUFE Clips; die Auswahl nach Punkten greift erst, wenn BILD_MAX
    kleiner als STUFE wird."""
    ergebnis = dict(bewertungen)
    beste = sorted(
        (i for i in roh if i in bewertungen),
        key=lambda i: (-bewertungen[i].punkte, -roh[i][0].view_count),
    )[:BILD_MAX]
    for clip_id in beste:
        c, a = roh[clip_id]
        eintrag = {"id": c.id, "titel": c.title, "dauer": a["dauer"], "woerter": a["woerter"],
                   "worum": bewertungen[clip_id].worum}
        ergebnis[clip_id] = bildpruefen(eintrag, bewertungen[clip_id], a.get("bilder"))
    return ergebnis


class _OhneModell(Exception):
    """Das Sprachmodell hat beim ersten Aufruf eines Streamers nichts geliefert."""


def lauf(
    cfg: Config, twitch, z: Zustand, now: datetime,
    analysieren: Callable[[Clip], dict | None],
    bewerten: Callable[[list[dict]], dict[str, Bewertung] | None],
    melden: Callable[[str, dict], None],
    hinweis: Callable[[str, str], None],
    bildpruefen: Callable[[dict, Bewertung, object], Bewertung] | None = None,
) -> Zustand:
    heute = tag(now)

    def fuer_streamer(s) -> None:
        if quelle_heute(cfg, z, s.login) == "bestof":
            return  # Best-of laeuft lokal (clips.bestof_lauf), nicht in Actions
        if any(
            r.get("login") == s.login and r.get("erstellt") and tag(datetime.fromisoformat(r["erstellt"])) == heute
            for r in z.rankings.values()
        ):
            return
        user_id = twitch.user_id(s.login)
        belegt = verbraucht(z)
        bekannt: dict[str, dict | None] = {}
        analysen = 0
        bewertet = False

        def unverbraucht(von: datetime, bis: datetime) -> list[Clip]:
            clips = twitch.clips(user_id, s.login, von, bis, limit=100)
            return sorted((c for c in clips if c.id not in belegt), key=lambda c: -c.view_count)

        def bereit(clips: list[Clip]) -> list[dict]:
            """Analysiert und bewertet die noch unbekannten Clips (im Rahmen von POOL_MAX)."""
            nonlocal analysen, bewertet
            offen = [c for c in clips if c.id not in bekannt][: max(0, POOL_MAX - analysen)]
            roh: dict[str, tuple[Clip, dict]] = {}
            for c in offen:
                analysen += 1
                try:
                    a = analysieren(c)
                except Exception as fehler:
                    # Ein kaputter Clip darf den Vorschlag nicht kippen; Logzeile ohne Inhalte.
                    print(f"Analyse fehlgeschlagen: {c.id}: {type(fehler).__name__}", file=sys.stderr)
                    a = None
                bekannt[c.id] = None
                if a is not None:
                    roh[c.id] = (c, a)
            if roh:
                bewertungen = bewerten([
                    {"id": c.id, "titel": c.title, "dauer": a["dauer"], "woerter": a["woerter"],
                     "spitzen": a["spitzen"], "streamer": s.name}
                    for c, a in roh.values()
                ])
                if bewertungen is None and not bewertet:
                    raise _OhneModell
                bewertet = True
                if bildpruefen is not None:
                    bewertungen = _bild_anwenden(bewertungen or {}, roh, bildpruefen)
                for clip_id, (c, a) in roh.items():
                    b = (bewertungen or {}).get(clip_id)
                    a.pop("bilder", None)
                    g = grundfenster(b, a["woerter"], a["dauer"]) if b is not None else None
                    if b is None or g is None:
                        continue
                    bekannt[clip_id] = {
                        "id": c.id, "titel": c.title, "views": c.view_count,
                        "thumbnail_url": c.thumbnail_url, "dauer": a["dauer"],
                        "kurztitel": b.kurztitel, "kategorie": b.kategorie,
                        "punkte": b.punkte, "verstaendlich": b.verstaendlich, "worum": b.worum,
                        "kontext_start": b.kontext_start, "moment": b.moment,
                        "reaktion_ende": b.reaktion_ende, "start": g.start, "ende": g.ende,
                        "layout": a["layout"], "jahr": c.created_at.year,
                    }
            return [bekannt[c.id] for c in clips if bekannt.get(c.id) is not None]

        def stufenweise(clips: list[Clip], format: str, jahr: int | None):
            """Laedt in Stufen nach, bis auswaehlen ein Ergebnis liefert oder nichts mehr da ist."""
            n = 0
            while True:
                n = min(n + STUFE, len(clips))
                ergebnis = auswaehlen(bereit(clips[:n]), format, jahr)
                if ergebnis is not None or n >= len(clips) or analysen >= POOL_MAX:
                    return ergebnis

        def fenster(jahr: int) -> tuple[datetime, datetime]:
            return (
                datetime(jahr, 1, 1, tzinfo=timezone.utc),
                min(datetime(jahr + 1, 1, 1, tzinfo=timezone.utc), now),
            )

        allgemein: list[Clip] | None = None

        def allgemeine_clips() -> list[Clip]:
            nonlocal allgemein
            if allgemein is None:
                clips: list[Clip] = []
                jahr = now.year
                while len(clips) < POOL_MAX and jahr >= UNTERGRENZE_JAHR:
                    clips += unverbraucht(*fenster(jahr))
                    jahr -= 1
                allgemein = clips[:POOL_MAX]
            return allgemein

        def jahres_auswahl(format: str):
            jahr = now.year if format == "meistgesehen" else now.year - 2
            while jahr >= UNTERGRENZE_JAHR and analysen < POOL_MAX:
                clips = unverbraucht(*fenster(jahr))
                if len(clips) >= PLAETZE:
                    ergebnis = stufenweise(clips, format, jahr)
                    if ergebnis is not None:
                        return ergebnis, jahr
                jahr -= 1
            return None

        gewaehlt = None
        try:
            for f in _reihenfolge(z, s.login):
                if f in JAHRESFORMATE:
                    treffer = jahres_auswahl(f)
                    ergebnis, jahr = treffer if treffer else (None, None)
                else:
                    ergebnis, jahr = stufenweise(allgemeine_clips(), f, None), None
                if ergebnis is not None:
                    gewaehlt = (f, jahr, ergebnis)
                    break
        except _OhneModell:
            hinweis(f"Ranking-Vorschlag ausgelassen: {s.login}", "Sprachmodell nicht erreichbar")
            return
        if gewaehlt is None:
            return

        format, jahr, (plaetze, ersatz) = gewaehlt
        teil = 1 + sum(
            1 for r in z.rankings.values()
            if r.get("login") == s.login and r.get("format") == format and r.get("jahr") is None
            and r.get("status") in ("rendern", "fertig")
        )
        ranking_id = f"{s.login}-{heute}"
        eintrag = {
            "login": s.login, "format": format,
            "titel": formattitel(format, s.name, teil, jahr),
            "teil": teil, "jahr": jahr, "status": "vorgeschlagen", "quelle": "twitch",
            "erstellt": now.isoformat(),
            "plaetze": [_gespeichert(k) for k in plaetze],
            "ersatz": [_gespeichert(k) for k in ersatz],
        }
        z.rankings[ranking_id] = eintrag
        try:
            melden(ranking_id, eintrag)
        except Exception as fehler:
            eintrag["status"] = "fehler"
            try:
                hinweis(
                    f"Ranking-Vorschlag fehlgeschlagen: {s.login}",
                    f"{ranking_id}: {type(fehler).__name__}: {str(fehler)[:200]}",
                )
            except Exception:
                pass

    for streamer in cfg.streamers:
        try:
            fuer_streamer(streamer)
        except Exception as fehler:
            # Twitch-API oder anderer Fehler je Streamer: ein Hinweis, die anderen laufen weiter.
            try:
                hinweis(
                    f"Ranking-Vorschlag fehlgeschlagen: {streamer.login}",
                    f"{type(fehler).__name__}: {str(fehler)[:200]}",
                )
            except Exception:
                pass
    return z


def analyse_echt(clip: Clip, ordner: Path, mit_bildern: bool = False) -> dict | None:
    """Laedt den Clip und liefert Dauer, Woerter, Lautheitsspitzen und Layout; loescht die Datei.
    Mit mit_bildern kommen die Standbilder dazu (Schluessel "bilder"; die Datei ist danach weg).
    Schlaegt das Erzeugen fehl, fehlen sie, und die Bildpruefung entfaellt fuer diesen Clip."""
    try:
        pfad = bauen_modul.laden(clip, ordner)
    except bauen_modul.DownloadFehler:
        return None
    try:
        woerter = transkribieren(pfad)
        laut = lautheit(pfad)
        gruppen, breite, hoehe = erkennung.finden(pfad)
        lay = layout_modul.einordnen(gruppen, breite, hoehe)
        bilder = None
        if mit_bildern:
            try:
                bilder = bild.standbilder(pfad, clip.duration)
            except Exception as fehler:
                print(f"Standbilder fehlgeschlagen: {clip.id}: {type(fehler).__name__}", file=sys.stderr)
        analyse = {
            "dauer": clip.duration, "woerter": woerter,
            "spitzen": spitzen(laut, 0.0, clip.duration),
            "layout": {
                "art": lay.art,
                "gesichter": [[b.x, b.y, b.w, b.h] for b in lay.gesichter],
                "spannen": [[y0, y1] for y0, y1 in lay.spannen],
            },
        }
        if bilder is not None:
            analyse["bilder"] = bilder
        return analyse
    finally:
        pfad.unlink(missing_ok=True)


def main() -> None:
    env = umgebung_oder_ende(
        "Schlaegt taeglich ein Top-5-Ranking vor und meldet es per ntfy. "
        "Optional: OPENROUTER_API_KEY, WHISPER_MODELL.",
        ENV_NAMEN,
    )
    cfg = load_config(CONFIG_PFAD)
    twitch = Twitch(env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"])
    now = datetime.now(timezone.utc)
    schluessel = os.environ.get("OPENROUTER_API_KEY") or None

    def melden(ranking_id: str, eintrag: dict) -> None:
        titel, text = meldung_vorschlag(eintrag)
        ntfy.senden(
            env["NTFY_KANAL"], titel, text,
            klick=ranking_url(env["WORKER_URL"], ranking_id, env["FREIGABE_SECRET"]),
        )

    ordner = Path(env["ZUSTAND_DIR"])
    z = zustand.laden(ordner)
    mit_bild = bool(cfg.llm_bildmodelle and schluessel)
    if not mit_bild:
        print("Bildpruefung entfaellt: keine Bildmodelle oder kein Schluessel", file=sys.stderr)

    def bildpruefen(eintrag: dict, b: Bewertung, bilder) -> Bewertung:
        return bild.verrechnen(eintrag, b, bilder, cfg.llm_bildmodelle, schluessel)[0]

    with tempfile.TemporaryDirectory(prefix="clips-") as tmp:
        try:
            lauf(
                cfg, twitch, z, now,
                lambda c: analyse_echt(c, Path(tmp), mit_bild),
                lambda clips: moment.bewerten(
                    clips, cfg.llm_modelle, schluessel, name=clips[0].get("streamer", "")
                ),
                melden, hinweis_senden(env),
                bildpruefen if mit_bild else None,
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()
