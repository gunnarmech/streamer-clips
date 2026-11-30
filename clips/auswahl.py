from dataclasses import dataclass
from datetime import datetime

from clips.config import Streamer
from clips.modell import Clip
from clips.zustand import Zustand, tag


@dataclass
class Treffer:
    clip: Clip
    clips_im_moment: int
    heiss: bool


def views_pro_minute(clip: Clip, now: datetime) -> float:
    minuten = (now - clip.created_at).total_seconds() / 60
    return clip.view_count / max(minuten, 5)


def moment_schluessel(clip: Clip) -> str:
    if clip.video_id is not None and clip.vod_offset is not None:
        return f"{clip.video_id}@{clip.vod_offset // 30}"
    return f"clip:{clip.id}"


def _gruppen(clips: list[Clip]) -> dict[str, list[Clip]]:
    gruppen: dict[str, list[Clip]] = {}
    for c in clips:
        gruppen.setdefault(moment_schluessel(c), []).append(c)
    return gruppen


def _bekannte_momente(z: Zustand) -> set:
    return {e.get("moment") for e in z.clips.values()}


def frische_auswahl(
    clips: list[Clip], s: Streamer, z: Zustand, now: datetime
) -> list[Treffer]:
    bekannt = _bekannte_momente(z)
    treffer: list[tuple[float, Treffer]] = []
    for schluessel, gruppe in _gruppen(clips).items():
        if schluessel in bekannt or any(c.id in z.clips for c in gruppe):
            continue
        vertreter = max(gruppe, key=lambda c: c.view_count)
        vpm = views_pro_minute(vertreter, now)
        if vpm < s.min_views_per_minute and vertreter.view_count < s.min_views:
            continue
        heiss = len(gruppe) >= 3 or vpm >= 3 * s.min_views_per_minute
        treffer.append((vpm, Treffer(vertreter, len(gruppe), heiss)))
    treffer.sort(key=lambda t: t[0], reverse=True)
    rest = s.max_meldungen_pro_tag - z.meldungen.get(f"{s.login}|{tag(now)}", 0)
    return [t for _, t in treffer[: max(rest, 0)]]


def archiv_auswahl(clips: list[Clip], z: Zustand, anzahl: int) -> list[Clip]:
    bekannt = _bekannte_momente(z)
    frei = [
        max(gruppe, key=lambda c: c.view_count)
        for schluessel, gruppe in _gruppen(clips).items()
        if schluessel not in bekannt and not any(c.id in z.clips for c in gruppe)
    ]
    frei.sort(key=lambda c: c.view_count, reverse=True)
    return frei[:anzahl]
