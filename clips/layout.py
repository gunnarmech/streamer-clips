"""Layout-Einordnung eines Clips und Quellausschnitte fuer das Hochkantformat."""

from __future__ import annotations

from dataclasses import dataclass

from clips.erkennung import Gruppe
from clips.gesicht import Box

# Verhaeltnisse der Ausgabe: zwei Haelften je 1080x960, ein Vollbild 1080x1920.
HALB = (1080, 960)
VOLL = (1080, 1920)
# Rankings: zwei Haelften je 1080x720, ein Vollbild 1080x1440.
RANKING_HALB = (1080, 720)
RANKING_VOLL = (1080, 1440)
# Oberes Facecam-Fenster: Vielfaches der Gesichtshoehe (Gesicht gross, kaum Spielbild).
FACECAM_FENSTER_FAKTOR = 1.6


@dataclass(frozen=True)
class Layout:
    """Art des Clips und die zugehoerigen Gesichter (zwei: oben, unten)."""

    art: str
    gesichter: tuple[Box, ...]
    # Senkrechte Spannen (y oben, y unten, Quellpixel) je Gesicht, gleiche Reihenfolge.
    spannen: tuple[tuple[int, int], ...] = ()


def _einzeln(gruppe: Gruppe, breite: int, hoehe: int) -> Layout:
    box = gruppe.box
    if gruppe.anteil < 0.6:
        return Layout("breit", ())
    spannen = (gruppe.senkrecht,)
    cx, cy = box.mitte
    if box.h < 0.25 * hoehe and (
        cx < 0.30 * breite or cx > 0.70 * breite or cy < 0.30 * hoehe or cy > 0.70 * hoehe
    ):
        return Layout("facecam", (box,), spannen)
    if cx < 0.30 * breite or cx > 0.70 * breite:
        return Layout("breit", ())
    if box.h >= 0.12 * hoehe:
        return Layout("eine", (box,), spannen)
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
            oben, unten = sorted((a, b), key=lambda gr: gr.box.mitte[0])
            return Layout("zwei", (oben.box, unten.box), (oben.senkrecht, unten.senkrecht))
        starker, schwacher = sorted(gruppen, key=lambda gr: gr.anteil, reverse=True)
        if schwacher.anteil >= 0.6:
            return Layout("breit", ())
        return _einzeln(starker, breite, hoehe)
    return _einzeln(gruppen[0], breite, hoehe)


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


def _mit_spanne(
    fenster: Box, spanne: tuple[int, int] | None, hoehe: int, pflicht: Box | None = None
) -> Box:
    """Schiebt das Fenster senkrecht so wenig wie noetig, dass die Spanne ganz drin liegt.
    Passt sie nicht hinein, sitzt das Fenster mittig auf der Spanne. Mit pflicht (Gesichtsbox)
    bleibt diese immer ganz im Fenster; sie hat Vorrang vor der Spanne."""
    if spanne is None:
        return fenster
    s0, s1 = spanne
    if s1 - s0 <= fenster.h:
        y = min(max(fenster.y, s1 - fenster.h), s0)
    else:
        y = int(round((s0 + s1) / 2 - fenster.h / 2))
    if pflicht is not None:
        y = min(max(y, pflicht.y + pflicht.h - fenster.h), pflicht.y)
    y = min(max(y, 0), hoehe - fenster.h)
    return Box(fenster.x, y, fenster.w, fenster.h)


def _spanne_von(layout: Layout, index: int) -> tuple[int, int] | None:
    return layout.spannen[index] if index < len(layout.spannen) else None


def ausschnitte(
    layout: Layout,
    breite: int,
    hoehe: int,
    halb: tuple[int, int] = HALB,
    voll: tuple[int, int] = VOLL,
) -> list[Box]:
    """Quellausschnitte in Ausgabereihenfolge (oben, unten); breit hat keine.
    Der untere Facecam-Ausschnitt sitzt immer in der Bildmitte."""
    if layout.art == "facecam":
        gesicht = layout.gesichter[0]
        cx, cy = gesicht.mitte
        oben = _mit_spanne(
            _fenster(FACECAM_FENSTER_FAKTOR * gesicht.h, halb, breite, hoehe, cx, cy),
            _spanne_von(layout, 0), hoehe, pflicht=gesicht,
        )
        unten = _fenster(0.65 * hoehe, halb, breite, hoehe, breite / 2, hoehe / 2)
        return [oben, unten]
    if layout.art == "zwei":
        return [
            _mit_spanne(
                _fenster(4.0 * g.h, halb, breite, hoehe, g.mitte[0], g.mitte[1], 0.4),
                _spanne_von(layout, i), hoehe,
            )
            for i, g in enumerate(layout.gesichter)
        ]
    if layout.art == "eine":
        gesicht = layout.gesichter[0]
        cx, _ = gesicht.mitte
        fenster = _fenster(hoehe, voll, breite, hoehe, cx, hoehe / 2)
        return [_mit_spanne(fenster, _spanne_von(layout, 0), hoehe)]
    return []


def _bereich(gesicht: Box, k: Box, versatz: int, hoehe_aus: int) -> tuple[int, int]:
    s = hoehe_aus / k.h
    y0 = versatz + (gesicht.y - k.y) * s
    y1 = versatz + (gesicht.y + gesicht.h - k.y) * s
    return int(round(y0 - 0.35 * gesicht.h * s)), int(round(y1 + 0.2 * gesicht.h * s))


def gesichtsbereiche(layout: Layout, ausschnitte: list[Box]) -> list[tuple[int, int]]:
    """y-Bereiche der Gesichter im Ausgabebild 1080x1920, oben um 0.35 und unten um 0.2
    Gesichtshoehe erweitert. Bei breit und ohne Ausschnitte leer."""
    if layout.art == "eine" and ausschnitte:
        return [_bereich(layout.gesichter[0], ausschnitte[0], 0, VOLL[1])]
    if layout.art == "facecam" and ausschnitte:
        return [_bereich(layout.gesichter[0], ausschnitte[0], 0, HALB[1])]
    if layout.art == "zwei" and len(ausschnitte) == len(layout.gesichter):
        return [
            _bereich(g, k, i * HALB[1], HALB[1])
            for i, (g, k) in enumerate(zip(layout.gesichter, ausschnitte))
        ]
    return []
