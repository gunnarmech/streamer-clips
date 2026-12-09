"""Taeglicher Ranking-Vorschlag: Kandidaten sammeln, analysieren, Format waehlen, melden."""

import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from clips import bauen as bauen_modul
from clips import gesicht, ntfy, sprachmodell, zustand
from clips.config import Config, load_config
from clips.kern import kern_fenster, laengen_verteilen, lautheit, spitzen
from clips.modell import Clip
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
POOL_ALLGEMEIN = 20  # so viele Clips werden fuer Kategorie- und Momente-Formate analysiert
POOL_JAHR = PLAETZE + MAX_ERSATZ
KERN_LAENGE = 12.0
TEXT_MAX = 600
GESPEICHERT = (
    "id", "titel", "views", "thumbnail_url", "dauer", "kurztitel", "kategorie",
    "start", "ende", "spitzen", "gesicht",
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


def _zoomfaehig(k: dict) -> bool:
    return bool(k.get("gesicht")) and bool(k.get("spitzen"))


def auswaehlen(
    kandidaten: list[dict], format: str, jahr: int | None
) -> tuple[list[dict], list[dict]] | None:
    if format in sprachmodell.KATEGORIEN:
        pool = [k for k in kandidaten if k.get("kategorie") == format]
    elif format == "momente":
        pool = list(kandidaten)
    else:
        # "jahr" ist nur im Lauf gesetzt; ohne Angabe gilt der Kandidat als passend.
        pool = [k for k in kandidaten if k.get("jahr", jahr) == jahr]
    pool.sort(key=lambda k: -k["views"])
    if format == "momente":
        pool.sort(key=lambda k: k.get("gesicht") is None)  # stabil: Gesicht zuerst, je Gruppe nach Views
    if len(pool) < PLAETZE:
        return None
    plaetze, rest = pool[:PLAETZE], pool[PLAETZE:]
    if not any(_zoomfaehig(k) for k in plaetze):
        extra = next((k for k in rest if _zoomfaehig(k)), None)
        if extra is not None:
            schwaechster = min(plaetze, key=lambda k: k["views"])
            plaetze[plaetze.index(schwaechster)] = extra
            rest.remove(extra)
            rest.append(schwaechster)
    plaetze.sort(key=lambda k: k["views"])
    ersatz = sorted(rest, key=lambda k: -k["views"])[:MAX_ERSATZ]
    verteilt = laengen_verteilen(
        [k["dauer"] for k in plaetze], [k["ende"] - k["start"] for k in plaetze]
    )
    if verteilt is None:
        return None
    return plaetze, ersatz


def _gespeichert(k: dict) -> dict:
    return {feld: k.get(feld) for feld in GESPEICHERT}


def meldung_vorschlag(eintrag: dict) -> tuple[str, str]:
    return f"Ranking-Vorschlag: {eintrag['titel']}", "5 Clips, tippen zum Anpassen und Rendern"


def lauf(
    cfg: Config, twitch, z: Zustand, now: datetime,
    analysieren: Callable[[Clip], dict | None],
    einschaetzen: Callable[[list[dict]], dict[str, dict]],
    melden: Callable[[str, dict], None],
    hinweis: Callable[[str, str], None],
) -> Zustand:
    heute = tag(now)

    def fuer_streamer(s) -> None:
        if any(
            r.get("login") == s.login and r.get("erstellt") and tag(datetime.fromisoformat(r["erstellt"])) == heute
            for r in z.rankings.values()
        ):
            return
        user_id = twitch.user_id(s.login)
        belegt = verbraucht(z)
        bekannt: dict[str, dict | None] = {}

        def unverbraucht(von: datetime, bis: datetime) -> list[Clip]:
            clips = twitch.clips(user_id, s.login, von, bis, limit=100)
            return sorted((c for c in clips if c.id not in belegt), key=lambda c: -c.view_count)

        def bereit(clips: list[Clip]) -> list[dict]:
            neu: list[dict] = []
            for c in clips:
                if c.id in bekannt:
                    continue
                try:
                    a = analysieren(c)
                except Exception as fehler:
                    # Ein kaputter Clip darf den Vorschlag nicht kippen; Logzeile ohne Inhalte.
                    print(f"Analyse fehlgeschlagen: {c.id}: {type(fehler).__name__}", file=sys.stderr)
                    a = None
                if a is None:
                    bekannt[c.id] = None
                    continue
                bekannt[c.id] = {
                    "id": c.id, "titel": c.title, "views": c.view_count,
                    "thumbnail_url": c.thumbnail_url, "dauer": a["dauer"],
                    "start": a["start"], "ende": a["ende"], "spitzen": a["spitzen"],
                    "gesicht": a["gesicht"], "text": a.get("text", ""),
                    "jahr": c.created_at.year,
                }
                neu.append(bekannt[c.id])
            if neu:
                for clip_id, e in einschaetzen(neu).items():
                    if bekannt.get(clip_id) is not None:
                        bekannt[clip_id]["kategorie"] = e.get("kategorie")
                        bekannt[clip_id]["kurztitel"] = e.get("kurztitel")
            return [bekannt[c.id] for c in clips if bekannt[c.id] is not None]

        def fenster(jahr: int) -> tuple[datetime, datetime]:
            return (
                datetime(jahr, 1, 1, tzinfo=timezone.utc),
                min(datetime(jahr + 1, 1, 1, tzinfo=timezone.utc), now),
            )

        allgemein: list[dict] | None = None

        def allgemeiner_pool() -> list[dict]:
            nonlocal allgemein
            if allgemein is None:
                clips: list[Clip] = []
                jahr = now.year
                while len(clips) < POOL_ALLGEMEIN and jahr >= UNTERGRENZE_JAHR:
                    clips += unverbraucht(*fenster(jahr))
                    jahr -= 1
                allgemein = bereit(clips[:POOL_ALLGEMEIN])
            return allgemein

        def jahres_auswahl(format: str):
            jahr = now.year if format == "meistgesehen" else now.year - 2
            while jahr >= UNTERGRENZE_JAHR:
                clips = unverbraucht(*fenster(jahr))
                if len(clips) >= PLAETZE:
                    ergebnis = auswaehlen(bereit(clips[:POOL_JAHR]), format, jahr)
                    if ergebnis is not None:
                        return ergebnis, jahr
                jahr -= 1
            return None

        gewaehlt = None
        for f in _reihenfolge(z, s.login):
            if f in JAHRESFORMATE:
                treffer = jahres_auswahl(f)
                ergebnis, jahr = treffer if treffer else (None, None)
            else:
                ergebnis, jahr = auswaehlen(allgemeiner_pool(), f, None), None
            if ergebnis is not None:
                gewaehlt = (f, jahr, ergebnis)
                break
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
            "teil": teil, "jahr": jahr, "status": "vorgeschlagen",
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


def analyse_echt(clip: Clip, ordner: Path) -> dict | None:
    """Laedt den Clip und bestimmt Kernfenster, Spitzen, Gesicht und Transkripttext."""
    try:
        pfad = bauen_modul.laden(clip, ordner)
    except bauen_modul.DownloadFehler:
        return None
    try:
        woerter = transkribieren(pfad)
        laut = lautheit(pfad)
        start, ende = kern_fenster(laut, woerter, clip.duration, KERN_LAENGE)
        box = gesicht.finden(pfad, start, ende)
        return {
            "start": start, "ende": ende, "dauer": clip.duration,
            "spitzen": spitzen(laut, start, ende),
            "gesicht": [box.x, box.y, box.w, box.h] if box else None,
            "text": " ".join(w.text for w in woerter)[:TEXT_MAX],
        }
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
    with tempfile.TemporaryDirectory(prefix="clips-") as tmp:
        try:
            lauf(
                cfg, twitch, z, now,
                lambda c: analyse_echt(c, Path(tmp)),
                lambda clips: sprachmodell.einschaetzen(clips, cfg.llm_modelle, schluessel),
                melden, hinweis_senden(env),
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()
