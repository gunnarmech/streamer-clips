"""Abendübersicht: was heute gemeldet wurde, als eine ntfy-Nachricht."""

from datetime import datetime, timedelta, timezone

from clips import ntfy, suche, zustand
from clips.config import load_config
from clips.signatur import heute_url
from clips.zustand import Zustand, tag

ENV_NAMEN = ("NTFY_KANAL", "FREIGABE_SECRET", "WORKER_URL", "ZUSTAND_DIR")
GEMELDET = ("gemeldet", "verarbeitung", "hochgeladen")
IM_POSTFACH = ("verarbeitung", "hochgeladen")
TOP = 5


def text(z: Zustand, datum: str, namen: dict[str, str] | None = None) -> str | None:
    """None, wenn am Tag nichts gemeldet wurde. Fehlt ein Login in namen, gilt der Login."""
    namen = namen or {}
    heute = [
        e for e in z.clips.values()
        if e.get("status") in GEMELDET and e.get("gemeldet_am")
        and tag(datetime.fromisoformat(e["gemeldet_am"])) == datum
    ]
    if not heute:
        return None
    heiss = sum(1 for e in heute if e.get("heiss"))
    postfach = sum(1 for e in heute if e["status"] in IM_POSTFACH)
    offen = sorted(
        (e for e in heute if e["status"] not in IM_POSTFACH),
        key=lambda e: e.get("views", 0), reverse=True,
    )[:TOP]
    zeilen = [f"{len(heute)} Clips heute, {heiss} heiß, {postfach} im Postfach"]
    for e in offen:
        login = e.get("login", "")
        zeilen.append(f"{namen.get(login, login)}: {e.get('titel', '')} ({e.get('views', 0)})")
    return "\n".join(zeilen)


def abend_datum(now: datetime) -> str:
    """Verspaetete Cron-Laeufe knapp nach Mitternacht zaehlen noch zum Vortag."""
    return tag(now - timedelta(hours=3))


def main() -> None:
    env = suche.umgebung_oder_ende("Sendet die Tagesübersicht der gemeldeten Clips per ntfy.", ENV_NAMEN)
    cfg = load_config(suche.CONFIG_PFAD)
    namen = {s.login: s.name for s in cfg.streamers}
    datum = abend_datum(datetime.now(timezone.utc))
    nachricht = text(zustand.laden(env["ZUSTAND_DIR"]), datum, namen)
    if nachricht is None:
        return
    ntfy.senden(
        env["NTFY_KANAL"], "Clips des Tages", nachricht,
        klick=heute_url(env["WORKER_URL"], datum, env["FREIGABE_SECRET"]),
    )


if __name__ == "__main__":
    main()
