"""Untertitel: Transkription mit faster-whisper und Ausgabe als ASS."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

PAUSE_GRENZE = 0.6
_SONDERZEICHEN = re.compile(r"[{}\\]")
_modelle: dict = {}

UNTERTITEL_STIL = (
    "Style: Clip,Montserrat ExtraBold,80,&H00FFFFFF,&H00FFFFFF,"
    "&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,6,0,5,10,10,10,1\n"
)


@dataclass
class Wort:
    text: str
    start: float
    ende: float


BEGRIFFE_PFAD = Path(__file__).resolve().parent.parent / "streamers.yml"


def begriffe(pfad: Path = BEGRIFFE_PFAD) -> list[str]:
    """Namen und Woerter, die Whisper sonst verhoert (Schluessel whisper_begriffe)."""
    try:
        import yaml

        roh = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return []
    return [str(b) for b in (roh.get("whisper_begriffe") or []) if str(b).strip()]


def einblenden(pfad: Path = BEGRIFFE_PFAD) -> bool:
    """Untertitel ins Video brennen? Schluessel untertitel_einblenden, Standard aus
    (andere Clipper nutzen keine; TikTok erzeugt eigene automatische Untertitel)."""
    try:
        import yaml

        roh = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return False
    return bool(roh.get("untertitel_einblenden", False))


def transkribieren(pfad: Path, modell: str | None = None) -> list[Wort]:
    name = modell or os.environ.get("WHISPER_MODELL") or "medium"
    liste = begriffe()
    if name not in _modelle:
        from faster_whisper import WhisperModel

        _modelle[name] = WhisperModel(name, device="cpu", compute_type="int8")
    segmente, _ = _modelle[name].transcribe(
        str(pfad), language="de", word_timestamps=True, vad_filter=True,
        initial_prompt=(", ".join(liste) + ".") if liste else None,
    )
    return [
        Wort(w.word.strip(), w.start, w.end)
        for segment in segmente
        for w in (segment.words or [])
        if w.word.strip()
    ]


def _zeit(sekunden: float) -> str:
    cs = round(max(sekunden, 0.0) * 100)
    h, rest = divmod(cs, 360000)
    m, rest = divmod(rest, 6000)
    s, c = divmod(rest, 100)
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def _bereinigt(woerter: list[Wort]) -> list[Wort]:
    ergebnis = []
    for w in woerter:
        text = _SONDERZEICHEN.sub("", w.text).strip()
        if text:
            ergebnis.append(Wort(text, w.start, w.ende))
    return ergebnis


def ass_text(
    woerter: list[Wort],
    max_woerter: int = 3,
    y_mitte: int = 960,
    versatz: float = 0.0,
) -> str | None:
    woerter = [
        Wort(w.text, w.start - versatz, w.ende - versatz)
        for w in _bereinigt(woerter)
        if w.ende - versatz >= 0
    ]
    if not woerter:
        return None
    gruppen: list[list[Wort]] = []
    for w in woerter:
        if (
            gruppen
            and len(gruppen[-1]) < max_woerter
            and w.start - gruppen[-1][-1].ende <= PAUSE_GRENZE
        ):
            gruppen[-1].append(w)
        else:
            gruppen.append([w])
    kopf = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        + UNTERTITEL_STIL
        + "\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, "
        "Effect, Text\n"
    )
    zeilen = [
        f"Dialogue: 0,{_zeit(g[0].start)},{_zeit(g[-1].ende)},Clip,,0,0,0,,"
        f"{{\\pos(540,{y_mitte})}}{' '.join(w.text for w in g)}"
        for g in gruppen
    ]
    return kopf + "\n".join(zeilen) + "\n"
