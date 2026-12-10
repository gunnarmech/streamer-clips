from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Streamer:
    login: str
    name: str
    min_views_per_minute: float
    min_views: int
    max_meldungen_pro_tag: int = 10


@dataclass
class Config:
    streamers: list[Streamer]
    archiv_pro_tag: int = 3
    klassiker_pro_tag: int = 0
    tiktok_limit_24h: int = 5
    live_nachlauf_min: int = 120
    fenster_stunden: int = 6
    llm_modelle: list[str] = field(default_factory=list)
    llm_bildmodelle: list[str] = field(default_factory=list)


_PFLICHT = ("login", "name", "min_views_per_minute", "min_views")


def _streamer(eintrag: dict, nr: int) -> Streamer:
    if not isinstance(eintrag, dict):
        raise ValueError(f"Streamer {nr}: Eintrag ist keine Zuordnung")
    for feld in _PFLICHT:
        if feld not in eintrag:
            raise ValueError(f"Streamer {nr}: Pflichtfeld {feld} fehlt")
    return Streamer(
        login=str(eintrag["login"]),
        name=str(eintrag["name"]),
        min_views_per_minute=float(eintrag["min_views_per_minute"]),
        min_views=int(eintrag["min_views"]),
        max_meldungen_pro_tag=int(eintrag.get("max_meldungen_pro_tag", 10)),
    )


def load_config(pfad: str | Path) -> Config:
    with open(pfad, encoding="utf-8") as f:
        roh = yaml.safe_load(f) or {}
    streamers = [_streamer(e, i + 1) for i, e in enumerate(roh.get("streamers") or [])]
    optionen = {
        k: int(roh[k])
        for k in ("archiv_pro_tag", "klassiker_pro_tag", "tiktok_limit_24h", "live_nachlauf_min", "fenster_stunden")
        if k in roh
    }
    llm_modelle = [str(m) for m in (roh.get("llm_modelle") or [])]
    llm_bildmodelle = [str(m) for m in (roh.get("llm_bildmodelle") or [])]
    return Config(
        streamers=streamers, llm_modelle=llm_modelle, llm_bildmodelle=llm_bildmodelle, **optionen
    )
