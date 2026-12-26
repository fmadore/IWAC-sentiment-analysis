"""The validator's checks, exercised on small hand-built data directories."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from iwac_preprocess import CONTRACT_V1, CONTRACT_V2, calculate_three_way_spread
from iwac_preprocess.extremes import CATEGORIES
from iwac_preprocess.generation import build_generation_payloads, stage_generation
from iwac_preprocess.serialization import manifest_filename, provenance_block
from iwac_preprocess.shards import justification_shard
from test_generation import fake_record
from validate_generated_data import (
    BASE_FILENAME,
    BASEMAP_FILENAME,
    ContractError,
    collect_violations,
    expected_manifest_files,
    validate_arbiter_envelope,
    validate_arbiter_rows,
    validate_base,
    validate_basemap,
    validate_core,
    validate_extremes,
    validate_extremes_model,
    validate_manifest,
    validate_places,
    validate_source_block,
)

IDS = ["1", "2", "40"]


def write(directory: Path, name: str, payload) -> None:
    (directory / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def core_directory(tmp_path: Path, contract=CONTRACT_V1, *, misplace: str | None = None) -> Path:
    """A complete, valid score-and-prose set for ``IDS``; ``misplace`` moves one row."""
    shards = contract.justification_shards
    write(tmp_path, "iwac_articles_base.json", [{"o:id": int(i)} for i in IDS])
    for model_id in contract.model_names:
        envelope = {
            "schema_version": contract.schema_version,
            "analysis_version": contract.analysis_version,
            "model": model_id,
        }
        write(
            tmp_path,
            f"iwac_sentiment_{model_id}.json",
            {**envelope, "sentiments": dict.fromkeys(IDS)},
        )
        prose: list[dict] = [{} for _ in range(shards)]
        for article_id in IDS:
            shard = justification_shard(article_id, shards)
            if article_id == misplace:
                shard = (shard + 1) % shards
            prose[shard][article_id] = {}
        for shard, rows in enumerate(prose):
            write(
                tmp_path,
                f"iwac_justifications_{model_id}_{shard:02d}.json",
                {**envelope, "shard": shard, "shard_count": shards, "justifications": rows},
            )
    return tmp_path


def test_a_well_placed_set_validates(tmp_path):
    directory = core_directory(tmp_path)
    assert validate_core(CONTRACT_V1, validate_base(directory), directory).keys() == set(
        CONTRACT_V1.model_names
    )


def test_a_row_in_a_shard_the_browser_never_fetches_is_rejected(tmp_path):
    """Coverage and disjointness both still hold here; only placement is wrong."""
    directory = core_directory(tmp_path, misplace="40")
    with pytest.raises(ContractError, match="misplaced"):
        validate_core(CONTRACT_V1, validate_base(directory), directory)


def extremes_payload(contract, model_id, members=None, **stamps):
    """An extremes file whose categories hold ``members`` (category key -> ids)."""
    members = members or {}
    return {
        **stamps,
        "model": model_id,
        "articles_index": {
            article_id: {"id": int(article_id)} for ids in members.values() for article_id in ids
        },
        "analysis": {
            category.key: {"article_ids": list(members.get(category.key, []))}
            for category in CATEGORIES
        },
        "statistics": {
            "total_articles": len(IDS),
            **{
                f"{category.stat_key}_count": len(members.get(category.key, []))
                for category in CATEGORIES
            },
        },
    }


def test_extremes_stamps_are_optional_but_must_match_when_present(tmp_path):
    for model_id in CONTRACT_V2.model_names:
        write(
            tmp_path,
            f"iwac_extreme_analysis_{model_id}.json",
            extremes_payload(CONTRACT_V2, model_id),
        )
    validate_extremes(CONTRACT_V2, set(IDS), tmp_path)

    model_id = next(iter(CONTRACT_V2.model_names))
    write(
        tmp_path,
        f"iwac_extreme_analysis_{model_id}.json",
        extremes_payload(CONTRACT_V2, model_id, analysis_version="v1"),
    )
    with pytest.raises(ContractError, match="analysis_version"):
        validate_extremes(CONTRACT_V2, set(IDS), tmp_path)


def published_arbiter() -> dict:
    return json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "ma-visualisation-sentiments/static/data/iwac_arbiter_evaluations_v2.json"
        ).read_text(encoding="utf-8")
    )


def test_the_published_panel_arbiter_envelope_is_valid():
    payload = published_arbiter()
    validate_arbiter_envelope(CONTRACT_V2, payload)
    payload["metadata"]["successful_evaluations"] += 1
    with pytest.raises(ContractError, match="count is stale"):
        validate_arbiter_envelope(CONTRACT_V2, payload)


CORRUPTIONS = {
    "short-fingerprint": (lambda row: row.update(cache_fingerprint="abc123"), "64 lowercase hex"),
    "uppercase-fingerprint": (
        lambda row: row.update(cache_fingerprint=row["cache_fingerprint"].upper()),
        "64 lowercase hex",
    ),
    "no-fingerprint": (lambda row: row.pop("cache_fingerprint"), "64 lowercase hex"),
    "another-article": (lambda row: row["arbiter"].update(article_id="1"), "is for article '1'"),
    "missing-field": (lambda row: row["arbiter"].pop("timestamp"), "published verdict's fields"),
    "extra-field": (lambda row: row["arbiter"].update(notes=""), "published verdict's fields"),
    "response-shape": (
        lambda row: row["arbiter"]["polarity"].update(
            arbiter_score=row["arbiter"]["polarity"].pop("score")
        ),
        "polarity does not have the published score's fields",
    ),
    "polarity-scale": (
        lambda row: row["arbiter"]["polarity"].update(score="Negatif"),
        "polarity score 'Negatif' is off",
    ),
    "subjectivity-label": (
        lambda row: row["arbiter"]["subjectivity"].update(score="Mixte"),
        "subjectivity score 'Mixte' is off",
    ),
    "centrality-scale": (
        lambda row: row["arbiter"]["centrality"].update(score="Non applicable"),
        "centrality score 'Non applicable' is off",
    ),
    "preferred-label": (
        lambda row: row["arbiter"]["centrality"].update(preferred="f"),
        "centrality preferred 'f'",
    ),
    "winner-label": (
        lambda row: row["arbiter"].update(overall_winner="deepseek"),
        "overall_winner 'deepseek'",
    ),
    "confidence": (
        lambda row: row["arbiter"].update(confidence_level="certain"),
        "unknown confidence_level 'certain'",
    ),
    "non-text": (
        lambda row: row["arbiter"]["polarity"].update(justification=None),
        "justification or explanation is not text",
    ),
}


@pytest.mark.parametrize(("corrupt", "message"), CORRUPTIONS.values(), ids=CORRUPTIONS)
def test_one_corrupted_verdict_is_rejected(corrupt, message):
    payload = published_arbiter()
    corrupt(payload["evaluations"][7])
    with pytest.raises(ContractError, match=re.escape(message)):
        validate_arbiter_envelope(CONTRACT_V2, payload)


def test_a_repeated_fingerprint_is_rejected():
    payload = published_arbiter()
    first, second = payload["evaluations"][:2]
    second["cache_fingerprint"] = first["cache_fingerprint"]
    with pytest.raises(ContractError, match="repeats a cache_fingerprint"):
        validate_arbiter_envelope(CONTRACT_V2, payload)


def analysis(polarite="Neutre", subjectivite_score=3, centralite="Central"):
    return {
        "polarite": polarite,
        "subjectivite_score": subjectivite_score,
        "centralite_islam_musulmans": centralite,
    }


class TestExtremesMembership:
    """Category membership is recomputed from the published score map."""

    model_id = "luna"
    scores = {
        "1": analysis("Très négatif", 5, "Très central"),
        "2": analysis("Neutre", 3, "Marginal"),
        "40": None,
    }
    members = {
        "polarity_very_negative": ["1"],
        "subjectivity_extreme_high": ["1"],
        "centrality_very_central": ["1"],
        "centrality_not_central": ["2"],
    }

    def check(self, tmp_path, members):
        write(
            tmp_path,
            f"iwac_extreme_analysis_{self.model_id}.json",
            extremes_payload(CONTRACT_V2, self.model_id, members),
        )
        validate_extremes_model(CONTRACT_V2, self.model_id, set(IDS), tmp_path, self.scores)

    def test_membership_matching_the_scores_validates(self, tmp_path):
        self.check(tmp_path, self.members)

    def test_a_category_missing_an_article_the_scores_place_in_it_fails(self, tmp_path):
        """What a renamed label produces: an empty category that otherwise validates."""
        members = {**self.members, "polarity_very_negative": []}
        with pytest.raises(ContractError, match="polarity_very_negative disagrees"):
            self.check(tmp_path, members)

    def test_an_article_the_scores_do_not_place_in_a_category_fails(self, tmp_path):
        members = {**self.members, "polarity_very_positive": ["2"]}
        with pytest.raises(ContractError, match="1 extra"):
            self.check(tmp_path, members)

    def test_a_stale_count_fails(self, tmp_path):
        payload = extremes_payload(CONTRACT_V2, self.model_id, self.members)
        payload["statistics"]["polarity_very_negative_count"] = 2
        write(tmp_path, f"iwac_extreme_analysis_{self.model_id}.json", payload)
        with pytest.raises(ContractError, match="count 2 is not its 1 references"):
            validate_extremes_model(CONTRACT_V2, self.model_id, set(IDS), tmp_path, self.scores)

    def test_an_index_row_no_category_references_fails(self, tmp_path):
        payload = extremes_payload(CONTRACT_V2, self.model_id, self.members)
        payload["articles_index"]["40"] = {"id": 40}
        write(tmp_path, f"iwac_extreme_analysis_{self.model_id}.json", payload)
        with pytest.raises(ContractError, match="no category references"):
            validate_extremes_model(CONTRACT_V2, self.model_id, set(IDS), tmp_path)


class TestSourceBlock:
    def test_absent_is_valid_for_files_published_before_it(self):
        validate_source_block({"places": []}, "iwac_places.json")

    def test_a_well_formed_block_validates(self):
        validate_source_block(
            {"source": provenance_block("example/corpus", "abc123")}, "iwac_places.json"
        )

    @pytest.mark.parametrize(
        "source",
        [
            "abc123",
            {"revision": "abc"},
            {"repository": "example/corpus", "revision": ""},
            {"repository": "example/corpus", "revision": "abc", "generated": "2026-11-14T10:00"},
        ],
    )
    def test_a_malformed_block_fails(self, source):
        with pytest.raises(ContractError):
            validate_source_block({"source": source}, "iwac_places.json")

    def test_places_check_it(self, tmp_path):
        write(tmp_path, "iwac_places.json", {"source": {"revision": "x"}, "places": []})
        with pytest.raises(ContractError, match="no repository"):
            validate_places(set(IDS), tmp_path)


class TestArbiterRows:
    """A verdict's stored spread and its selection rule, against the scores."""

    panel = list(CONTRACT_V2.arbiter_model_ids)

    def sentiments(self, flip_polarity="Négatif"):
        rows = {model_id: {i: analysis() for i in IDS} for model_id in CONTRACT_V2.model_names}
        rows[self.panel[0]]["1"] = analysis("Positif")
        rows[self.panel[1]]["1"] = analysis(flip_polarity)
        return rows

    def payload(self, sentiments, ids=("1",), **selection):
        evaluations = [
            {
                "article_id": article_id,
                "spread": calculate_three_way_spread(
                    [sentiments[m][article_id] for m in self.panel], CONTRACT_V2
                ),
            }
            for article_id in ids
        ]
        return {
            "metadata": {
                "selection": {
                    "arbiter_rule": "valence",
                    "dimensions": ["polarity", "subjectivity", "centrality"],
                    "threshold": 3,
                    "eligible_articles": 1,
                    **selection,
                }
            },
            "evaluations": evaluations,
        }

    def test_rows_matching_the_scores_validate(self):
        sentiments = self.sentiments()
        validate_arbiter_rows(CONTRACT_V2, self.payload(sentiments), set(IDS), sentiments)

    def test_a_spread_the_scores_no_longer_give_fails(self):
        sentiments = self.sentiments()
        payload = self.payload(sentiments)
        sentiments[self.panel[1]]["1"] = analysis("Très négatif")
        with pytest.raises(ContractError, match="spread record"):
            validate_arbiter_rows(CONTRACT_V2, payload, set(IDS), sentiments)

    def test_a_row_its_recorded_rule_does_not_select_fails(self):
        sentiments = self.sentiments()
        payload = self.payload(sentiments, ids=("1", "2"))
        with pytest.raises(ContractError, match="'valence' rule does not select"):
            validate_arbiter_rows(CONTRACT_V2, payload, set(IDS), sentiments)

    def test_a_recorded_frame_size_the_scores_no_longer_give_fails(self):
        sentiments = self.sentiments()
        with pytest.raises(ContractError, match="frame of 2 articles"):
            validate_arbiter_rows(
                CONTRACT_V2, self.payload(sentiments, eligible_articles=2), set(IDS), sentiments
            )

    def test_a_recused_model_never_moves_the_frame(self):
        """The recused member's ratings are not the judge's panel."""
        sentiments = self.sentiments(flip_polarity="Neutre")
        (recused,) = CONTRACT_V2.arbiter_recused_ids
        sentiments[recused]["1"] = analysis("Négatif")
        with pytest.raises(ContractError, match="rule does not select"):
            validate_arbiter_rows(CONTRACT_V2, self.payload(sentiments), set(IDS), sentiments)


def test_collect_violations_reports_every_failure_not_the_first(tmp_path):
    directory = core_directory(tmp_path, misplace="40")
    write(directory, "iwac_places.json", {"places": [{"id": 1}, {"id": 1}], "articles": {}})
    violations = collect_violations(directory)
    assert any(line.startswith("places:") for line in violations)
    # Every v1 model's misplaced row is reported, not only the first model's.
    misplaced = [line for line in violations if "misplaced" in line and line.startswith("v1/")]
    assert len(misplaced) == len(CONTRACT_V1.model_names)
    # Absent files are reported beside the others rather than hiding them.
    assert any("FileNotFoundError" in line for line in violations)


# ---------------------------------------------------------------------------
# Justification shards: values, not only keys
# ---------------------------------------------------------------------------


def rewrite_prose_row(directory: Path, contract, article_id: str, row) -> None:
    """Replace one article's prose row in the shard the browser fetches it from."""
    model_id = next(iter(contract.model_names))
    shard = justification_shard(article_id, contract.justification_shards)
    name = f"iwac_justifications_{model_id}_{shard:02d}.json"
    payload = json.loads((directory / name).read_text(encoding="utf-8"))
    payload["justifications"][article_id] = row
    write(directory, name, payload)


@pytest.mark.parametrize("contract", [CONTRACT_V1, CONTRACT_V2], ids=["v1", "v2"])
def test_a_prose_row_may_be_null_or_hold_the_contracts_fields(tmp_path, contract):
    directory = core_directory(tmp_path, contract)
    fields = dict.fromkeys(contract.justification_suffixes, "Une justification.")
    rewrite_prose_row(directory, contract, "1", {**fields, "polarite_justification": None})
    rewrite_prose_row(directory, contract, "2", None)
    validate_core(contract, validate_base(directory), directory)


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ({"OCR": "Le texte intégral de l'article."}, "outside the contract's justifications"),
        ({"polarite_justification": "j", "polarite": "Neutre"}, "outside the contract's"),
        ({"polarite_justification": 3}, "non-string prose"),
        ({"polarite_justification": ["j"]}, "non-string prose"),
        ("Une justification.", "must be an object or null"),
        ([], "must be an object or null"),
    ],
    ids=["ocr", "score-field", "number", "list", "bare-string", "array"],
)
def test_a_malformed_prose_row_is_rejected(tmp_path, row, message):
    directory = core_directory(tmp_path, CONTRACT_V2)
    rewrite_prose_row(directory, CONTRACT_V2, "40", row)
    with pytest.raises(ContractError, match=message):
        validate_core(CONTRACT_V2, validate_base(directory), directory)


def test_a_shard_without_a_justification_map_is_rejected(tmp_path):
    directory = core_directory(tmp_path, CONTRACT_V2)
    model_id = next(iter(CONTRACT_V2.model_names))
    name = f"iwac_justifications_{model_id}_00.json"
    payload = json.loads((directory / name).read_text(encoding="utf-8"))
    payload["justifications"] = [None]
    write(directory, name, payload)
    with pytest.raises(ContractError, match="has no map"):
        validate_core(CONTRACT_V2, validate_base(directory), directory)


# ---------------------------------------------------------------------------
# Manifests: required, and covering the generation's files
# ---------------------------------------------------------------------------


def staged_generation(directory: Path, contract) -> Path:
    """A generation staged by the real writer, its manifest included."""
    records = [fake_record(int(article_id), contract) for article_id in IDS]
    if contract is not CONTRACT_V1:
        write(directory, BASE_FILENAME, [{"o:id": int(article_id)} for article_id in IDS])
    stage_generation(
        directory,
        build_generation_payloads(records, contract),
        source_repository="example/corpus",
        source_revision="abc",
    )
    return directory


@pytest.mark.parametrize("contract", [CONTRACT_V1, CONTRACT_V2], ids=["v1", "v2"])
def test_the_manifest_writer_covers_exactly_what_the_validator_requires(tmp_path, contract):
    directory = staged_generation(tmp_path, contract)
    name = manifest_filename(contract.analysis_version)
    manifest = json.loads((directory / name).read_text(encoding="utf-8"))
    assert list(manifest["files"]) == expected_manifest_files(contract)
    validate_manifest(contract, directory)


@pytest.mark.parametrize("contract", [CONTRACT_V1, CONTRACT_V2], ids=["v1", "v2"])
def test_the_checked_in_manifests_cover_their_generation(contract):
    """Both generations publish one; the frozen v1 archive is no exception."""
    validate_manifest(contract)


@pytest.mark.parametrize("contract", [CONTRACT_V1, CONTRACT_V2], ids=["v1", "v2"])
def test_a_missing_manifest_is_rejected(tmp_path, contract):
    directory = staged_generation(tmp_path, contract)
    (directory / manifest_filename(contract.analysis_version)).unlink()
    with pytest.raises(ContractError, match="is missing"):
        validate_manifest(contract, directory)


@pytest.mark.parametrize(
    ("files", "message"),
    [(None, "no file map"), ([], "no file map"), ({}, "does not cover")],
    ids=["absent", "array", "empty"],
)
def test_an_empty_manifest_is_rejected(tmp_path, files, message):
    directory = staged_generation(tmp_path, CONTRACT_V2)
    name = manifest_filename("v2")
    manifest = json.loads((directory / name).read_text(encoding="utf-8"))
    if files is None:
        del manifest["files"]
    else:
        manifest["files"] = files
    write(directory, name, manifest)
    with pytest.raises(ContractError, match=message):
        validate_manifest(CONTRACT_V2, directory)


@pytest.mark.parametrize(
    "dropped",
    [BASE_FILENAME, "iwac_sentiment_qwen.json", "iwac_justifications_haiku_31.json"],
    ids=["base", "scores", "prose-shard"],
)
def test_a_manifest_that_skips_a_generation_file_is_rejected(tmp_path, dropped):
    """Every entry it does list may checksum correctly; the omission is the fault."""
    directory = staged_generation(tmp_path, CONTRACT_V2)
    name = manifest_filename("v2")
    manifest = json.loads((directory / name).read_text(encoding="utf-8"))
    del manifest["files"][dropped]
    write(directory, name, manifest)
    with pytest.raises(ContractError, match=rf"does not cover 1 .*{re.escape(dropped)}"):
        validate_manifest(CONTRACT_V2, directory)


# ---------------------------------------------------------------------------
# The basemap
# ---------------------------------------------------------------------------


def feature(geometry=None) -> dict:
    return {
        "type": "Feature",
        "properties": {"name": "Togo", "iso_a3": "TGO"},
        "geometry": geometry or {"type": "Polygon", "coordinates": [[[0, 6], [1, 6], [0, 7]]]},
    }


def test_the_checked_in_basemap_validates():
    validate_basemap()


def test_a_non_empty_feature_collection_validates(tmp_path):
    write(tmp_path, BASEMAP_FILENAME, {"type": "FeatureCollection", "features": [feature()]})
    validate_basemap(tmp_path)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"features": []}, "not a FeatureCollection"),
        ({"type": "FeatureCollection", "features": []}, "holds no features"),
        ({"type": "FeatureCollection"}, "holds no features"),
        ([feature()], "must be an object"),
        ({"type": "FeatureCollection", "features": [{"type": "Point"}]}, "is not a Feature"),
        (
            {"type": "FeatureCollection", "features": [{**feature(), "geometry": None}]},
            "has no geometry",
        ),
        (
            {
                "type": "FeatureCollection",
                "features": [feature({"type": "Polygon", "coordinates": []})],
            },
            "has no geometry",
        ),
    ],
    ids=[
        "empty-upstream",
        "no-features",
        "features-absent",
        "array",
        "not-a-feature",
        "null-geometry",
        "empty-geometry",
    ],
)
def test_an_empty_or_malformed_basemap_is_rejected(tmp_path, payload, message):
    write(tmp_path, BASEMAP_FILENAME, payload)
    with pytest.raises(ContractError, match=message):
        validate_basemap(tmp_path)


def test_collect_violations_reports_a_missing_basemap_even_without_a_base(tmp_path):
    violations = collect_violations(tmp_path)
    assert any(line.startswith("base:") for line in violations)
    assert any(line.startswith("basemap:") for line in violations)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"places": [], "articles": {}}, "holds no places"),
        (
            {"places": [{"id": 10, "title": "Lomé", "lat": 6.13, "lng": 1.22}], "articles": {}},
            "maps no article",
        ),
        (
            {
                "places": [{"id": 10, "title": "", "lat": 6.13, "lng": 1.22}],
                "articles": {"1": [10]},
            },
            "title must be a non-empty string",
        ),
        (
            {
                "places": [{"id": 10, "title": "Lomé", "lat": 95.0, "lng": 1.22}],
                "articles": {"1": [10]},
            },
            "invalid latitude",
        ),
        (
            {
                "places": [{"id": 10, "title": "Lomé", "lat": 6.13, "lng": 1.22}],
                "articles": {"1": [10, 10]},
            },
            "repeats a place",
        ),
        (
            {
                "places": [
                    {"id": 10, "title": "Lomé", "lat": 6.13, "lng": 1.22},
                    {"id": 11, "title": "Bamako", "lat": 12.64, "lng": -8.0},
                ],
                "articles": {"1": [10]},
            },
            "lists a place no article references",
        ),
    ],
    ids=["empty", "no-articles", "blank-title", "bad-lat", "duplicate-edge", "uncited-place"],
)
def test_empty_or_malformed_places_payload_is_rejected(tmp_path, payload, message):
    write(tmp_path, "iwac_places.json", payload)
    with pytest.raises(ContractError, match=message):
        validate_places(set(IDS), tmp_path)


def test_arbiter_envelope_rejects_unaccepted_prompt_version_and_cache_schema():
    payload = published_arbiter()
    payload["metadata"]["prompt_version"] = "v9.9.9"
    with pytest.raises(ContractError, match="prompt_version"):
        validate_arbiter_envelope(CONTRACT_V2, payload)

    payload = published_arbiter()
    payload["metadata"]["cache_schema_version"] = 999
    with pytest.raises(ContractError, match="cache_schema_version"):
        validate_arbiter_envelope(CONTRACT_V2, payload)


def test_second_judge_envelope_rejects_same_developer_as_published_arbiter():
    from validate_generated_data import validate_second_judge_envelope

    payload = published_arbiter()
    payload["metadata"]["arbiter_developer"] = CONTRACT_V2.arbiter_developer
    payload["metadata"]["recused_models"] = list(CONTRACT_V2.arbiter_recused_ids)
    with pytest.raises(ContractError, match="another developer"):
        validate_second_judge_envelope(CONTRACT_V2, payload)


def test_base_rejects_empty_array_unexpected_fields_and_boolean_hijri_month(tmp_path):
    write(tmp_path, BASE_FILENAME, [])
    with pytest.raises(ContractError, match="non-empty array"):
        validate_base(tmp_path)

    write(tmp_path, BASE_FILENAME, [{"o:id": 1, "OCR": "private"}])
    with pytest.raises(ContractError, match="outside the public base schema"):
        validate_base(tmp_path)

    write(tmp_path, BASE_FILENAME, [{"o:id": 1, "hijri_month": True}])
    with pytest.raises(ContractError, match="invalid hijri_month"):
        validate_base(tmp_path)


def test_core_scores_reject_unexpected_fields_and_boolean_subjectivity(tmp_path):
    directory = core_directory(tmp_path)
    model_id = next(iter(CONTRACT_V1.model_names))
    scores_path = directory / f"iwac_sentiment_{model_id}.json"

    payload = json.loads(scores_path.read_text(encoding="utf-8"))
    payload["sentiments"]["1"] = {"polarite": "Neutre", "OCR": "private"}
    scores_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ContractError, match="outside the contract's scores"):
        validate_core(CONTRACT_V1, validate_base(directory), directory)

    payload["sentiments"]["1"] = {"polarite": "Neutre", "subjectivite_score": True}
    scores_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ContractError, match="invalid subjectivity"):
        validate_core(CONTRACT_V1, validate_base(directory), directory)
