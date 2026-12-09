from unittest.mock import MagicMock, patch
from pathlib import Path

from clips import kern


def test_spitzen_abstand():
    laut = [0.1] * 200
    laut[50] = 0.9
    laut[70] = 1.0
    assert kern.spitzen(laut, 0.0, 20.0) == [7.0]
    laut[70] = 0.1
    laut[110] = 1.0
    assert kern.spitzen(laut, 0.0, 20.0) == [5.0, 11.0]


def test_lautheit_ohne_ton():
    container = MagicMock()
    container.streams.audio = []
    container.__enter__.return_value = container
    with patch("clips.kern.av.open", return_value=container):
        assert kern.lautheit(Path("x.mp4")) == []
