"""Argument handling of the side scripts, without running anything networked."""

from __future__ import annotations

import importlib.util
import io
import json
import random
import sys
from pathlib import Path

import pytest
from validate_generated_data import ContractError


def load(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def basemap():
    return load("basemap-export.py", "iwac_basemap_export")


@pytest.fixture(scope="module")
def differences():
    return load("significant-differences-export.py", "iwac_significant_differences")


def test_basemap_downloads_from_the_requested_ref(basemap):
    sha = "0123456789abcdef0123456789abcdef01234567"
    assert f"/natural-earth-vector/{sha}/geojson/" in basemap.source_url(sha)
    assert "/master/" in basemap.source_url()


@pytest.mark.parametrize("ref", ["", "../etc", "a b", "x?y=1"])
def test_basemap_refuses_something_that_is_not_a_ref(basemap, ref):
    with pytest.raises(ValueError):
        basemap.source_url(ref)


NATURAL_EARTH_FEATURE = {
    "type": "Feature",
    "properties": {"NAME": "Togo", "ISO_A3": "TGO", "POP_EST": 1},
    "geometry": {"type": "Polygon", "coordinates": [[[0.123, 6.456], [1.0, 6.0], [0.0, 7.0]]]},
}


@pytest.fixture
def offline_basemap(basemap, monkeypatch, tmp_path):
    """The exporter with its download and its directories replaced; returns a setter."""
    target = tmp_path / "data"
    target.mkdir()
    monkeypatch.setattr(basemap, "get_webapp_data_dir", lambda: str(target))
    monkeypatch.setattr(basemap, "get_staging_dir", lambda: str(tmp_path / "staging"))

    def serve(payload: dict) -> Path:
        body = json.dumps(payload).encode("utf-8")
        monkeypatch.setattr(
            basemap.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(body)
        )
        return target

    return serve


def test_the_basemap_export_publishes_a_validated_collection(basemap, offline_basemap):
    target = offline_basemap({"type": "FeatureCollection", "features": [NATURAL_EARTH_FEATURE]})
    basemap.main(["--ref", "abc123"])
    published = json.loads((target / basemap.OUTPUT_FILENAME).read_text(encoding="utf-8"))
    (feature,) = published["features"]
    assert feature["properties"] == {"name": "Togo", "iso_a3": "TGO"}
    assert feature["geometry"]["coordinates"][0][0] == [0.12, 6.46]


@pytest.mark.parametrize(
    "upstream", [{"type": "FeatureCollection", "features": []}, {}], ids=["empty", "no-features"]
)
def test_an_empty_upstream_response_never_replaces_the_basemap(basemap, offline_basemap, upstream):
    target = offline_basemap(upstream)
    previous = '{"type":"FeatureCollection","features":["kept"]}'
    (target / basemap.OUTPUT_FILENAME).write_text(previous, encoding="utf-8")
    with pytest.raises(ContractError, match="holds no features"):
        basemap.main(["--ref", "abc123"])
    assert (target / basemap.OUTPUT_FILENAME).read_text(encoding="utf-8") == previous


def test_differences_parse_their_own_arguments(differences):
    args = differences.parse_args([])
    assert args.seed == differences.DEFAULT_SEED == 42
    assert not args.all_pairs and args.pairs is None
    args = differences.parse_args(["--pair", "gemini-mistral", "--seed", "913"])
    assert args.pairs == ["gemini-mistral"] and args.seed == 913


def test_differences_draw_the_assignment_from_the_seeded_generator(differences):
    """The draw is reproducible for a seed, and only the seed decides it."""

    def draw(seed):
        _, first_is_a = differences.extract_significant_differences(
            [], "chatgpt", "gemini", random.Random(seed)
        )
        return first_is_a

    assert draw(42) == draw(42)
    assert {draw(seed) for seed in range(20)} == {True, False}


def test_differences_prefer_the_private_mirrors_text(differences, monkeypatch):
    """The public projection blanks OCR per row; the mirror's text fills it."""
    analysis = {
        key: None
        for key in (
            "polarite",
            "polarite_justification",
            "subjectivite_score",
            "subjectivite_justification",
            "centralite_islam_musulmans",
            "centralite_justification",
        )
    }
    monkeypatch.setattr(differences, "extract_model_analysis", lambda item, model: analysis)
    conflict = dict.fromkeys(
        ("polarity_diff", "subjectivity_diff", "centrality_diff", "total_diff"), 3
    )
    monkeypatch.setattr(
        differences,
        "calculate_discrepancies",
        lambda a, b: {**conflict, "has_significant_conflict": True},
    )
    records = [{"o:id": 7, "OCR": ""}, {"o:id": 8, "OCR": "public text"}]

    rows, _ = differences.extract_significant_differences(
        records, "chatgpt", "gemini", random.Random(0), {"7": "private text"}
    )
    assert [row["article_text"] for row in rows] == ["private text", "public text"]

    rows, _ = differences.extract_significant_differences(
        records, "chatgpt", "gemini", random.Random(0)
    )
    assert [row["article_text"] for row in rows] == ["", "public text"]
