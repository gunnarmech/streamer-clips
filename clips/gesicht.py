"""Erkennung eines stabilen Streamer-Gesichts (Facecam) in einem Clipfenster."""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Box:
    """Gesichtsrahmen in Quellpixeln."""

    x: int
    y: int
    w: int
    h: int

    @property
    def mitte(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


def erkennen(pfad: Path, start: float, ende: float, takt: float = 0.5) -> tuple[list[list[Box]], int, int]:
    """Haar-Kaskade auf Graubildern alle `takt` Sekunden. Liefert Boxen je Bild, Breite, Hoehe."""
    import av
    import cv2

    kaskade = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))
    boxen: list[list[Box]] = []
    breite = hoehe = 0
    with av.open(str(pfad)) as container:
        strom = container.streams.video[0]
        breite, hoehe = strom.codec_context.width, strom.codec_context.height
        container.seek(int(start * av.time_base))
        naechster = start
        for frame in container.decode(strom):
            if frame.time is None or frame.time < naechster:
                continue
            if frame.time > ende:
                break
            naechster += takt
            grau = cv2.cvtColor(frame.to_ndarray(format="rgb24"), cv2.COLOR_RGB2GRAY)
            gefunden = kaskade.detectMultiScale(grau, scaleFactor=1.1, minNeighbors=5)
            boxen.append([Box(int(x), int(y), int(w), int(h)) for x, y, w, h in gefunden])
    return boxen, breite, hoehe


def gruppieren(boxen: list[list[Box]]) -> list[list[tuple[int, Box]]]:
    """Gruppiert Gesichter ueber Bilder nach Mittelpunktnaehe. Je Eintrag (Bildindex, Box)."""
    gruppen: list[list[tuple[int, Box]]] = []
    for index, bild in enumerate(boxen):
        for box in bild:
            mx, my = box.mitte
            for gruppe in gruppen:
                gx = statistics.median(b.mitte[0] for _, b in gruppe)
                gy = statistics.median(b.mitte[1] for _, b in gruppe)
                gh = statistics.median(b.h for _, b in gruppe)
                if abs(mx - gx) <= 0.5 * gh and abs(my - gy) <= 0.5 * gh:
                    gruppe.append((index, box))
                    break
            else:
                gruppen.append([(index, box)])
    return gruppen


def stabile_box(
    boxen: list[list[Box]],
    breite: int,
    hoehe: int,
    min_anteil: float = 0.4,
    min_groesse: float = 0.06,
) -> Box | None:
    """Liefert den Median der besten Gesichtsgruppe (siehe `gruppieren`)."""
    if not boxen:
        return None
    gruppen = gruppieren(boxen)
    beste: list[tuple[int, Box]] | None = None
    beste_anzahl = 0
    for gruppe in gruppen:
        anzahl = len({i for i, _ in gruppe})
        if anzahl / len(boxen) < min_anteil:
            continue
        if statistics.median(b.h for _, b in gruppe) < min_groesse * hoehe:
            continue
        if anzahl > beste_anzahl:
            beste, beste_anzahl = gruppe, anzahl
    if beste is None:
        return None
    return Box(*(int(round(statistics.median(getattr(b, f) for _, b in beste))) for f in ("x", "y", "w", "h")))


def finden(pfad: Path, start: float, ende: float) -> Box | None:
    boxen, breite, hoehe = erkennen(pfad, start, ende)
    return stabile_box(boxen, breite, hoehe)
