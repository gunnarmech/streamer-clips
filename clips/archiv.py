"""Archiv: vergessene Clips aus aelteren Zeitraeumen und Klassiker aller Zeiten melden."""

import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from clips import bauen as bauen_modul
from clips import ntfy, speicher, zustand
from clips.auswahl import archiv_auswahl
from clips.bauen import Gebaut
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


def meldung_archiv(
    clip: Clip, name: str, art: str = "archiv", ueberschrift: str | None = None,
) -> tuple[str, str]:
    datum = clip.created_at.astimezone(BERLIN).strftime("%d.%m.%Y")
    vorsatz = "Klassiker" if art == "klassiker" else "Vergessen"
    text = f"{clip.view_count} Views, vom {datum}"
    if ueberschrift:
        text += f"\nÜberschrift: {ueberschrift}"
    return f"{vorsatz}: {name}: {clip.title}", text


def _in_rankings(z: Zustand) -> set[str]:
    """Clip-IDs aus gerenderten oder laufenden Rankings (die nicht nochmal einzeln kommen)."""
    ids: set[str] = set()
    for r in z.rankings.values():
        if r.get("status") in ("rendern", "fertig"):
            ids.update(k["id"] for k in r.get("plaetze", []) + r.get("ersatz", []))
    return ids


def _klassiker(
    cfg: Config, twitch, z: Zustand, now: datetime, login: str, user_id: str,
    bauen, hochladen, melden_archiv, hinweis, sichern,
) -> None:
    """Meistgesehene Clips aller Zeiten, die noch nie gemeldet wurden."""
    clips = twitch.clips(user_id, login, UNTERGRENZE, now, limit=100)
    gesperrt = _in_rankings(z)
    clips = [c for c in clips if c.id not in gesperrt]
    for c in archiv_auswahl(clips, z, cfg.klassiker_pro_tag):
        url = bauen_und_hochladen(c, "klassiker", False, z, now, bauen, hochladen, hinweis)
        ok = url is not None and melden_und_buchen(
            c, "klassiker", False, z, now, url, lambda: melden_archiv(c, url), hinweis
        )
        if sichern is not None:
            sichern(z)
        if not ok:
            break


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
        if cfg.klassiker_pro_tag > 0:
            user_id = user_id or twitch.user_id(s.login)
            _klassiker(cfg, twitch, z, now, s.login, user_id,
                       bauen, hochladen, melden_archiv, hinweis, sichern)
    return z


def main() -> None:
    env = umgebung_oder_ende("Meldet vergessene Twitch-Clips aus dem Archiv per ntfy.")
    cfg = load_config(CONFIG_PFAD)
    namen = {s.login: s.name for s in cfg.streamers}
    twitch = Twitch(env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"])
    now = datetime.now(timezone.utc)

    ordner = Path(env["ZUSTAND_DIR"])
    z = zustand.laden(ordner)

    schluessel = os.environ.get("OPENROUTER_API_KEY") or None
    gebaut: dict[str, Gebaut] = {}

    def bauen(c: Clip, tmp: str) -> Path:
        g = bauen_modul.bauen(
            c, Path(tmp), namen[c.broadcaster_login], cfg.llm_modelle, schluessel,
            bildmodelle=cfg.llm_bildmodelle,
        )
        gebaut[c.id] = g
        return g.pfad

    def melden(c: Clip, url: str) -> None:
        g = gebaut[c.id]
        art = z.clips.get(c.id, {}).get("art", "archiv")
        titel, text = meldung_archiv(c, namen[c.broadcaster_login], art, g.ueberschrift)
        ntfy.senden(
            env["NTFY_KANAL"], titel, text, anhang=url, klick=url,
            knopf=("Freigeben", freigabe_url(env["WORKER_URL"], c.id, env["FREIGABE_SECRET"])),
        )
        z.clips[c.id].update(layout=g.layout, ueberschrift=g.ueberschrift, start=g.start)

    with tempfile.TemporaryDirectory(prefix="clips-") as tmp:
        try:
            lauf(
                cfg, twitch, z, now,
                lambda c: bauen(c, tmp),
                lambda p: speicher.hochladen(p, env["GITHUB_REPOSITORY"]),
                melden, hinweis_senden(env),
                lambda zz: zustand.speichern(zz, ordner),
            )
        finally:
            zustand.speichern(z, ordner)


if __name__ == "__main__":
    main()
