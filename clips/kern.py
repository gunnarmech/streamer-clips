"""Analysefunktionen fuer Rankings: Lautheit, Kernfenster, Spitzen, Laengen."""

from pathlib import Path

import av
import numpy as np

from clips.untertitel import Wort

TAKT = 0.1
MAX_VERSCHIEBUNG = 1.5
KERN_MIN = 4.0
KERN_MAX = 25.0
WORT_GEWICHT = 0.5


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


def _naechster(zeiten: list[float], ziel: float) -> float | None:
    if not zeiten:
        return None
    return min(zeiten, key=lambda z: abs(z - ziel))


def kern_fenster(
    lautheit: list[float], woerter: list[Wort], dauer: float, laenge: float
) -> tuple[float, float]:
    fenster = min(laenge, dauer)
    if dauer <= laenge:
        return (0.0, dauer)
    n = max(1, int(round(fenster / TAKT)))
    gesamt = len(lautheit)
    summe = np.concatenate(([0.0], np.cumsum(lautheit)))
    letzter = max(0, int((dauer - fenster) / TAKT + 1e-9))
    bester, beste_wertung = 0, -1.0
    starts = [w.start for w in woerter]
    for i in range(letzter + 1):
        a, b = min(i, gesamt), min(i + n, gesamt)
        wertung = float(summe[b] - summe[a])
        von, bis = i * TAKT, i * TAKT + fenster
        wertung += WORT_GEWICHT * sum(1 for s in starts if von <= s < bis)
        if wertung > beste_wertung + 1e-9:
            bester, beste_wertung = i, wertung
    start = min(bester * TAKT, dauer - fenster)
    ende = start + fenster

    ziel = _naechster([w.start for w in woerter], start)
    if ziel is not None and 0.0 <= ziel < ende:
        if abs(ziel - start) <= MAX_VERSCHIEBUNG and KERN_MIN <= ende - ziel <= KERN_MAX:
            start = ziel
    ziel = _naechster([w.ende for w in woerter], ende)
    if ziel is not None and start < ziel <= dauer:
        if abs(ziel - ende) <= MAX_VERSCHIEBUNG and KERN_MIN <= ziel - start <= KERN_MAX:
            ende = ziel
    return (max(0.0, start), min(ende, dauer))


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


def laengen_verteilen(
    dauern: list[float],
    natuerlich: list[float],
    min_gesamt: float = 61.0,
    max_gesamt: float = 90.0,
    min_teil: float = 4.0,
    max_teil: float = 25.0,
) -> list[float] | None:
    oben = [min(max_teil, d) for d in dauern]
    unten = [min(min_teil, o) for o in oben]
    if sum(oben) < min_gesamt - 1e-9 or sum(unten) > max_gesamt + 1e-9:
        return None
    ziele = [min(max(n, u), o) for n, u, o in zip(natuerlich, unten, oben)]
    if sum(ziele) < min_gesamt:
        ziele = _angleichen(ziele, oben, min_gesamt, 1)
    elif sum(ziele) > max_gesamt:
        ziele = _angleichen(ziele, unten, max_gesamt, -1)
    return ziele
