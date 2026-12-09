import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from clips import vorschlag, zustand  # noqa: E402
from clips.zustand import Zustand  # noqa: E402
from ranking_verwerfen import hauptprogramm, verwerfen  # noqa: E402


def _z() -> Zustand:
    plaetze = [{"id": f"c{i}"} for i in range(5)]
    return Zustand(
        rankings={"trymacs-2026-12-09": {"status": "rendern", "plaetze": plaetze, "ersatz": [{"id": "e1"}]}},
        clips={"r-trymacs-2026-12-09": {"status": "gemeldet", "titel": "Top 5"}},
    )


def test_verwerfen_setzt_status_und_gibt_clips_frei():
    z = _z()
    assert vorschlag.verbraucht(z) != set()
    assert verwerfen(z, "trymacs-2026-12-09") is True
    assert z.rankings["trymacs-2026-12-09"]["status"] == "verworfen"
    assert z.clips["r-trymacs-2026-12-09"]["status"] == "verworfen"
    assert vorschlag.verbraucht(z) == set()


def test_verwerfen_ohne_render_eintrag_und_unbekannte_id():
    z = _z()
    del z.clips["r-trymacs-2026-12-09"]
    assert verwerfen(z, "trymacs-2026-12-09") is True
    assert "r-trymacs-2026-12-09" not in z.clips
    assert verwerfen(z, "nix") is False


def test_hauptprogramm_speichert(tmp_path):
    zustand.speichern(_z(), tmp_path)
    assert hauptprogramm([str(tmp_path), "trymacs-2026-12-09"]) == 0
    assert zustand.laden(tmp_path).rankings["trymacs-2026-12-09"]["status"] == "verworfen"
    assert hauptprogramm([str(tmp_path), "nix"]) == 1
