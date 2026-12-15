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


def test_config_llm_modelle(tmp_path):
    p = tmp_path / "s.yml"
    p.write_text("llm_modelle:\n  - a/b:free\n  - c/d:free\nstreamers: []\n", encoding="utf-8")
    assert load_config(p).llm_modelle == ["a/b:free", "c/d:free"]
    p.write_text("streamers: []\n", encoding="utf-8")
    assert load_config(p).llm_modelle == []


def test_config_llm_bildmodelle(tmp_path):
    p = tmp_path / "s.yml"
    p.write_text("llm_bildmodelle:\n  - a/b:free\nstreamers: []\n", encoding="utf-8")
    assert load_config(p).llm_bildmodelle == ["a/b:free"]
    p.write_text("streamers: []\n", encoding="utf-8")
    assert load_config(p).llm_bildmodelle == []


def test_streamers_yml_hat_bildmodelle():
    assert load_config("streamers.yml").llm_bildmodelle[0] == "meta/muse-ember-1.1:free"


def test_config_ranking_quelle_ungueltig_fehler(tmp_path):
    p = tmp_path / "s.yml"
    p.write_text("ranking_quelle: youtube\nstreamers: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="ranking_quelle"):
        load_config(p)


def test_config_bestof_felder(tmp_path):
    p = tmp_path / "s.yml"
    p.write_text(
        "ranking_quelle: beide\nstreamers:\n  - login: a\n    name: A\n    min_views_per_minute: 1\n"
        "    min_views: 1\n    bestof_quellen: [\"https://y/@x/videos\"]\n",
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.ranking_quelle == "beide"
    assert cfg.streamers[0].bestof_quellen == ["https://y/@x/videos"]


def test_config_standard_bestof(tmp_path):
    p = tmp_path / "s.yml"
    p.write_text("streamers: []\n", encoding="utf-8")
    assert load_config(p).ranking_quelle == "bestof"


def test_streamers_yml_trymacs_bestof():
    cfg = load_config("streamers.yml")
    assert cfg.ranking_quelle == "bestof"
    assert cfg.streamers[0].bestof_quellen == ["https://www.youtube.com/@LostMoments/videos"]
