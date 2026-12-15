"""Schnittfenster je Clip aus den Momentzeiten und Einpassen der Rankinglaenge."""

from dataclasses import dataclass

from clips.kern import _angleichen
from clips.moment import Bewertung
from clips.untertitel import Wort

NACHLAUF_S = 1.0  # Ende liegt so weit hinter reaktion_ende
WORT_TOLERANZ_S = 1.0  # so weit darf ein Wort den Schnitt nach vorn oder hinten verschieben
ENDE_ZUGABE_S = 2.0  # so weit darf das Ende beim Verlaengern ueber das Grundfenster hinaus
MAX_TEIL_S = 25.0
MIN_TEIL_S = 4.0
MIN_GESAMT_STANDARD = 61.5
RAND_S = 1e-6  # Zielwerte liegen knapp innerhalb, damit Rundung die Grenzen nicht verletzt


@dataclass(frozen=True)
class Grenzen:
    start: float  # Grundfenster
    ende: float
    kontext_start: float
    reaktion_ende: float
    dauer: float


def grundfenster(b: Bewertung, woerter: list[Wort], dauer: float) -> Grenzen | None:
    start = b.kontext_start
    davor = [w for w in woerter if w.start <= b.kontext_start]
    if davor and b.kontext_start - davor[-1].start <= WORT_TOLERANZ_S:
        start = davor[-1].start
    ende = min(dauer, b.reaktion_ende + NACHLAUF_S)
    for w in woerter:
        if w.start < ende < w.ende:
            ende = min(w.ende, ende + WORT_TOLERANZ_S, dauer)
            break
    if ende - start > MAX_TEIL_S + 1e-9:
        return None
    return Grenzen(start, ende, b.kontext_start, b.reaktion_ende, dauer)


def _verlaengern(fenster: list[list[float]], grenzen: list[Grenzen], ziel: float) -> None:
    """Erst vorn bis Clipanfang, dann hinten um hoechstens ENDE_ZUGABE_S; nie ueber MAX_TEIL_S."""
    laengen = [e - s for s, e in fenster]
    platz = [max(0.0, min(s, MAX_TEIL_S - l)) for (s, _), l in zip(fenster, laengen)]
    mehr = _angleichen([0.0] * len(fenster), platz, ziel - sum(laengen), 1)
    for f, m in zip(fenster, mehr):
        f[0] -= m
    laengen = [e - s for s, e in fenster]
    platz = [
        max(0.0, min(g.ende + ENDE_ZUGABE_S, g.dauer, f[1] + MAX_TEIL_S - l) - f[1])
        for f, g, l in zip(fenster, grenzen, laengen)
    ]
    mehr = _angleichen([0.0] * len(fenster), platz, ziel - sum(laengen), 1)
    for f, m in zip(fenster, mehr):
        f[1] += m


def _hinten_kuerzen(fenster: list[list[float]], grenzen: list[Grenzen], ziel: float) -> None:
    """Die laengsten Plaetze zuerst: gemeinsame Hoehe suchen, ab der gekappt wird."""
    laengen = [e - s for s, e in fenster]
    platz = [max(0.0, min(f[1] - g.reaktion_ende, l - MIN_TEIL_S)) for f, g, l in zip(fenster, grenzen, laengen)]
    noetig = sum(laengen) - ziel
    if noetig <= 1e-9:
        return

    def schnitt(hoehe: float) -> list[float]:
        return [min(p, max(0.0, l - hoehe)) for p, l in zip(platz, laengen)]

    if sum(schnitt(0.0)) < noetig:
        schnitt_ = platz
    else:
        unten, oben = 0.0, max(laengen)
        for _ in range(60):
            mitte = (unten + oben) / 2
            if sum(schnitt(mitte)) > noetig:
                unten = mitte
            else:
                oben = mitte
        schnitt_ = schnitt(oben)
    for f, k in zip(fenster, schnitt_):
        f[1] -= k


def _mindestlaenge(fenster: list[list[float]], grenzen: list[Grenzen]) -> bool:
    """Hebt jeden Platz unter MIN_TEIL_S auf MIN_TEIL_S: erst vorn bis 0, dann hinten (Zugabe, dauer)."""
    for f, g in zip(fenster, grenzen):
        fehlt = MIN_TEIL_S - (f[1] - f[0])
        if fehlt <= 0:
            continue
        vorn = min(f[0], fehlt)
        f[0] -= vorn
        fehlt -= vorn
        if fehlt > 0:
            hinten = min(g.ende + ENDE_ZUGABE_S, g.dauer) - f[1]
            if hinten < fehlt - 1e-9:
                return False
            f[1] += fehlt
    return True


def einpassen(
    grenzen: list[Grenzen], min_gesamt: float = MIN_GESAMT_STANDARD, max_gesamt: float = 89.8,
    verlaengern_bis: float | None = None,
) -> list[tuple[float, float]] | None:
    """verlaengern_bis: Ziel beim Verlaengern (Standard min_gesamt). Im Kurzrueckfall nutzt es das
    vorhandene Material bis dorthin; min_gesamt bleibt die echte Untergrenze der Pruefung."""
    fenster = [[g.start, g.ende] for g in grenzen]
    if not _mindestlaenge(fenster, grenzen):
        return None
    gesamt = sum(e - s for s, e in fenster)
    if gesamt < min_gesamt:
        _verlaengern(fenster, grenzen, max(min_gesamt, verlaengern_bis or 0.0) + RAND_S)
    elif gesamt > max_gesamt:
        # erst vorn (nie hinter kontext_start, Teil mindestens MIN_TEIL_S), dann hinten
        laengen = [e - s for s, e in fenster]
        platz = [max(0.0, min(g.kontext_start - f[0], l - MIN_TEIL_S)) for f, g, l in zip(fenster, grenzen, laengen)]
        weniger = _angleichen([0.0] * len(fenster), platz, gesamt - max_gesamt + RAND_S, 1)
        for f, w in zip(fenster, weniger):
            f[0] += w
        _hinten_kuerzen(fenster, grenzen, max_gesamt - RAND_S)
    gesamt = sum(e - s for s, e in fenster)
    if gesamt < min_gesamt or gesamt > max_gesamt:
        return None
    if any(e - s > MAX_TEIL_S + 1e-9 for s, e in fenster):
        return None
    return [(s, e) for s, e in fenster]
