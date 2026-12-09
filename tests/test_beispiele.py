import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from beispiele import _dauer  # noqa: E402


def test_dauer_in_sekunden():
    assert _dauer("  Duration: 01:02:03.50, start: 0.0") == 3723.5
    assert _dauer("  Duration: 00:00:29.04, start") == 29.04


def test_dauer_fehlt_gibt_null():
    assert _dauer("kein Video") == 0.0
