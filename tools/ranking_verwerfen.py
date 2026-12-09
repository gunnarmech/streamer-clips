"""Verwirft ein Ranking und seinen Render-Eintrag, die Clips werden wieder frei.

Aufruf: python tools/ranking_verwerfen.py <zustand_ordner> <ranking_id>
"""

import sys
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WURZEL))

from clips import zustand  # noqa: E402
from clips.zustand import Zustand  # noqa: E402


def verwerfen(z: Zustand, ranking_id: str) -> bool:
    """Setzt Ranking und (falls vorhanden) Render-Clip auf "verworfen". False, wenn die ID fehlt."""
    if ranking_id not in z.rankings:
        return False
    z.rankings[ranking_id]["status"] = "verworfen"
    render = z.clips.get("r-" + ranking_id)
    if render is not None:
        render["status"] = "verworfen"
    return True


def hauptprogramm(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Aufruf: ranking_verwerfen.py <zustand_ordner> <ranking_id>", file=sys.stderr)
        return 2
    ordner, ranking_id = Path(argv[0]), argv[1]
    z = zustand.laden(ordner)
    if not verwerfen(z, ranking_id):
        print(f"Ranking nicht gefunden: {ranking_id}", file=sys.stderr)
        return 1
    zustand.speichern(z, ordner)
    print(f"Verworfen: {ranking_id}")
    return 0


if __name__ == "__main__":
    sys.exit(hauptprogramm(sys.argv[1:]))
