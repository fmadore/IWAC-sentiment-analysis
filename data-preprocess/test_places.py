"""The map payload: place lookup, edges, and scoping to the processed articles."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pandas as pd
import pytest
from iwac_preprocess.places import build_place_edges, build_place_lookup, build_places_payload
from validate_generated_data import ContractError


def load_script():
    path = Path(__file__).with_name("places-export.py")
    spec = importlib.util.spec_from_file_location("iwac_places_export", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def index_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "o:id": 10,
                "Type": "Lieux",
                "Titre": "Lomé",
                "Titre alternatif": "Lome|Bamako",
                "Coordonnées": "6.1319, 1.2228",
            },
            {
                "o:id": 11,
                "Type": "Lieux",
                "Titre": "Bamako",
                "Titre alternatif": None,
                "Coordonnées": "12.6392; -8.0029",
            },
            {
                "o:id": 12,
                "Type": "Lieux",
                "Titre": "Nowhere",
                "Titre alternatif": None,
                "Coordonnées": "not a coordinate",
            },
            {
                "o:id": 13,
                "Type": "Personnes",
                "Titre": "Somebody",
                "Titre alternatif": None,
                "Coordonnées": "1, 1",
            },
            {
                "o:id": 14,
                "Type": "Lieux",
                "Titre": "Niamey",
                "Titre alternatif": None,
                "Coordonnées": "13.5116, 2.1254",
            },
        ]
    )


def test_a_canonical_title_wins_over_another_records_alias():
    lookup, records = build_place_lookup(index_frame())
    assert lookup["Bamako"] == 11  # alias of Lomé, title of Bamako
    assert lookup["Lome"] == 10
    assert set(records) == {10, 11, 14}  # no coordinates, or not a place


def test_coordinates_are_rounded_to_the_export_precision():
    _, records = build_place_lookup(index_frame())
    assert records[11] == {"id": 11, "title": "Bamako", "lat": 12.6392, "lng": -8.0029}


def test_without_spatial_ids_a_place_and_its_alias_resolve_by_label_once():
    """The fallback for a source schema that predates ``spatial_ids``."""
    lookup, records = build_place_lookup(index_frame())
    edges = build_place_edges(
        [
            {"o:id": 1, "spatial": "Lomé|Lome|Atlantis"},
            {"o:id": 2, "spatial": None},
            {"o:id": None, "spatial": "Lomé"},
        ],
        lookup,
        records,
    )
    assert edges.edges == {"1": [10]}
    assert edges.mentions[10] == 1
    assert edges.unresolved == {"Atlantis": 1}
    assert edges.label_fallback == 1


def gourma_index() -> pd.DataFrame:
    """The two records behind issue #246, as the index subset carries them."""
    return pd.DataFrame(
        [
            {
                "o:id": "126862",
                "Type": "Lieux",
                "Titre": "Gourma",
                "Titre alternatif": "Gulmu",
                "Coordonnées": "",
            },
            {
                "o:id": "125974",
                "Type": "Lieux",
                "Titre": "Province du Gourma",
                "Titre alternatif": "Gourma",
                "Coordonnées": "12.083333,-0.5",
            },
            {
                "o:id": "311",
                "Type": "Lieux",
                "Titre": "Fada N'Gourma",
                "Titre alternatif": None,
                "Coordonnées": "12.0616,0.3584",
            },
        ]
    )


def test_an_ungeocoded_authority_does_not_borrow_an_alias_coordinates():
    """Article 3323 tags Gourma (126862, no coordinates); Province du Gourma
    (125974) lists "Gourma" as an alias. The label join put the article on the
    province; the id join leaves Gourma unmapped and says so."""
    lookup, records = build_place_lookup(gourma_index())
    assert lookup["Gourma"] == 125974  # the trap: the alias is in the label map
    edges = build_place_edges(
        [{"o:id": "3323", "spatial": "Fada N'Gourma|Gourma", "spatial_ids": "311|126862"}],
        lookup,
        records,
    )
    assert edges.edges == {"3323": [311]}
    assert edges.mentions[125974] == 0
    assert edges.unresolved == {"Gourma (126862)": 1}
    assert edges.label_fallback == 0
    payload = build_places_payload(records, edges)
    assert [place["id"] for place in payload["places"]] == [311]


def test_the_id_join_still_reaches_the_province_when_it_is_tagged():
    lookup, records = build_place_lookup(gourma_index())
    edges = build_place_edges(
        [{"o:id": 7, "spatial": "Province du Gourma|Gourma", "spatial_ids": "125974|126862"}],
        lookup,
        records,
    )
    assert edges.edges == {"7": [125974]}
    assert edges.mentions[125974] == 1
    assert edges.unresolved == {"Gourma (126862)": 1}


def test_id_resolution_ignores_labels_and_counts_each_place_once():
    lookup, records = build_place_lookup(index_frame())
    edges = build_place_edges(
        [
            # A label that matches nothing does not matter when the id is geocoded.
            {"o:id": 1, "spatial": "Lomé|Lomé (ville)|Mars", "spatial_ids": "10|10|99"},
            # No tags at all: the column is present but null.
            {"o:id": 2, "spatial": None, "spatial_ids": None},
            # Labels that do not line up with ids are reported by bare id.
            {"o:id": 3, "spatial": "Bamako", "spatial_ids": "11|12|x"},
        ],
        lookup,
        records,
    )
    assert edges.edges == {"1": [10], "3": [11]}
    assert edges.mentions == {10: 1, 11: 1}
    # 12 exists but has no usable coordinates; "x" is not an id.
    assert edges.unresolved == {"Mars (99)": 1, "12": 1, "x": 1}
    assert edges.label_fallback == 0


def test_only_cited_places_ship_sorted_by_id():
    lookup, records = build_place_lookup(index_frame())
    edges = build_place_edges([{"o:id": 1, "spatial": "Niamey|Bamako"}], lookup, records)
    payload = build_places_payload(records, edges)
    assert [place["id"] for place in payload["places"]] == [11, 14]
    assert payload["articles"] == {"1": [14, 11]}


@pytest.fixture
def stub_export(monkeypatch, tmp_path):
    script = load_script()
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "iwac_articles_base.json").write_text(
        json.dumps([{"o:id": 1}, {"o:id": 2}]), encoding="utf-8"
    )
    monkeypatch.setattr(script, "get_webapp_data_dir", lambda: str(data_dir))
    monkeypatch.setattr(script, "get_staging_dir", lambda: str(tmp_path / "staging"))
    monkeypatch.setattr(script, "load_iwac_index", index_frame)
    return script, data_dir


def test_an_article_ingested_after_the_panel_run_is_left_off_the_map(stub_export, monkeypatch):
    """The corpus grows after a panel run; its new articles carry no annotation.

    An unscoped export wrote their edges too, and `validate_places` rejects any
    edge outside the base, so the next regeneration would have failed CI.
    """
    script, data_dir = stub_export
    monkeypatch.setattr(
        script,
        "load_iwac_metadata_records",
        lambda columns: [
            {"o:id": 1, "spatial": "Lomé"},
            {"o:id": 2, "spatial": "Bamako"},
            {"o:id": 3, "spatial": "Niamey"},  # ingested after the run
        ],
    )
    script.main()
    payload = json.loads((data_dir / "iwac_places.json").read_text(encoding="utf-8"))
    assert payload["articles"] == {"1": [10], "2": [11]}
    assert [place["id"] for place in payload["places"]] == [10, 11]


def test_the_export_joins_on_authority_ids_when_the_source_has_them(stub_export, monkeypatch):
    script, data_dir = stub_export
    monkeypatch.setattr(
        script,
        "load_iwac_metadata_records",
        # "Bamako" is Lomé's alias too; the id says which authority was tagged.
        lambda columns: [
            {"o:id": 1, "spatial": "Bamako", "spatial_ids": "11"},
            {"o:id": 2, "spatial": "Nowhere", "spatial_ids": "12"},
        ],
    )
    script.main()
    payload = json.loads((data_dir / "iwac_places.json").read_text(encoding="utf-8"))
    assert payload["articles"] == {"1": [11]}
    assert [place["id"] for place in payload["places"]] == [11]


def test_a_payload_the_validator_rejects_is_never_published(stub_export, monkeypatch):
    script, data_dir = stub_export
    previous = '{"places": [], "articles": {}}'
    (data_dir / "iwac_places.json").write_text(previous, encoding="utf-8")
    monkeypatch.setattr(
        script,
        "load_iwac_metadata_records",
        lambda columns: [{"o:id": 1}, {"o:id": 2, "spatial": "Lomé"}],
    )
    # A registry with a duplicate id is a contract violation.
    monkeypatch.setattr(
        script,
        "build_places_payload",
        lambda records, edges, source=None: {"places": [{"id": 1}, {"id": 1}], "articles": {}},
    )
    with pytest.raises(ContractError):
        script.main()
    assert (data_dir / "iwac_places.json").read_text(encoding="utf-8") == previous


def test_an_interrupted_publication_is_recovered_before_the_base_is_read(stub_export, monkeypatch):
    """A killed publisher left a new base and its journal; the export must not
    scope against that base, which recovery is about to roll back."""
    from iwac_preprocess import publication

    script, data_dir = stub_export
    backup = data_dir / publication.BACKUP
    backup.mkdir()
    (backup / "iwac_articles_base.json").write_text(
        (data_dir / "iwac_articles_base.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (data_dir / "iwac_articles_base.json").write_text(
        json.dumps([{"o:id": 1}, {"o:id": 2}, {"o:id": 3}]), encoding="utf-8"
    )
    (data_dir / publication.JOURNAL).write_text(
        json.dumps({"files": [{"name": "iwac_articles_base.json", "existed": True}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        script,
        "load_iwac_metadata_records",
        lambda columns: [
            {"o:id": 1, "spatial": "Lomé"},
            {"o:id": 2, "spatial": "Bamako"},
            {"o:id": 3, "spatial": "Niamey"},
        ],
    )
    script.main()
    payload = json.loads((data_dir / "iwac_places.json").read_text(encoding="utf-8"))
    assert payload["articles"] == {"1": [10], "2": [11]}
    assert not (data_dir / publication.JOURNAL).exists()


def test_edges_are_ordered_by_article_id_and_provenance_is_optional():
    from iwac_preprocess.serialization import provenance_block

    lookup, records = build_place_lookup(index_frame())
    edges = build_place_edges(
        [{"o:id": 40, "spatial": "Lomé"}, {"o:id": 3, "spatial": "Bamako"}], lookup, records
    )
    payload = build_places_payload(records, edges)
    assert list(payload["articles"]) == ["3", "40"]
    assert "source" not in payload

    source = provenance_block("example/corpus", "abc123")
    stamped = build_places_payload(records, edges, source)
    assert stamped["source"] == source
    assert {key: stamped[key] for key in ("places", "articles")} == payload


def test_missing_index_columns_raise_instead_of_emitting_an_empty_map():
    renamed = index_frame().rename(columns={"Coordonnées": "coords"})
    with pytest.raises(ValueError, match="Coordonnées"):
        build_place_lookup(renamed)
