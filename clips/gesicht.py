"""Gesichtsrahmen und Gruppierung von Gesichtern ueber Bilder."""

from __future__ import annotations

import statistics
from dataclasses import dataclass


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

