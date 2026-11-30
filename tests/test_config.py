import pytest

from clips.config import load_config


def test_laedt_startwerte():
    cfg = load_config("streamers.yml")
    assert len(cfg.streamers) == 1
    s = cfg.streamers[0]
    assert s.login == "trymacs"
    assert s.name == "Trymacs"
    assert s.max_meldungen_pro_tag == 10
    assert cfg.tiktok_limit_24h == 5
    assert cfg.fenster_stunden == 6


def test_fehlendes_pflichtfeld(tmp_path):
    p = tmp_path / "s.yml"
    p.write_text(
        "streamers:\n  - login: a\n    name: A\n    min_views_per_minute: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="min_views"):
        load_config(p)
