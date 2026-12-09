"""Ranking rendern: Auswahl aus der Freigabeseite zu einem Video bauen, buchen, melden."""

import copy
import json
import re
import signal
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from clips import bauen as bauen_modul
from clips import ntfy, ranking_render, speicher, zustand
from clips.gesicht import Box
from clips.kern import kern_fenster, laengen_verteilen, lautheit, spitzen
from clips.modell import Clip
from clips.ranking_render import Teil, dateidauer, kurztitel_saeubern
from clips.signatur import freigabe_url
from clips.suche import hinweis_senden, umgebung_oder_ende
from clips.untertitel import transkribieren
from clips.zuschnitt import crop_filter, grundausschnitt
from clips.zustand import Zustand

PLAETZE = 5
KURZTITEL_MAX = 32
MIN_GESAMT = 61.0
MAX_GESAMT = 90.0
ID_MUSTER = re.compile(r"[A-Za-z0-9_-]+")
STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f-\x9f]")
ENV_NAMEN = ("NTFY_KANAL", "FREIGABE_SECRET", "WORKER_URL", "GITHUB_REPOSITORY", "ZUSTAND_DIR")


def auswahl_lesen(text: str, ranking: dict) -> list[dict]:
    """Prueft die Auswahl aus dem Workflow-Input (Platz 5 bis 1). Fehler nennen nie die Eingabe."""
    try:
        roh = json.loads(text)
    except (ValueError, TypeError):
        raise ValueError("Auswahl ist kein gueltiges JSON") from None
    erlaubt = {k["id"] for k in ranking.get("plaetze", []) + ranking.get("ersatz", [])}
    if roh == [] and ranking.get("status") == "fertig":
        return []  # nur fuer "Meldung erneut senden"
    if not isinstance(roh, list) or len(roh) != PLAETZE:
        raise ValueError(f"Auswahl braucht genau {PLAETZE} Eintraege")
    ergebnis: list[dict] = []
    gesehen: set[str] = set()
    for e in roh:
        if not isinstance(e, dict) or not isinstance(e.get("clip"), str):
            raise ValueError("Auswahl-Eintrag ohne Clip-ID")
        if e["clip"] not in erlaubt:
            raise ValueError("Auswahl enthaelt einen unbekannten Clip")
        if e["clip"] in gesehen:
            raise ValueError("Auswahl enthaelt einen Clip doppelt")
        kurz = e.get("kurztitel")
        if not isinstance(kurz, str):
            raise ValueError("Auswahl-Eintrag ohne Kurztitel")
        kurz = kurz.strip()
        if not 1 <= len(kurz) <= KURZTITEL_MAX or STEUERZEICHEN.search(kurz):
            raise ValueError("Kurztitel ungueltig")
        gesehen.add(e["clip"])
        ergebnis.append({"clip": e["clip"], "kurztitel": kurz})
    return ergebnis


def _kandidaten(auswahl: list[dict], ranking: dict) -> list[dict]:
    nach_id = {k["id"]: k for k in ranking.get("plaetze", []) + ranking.get("ersatz", [])}
    return [nach_id[a["clip"]] for a in auswahl]


def _aufloesung(pfad: Path) -> tuple[int, int]:
    import av

    with av.open(str(pfad)) as container:
        strom = container.streams.video[0]
        return strom.codec_context.width, strom.codec_context.height


def _gesamt_einpassen(
    fenster: list[tuple[float, float]], dauern: list[float]
) -> list[tuple[float, float]]:
    """Kern_fenster rastet an Wortgrenzen ein und kann die Summe unter 61 s oder ueber 90 s ziehen.
    Dann werden die Fenster gleichmaessig verlaengert (erst hinten, dann vorn) oder hinten gekuerzt."""
    # Unten mehr Puffer: Bildraster und Rundung beim Schneiden kosten Bruchteile einer Sekunde.
    ziel_min, ziel_max = MIN_GESAMT + 0.5, MAX_GESAMT - 0.2
    f = [list(w) for w in fenster]
    gesamt = sum(e - s for s, e in f)
    if gesamt < ziel_min:
        rest = ziel_min - gesamt
        for _ in range(len(f) * 2):
            offen = [i for i, (s, e) in enumerate(f) if e - s < 25.0 and (s > 0.0 or e < dauern[i])]
            if rest <= 1e-9 or not offen:
                break
            anteil = rest / len(offen)
            for i in offen:
                s, e = f[i]
                plus = min(anteil, 25.0 - (e - s))
                hinten = min(plus, dauern[i] - e)
                f[i][1] = e + hinten
                vorn = min(plus - hinten, s)
                f[i][0] = s - vorn
                rest -= hinten + vorn
    elif gesamt > ziel_max:
        rest = gesamt - ziel_max
        for _ in range(len(f) * 2):
            offen = [i for i, (s, e) in enumerate(f) if e - s > 4.0]
            if rest <= 1e-9 or not offen:
                break
            anteil = rest / len(offen)
            for i in offen:
                s, e = f[i]
                minus = min(anteil, e - s - 4.0)
                f[i][1] = e - minus
                rest -= minus
    return [(s, e) for s, e in f]


def teile_bauen(auswahl: list[dict], ranking: dict, ordner: Path) -> list[Teil]:
    """Je Platz laden, Kernfenster in der verteilten Laenge, Zuschnitt und Transkript bestimmen."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    gewaehlt = _kandidaten(auswahl, ranking)
    laengen = laengen_verteilen(
        [k["dauer"] for k in gewaehlt], [k["ende"] - k["start"] for k in gewaehlt]
    )
    if laengen is None:
        raise ValueError("Laengen der Auswahl lassen sich nicht auf 61 bis 90 s verteilen")
    geladen = []
    dauern: list[float] = []
    for k, laenge in zip(gewaehlt, laengen):
        clip = Clip(
            id=k["id"], url=f"https://clips.twitch.tv/{k['id']}",
            broadcaster_login=ranking.get("login", ""), title=k.get("titel") or "",
            view_count=k.get("views") or 0, created_at=datetime.fromtimestamp(0, timezone.utc),
            duration=k["dauer"], video_id=None, vod_offset=None,
            thumbnail_url=k.get("thumbnail_url") or "",
        )
        pfad = bauen_modul.laden(clip, ordner)
        woerter = transkribieren(pfad)
        laut = lautheit(pfad)
        # Die Datei kann kuerzer sein als die Twitch-Dauer: Fenster nie ueber das echte Ende hinaus.
        echt = min(k["dauer"], dateidauer(pfad))
        dauern.append(echt)
        geladen.append((pfad, woerter, laut, kern_fenster(laut, woerter, echt, laenge)))
    fenster = _gesamt_einpassen([g[3] for g in geladen], dauern)
    teile: list[Teil] = []
    for platz, a, k, (pfad, woerter, laut, _), (start, ende) in zip(
        range(PLAETZE, 0, -1), auswahl, gewaehlt, geladen, fenster
    ):
        breite, hoehe = _aufloesung(pfad)
        box = Box(*k["gesicht"]) if k.get("gesicht") else None
        relativ = [s - start for s in spitzen(laut, start, ende) if start <= s <= ende]
        crop = crop_filter(grundausschnitt(breite, hoehe, box), box, relativ, breite, hoehe)
        teile.append(Teil(
            platz=platz, quelle=pfad, start=start, ende=ende,
            kurztitel=kurztitel_saeubern(a["kurztitel"]), crop=crop, woerter=woerter,
        ))
    return teile


def lauf(
    ranking_id: str, auswahl: list[dict], z: Zustand, now: datetime,
    teile_bauen: Callable[[list[dict], dict], list[Teil]],
    rendern: Callable[[list[Teil], str, Path], float],
    hochladen: Callable[[Path], str],
    melden: Callable[[str, str], None],
    hinweis: Callable[[str, str], None],
    ordner: Path,
) -> Zustand:
    def sagen(titel: str, text: str) -> None:
        try:
            hinweis(titel, text)
        except Exception:
            pass

    r = z.rankings.get(ranking_id)
    if r is None:
        sagen(f"Ranking fehlgeschlagen: {ranking_id}", "Ranking nicht im Zustand gefunden")
        return z
    if r.get("status") == "fertig":
        c = z.clips.get(f"r-{ranking_id}")
        if c and c.get("asset_url") and c.get("status") == "fehler":
            # Video ist hochgeladen, nur die Meldung ist gescheitert: ohne Render erneut senden.
            try:
                melden(f"Ranking fertig: {r.get('titel', ranking_id)}", f"{PLAETZE} Clips")
                c["status"] = "gemeldet"
            except Exception as fehler:
                sagen(
                    f"Meldung fehlgeschlagen: {r.get('login')}",
                    f"r-{ranking_id}: {type(fehler).__name__}: {str(fehler)[:200]}",
                )
            return z
        sagen(f"Ranking schon fertig: {r.get('titel', ranking_id)}", "Ranking schon fertig, nichts getan")
        return z

    alt_plaetze, alt_ersatz = copy.deepcopy(r.get("plaetze", [])), copy.deepcopy(r.get("ersatz", []))
    nach_id = {k["id"]: k for k in alt_plaetze + alt_ersatz}
    try:
        neue_plaetze = [dict(nach_id[a["clip"]], kurztitel=a["kurztitel"]) for a in auswahl]
    except KeyError:
        sagen(f"Ranking fehlgeschlagen: {ranking_id}", "Auswahl passt nicht zum Ranking")
        return z

    for andere_id, andere in z.rankings.items():
        if andere_id != ranking_id and andere.get("status") in ("rendern", "fertig"):
            doppelt = {a["clip"] for a in auswahl} & {k["id"] for k in andere.get("plaetze", []) + andere.get("ersatz", [])}
            if doppelt:
                sagen(
                    f"Ranking fehlgeschlagen: {ranking_id}",
                    f"Clip schon in Ranking {andere_id}, nichts gerendert",
                )
                return z

    def zurueck(status: str) -> None:
        r["status"] = status
        r["plaetze"], r["ersatz"] = alt_plaetze, alt_ersatz

    # Nur die gewaehlten fuenf gelten als verbraucht, solange gerendert wird. Der Stand "rendern"
    # wird nicht vorab gesichert: bricht der Lauf ab, bleibt im Zustandszweig der alte Stand.
    r["status"], r["plaetze"], r["ersatz"] = "rendern", neue_plaetze, []
    ziel = Path(ordner) / f"r-{ranking_id}.mp4"
    hochgeladen = False
    try:
        try:
            dauer = rendern(teile_bauen(auswahl, r), r["titel"], ziel)
            if not MIN_GESAMT <= dauer <= MAX_GESAMT:
                zurueck("fehler")
                sagen(
                    f"Ranking fehlgeschlagen: {ranking_id}",
                    f"Dauer {dauer:.0f} s liegt ausserhalb von 61 bis 90 s",
                )
                return z
            url = hochladen(ziel)
            hochgeladen = True
        except Exception as fehler:
            zurueck("vorgeschlagen")
            sagen(
                f"Ranking fehlgeschlagen: {ranking_id}",
                f"{type(fehler).__name__}: {str(fehler)[:200]}",
            )
            return z
    finally:
        # Abbruch (SIGINT, Timeout): nie auf "rendern" stehen lassen, sonst waere das Ranking
        # fuer den Worker gesperrt und die Clips verbraucht.
        if not hochgeladen and r.get("status") == "rendern":
            zurueck("vorgeschlagen")
            sagen(f"Ranking abgebrochen: {ranking_id}", "Lauf unterbrochen, Ranking wieder freigegeben")

    clip_id = f"r-{ranking_id}"
    jetzt = now.isoformat()
    z.clips[clip_id] = {
        "status": "gemeldet", "art": "ranking", "login": r.get("login"), "titel": r["titel"],
        "views": sum(k.get("views") or 0 for k in neue_plaetze),
        "erstellt": jetzt, "gemeldet_am": jetzt, "heiss": False, "moment": clip_id,
        "asset_url": url,
    }
    r["status"] = "fertig"
    try:
        melden(f"Ranking fertig: {r['titel']}", f"{dauer:.0f} s, {PLAETZE} Clips")
    except Exception as fehler:
        z.clips[clip_id]["status"] = "fehler"
        sagen(
            f"Meldung fehlgeschlagen: {r.get('login')}",
            f"{clip_id}: {type(fehler).__name__}: {str(fehler)[:200]}",
        )
    return z


def main() -> None:
    env = umgebung_oder_ende(
        "Rendert ein freigegebenes Ranking: python -m clips.ranking <ranking_id> <auswahl_json>",
        ENV_NAMEN,
    )
    if len(sys.argv) != 3 or not ID_MUSTER.fullmatch(sys.argv[1]):
        print("Nutzung: python -m clips.ranking <ranking_id> <auswahl_json>", file=sys.stderr)
        raise SystemExit(2)
    ranking_id, auswahl_text = sys.argv[1], sys.argv[2]
    ordner = Path(env["ZUSTAND_DIR"])
    z = zustand.laden(ordner)
    r = z.rankings.get(ranking_id)
    if r is None:
        print("Ranking nicht im Zustand gefunden", file=sys.stderr)
        raise SystemExit(2)
    try:
        auswahl = auswahl_lesen(auswahl_text, r)
    except ValueError as fehler:
        print(f"Auswahl ungueltig: {fehler}", file=sys.stderr)
        raise SystemExit(2)

    bisher = z.clips.get(f"r-{ranking_id}") or {}
    letzte_url: dict[str, str] = {"url": bisher["asset_url"]} if bisher.get("asset_url") else {}

    def hoch(p: Path) -> str:
        letzte_url["url"] = speicher.hochladen(p, env["GITHUB_REPOSITORY"])
        return letzte_url["url"]

    def melden(titel: str, text: str) -> None:
        url = letzte_url["url"]
        ntfy.senden(
            env["NTFY_KANAL"], titel, text, anhang=url, klick=url,
            knopf=("Freigeben", freigabe_url(env["WORKER_URL"], f"r-{ranking_id}", env["FREIGABE_SECRET"])),
        )

    # Der Runner beendet bei Abbruch mit SIGTERM: in eine Ausnahme umwandeln, damit finally greift.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    with tempfile.TemporaryDirectory(prefix="ranking-lauf-") as tmp:
        arbeit = Path(tmp)
        try:
            lauf(
                ranking_id, auswahl, z, datetime.now(timezone.utc),
                lambda a, rr: teile_bauen(a, rr, arbeit),
                lambda teile, titel, ziel: ranking_render.rendern_ranking(teile, titel, ziel),
                hoch, melden, hinweis_senden(env), arbeit,
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()
