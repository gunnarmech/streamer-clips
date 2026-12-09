"""YuNet-Gesichtserkennung ueber einen ganzen Clip und Gesichtsgruppen."""

from __future__ import annotations

import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

from clips.gesicht import Box, gruppieren

MODELL = Path(__file__).resolve().parent.parent / "assets" / "modelle" / "face_detection_yunet_2023mar.onnx"
MAX_BREITE = 640


@dataclass(frozen=True)
class Gruppe:
    """Ein ueber mehrere Bilder stabiles Gesicht."""

    box: Box
    anteil: float
    # y oben und y unten in Quellpixeln (10. Perzentil der Oberkanten bis 90. Perzentil der
    # Unterkanten); None heisst box.y bis box.y + box.h.
    spanne: tuple[int, int] | None = None

    @property
    def senkrecht(self) -> tuple[int, int]:
        """Die senkrechte Spanne, auch ohne gemessene Spanne."""
        return self.spanne if self.spanne is not None else (self.box.y, self.box.y + self.box.h)


def _perzentil(werte: list[int], p: float) -> int:
    ordnung = sorted(werte)
    return ordnung[int(round(p * (len(ordnung) - 1)))]


def _spanne(box: Box, alle: list[Box]) -> tuple[int, int]:
    """Senkrechte Spanne einer Gruppe. Boxen aller Bilder, deren Mittelpunkt waagerecht zur
    Gruppe passt (innerhalb einer Gruppenhoehe), zaehlen mit, auch wenn sie senkrecht
    verschoben sind (Streamer steht auf)."""
    cx = box.mitte[0]
    passend = [b for b in alle if abs(b.mitte[0] - cx) <= 1.0 * box.h]
    oben = _perzentil([b.y for b in passend], 0.1)
    unten = _perzentil([b.y + b.h for b in passend], 0.9)
    return min(oben, box.y), max(unten, box.y + box.h)


def gruppen(
    boxen: list[list[Box]],
    breite: int,
    hoehe: int,
    min_anteil: float = 0.4,
    min_groesse: float = 0.06,
) -> list[Gruppe]:
    """Alle Gesichtsgruppen mit genug Anteil und Groesse, nach Anteil absteigend."""
    if not boxen:
        return []
    ergebnis: list[Gruppe] = []
    alle = [b for bild in boxen for b in bild]
    for gruppe in gruppieren(boxen):
        anteil = len({i for i, _ in gruppe}) / len(boxen)
        if anteil < min_anteil:
            continue
        if statistics.median(b.h for _, b in gruppe) < min_groesse * hoehe:
            continue
        box = Box(*(int(round(statistics.median(getattr(b, f) for _, b in gruppe))) for f in ("x", "y", "w", "h")))
        ergebnis.append(Gruppe(box, anteil, _spanne(box, alle)))
    ergebnis.sort(key=lambda g: g.anteil, reverse=True)
    return ergebnis


def erkennen(pfad: Path, takt: float = 0.5) -> tuple[list[list[Box]], int, int]:
    """YuNet auf Bildern alle `takt` Sekunden ueber den ganzen Clip. Liefert Boxen je Bild (Quellpixel), Breite, Hoehe."""
    import av
    import cv2

    boxen: list[list[Box]] = []
    with av.open(str(pfad)) as container:
        strom = container.streams.video[0]
        breite, hoehe = strom.codec_context.width, strom.codec_context.height
        faktor = min(1.0, MAX_BREITE / breite)
        dw, dh = max(1, round(breite * faktor)), max(1, round(hoehe * faktor))
        detektor = cv2.FaceDetectorYN.create(str(MODELL), "", (dw, dh), score_threshold=0.6)
        detektor.setInputSize((dw, dh))
        naechster = 0.0
        for frame in container.decode(strom):
            if frame.time is None or frame.time < naechster:
                continue
            naechster = frame.time + takt
            bild = frame.to_ndarray(format="bgr24")
            if faktor < 1.0:
                bild = cv2.resize(bild, (dw, dh), interpolation=cv2.INTER_AREA)
            _, gesichter = detektor.detect(bild)
            bild_boxen: list[Box] = []
            for zeile in gesichter if gesichter is not None else []:
                x0 = max(0, int(round(zeile[0] / faktor)))
                y0 = max(0, int(round(zeile[1] / faktor)))
                x1 = min(breite, int(round((zeile[0] + zeile[2]) / faktor)))
                y1 = min(hoehe, int(round((zeile[1] + zeile[3]) / faktor)))
                if x1 > x0 and y1 > y0:
                    bild_boxen.append(Box(x0, y0, x1 - x0, y1 - y0))
            boxen.append(bild_boxen)
    return boxen, breite, hoehe


def finden(pfad: Path) -> tuple[list[Gruppe], int, int]:
    """Gesichtsgruppen eines Clips; bei jedem Fehler ([], 0, 0)."""
    try:
        boxen, breite, hoehe = erkennen(pfad)
        return gruppen(boxen, breite, hoehe), breite, hoehe
    except Exception as fehler:
        print(f"Erkennung fehlgeschlagen: {type(fehler).__name__}", file=sys.stderr)
        return [], 0, 0
