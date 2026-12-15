"""Best-of-Vorschlag auf dem PC: ein YouTube-Best-of zum Top-5-Ranking machen und melden.

Laeuft lokal (geplante Windows-Aufgabe), weil YouTube Actions sperrt. Der Zustand-Branch wird in
einen lokalen Ordner geholt, am Ende per tools/zustand_push.sh zurueckgeschoben."""

import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from clips import bestof, ntfy, sprachmodell, vorschlag, youtube, zustand
from clips import moment as moment_modul
from clips.config import Config, Streamer, load_config
from clips.signatur import ranking_url
from clips.suche import CONFIG_PFAD
from clips.youtube import YoutubeFehler
from clips.zustand import Zustand, tag

MAX_VIDEOS = 3  # so viele Quellvideos je Streamer und Lauf
MAX_ANALYSEN = 10  # so viele Segmente (nach Heatmap) werden je Video analysiert
PROJEKT = Path(__file__).resolve().parent.parent
STANDARD_ENV = Path(r"C:\Users\gunna\projects\streamer-clips\.env")
ENV_PFLICHT = ("NTFY_KANAL", "FREIGABE_SECRET", "WORKER_URL")


class PushFehler(RuntimeError):
    pass


def lauf(
    cfg: Config, z: Zustand, now: datetime, youtube_modul,
    analysieren: Callable[[dict, str], dict | None],
    bewerten: Callable[[list[dict]], dict | None],
    melden: Callable[[str, dict], None],
    hinweis: Callable[[str, str], None],
    *, ordner: Path = Path("."), zerlegen_fn=None,
    titel_fn: Callable[[str, str], str | None] | None = None,
) -> Zustand:
    """Je Streamer mit quelle_heute == "bestof" hoechstens ein Ranking aus einem Best-of-Video."""
    heute = tag(now)
    zerlegen = zerlegen_fn or bestof.zerlegen

    def fuer_streamer(s: Streamer) -> None:
        if vorschlag.quelle_heute(cfg, z, s.login) != "bestof":
            return
        if any(
            r.get("login") == s.login and r.get("erstellt")
            and tag(datetime.fromisoformat(r["erstellt"])) == heute
            for r in z.rankings.values()
        ):
            return
        versucht: set[str] = set()
        kanal: list[dict] | None = None
        unerreichbar = 0

        def kanal_liste() -> list[dict]:
            nonlocal kanal, unerreichbar
            if kanal is None:
                kanal = []
                for url in s.bestof_quellen:
                    try:
                        kanal += youtube_modul.kanal_videos(url)
                    except YoutubeFehler:
                        unerreichbar += 1
            return kanal

        def naechstes() -> str | None:
            offen = sorted(
                (v for v, e in z.bestof.items()
                 if e.get("login") == s.login and e.get("status") == "offen" and v not in versucht),
                key=lambda v: z.bestof[v].get("erstellt", ""),
            )
            if offen:
                return offen[0]
            neu = [v for v in kanal_liste() if v["id"] not in z.bestof and v["id"] not in versucht]
            neu.sort(key=lambda v: -(v.get("views") or 0))
            return neu[0]["id"] if neu else None

        grund = "alle Videos der Quellen sind verbraucht"
        for _ in range(MAX_VIDEOS):
            video_id = naechstes()
            if video_id is None:
                if unerreichbar:
                    grund = "Kanal nicht erreichbar"
                break
            versucht.add(video_id)
            if video_id not in z.bestof:
                try:
                    z.bestof[video_id] = zerlegen(video_id, s.login, ordner, now)
                except YoutubeFehler:
                    grund = "Zerlegen des Videos fehlgeschlagen"
                    continue
            eintrag = z.bestof[video_id]
            ergebnis = _auswahl(eintrag, video_id, s, z, analysieren, bewerten)
            if ergebnis is None:
                eintrag["status"] = "ungeeignet"
                grund = "kein Video mit fuenf passenden Segmenten"
                continue
            plaetze, ersatz, min_gesamt = ergebnis
            eintrag["status"] = "vorgeschlagen"
            titel = (titel_fn(eintrag["titel"], s.name) if titel_fn else None) or f"Top 5 {s.name} Momente"
            ranking_id = f"{s.login}-{heute}"
            ranking = {
                "login": s.login, "format": "bestof", "titel": titel, "teil": 1, "jahr": None,
                "status": "vorgeschlagen", "quelle": "bestof", "video": video_id,
                "erstellt": now.isoformat(), "min_gesamt": min_gesamt,
                "plaetze": [vorschlag._gespeichert(k) for k in plaetze],
                "ersatz": [vorschlag._gespeichert(k) for k in ersatz],
            }
            z.rankings[ranking_id] = ranking
            try:
                melden(ranking_id, ranking)
            except Exception as fehler:
                ranking["status"] = "fehler"
                eintrag["status"] = "offen"
                _versuche_hinweis(
                    hinweis, f"Best-of-Vorschlag fehlgeschlagen: {s.login}",
                    f"{ranking_id}: {type(fehler).__name__}: {str(fehler)[:200]}",
                )
            return
        _versuche_hinweis(hinweis, f"Best-of-Vorschlag ausgelassen: {s.login}", grund)

    for streamer in cfg.streamers:
        try:
            fuer_streamer(streamer)
        except Exception as fehler:
            _versuche_hinweis(
                hinweis, f"Best-of-Vorschlag fehlgeschlagen: {streamer.login}",
                f"{type(fehler).__name__}: {str(fehler)[:200]}",
            )
    return z


def _versuche_hinweis(hinweis, titel: str, text: str) -> None:
    try:
        hinweis(titel, text)
    except Exception:
        pass


def _auswahl(eintrag, video_id, s, z, analysieren, bewerten):
    """Analysiert die besten Segmente ohne Doppelte und waehlt fuenf plus Ersatz; sonst None."""
    verwendet = bestof.verwendete_texte(z.bestof)
    belegt = vorschlag.verbraucht(z)
    frei = [seg for seg in eintrag["segmente"] if not bestof.doppelt(seg, verwendet, belegt)]
    frei.sort(key=lambda seg: -(seg.get("heat") if seg.get("heat") is not None else -1.0))
    analysen: dict[str, dict] = {}
    for seg in frei[:MAX_ANALYSEN]:
        try:
            a = analysieren(seg, video_id)
        except Exception as fehler:
            # Ein kaputtes Segment (Upload, Erkennung) darf das Video nicht kippen; ohne Inhalte loggen.
            print(f"Analyse fehlgeschlagen: {seg['id']}: {type(fehler).__name__}", file=sys.stderr)
            a = None
        if a is not None:
            analysen[seg["id"]] = a
    if len(analysen) < bestof.PLAETZE:
        return None
    clips = [
        {"id": seg["id"], "titel": eintrag["titel"], "dauer": round(seg["ende"] - seg["start"], 2),
         "woerter": bestof.woerter_aus_index(seg.get("woerter", [])), "spitzen": [], "streamer": s.name}
        for seg in frei[:MAX_ANALYSEN] if seg["id"] in analysen
    ]
    try:
        bewertungen = bewerten(clips)
    except Exception as fehler:
        print(f"Bewertung fehlgeschlagen: {type(fehler).__name__}", file=sys.stderr)
        bewertungen = None
    return bestof.auswaehlen_bestof(bestof.kandidaten(eintrag, video_id, bewertungen, analysen))


# ---- Einstieg auf dem PC ----

def env_lesen(pfad: Path) -> dict[str, str]:
    """Einfache Zeilen NAME=wert (optional in Anfuehrungszeichen). Werte werden nie ausgegeben."""
    werte: dict[str, str] = {}
    for zeile in Path(pfad).read_text(encoding="utf-8").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, wert = zeile.split("=", 1)
        wert = wert.strip()
        if len(wert) >= 2 and wert[0] == wert[-1] and wert[0] in "\"'":
            wert = wert[1:-1]
        werte[name.strip()] = wert
    return werte


def env_pfade() -> list[Path]:
    """Reihenfolge: STREAMER_CLIPS_ENV, sonst .env im Projekt, dann die des Hauptordners."""
    eigener = os.environ.get("STREAMER_CLIPS_ENV")
    if eigener:
        return [Path(eigener), PROJEKT / ".env"]
    return [PROJEKT / ".env", STANDARD_ENV]


def env_laden() -> None:
    for pfad in env_pfade():
        if pfad.is_file():
            for name, wert in env_lesen(pfad).items():
                os.environ.setdefault(name, wert)
            return


def bash_pfad() -> str | None:
    """Git-Bash bevorzugt (neben git.exe), sonst bash im PATH."""
    git = shutil.which("git")
    if git:
        for rel in (("..", "..", "bin", "bash.exe"), ("..", "bin", "bash.exe")):
            kandidat = (Path(git).resolve().parent.joinpath(*rel)).resolve()
            if kandidat.is_file():
                return str(kandidat)
    return shutil.which("bash")


def zustand_pushen(ordner: Path, nachricht: str) -> None:
    bash = bash_pfad()
    if not bash:
        raise PushFehler("bash (Git-Bash) nicht gefunden, der Zustand wurde nicht gepusht")
    env = dict(os.environ, PYTHON=sys.executable)
    r = subprocess.run(
        [bash, str(PROJEKT / "tools" / "zustand_push.sh"), str(ordner), nachricht], env=env
    )
    if r.returncode != 0:
        raise PushFehler(f"Push des Zustands fehlgeschlagen (Code {r.returncode})")


def _git(*args: str, ordner: Path | None = None) -> subprocess.CompletedProcess:
    cmd = ["git"] + (["-C", str(ordner)] if ordner else []) + list(args)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def zustand_holen(ordner: Path) -> None:
    """Holt den Zweig zustand in einen eigenen Klon (nur fuer diesen Lauf gedacht)."""
    if not (ordner / ".git").exists():
        url = _git("remote", "get-url", "origin", ordner=PROJEKT).stdout.strip()
        if not url:
            raise RuntimeError("Kein origin im Projekt, der Zustand kann nicht geholt werden")
        ordner.parent.mkdir(parents=True, exist_ok=True)
        r = _git("clone", "--quiet", "--branch", "zustand", "--single-branch", url, str(ordner))
        if r.returncode != 0:
            raise RuntimeError("Klonen des Zustand-Zweigs fehlgeschlagen")
        return
    if _git("fetch", "--quiet", "origin", "zustand", ordner=ordner).returncode != 0:
        raise RuntimeError("Holen des Zustand-Zweigs fehlgeschlagen")
    if _git("reset", "--quiet", "--hard", "origin/zustand", ordner=ordner).returncode != 0:
        raise RuntimeError("Zuruecksetzen auf den Zustand-Zweig fehlgeschlagen")


def zustand_ordner() -> Path:
    eigener = os.environ.get("ZUSTAND_DIR")
    if eigener:
        return Path(eigener)
    basis = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(basis) / "streamer-clips" / "zustand"


def main() -> None:
    env_laden()
    os.environ.setdefault("GITHUB_REPOSITORY", "gunnarmech/streamer-clips")
    fehlt = [n for n in ENV_PFLICHT if not os.environ.get(n)]
    if fehlt:
        print(f"Fehlende Umgebungsvariablen: {', '.join(fehlt)}", file=sys.stderr)
        raise SystemExit(2)
    kanal_name, freigabe, worker = (os.environ[n] for n in ENV_PFLICHT)
    repo = os.environ["GITHUB_REPOSITORY"]
    schluessel = os.environ.get("OPENROUTER_API_KEY") or None

    def hinweis(titel: str, text: str) -> None:
        ntfy.senden(kanal_name, titel, text)

    def melden(ranking_id: str, eintrag: dict) -> None:
        titel, text = vorschlag.meldung_vorschlag(eintrag)
        ntfy.senden(kanal_name, titel, text, klick=ranking_url(worker, ranking_id, freigabe))

    cfg = load_config(CONFIG_PFAD)
    ordner = zustand_ordner()
    try:
        zustand_holen(ordner)
    except Exception as fehler:
        print(f"{type(fehler).__name__}: {fehler}", file=sys.stderr)
        _versuche_hinweis(hinweis, "Best-of-Vorschlag ausgelassen", "Zustand konnte nicht geholt werden")
        raise SystemExit(1)
    if not bash_pfad():
        _versuche_hinweis(hinweis, "Best-of-Vorschlag ausgelassen", "bash (Git-Bash) fehlt, Push waere nicht moeglich")
        print("bash (Git-Bash) nicht gefunden", file=sys.stderr)
        raise SystemExit(1)

    z = zustand.laden(ordner)
    now = datetime.now(timezone.utc)
    with tempfile.TemporaryDirectory(prefix="bestof-") as tmp:
        try:
            lauf(
                cfg, z, now, youtube,
                lambda seg, vid: bestof.analysieren(seg, vid, Path(tmp), repo),
                lambda clips: moment_modul.bewerten(
                    clips, cfg.llm_modelle, schluessel, name=clips[0].get("streamer", "")
                ),
                melden, hinweis,
                ordner=Path(tmp),
                titel_fn=lambda t, n: sprachmodell.bestof_titel(t, n, cfg.llm_modelle, schluessel),
            )
        finally:
            zustand.speichern(z, ordner)
            try:
                zustand_pushen(ordner, "Zustand aktualisiert (Best-of)")
            except PushFehler as fehler:
                print(str(fehler), file=sys.stderr)
                _versuche_hinweis(hinweis, "Best-of-Zustand nicht gepusht", str(fehler)[:200])
                raise SystemExit(1)


if __name__ == "__main__":
    main()
