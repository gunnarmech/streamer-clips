"""Archiv: vergessene Clips aus aelteren Zeitraeumen melden."""

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from clips import bauen as bauen_modul
from clips import ntfy, speicher, zustand
from clips.auswahl import archiv_auswahl
from clips.config import Config, load_config
from clips.modell import Clip
from clips.signatur import freigabe_url
from clips.suche import (
    CONFIG_PFAD, bauen_und_hochladen, hinweis_senden, melden_und_buchen, umgebung_oder_ende,
)
from clips.twitch import Twitch
from clips.zustand import BERLIN, Zustand

FENSTER = timedelta(days=30)
MAX_FENSTER = 6
UNTERGRENZE = datetime(2016, 1, 1, tzinfo=timezone.utc)


def meldung_archiv(clip: Clip, name: str) -> tuple[str, str]:
    datum = clip.created_at.astimezone(BERLIN).strftime("%d.%m.%Y")
    return f"Vergessen: {name}: {clip.title}", f"{clip.view_count} Views, vom {datum}"


def lauf(
    cfg: Config, twitch, z: Zustand, now: datetime,
    bauen: Callable[[Clip], Path],
    hochladen: Callable[[Path], str],
    melden_archiv: Callable[[Clip, str], None],
    hinweis: Callable[[str, str], None],
    sichern: Callable[[Zustand], None] | None = None,
) -> Zustand:
    for s in cfg.streamers:
        if s.login in z.archiv_bis:
            ende = datetime.fromisoformat(z.archiv_bis[s.login])
        else:
            ende = now - FENSTER
        offen = cfg.archiv_pro_tag
        user_id = None
        fenster = 0
        while offen > 0 and fenster < MAX_FENSTER and ende > UNTERGRENZE:
            start = max(ende - FENSTER, UNTERGRENZE)
            user_id = user_id or twitch.user_id(s.login)
            clips = twitch.clips(user_id, s.login, start, ende, limit=100)
            gefragt = offen
            auswahl = archiv_auswahl(clips, z, gefragt)
            fehlgeschlagen = False
            for c in auswahl:
                url = bauen_und_hochladen(c, "archiv", False, z, now, bauen, hochladen, hinweis)
                if url is not None and melden_und_buchen(
                    c, "archiv", False, z, now, url, lambda: melden_archiv(c, url), hinweis
                ):
                    offen -= 1
                else:
                    fehlgeschlagen = True
                if sichern is not None:
                    sichern(z)
            if len(auswahl) < gefragt:
                # Fenster ist aufgebraucht: archiv_bis rueckt an dessen Anfang.
                ende = start
                z.archiv_bis[s.login] = ende.isoformat()
                fenster += 1
            if fehlgeschlagen:
                break  # kein Wiederholen im selben Lauf, damit keine Hinweisflut entsteht
    return z


def main() -> None:
    env = umgebung_oder_ende("Meldet vergessene Twitch-Clips aus dem Archiv per ntfy.")
    cfg = load_config(CONFIG_PFAD)
    namen = {s.login: s.name for s in cfg.streamers}
    twitch = Twitch(env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"])
    now = datetime.now(timezone.utc)

    def melden(c: Clip, url: str) -> None:
        titel, text = meldung_archiv(c, namen[c.broadcaster_login])
        ntfy.senden(
            env["NTFY_KANAL"], titel, text, anhang=url, klick=url,
            knopf=("Freigeben", freigabe_url(env["WORKER_URL"], c.id, env["FREIGABE_SECRET"])),
        )

    ordner = Path(env["ZUSTAND_DIR"])
    z = zustand.laden(ordner)
    with tempfile.TemporaryDirectory(prefix="clips-") as tmp:
        try:
            lauf(
                cfg, twitch, z, now,
                lambda c: bauen_modul.bauen(c, Path(tmp)),
                lambda p: speicher.hochladen(p, env["GITHUB_REPOSITORY"]),
                melden, hinweis_senden(env),
                lambda zz: zustand.speichern(zz, ordner),
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()
