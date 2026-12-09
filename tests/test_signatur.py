from clips.signatur import freigabe_url, heute_url, signieren


def test_signatur_vektoren():
    assert signieren("freigabe", "AwkwardHelplessSalamanderSwiftRage", "geheim") == "8ba0e98d770ca14436ffdaa5a1321077"
    assert signieren("heute", "2026-11-30", "geheim") == "f10f12f1aae27fed6ed9bf97f850b935"


def test_urls():
    assert freigabe_url("https://x.de", "abc", "geheim") == (
        "https://x.de/freigabe?clip=abc&sig=" + signieren("freigabe", "abc", "geheim")
    )
    assert heute_url("https://x.de", "2026-11-30", "geheim") == (
        "https://x.de/heute?d=2026-11-30&sig=f10f12f1aae27fed6ed9bf97f850b935"
    )


def test_ranking_url():
    from clips.signatur import ranking_url

    assert signieren("ranking", "r1", "geheim") == "5b3891cf2da9780725c34e46f42bcfa9"
    assert ranking_url("https://x.de", "r1", "geheim") == (
        "https://x.de/ranking?id=r1&sig=5b3891cf2da9780725c34e46f42bcfa9"
    )
