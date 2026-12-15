"""Ranking rendern: Auswahl aus der Freigabeseite zu einem Video bauen, buchen, melden."""

import copy
import json
import re
import signal
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import requests

from clips import bauen as bauen_modul
from clips import layout as layout_modul
from clips import ntfy, ranking_render, speicher, zustand
from clips.fenster import MIN_GESAMT_STANDARD, Grenzen, einpassen
from clips.gesicht import Box
from clips.modell import Clip
from clips.ranking_render import Teil, dateidauer, kurztitel_saeubern
from clips.signatur import freigabe_url
from clips.suche import hinweis_senden, umgebung_oder_ende
from clips.untertitel import einblenden, transkribieren
from clips.zustand import Zustand

PLAETZE = 5
KURZTITEL_MAX = 32
MIN_GESAMT = 61.0
MAX_GESAMT = 90.0
ID_MUSTER = re.compile(r"[A-Za-z0-9_-]+")
STEUERZEICHEN = re.compile(r"[\x00-\x1f\x7f-\x9f]")
NEUE_FELDER = ("kontext_start", "reaktion_ende", "start", "ende", "dauer", "layout")
ENV_NAMEN = ("NTFY_KANAL", "FREIGABE_SECRET", "WORKER_URL", "GITHUB_REPOSITORY", "ZUSTAND_DIR")


def _grenze_text(min_gesamt: float | None) -> str:
    """Untergrenze der Gesamtlaenge fuer Meldungen: 61,5 gilt als 61, der Kurzrueckfall als 30."""
    return str(int(min_gesamt or MIN_GESAMT))


def hinweis_passt_nicht(min_gesamt: float | None) -> str:
    return f"Auswahl passt nicht in {_grenze_text(min_gesamt)} bis 90 s, anderen Ersatz wählen"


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


class AuswahlPasstNicht(ValueError):
    """Die gewaehlten Fenster lassen sich nicht auf die Gesamtlaenge des Rankings einpassen (61 bis 90 s,
    im Kurzrueckfall ab 30 s), oder ein Eintrag ist alt."""


def _layout(k: dict) -> layout_modul.Layout:
    roh = k["layout"]
    return layout_modul.Layout(
        art=roh["art"],
        gesichter=tuple(Box(*g) for g in roh.get("gesichter", [])),
        spannen=tuple((y0, y1) for y0, y1 in roh.get("spannen", [])),
    )


LADE_LIMIT = 60.0


def _asset_laden(url: str, ziel: Path, http=None, limit: float = LADE_LIMIT) -> None:
    """Laedt ein Best-of-Segment (Release-Asset) in eine Datei. Jeder Fehler wird zu DownloadFehler,
    eine halbe Datei bleibt nie liegen. Die Meldung nennt weder URL-Parameter noch Header."""
    http = http or requests
    ziel = Path(ziel)
    ende = time.monotonic() + limit
    try:
        with http.get(url, stream=True, timeout=limit) as antwort:
            if antwort.status_code != 200:
                raise bauen_modul.DownloadFehler(f"Asset-Download fehlgeschlagen: HTTP {antwort.status_code}")
            with open(ziel, "wb") as datei:
                for block in antwort.iter_content(chunk_size=1 << 20):
                    if time.monotonic() > ende:
                        raise bauen_modul.DownloadFehler("Asset-Download fehlgeschlagen: Zeitlimit")
                    datei.write(block)
    except bauen_modul.DownloadFehler:
        ziel.unlink(missing_ok=True)
        raise
    except Exception as fehler:
        ziel.unlink(missing_ok=True)
        raise bauen_modul.DownloadFehler(
            f"Asset-Download fehlgeschlagen: {type(fehler).__name__}"
        ) from None


def _platz_laden(k: dict, clip: Clip, ordner: Path, lader=None) -> Path:
    if k.get("quelle") != "youtube":
        return bauen_modul.laden(clip, ordner)
    if not k.get("asset_url"):
        raise bauen_modul.DownloadFehler(f"Best-of-Platz {k['id']} ohne asset_url")
    pfad = ordner / f"{k['id']}-roh.mp4"
    (lader or _asset_laden)(k["asset_url"], pfad)
    return pfad


def teile_bauen(auswahl: list[dict], ranking: dict, ordner: Path, lader=None) -> list[Teil]:
    """Je Platz laden, die gespeicherten Fenster auf die Gesamtlaenge einpassen, Layout aufbauen.
    Wirft AuswahlPasstNicht, wenn ein Eintrag die neuen Felder nicht hat oder nichts passt.
    lader(url, ziel) ersetzt den HTTP-Download der Best-of-Assets (fuer die lokale Probe)."""
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    gewaehlt = _kandidaten(auswahl, ranking)
    for k in gewaehlt:
        if any(k.get(f) is None for f in NEUE_FELDER):
            raise AuswahlPasstNicht("Eintrag ohne gespeicherte Fenster")
    geladen = []
    grenzen: list[Grenzen] = []
    for k in gewaehlt:
        clip = Clip(
            id=k["id"], url=f"https://clips.twitch.tv/{k['id']}",
            broadcaster_login=ranking.get("login", ""), title=k.get("titel") or "",
            view_count=k.get("views") or 0, created_at=datetime.fromtimestamp(0, timezone.utc),
            duration=k["dauer"], video_id=None, vod_offset=None,
            thumbnail_url=k.get("thumbnail_url") or "",
        )
        pfad = _platz_laden(k, clip, ordner, lader)
        woerter = transkribieren(pfad) if einblenden() else []
        # Die Datei kann kuerzer sein als die Twitch-Dauer: Fenster nie ueber das echte Ende hinaus.
        echt = min(k["dauer"], dateidauer(pfad))
        ende = min(k["ende"], echt)
        grenzen.append(Grenzen(
            start=min(k["start"], ende), ende=ende,
            kontext_start=min(k["kontext_start"], echt),
            reaktion_ende=min(k["reaktion_ende"], echt), dauer=echt,
        ))
        geladen.append((pfad, woerter))
    min_gesamt = ranking.get("min_gesamt", 61.5)
    fenster = einpassen(grenzen, min_gesamt=min_gesamt, verlaengern_bis=MIN_GESAMT_STANDARD)
    if fenster is None:
        raise AuswahlPasstNicht(f"Fenster passen nicht auf {_grenze_text(min_gesamt)} bis 90 s")
    teile: list[Teil] = []
    for platz, a, k, (pfad, woerter), (start, ende) in zip(
        range(PLAETZE, 0, -1), auswahl, gewaehlt, geladen, fenster
    ):
        breite, hoehe = _aufloesung(pfad)
        lay = _layout(k)
        boxen = layout_modul.ausschnitte(
            lay, breite, hoehe, halb=layout_modul.RANKING_HALB, voll=layout_modul.RANKING_VOLL
        )
        teile.append(Teil(
            platz=platz, quelle=pfad, start=start, ende=ende,
            kurztitel=kurztitel_saeubern(a["kurztitel"]), art=lay.art, ausschnitte=boxen,
            woerter=woerter,
        ))
    return teile


def _bestof_verbrauchen(z: Zustand, plaetze: list[dict]) -> None:
    """Best-of-Plaetze: Segment und Video im Index als verwendet markieren."""
    for k in plaetze:
        if k.get("quelle") != "youtube":
            continue
        eintrag = z.bestof.get(k.get("video"))
        if not eintrag:
            continue
        for seg in eintrag.get("segmente", []):
            if seg.get("id") == k["id"]:
                seg["verwendet"] = True
        eintrag["status"] = "verwendet"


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
    if r.get("status") == "verworfen":
        sagen(f"Ranking verworfen: {r.get('titel', ranking_id)}", "Ranking verworfen, nichts getan")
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
            min_gesamt = r.get("min_gesamt")
            untergrenze = min_gesamt - 0.5 if min_gesamt else MIN_GESAMT
            if not untergrenze <= dauer <= MAX_GESAMT:
                zurueck("fehler")
                sagen(
                    f"Ranking fehlgeschlagen: {ranking_id}",
                    f"Dauer {dauer:.0f} s liegt ausserhalb von {_grenze_text(min_gesamt)} bis 90 s",
                )
                return z
            url = hochladen(ziel)
            hochgeladen = True
        except AuswahlPasstNicht:
            zurueck("vorgeschlagen")
            sagen(f"Ranking fehlgeschlagen: {ranking_id}", hinweis_passt_nicht(r.get("min_gesamt")))
            return z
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
    _bestof_verbrauchen(z, neue_plaetze)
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
