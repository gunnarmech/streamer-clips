"""Bildausschnitt fuer den Clipbereich und Zoom aufs Streamer-Gesicht (ffmpeg-Filterkette)."""

from __future__ import annotations

import math

from clips.gesicht import Box

# x, y, Breite, Hoehe im 1080x1920-Bild
CLIPBEREICH = (0, 860, 1080, 940)
_BW, _BH = CLIPBEREICH[2], CLIPBEREICH[3]
# Sicherheitsrand um das Gesicht (Quellpixel), damit Rundung es nie anschneidet
_RAND = 2


def grundausschnitt(breite: int, hoehe: int, gesicht: Box | None) -> Box:
    """Groesster Ausschnitt im Verhaeltnis 1080:940, waagerecht aufs Gesicht ausgerichtet."""
    h = hoehe
    w = round(h * _BW / _BH)
    if w > breite:
        w = breite
        h = round(w * _BH / _BW)
    y = (hoehe - h) // 2
    if gesicht is None:
        return Box((breite - w) // 2, y, w, h)
    cx = gesicht.x + gesicht.w / 2
    x = round(cx - w / 2)
    x = max(0, min(x, breite - w))
    return Box(x, y, w, h)


def zoom_faktor(
    t: float,
    spitzen: list[float],
    stark: float = 1.6,
    rein: float = 0.3,
    halten: float = 1.2,
    raus: float = 0.3,
) -> float:
    """Zoomfaktor zur Zeit t (1.0 ausserhalb der Spitzen), bei ueberlappenden Spitzen der groesste."""
    z = 1.0
    for a in spitzen:
        b = a + rein
        c = b + halten
        d = c + raus
        if t < a or t > d:
            continue
        if t >= b and t <= c:
            wert = stark
        elif t < b:
            wert = 1.0 + (stark - 1.0) * (t - a) / rein
        else:
            wert = stark - (stark - 1.0) * (t - c) / raus
        z = max(z, wert)
    return z


def _zmax(grund: Box, gesicht: Box) -> float:
    """Groesster Zoom, bei dem das Gesicht (mit Rand) noch ganz in den Ausschnitt passt."""
    return max(1.0, min(grund.w / (gesicht.w + 2 * _RAND), grund.h / (gesicht.h + 2 * _RAND)))


def _breite_skaliert(z: float) -> int:
    """Breite des skalierten Grundausschnitts (gerade, wie im Filter)."""
    return 2 * math.trunc(_BW * z / 2)


def _wirksamer_zoom(t: float, grund: Box, gesicht: Box, spitzen: list[float]) -> float:
    return max(1.0, min(zoom_faktor(t, spitzen), _zmax(grund, gesicht)))


def ausschnitt_bei(t: float, grund: Box, gesicht: Box | None, spitzen: list[float]) -> Box:
    """Sichtbarer Ausschnitt in Quellpixeln zur Zeit t (Rechenvorlage zur Filterkette)."""
    if gesicht is None or not spitzen:
        return grund
    z = _wirksamer_zoom(t, grund, gesicht, spitzen)
    sw = _breite_skaliert(z)
    sh = 2 * math.trunc(_BH * z / 2)
    # Fensterbreite/-hoehe im Grundausschnitt (Quellpixel)
    fw = grund.w * _BW / sw
    fh = grund.h * _BH / sh
    gcx, gcy = gesicht.mitte
    x0 = max(grund.x, min(gcx - fw / 2, grund.x + grund.w - fw))
    y0 = max(grund.y, min(gcy - fh / 2, grund.y + grund.h - fh))
    x1 = min(grund.x + grund.w, math.ceil(x0 + fw))
    y1 = min(grund.y + grund.h, math.ceil(y0 + fh))
    x0 = max(grund.x, math.floor(x0))
    y0 = max(grund.y, math.floor(y0))
    return Box(x0, y0, x1 - x0, y1 - y0)


def _zahl(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def _spitzen_ausdruck(a: float, stark: float, rein: float, halten: float, raus: float) -> str:
    b = a + rein
    c = b + halten
    d = c + raus
    st = _zahl(stark)
    m = _zahl(stark - 1.0)
    return (
        f"if(between(t,{_zahl(a)},{_zahl(b)}),1+{m}*(t-{_zahl(a)})/{_zahl(rein)},"
        f"if(between(t,{_zahl(b)},{_zahl(c)}),{st},"
        f"if(between(t,{_zahl(c)},{_zahl(d)}),{st}-{m}*(t-{_zahl(c)})/{_zahl(raus)},1)))"
    )


def _zoom_ausdruck(spitzen: list[float], zmax: float) -> str:
    teile = [_spitzen_ausdruck(a, 1.6, 0.3, 1.2, 0.3) for a in spitzen]
    z = teile[0]
    for teil in teile[1:]:
        z = f"max({z},{teil})"
    return f"max(1,min({_zahl(zmax)},{z}))"


def crop_filter(grund: Box, gesicht: Box | None, spitzen: list[float], breite: int, hoehe: int) -> str:
    """ffmpeg-Filterkette: fester Grundausschnitt, bei Spitzen Zoom zum Gesicht, Ausgabe 1080x940."""
    fest = f"crop={grund.w}:{grund.h}:{grund.x}:{grund.y}"
    if gesicht is None or not spitzen:
        return f"{fest},scale={_BW}:{_BH},setsar=1"
    z = _zoom_ausdruck(sorted(spitzen), _zmax(grund, gesicht))
    gcx, gcy = gesicht.mitte
    rel_x = _zahl((gcx - grund.x) / grund.w)
    rel_y = _zahl((gcy - grund.y) / grund.h)
    sw = f"2*trunc({_BW}*({z})/2)"
    sh = f"2*trunc({_BH}*({z})/2)"
    skaliert = f"scale=w='{sw}':h='{sh}':eval=frame"
    # iw/ih werden im crop nicht je Bild nachgefuehrt, darum die skalierte Groesse aus dem Zoomausdruck
    ausschnitt = (
        f"crop={_BW}:{_BH}:x='clip({rel_x}*({sw})-{_BW // 2},0,({sw})-{_BW})'"
        f":y='clip({rel_y}*({sh})-{_BH // 2},0,({sh})-{_BH})'"
    )
    return f"{fest},{skaliert},{ausschnitt},scale={_BW}:{_BH},setsar=1"
