"""Suche nach frischen Clips: bauen, hochladen, melden."""

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from clips import bauen as bauen_modul
from clips import ntfy, speicher, zustand
from clips.auswahl import Treffer, frische_auswahl, moment_schluessel
from clips.bauen import Gebaut
from clips.config import Config, load_config
from clips.modell import Clip
from clips.signatur import freigabe_url
from clips.twitch import Twitch
from clips.zustand import Zustand, tag

ENV_NAMEN = (
    "TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "NTFY_KANAL", "FREIGABE_SECRET",
    "WORKER_URL", "GITHUB_REPOSITORY", "ZUSTAND_DIR",
)
CONFIG_PFAD = Path(__file__).resolve().parent.parent / "streamers.yml"


def eintrag(clip: Clip, art: str, heiss: bool, status: str, now: datetime,
            asset_url: str | None) -> dict:
    return {
        "status": status,
        "art": art,
        "login": clip.broadcaster_login,
        "titel": clip.title,
        "views": clip.view_count,
        "erstellt": clip.created_at.isoformat(),
        "gemeldet_am": now.isoformat(),
        "heiss": heiss,
        "moment": moment_schluessel(clip),
        "asset_url": asset_url,
    }


def bauen_und_hochladen(
    clip: Clip, art: str, heiss: bool, z: Zustand, now: datetime,
    bauen: Callable[[Clip], Path], hochladen: Callable[[Path], str],
    hinweis: Callable[[str, str], None],
) -> str | None:
    """Gibt die Asset-URL zurueck. Bei Fehler: Eintrag "fehler", ein Hinweis, None."""
    try:
        return hochladen(bauen(clip))
    except Exception as fehler:
        z.clips[clip.id] = eintrag(clip, art, heiss, "fehler", now, None)
        hinweis(
            f"Clip fehlgeschlagen: {clip.broadcaster_login}",
            f"{clip.id}: {type(fehler).__name__}: {str(fehler)[:200]}",
        )
        return None


def melden_und_buchen(
    clip: Clip, art: str, heiss: bool, z: Zustand, now: datetime, url: str,
    melden: Callable[[], None], hinweis: Callable[[str, str], None],
) -> bool:
    """Bucht den Clip als gemeldet, bevor gemeldet wird. Wirft melden, wird er "fehler"."""
    z.clips[clip.id] = eintrag(clip, art, heiss, "gemeldet", now, url)
    try:
        melden()
    except Exception as fehler:
        z.clips[clip.id] = eintrag(clip, art, heiss, "fehler", now, url)
        try:
            hinweis(
                f"Meldung fehlgeschlagen: {clip.broadcaster_login}",
                f"{clip.id}: {type(fehler).__name__}: {str(fehler)[:200]}",
            )
        except Exception:
            pass
        return False
    return True


def meldung_frisch(
    treffer: Treffer, name: str, now: datetime, ueberschrift: str | None = None,
) -> tuple[str, str]:
    c = treffer.clip
    minuten = round((now - c.created_at).total_seconds() / 60)
    text = f"{c.view_count} Views in {minuten} Min"
    if treffer.heiss:
        text += " | HEISS, schnell sein"
    if ueberschrift:
        text += f"\nÜberschrift: {ueberschrift}"
    return f"{name}: {c.title}", text


def lauf(
    cfg: Config, twitch, z: Zustand, now: datetime,
    bauen: Callable[[Clip], Path],
    hochladen: Callable[[Path], str],
    melden: Callable[[Treffer, str], None],
    hinweis: Callable[[str, str], None],
    sichern: Callable[[Zustand], None] | None = None,
) -> Zustand:
    def gesichert() -> None:
        if sichern is not None:
            sichern(z)

    for s in cfg.streamers:
        if twitch.is_live(s.login):
            z.live_zuletzt[s.login] = now.isoformat()
        zuletzt = z.live_zuletzt.get(s.login)
        if zuletzt is None:
            continue
        if now - datetime.fromisoformat(zuletzt) > timedelta(minutes=cfg.live_nachlauf_min):
            continue
        clips = twitch.clips(
            twitch.user_id(s.login), s.login,
            now - timedelta(hours=cfg.fenster_stunden), now, limit=100,
        )
        for t in frische_auswahl(clips, s, z, now):
            url = bauen_und_hochladen(t.clip, "frisch", t.heiss, z, now, bauen, hochladen, hinweis)
            if url is not None and melden_und_buchen(
                t.clip, "frisch", t.heiss, z, now, url, lambda: melden(t, url), hinweis
            ):
                schluessel = f"{s.login}|{tag(now)}"
                z.meldungen[schluessel] = z.meldungen.get(schluessel, 0) + 1
            gesichert()
    return z


def fehlende_umgebung(namen: tuple[str, ...] = ENV_NAMEN) -> list[str]:
    return [n for n in namen if not os.environ.get(n)]


def umgebung_oder_ende(beschreibung: str, namen: tuple[str, ...] = ENV_NAMEN) -> dict[str, str]:
    """Liest die Umgebung; fehlt etwas, werden nur die Namen genannt (nie Werte)."""
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(f"{beschreibung}\nBenoetigte Umgebungsvariablen: {', '.join(namen)}")
        raise SystemExit(0)
    fehlt = fehlende_umgebung(namen)
    if fehlt:
        print(f"Fehlende Umgebungsvariablen: {', '.join(fehlt)}", file=sys.stderr)
        raise SystemExit(2)
    return {n: os.environ[n] for n in namen}


def hinweis_senden(env: dict[str, str]) -> Callable[[str, str], None]:
    return lambda titel, text: ntfy.senden(env["NTFY_KANAL"], titel, text)


def main() -> None:
    env = umgebung_oder_ende("Sucht frische Twitch-Clips und meldet sie per ntfy.")
    cfg = load_config(CONFIG_PFAD)
    namen = {s.login: s.name for s in cfg.streamers}
    twitch = Twitch(env["TWITCH_CLIENT_ID"], env["TWITCH_CLIENT_SECRET"])
    now = datetime.now(timezone.utc)

    schluessel = os.environ.get("OPENROUTER_API_KEY") or None
    gebaut: dict[str, Gebaut] = {}

    def bauen(c: Clip, tmp: str) -> Path:
        g = bauen_modul.bauen(
            c, Path(tmp), namen[c.broadcaster_login], cfg.llm_modelle, schluessel,
            bildmodelle=cfg.llm_bildmodelle,
        )
        gebaut[c.id] = g
        return g.pfad

    ordner = Path(env["ZUSTAND_DIR"])
    z = zustand.laden(ordner)

    def melden(t: Treffer, url: str) -> None:
        g = gebaut[t.clip.id]
        titel, text = meldung_frisch(t, namen[t.clip.broadcaster_login], now, g.ueberschrift)
        ntfy.senden(
            env["NTFY_KANAL"], titel, text, anhang=url, klick=url,
            knopf=("Freigeben", freigabe_url(env["WORKER_URL"], t.clip.id, env["FREIGABE_SECRET"])),
        )
        z.clips[t.clip.id].update(layout=g.layout, ueberschrift=g.ueberschrift, start=g.start)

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
