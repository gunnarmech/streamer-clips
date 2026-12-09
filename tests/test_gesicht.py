import random

from clips.gesicht import Box, stabile_box

B, H = 1920, 1080


def rausch(rng, x, y, w, h, s=4):
    return Box(x + rng.randint(-s, s), y + rng.randint(-s, s), w + rng.randint(-s, s), h + rng.randint(-s, s))


def test_stabil_gefunden():
    rng = random.Random(1)
    bilder = [[rausch(rng, 1600, 800, 120, 120)] if i < 8 else [] for i in range(10)]
    box = stabile_box(bilder, B, H)
    assert box is not None
    assert abs(box.x - 1600) <= 6 and abs(box.y - 800) <= 6
    assert abs(box.w - 120) <= 6 and abs(box.h - 120) <= 6


def test_springendes_gesicht_verworfen():
    bilder = [[Box(100 + i * 150, 100 + i * 70, 120, 120)] for i in range(10)]
    assert stabile_box(bilder, B, H) is None


def test_zu_klein():
    bilder = [[Box(1600, 800, 30, 30)] for _ in range(10)]
    assert stabile_box(bilder, B, 1080) is None


def test_zwei_kandidaten():
    rng = random.Random(2)
    bilder = []
    for i in range(10):
        bild = []
        if i < 9:
            bild.append(rausch(rng, 1600, 800, 120, 120))
        if i < 5:
            bild.append(rausch(rng, 200, 200, 150, 150))
        bilder.append(bild)
    box = stabile_box(bilder, B, H)
    assert box is not None
    assert abs(box.x - 1600) <= 6


def test_keine_bilder():
    assert stabile_box([], B, H) is None
