"""Layout-Einordnung eines Clips und Quellausschnitte fuer das Hochkantformat."""

from __future__ import annotations

from dataclasses import dataclass

from clips.erkennung import Gruppe
from clips.gesicht import Box

# Verhaeltnisse der Ausgabe: zwei Haelften je 1080x960, ein Vollbild 1080x1920.
HALB = (1080, 960)
VOLL = (1080, 1920)


@dataclass(frozen=True)
class Layout:
    """Art des Clips und die zugehoerigen Gesichter (zwei: oben, unten)."""

    art: str
    gesichter: tuple[Box, ...]


def _einzeln(box: Box, breite: int, hoehe: int) -> Layout:
    cx, cy = box.mitte
    if box.h < 0.25 * hoehe and (
        cx < 0.30 * breite or cx > 0.70 * breite or cy < 0.30 * hoehe or cy > 0.70 * hoehe
    ):
        return Layout("facecam", (box,))
    if box.h >= 0.12 * hoehe:
        return Layout("eine", (box,))
    return Layout("breit", ())


def einordnen(gruppen: list[Gruppe], breite: int, hoehe: int) -> Layout:
    """Ordnet die Gesichtsgruppen einem Layout zu."""
    if len(gruppen) > 2 or not gruppen:
        return Layout("breit", ())
    if len(gruppen) == 2:
        a, b = gruppen
        groesser, kleiner = sorted((a.box.h, b.box.h), reverse=True)
        if (
            min(a.anteil, b.anteil) >= 0.6
            and min(a.box.h, b.box.h) >= 0.10 * hoehe
            and kleiner >= groesser / 2
            and abs(a.box.mitte[0] - b.box.mitte[0]) >= 0.25 * breite
        ):
            oben, unten = sorted((a.box, b.box), key=lambda box: box.mitte[0])
            return Layout("zwei", (oben, unten))
        starker, schwacher = sorted(gruppen, key=lambda gr: gr.anteil, reverse=True)
        if schwacher.anteil >= 0.6:
            return Layout("breit", ())
        return _einzeln(starker.box, breite, hoehe)
    return _einzeln(gruppen[0].box, breite, hoehe)


def _fenster(
    wunsch_h: float,
    verhaeltnis: tuple[int, int],
    breite: int,
    hoehe: int,
    cx: float,
    cy: float,
    anker_y: float = 0.5,
) -> Box:
    """Gerades Fenster im Bild: Mitte waagerecht bei cx, cy bei anker_y der Fensterhoehe."""
    vw, vh = verhaeltnis
    h = min(wunsch_h, hoehe, breite * vh / vw)
    h = max(2, int(h) // 2 * 2)
    w = max(2, int(round(h * vw / vh / 2)) * 2)
    while w > breite:
        w -= 2
        h = max(2, int(w * vh / vw) // 2 * 2)
    x = min(max(int(round(cx - w / 2)), 0), breite - w)
    y = min(max(int(round(cy - anker_y * h)), 0), hoehe - h)
    return Box(x, y, w, h)


def _ueberlappt(a: Box, b: Box) -> bool:
    return a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h


def ausschnitte(layout: Layout, breite: int, hoehe: int) -> list[Box]:
    """Quellausschnitte in Ausgabereihenfolge (oben, unten); breit hat keine."""
    if layout.art == "facecam":
        gesicht = layout.gesichter[0]
        cx, cy = gesicht.mitte
        oben = _fenster(3.0 * gesicht.h, HALB, breite, hoehe, cx, cy)
        unten = _fenster(0.65 * hoehe, HALB, breite, hoehe, breite / 2, hoehe / 2)
        if _ueberlappt(oben, unten):
            if cx >= breite / 2:
                x = max(oben.x - unten.w, 0)
            else:
                x = min(oben.x + oben.w, breite - unten.w)
            unten = Box(x, unten.y, unten.w, unten.h)
        return [oben, unten]
    if layout.art == "zwei":
        return [
            _fenster(4.0 * g.h, HALB, breite, hoehe, g.mitte[0], g.mitte[1], 0.4)
            for g in layout.gesichter
        ]
    if layout.art == "eine":
        gesicht = layout.gesichter[0]
        cx, _ = gesicht.mitte
        return [_fenster(hoehe, VOLL, breite, hoehe, cx, hoehe / 2)]
    return []
