"""Extreme-keyword analysis, tested on a hand-built corpus."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from iwac_preprocess import CONTRACT_V1, CONTRACT_V2
from iwac_preprocess.extremes import (
    CATEGORIES,
    analyze_extreme_keywords,
    clean_and_split_keywords,
)
from test_generation import fake_record
from validate_generated_data import EXTREME_CATEGORIES


def v1_row(article_id, *, polarity, subjectivity, centrality, **extra):
    prefix = CONTRACT_V1.hf_column_prefixes["chatgpt"]
    return {
        "o:id": article_id,
        "title": f"Article {article_id}",
        "country": "Togo",
        "newspaper": "Togo-Presse",
        "pub_date": "2001-05-12",
        f"{prefix}_polarite": polarity,
        f"{prefix}_subjectivite_score": subjectivity,
        f"{prefix}_centralite_islam_musulmans": centrality,
        **extra,
    }


def test_keywords_are_split_trimmed_and_short_ones_dropped():
    assert clean_and_split_keywords(" islam | ok |musulman||") == ["islam", "musulman"]
    assert clean_and_split_keywords(None) == []
    assert clean_and_split_keywords(float("nan")) == []


def test_the_category_keys_are_the_ones_the_validator_and_webapp_read():
    assert {category.key for category in CATEGORIES} == EXTREME_CATEGORIES


def test_an_article_counts_in_every_category_it_matches():
    records = [
        v1_row(
            1,
            polarity="Très négatif",
            subjectivity=5,
            centrality="Très central",
            subject="islam|mosquée",
            spatial="Lomé",
        ),
        v1_row(2, polarity="Neutre", subjectivity=3, centrality="Secondaire"),
        v1_row(3, polarity=None, subjectivity=None, centrality=None),
    ]
    result = analyze_extreme_keywords(records, "chatgpt", contract=CONTRACT_V1)

    analysis = result["analysis"]
    assert analysis["polarity_very_negative"]["article_ids"] == ["1"]
    assert analysis["subjectivity_extreme_high"]["article_ids"] == ["1"]
    assert analysis["centrality_very_central"]["article_ids"] == ["1"]
    assert analysis["polarity_very_positive"]["article_ids"] == []
    assert analysis["polarity_very_negative"]["subject"] == {"islam": 1, "mosquée": 1}
    assert analysis["polarity_very_negative"]["by_country"] == {"Togo": 1}
    # Stored once, referenced from every category it belongs to.
    assert set(result["articles_index"]) == {"1"}
    # Every processed article is in the denominator, annotated or not.
    assert result["statistics"]["total_articles"] == 3
    assert result["statistics"]["polarity_very_negative_count"] == 1


def test_the_payload_is_stamped_with_its_generation():
    result = analyze_extreme_keywords([], "luna", contract=CONTRACT_V2)
    assert result["schema_version"] == CONTRACT_V2.schema_version
    assert result["analysis_version"] == "v2"
    assert result["model"] == "luna"


def test_v2_subjectivity_labels_are_decoded_before_matching():
    prefix = CONTRACT_V2.hf_column_prefixes["luna"]
    record = {
        "o:id": 1,
        f"{prefix}_polarite": "Neutre",
        f"{prefix}_subjectivite_score": "Très objectif",
        f"{prefix}_centralite_islam_musulmans": "Central",
    }
    result = analyze_extreme_keywords([record], "luna", contract=CONTRACT_V2)
    assert result["analysis"]["subjectivity_extreme_low"]["article_ids"] == ["1"]


def test_an_unknown_v2_subjectivity_label_fails_loudly():
    prefix = CONTRACT_V2.hf_column_prefixes["luna"]
    record = {"o:id": 1, f"{prefix}_subjectivite_score": "Assez subjectif"}
    with pytest.raises(ValueError):
        analyze_extreme_keywords([record], "luna", contract=CONTRACT_V2)


def test_an_unknown_polarity_label_raises_instead_of_matching_nothing():
    """A renamed label used to publish an empty category that still validated."""
    records = [v1_row(1, polarity="Tres negatif", subjectivity=3, centrality="Central")]
    with pytest.raises(ValueError, match="polarity label 'Tres negatif'"):
        analyze_extreme_keywords(records, "chatgpt", contract=CONTRACT_V1)


def test_an_unknown_centrality_label_raises():
    records = [v1_row(1, polarity="Neutre", subjectivity=3, centrality="Peripherique")]
    with pytest.raises(ValueError, match="centrality label"):
        analyze_extreme_keywords(records, "chatgpt", contract=CONTRACT_V1)


@pytest.mark.parametrize("contract", [CONTRACT_V1, CONTRACT_V2])
def test_every_category_label_is_a_contract_label(contract):
    from iwac_preprocess.extremes import check_category_labels

    check_category_labels(contract)


def test_a_category_label_missing_from_the_contract_is_refused(monkeypatch):
    from iwac_preprocess import extremes

    monkeypatch.setattr(extremes, "EXTREME_CENTRALITY_MARGINAL", "Périphérique")
    with pytest.raises(ValueError, match="Périphérique"):
        extremes.check_category_labels(CONTRACT_V1)


def test_the_provenance_block_is_published_only_when_given():
    from iwac_preprocess.extremes import build_extremes_payloads
    from iwac_preprocess.serialization import provenance_block

    records = [v1_row(1, polarity="Neutre", subjectivity=3, centrality="Central")]
    assert "source" not in analyze_extreme_keywords(records, "chatgpt", contract=CONTRACT_V1)
    source = provenance_block("example/corpus", "abc123")
    payloads = build_extremes_payloads(records, CONTRACT_V1, source)
    assert set(payloads) == {
        f"iwac_extreme_analysis_{model_id}.json" for model_id in CONTRACT_V1.model_names
    }
    assert all(payload["source"] == source for payload in payloads.values())


@pytest.fixture
def script(tmp_path, monkeypatch):
    """``extreme-analysis.py`` on a two-article corpus, publishing to a temporary folder."""
    path = Path(__file__).with_name("extreme-analysis.py")
    spec = importlib.util.spec_from_file_location("iwac_extreme_analysis", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    # Article 3 was ingested upstream after the base was written.
    records = [fake_record(i, CONTRACT_V1, subject="Hadj") for i in (1, 2, 3)]
    (data_dir / "iwac_articles_base.json").write_text(
        json.dumps([{"o:id": 1}, {"o:id": 2}]), encoding="utf-8"
    )
    score = {
        "polarite": "Neutre",
        "subjectivite_score": 3,
        "centralite_islam_musulmans": "Central",
    }
    monkeypatch.setattr(module, "get_webapp_data_dir", lambda: str(data_dir))
    monkeypatch.setattr(module, "get_staging_dir", lambda: str(tmp_path / "staging"))
    monkeypatch.setattr(module, "load_iwac_records", lambda contract: records)
    monkeypatch.setattr(module, "get_source_revision", lambda repo: "b" * 40)
    monkeypatch.setattr(
        module,
        "read_scores",
        lambda contract, directory: {
            model_id: {"1": score, "2": score} for model_id in contract.model_names
        },
    )
    return module, data_dir


def test_the_generation_is_required_and_v2_publishes_no_extremes(script, capsys):
    module, data_dir = script
    for argv, message in (([], "--generation"), (["--generation", "v2"], "keywords-export.py")):
        with pytest.raises(SystemExit):
            module.main(argv)
        assert message in capsys.readouterr().err
    assert [path.name for path in data_dir.iterdir()] == ["iwac_articles_base.json"]


def test_a_v1_run_publishes_one_scoped_file_per_model(script):
    module, data_dir = script
    module.main(["--generation", "v1"])
    names = {path.name for path in data_dir.glob("iwac_extreme_analysis_*.json")}
    assert names == {f"iwac_extreme_analysis_{m}.json" for m in CONTRACT_V1.model_names}
    payload = json.loads(
        (data_dir / "iwac_extreme_analysis_chatgpt.json").read_text(encoding="utf-8")
    )
    assert payload["statistics"]["total_articles"] == 2
    assert payload["source"]["revision"] == "b" * 40
