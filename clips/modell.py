from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Clip:
    id: str
    url: str
    broadcaster_login: str
    title: str
    view_count: int
    created_at: datetime  # UTC, aware
    duration: float
    video_id: str | None
    vod_offset: int | None
    thumbnail_url: str
