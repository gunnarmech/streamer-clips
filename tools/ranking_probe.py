"""Probelauf fuer Rankings: bewertet Clips mit der echten Kette und baut bei fuenf ein Video.

Aufruf: python tools/ranking_probe.py <ausgabeordner> [--name <Streamer>] <clip_id>...
Bei genau fuenf IDs (Platz 5 zuerst) entstehen ranking.mp4 und platz<N>.png, sonst nur
bewertung.txt. Benoetigt TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET und OPENROUTER_API_KEY.
"""

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from beispiele import _ffmpeg_auf_pfad  # noqa: E402
from clips import bild, moment, ranking, ranking_render  # noqa: E402
from clips.config import load_config  # noqa: E402
from clips.fenster import grundfenster  # noqa: E402
from clips.modell import Clip  # noqa: E402
from clips.suche import umgebung_oder_ende  # noqa: E402
from clips.twitch import Twitch  # noqa: E402
from clips.vorschlag import analyse_echt, formattitel  # noqa: E402

PLAETZE = 5


def _bildzeile(f: bild.BildBefund | None) -> str:
    if f is None:
        return "  Bild: nicht geprueft"
    moment_text = "keiner" if f.moment is None else f.moment
    return f"  Bild: sichtbar {'ja' if f.sichtbar else 'nein'}, {f.was_man_sieht}, moment {moment_text}"


def bericht(zeilen: list[dict]) -> str:
    """Eine Gruppe Zeilen je Clip fuer bewertung.txt."""
    teile = []
    for z in zeilen:
        teile.append("\n".join([
            f"{z['id']}: {z['titel']}",
            f"  Punkte {z['punkte']}, verstaendlich {'ja' if z['verstaendlich'] else 'nein'}",
            f"  worum: {z['worum']}",
            f"  Kurztitel: {z['kurztitel']}",
            f"  kontext_start {z['kontext_start']}, moment {z['moment']}, "
            f"reaktion_ende {z['reaktion_ende']}",
            f"  Grundfenster {z['start']} bis {z['ende']}",
            *([_bildzeile(z["bild"])] if "bild" in z else []),
        ]))
    return "\n\n".join(teile) + "\n"


def optionen(argv: list[str]) -> tuple[list[str], str | None]:
    """Trennt --name <Streamer> von den Clip-IDs."""
    ids = list(argv)
    name = None
    if "--name" in ids:
        i = ids.index("--name")
        if i + 1 >= len(ids):
            raise SystemExit("--name braucht einen Streamernamen")
        name = ids[i + 1]
        del ids[i:i + 2]
    return ids, name


def probe_titel(name: str) -> str:
    """Titel wie die Produktion ihn fuer das Format momente bildet."""
    return formattitel("momente", name, 1, None)


def _clips_holen(twitch: Twitch, ids: list[str]) -> list[tuple[Clip, str]]:
    """Clip-Daten per ID, in der uebergebenen Reihenfolge, mit dem Anzeigenamen des Streamers."""
    daten = {e["id"]: e for e in twitch._get("/clips", {"id": ids})["data"]}
    fehlt = [i for i in ids if i not in daten]
    if fehlt:
        raise SystemExit(f"Clips nicht gefunden: {', '.join(fehlt)}")
    ergebnis = []
    for i in ids:
        e = daten[i]
        clip = Clip(
            id=e["id"], url=e["url"], broadcaster_login=e["broadcaster_name"].lower(),
            title=e["title"], view_count=e["view_count"],
            created_at=datetime.fromisoformat(e["created_at"].replace("Z", "+00:00")),
            duration=float(e["duration"]), video_id=e.get("video_id") or None,
            vod_offset=e.get("vod_offset"), thumbnail_url=e["thumbnail_url"],
        )
        ergebnis.append((clip, e["broadcaster_name"]))
    return ergebnis


def main(argv: list[str]) -> int:
    env = umgebung_oder_ende(__doc__, ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "OPENROUTER_API_KEY"))
    if len(argv) < 3:
        print(__doc__)
        return 2
    ids, streamer = optionen(argv[2:])
    if not ids:
        print(__doc__)
        return 2
    ordner = Path(argv[1])
    ordner.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg_auf_pfad(ordner)
    cfg = load_config(WURZEL / "streamers.yml")
    modelle, bildmodelle = cfg.llm_modelle, cfg.llm_bildmodelle
    clips = _clips_holen(Twitch(env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"]), ids)

    zeilen: list[dict] = []
    kandidaten: list[dict] = []
    for clip, clipname in clips:
        name = streamer or clipname
        a = analyse_echt(clip, ordner, mit_bildern=bool(bildmodelle))
        if a is None:
            print(f"Download fehlgeschlagen: {clip.id}", file=sys.stderr)
            continue
        roh = [{"id": clip.id, "titel": clip.title, "dauer": a["dauer"], "woerter": a["woerter"],
                "spitzen": a["spitzen"], "streamer": name}]
        b = (moment.bewerten(roh, modelle, env["OPENROUTER_API_KEY"], name=name) or {}).get(clip.id)
        befund = None
        if b is not None:
            # Derselbe Weg wie in der Produktion (clips.bild.verrechnen).
            b, befund = bild.verrechnen(
                {**roh[0], "worum": b.worum}, b, a.get("bilder"), bildmodelle,
                env["OPENROUTER_API_KEY"],
            )
        g = grundfenster(b, a["woerter"], a["dauer"]) if b is not None else None
        if b is None or g is None:
            print(f"Keine Bewertung: {clip.id}", file=sys.stderr)
            continue
        zeilen.append({
            "id": clip.id, "titel": clip.title, "punkte": b.punkte, "verstaendlich": b.verstaendlich,
            "worum": b.worum, "kurztitel": b.kurztitel, "kontext_start": b.kontext_start,
            "moment": b.moment, "reaktion_ende": b.reaktion_ende, "start": g.start, "ende": g.ende,
            "bild": befund,
        })
        kandidaten.append({
            "id": clip.id, "titel": clip.title, "views": clip.view_count,
            "thumbnail_url": clip.thumbnail_url, "dauer": a["dauer"], "kurztitel": b.kurztitel,
            "punkte": b.punkte, "worum": b.worum, "kontext_start": b.kontext_start,
            "moment": b.moment, "reaktion_ende": b.reaktion_ende, "start": g.start,
            "ende": g.ende, "layout": a["layout"],
        })
    (ordner / "bewertung.txt").write_text(bericht(zeilen), encoding="utf-8")
    print(f"bewertung.txt geschrieben ({len(zeilen)} Clips)")

    if len(ids) != PLAETZE or len(kandidaten) != PLAETZE:
        return 0
    eintrag = {"login": clips[0][0].broadcaster_login, "plaetze": kandidaten, "ersatz": []}
    auswahl = [{"clip": k["id"], "kurztitel": k["kurztitel"]} for k in kandidaten]
    try:
        teile = ranking.teile_bauen(auswahl, eintrag, ordner / "teile")
    except ranking.AuswahlPasstNicht as fehler:
        print(f"Kein Video: {fehler}", file=sys.stderr)
        return 1
    ziel = ordner / "ranking.mp4"
    dauer = ranking_render.rendern_ranking(teile, probe_titel(streamer or clips[0][1]), ziel, ffmpeg)
    print(f"ranking.mp4 geschrieben ({dauer:.1f} s)")
    # Teile liegen in Reihenfolge Platz 5 bis 1 hintereinander im Video.
    anfang = 0.0
    for teil in sorted(teile, key=lambda t: -t.platz):
        laenge = teil.ende - teil.start
        subprocess.run(
            [ffmpeg, "-y", "-ss", f"{anfang + laenge / 2:.2f}", "-i", str(ziel),
             "-frames:v", "1", str(ordner / f"platz{teil.platz}.png")],
            capture_output=True, check=True,
        )
        anfang += laenge
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
