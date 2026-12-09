"""Analysefunktionen fuer Rankings: Lautheit, Spitzen und Angleichen von Werten."""

from pathlib import Path

import av
import numpy as np

TAKT = 0.1


def lautheit(pfad: Path) -> list[float]:
    """RMS je TAKT Sekunden, mono, normiert auf 0..1 (Maximum des Clips = 1)."""
    teile: list[np.ndarray] = []
    with av.open(str(pfad)) as container:
        if not container.streams.audio:
            return []
        strom = container.streams.audio[0]
        rate = strom.rate or strom.codec_context.sample_rate
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=rate)
        for frame in container.decode(strom):
            for neu in resampler.resample(frame):
                teile.append(neu.to_ndarray().reshape(-1))
        for neu in resampler.resample(None):
            teile.append(neu.to_ndarray().reshape(-1))
    if not teile:
        return []
    daten = np.concatenate(teile).astype(np.float64)
    je = max(1, int(round(rate * TAKT)))
    anzahl = len(daten) // je
    if anzahl == 0:
        return []
    bloecke = daten[: anzahl * je].reshape(anzahl, je)
    rms = np.sqrt((bloecke ** 2).mean(axis=1))
    spitze = rms.max()
    if spitze <= 0:
        return [0.0] * anzahl
    return (rms / spitze).tolist()


def spitzen(
    lautheit: list[float],
    start: float,
    ende: float,
    schwelle: float = 0.8,
    abstand: float = 4.0,
) -> list[float]:
    """Lokale Maxima ueber der Schwelle, mindestens abstand auseinander, hoechstens 2."""
    kandidaten: list[tuple[float, int]] = []
    erste = max(0, int(round(start / TAKT)))
    letzte = min(len(lautheit), int(round(ende / TAKT)))
    for i in range(erste, letzte):
        w = lautheit[i]
        if w <= schwelle:
            continue
        links = lautheit[i - 1] if i > 0 else -1.0
        rechts = lautheit[i + 1] if i + 1 < len(lautheit) else -1.0
        if w > links and w >= rechts:
            kandidaten.append((w, i))
    kandidaten.sort(key=lambda k: (-k[0], k[1]))
    gewaehlt: list[float] = []
    for _, i in kandidaten:
        t = i * TAKT
        if all(abs(t - g) >= abstand - 1e-9 for g in gewaehlt):
            gewaehlt.append(t)
            if len(gewaehlt) == 2:
                break
    return sorted(gewaehlt)


def _angleichen(werte: list[float], grenzen: list[float], ziel: float, richtung: int) -> list[float]:
    """Gleichmaessig um insgesamt |ziel - summe| verschieben, ohne Grenzen zu verletzen."""
    werte = list(werte)
    rest = (ziel - sum(werte)) * richtung
    offen = [i for i in range(len(werte)) if (grenzen[i] - werte[i]) * richtung > 1e-9]
    while rest > 1e-9 and offen:
        anteil = rest / len(offen)
        for i in list(offen):
            platz = (grenzen[i] - werte[i]) * richtung
            schritt = min(anteil, platz)
            werte[i] += schritt * richtung
            rest -= schritt
            if (grenzen[i] - werte[i]) * richtung <= 1e-9:
                offen.remove(i)
    return werte
