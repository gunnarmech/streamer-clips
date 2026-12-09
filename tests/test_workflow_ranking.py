from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ranking.yml"


def test_gruppe_je_ranking_ohne_abbrechen():
    w = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert w["concurrency"]["group"] == "ranking-${{ inputs.ranking_id }}"
    assert w["concurrency"]["cancel-in-progress"] is False


def test_inputs_nicht_in_run_zeilen():
    w = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    for schritt in w["jobs"]["ranking"]["steps"]:
        assert "inputs." not in schritt.get("run", "")
