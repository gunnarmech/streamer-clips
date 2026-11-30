"""Untertitel: Transkription mit faster-whisper und Ausgabe als ASS."""

import re
from dataclasses import dataclass
from pathlib import Path

PAUSE_GRENZE = 0.6
_SONDERZEICHEN = re.compile(r"[{}\\]")
_modell = None


@dataclass
class Wort:
    text: str
    start: float
    ende: float


def transkribieren(pfad: Path) -> list[Wort]:
    global _modell
    if _modell is None:
        from faster_whisper import WhisperModel

        _modell = WhisperModel("small", device="cpu", compute_type="int8")
    segmente, _ = _modell.transcribe(
        str(pfad), language="de", word_timestamps=True, vad_filter=True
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
        text = _SONDERZEICHEN.sub("", w.text).strip().upper()
        if text:
            ergebnis.append(Wort(text, w.start, w.ende))
    return ergebnis


def ass_text(
    woerter: list[Wort], max_woerter: int = 3, y_mitte: int = 1500
) -> str | None:
    woerter = _bereinigt(woerter)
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
        "Style: Clip,Montserrat ExtraBold,80,&H00FFFFFF,&H00FFFFFF,"
        "&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,6,0,5,10,10,10,1\n"
        "\n"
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
