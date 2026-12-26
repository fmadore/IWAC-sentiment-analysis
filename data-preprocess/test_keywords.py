"""The shared keyword payload: construction, validation and the export's scoping."""

import importlib.util
import json
from pathlib import Path

import pytest
from iwac_preprocess.keywords import KEYWORDS_FILENAME, article_keywords, build_keywords_payload
from validate_generated_data import ContractError, validate_keywords

ROWS = [
    {"o:id": 40, "subject": "Hadj|Ahmadiyya|Ahmadiyya", "spatial": "Pô|Dakar|Dakar"},
    {"o:id": 3, "subject": "Hadj", "spatial": None},
    {"o:id": 7, "subject": float("nan"), "spatial": ""},
]


def test_an_article_carries_each_keyword_once_and_short_names_survive():
    assert article_keywords("Ahmadiyya| Ahmadiyya |Hadj") == ["Ahmadiyya", "Hadj"]
    assert article_keywords("Pô|Bè|") == ["Pô", "Bè"]
    assert article_keywords(None) == []


def test_frequent_terms_come_first_and_articles_are_ordered_by_id():
    payload = build_keywords_payload(ROWS)
    assert payload["subjects"] == ["Hadj", "Ahmadiyya"]
    assert payload["spatial"] == ["Dakar", "Pô"]
    # Article 7 has no keyword at all, so it carries no edge.
    assert list(payload["articles"].items()) == [("3", [[0], []]), ("40", [[0, 1], [1, 0]])]
    assert "source" not in payload


def test_the_bytes_do_not_depend_on_upstream_row_order():
    assert json.dumps(build_keywords_payload(ROWS)) == json.dumps(
        build_keywords_payload(reversed(ROWS))
    )


def published(tmp_path: Path, payload: dict) -> Path:
    (tmp_path / KEYWORDS_FILENAME).write_text(json.dumps(payload), encoding="utf-8")
    return tmp_path


def test_a_built_payload_validates(tmp_path):
    validate_keywords({"3", "7", "40"}, published(tmp_path, build_keywords_payload(ROWS)))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"subjects": []}, "vocabulary is empty"),
        ({"subjects": ["Hadj", "Hadj"]}, "must be unique"),
        ({"subjects": ["Hadj", " "]}, "non-empty string"),
        ({"subjects": ["Hadj", "Ahmadiyya", "Orphan"]}, "no article carries"),
        ({"articles": {"99": [[0], []]}}, "unknown article 99"),
        ({"articles": {"3": [[5], []]}}, "unknown keyword"),
        ({"articles": {"3": [[True], []]}}, "unknown keyword"),
        ({"articles": {"3": [[0, 0], []]}}, "repeats a keyword"),
        ({"articles": {"3": [[0]]}}, "its subjects and its places"),
        ({"articles": {}}, "maps no article"),
    ],
)
def test_a_malformed_payload_is_refused(tmp_path, change, message):
    payload = {**build_keywords_payload(ROWS), **change}
    with pytest.raises(ContractError, match=message):
        validate_keywords({"3", "7", "40"}, published(tmp_path, payload))


def test_the_export_scopes_to_the_base_and_records_its_revision(tmp_path, monkeypatch):
    path = Path(__file__).with_name("keywords-export.py")
    spec = importlib.util.spec_from_file_location("iwac_keywords_export", path)
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "iwac_articles_base.json").write_text(
        json.dumps([{"o:id": 3}, {"o:id": 7}]), encoding="utf-8"
    )
    monkeypatch.setattr(script, "get_webapp_data_dir", lambda: str(data_dir))
    monkeypatch.setattr(script, "get_staging_dir", lambda: str(tmp_path / "staging"))
    monkeypatch.setattr(script, "load_iwac_metadata_records", lambda columns: ROWS)
    monkeypatch.setattr(script, "get_source_revision", lambda repo: "a" * 40)
    # Without a place keyword the vocabulary is empty and the file is refused.
    with pytest.raises(ContractError, match="vocabulary is empty"):
        script.main()
    assert not (data_dir / KEYWORDS_FILENAME).exists()
    monkeypatch.setattr(
        script,
        "load_iwac_metadata_records",
        lambda columns: [*ROWS[:1], {**ROWS[1], "spatial": "Dakar"}, ROWS[2]],
    )
    script.main()
    payload = json.loads((data_dir / KEYWORDS_FILENAME).read_text(encoding="utf-8"))
    assert payload["articles"] == {"3": [[0], [0]]}
    assert payload["source"]["revision"] == "a" * 40
