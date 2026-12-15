import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BERLIN = ZoneInfo("Europe/Berlin")


@dataclass
class Zustand:
    clips: dict[str, dict] = field(default_factory=dict)
    live_zuletzt: dict[str, str] = field(default_factory=dict)
    meldungen: dict[str, int] = field(default_factory=dict)
    archiv_bis: dict[str, str] = field(default_factory=dict)
    uploads: list[str] = field(default_factory=list)
    rankings: dict[str, dict] = field(default_factory=dict)
    bestof: dict[str, dict] = field(default_factory=dict)


def _lesen(pfad: Path):
    if not pfad.exists():
        return None
    return json.loads(pfad.read_text(encoding="utf-8"))


def laden(ordner: Path) -> Zustand:
    roh = _lesen(Path(ordner) / "clips.json") or {}
    uploads = _lesen(Path(ordner) / "uploads.json") or []
    rankings = _lesen(Path(ordner) / "rankings.json") or {}
    bestof = _lesen(Path(ordner) / "bestof.json") or {}
    return Zustand(
        clips=roh.get("clips", {}),
        live_zuletzt=roh.get("live_zuletzt", {}),
        meldungen=roh.get("meldungen", {}),
        archiv_bis=roh.get("archiv_bis", {}),
        uploads=list(uploads),
        rankings=dict(rankings),
        bestof=dict(bestof),
    )


def _schreiben(pfad: Path, daten) -> None:
    pfad.write_text(
        json.dumps(daten, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )


def speichern(z: Zustand, ordner: Path) -> None:
    ordner = Path(ordner)
    ordner.mkdir(parents=True, exist_ok=True)
    _schreiben(
        ordner / "clips.json",
        {
            "clips": z.clips,
            "live_zuletzt": z.live_zuletzt,
            "meldungen": z.meldungen,
            "archiv_bis": z.archiv_bis,
        },
    )
    _schreiben(ordner / "uploads.json", z.uploads)
    _schreiben(ordner / "rankings.json", z.rankings)
    _schreiben(ordner / "bestof.json", z.bestof)


def tag(now: datetime) -> str:
    return now.astimezone(BERLIN).strftime("%Y-%m-%d")
