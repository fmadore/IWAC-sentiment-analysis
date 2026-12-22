"""Payloads derived from the scores or the corpus: extremes, places and the basemap."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..contract import SentimentContract
from ..extremes import CATEGORIES, check_category_labels
from ..keywords import KEYWORDS_FILENAME
from .core import DATA_DIR, read_json, require, validate_source_block

EXTREME_CATEGORIES = {category.key for category in CATEGORIES}
# Drawn by the sentiment map; generation-independent, written by basemap-export.py.
BASEMAP_FILENAME = "world-110m.geojson"


def extreme_members(scores: Mapping[str, dict | None]) -> dict[str, set[str]]:
    """Each extremes category's article ids, recomputed from one score map.

    The same predicates the export applies to the upstream rows, applied to
    what was published from those rows: a mismatch means the extremes and the
    scores were computed from different data, or a label stopped matching.
    """
    members: dict[str, set[str]] = {category.key: set() for category in CATEGORIES}
    for article_id, analysis in scores.items():
        if not analysis:
            continue
        values = (
            analysis.get("subjectivite_score"),
            analysis.get("polarite"),
            analysis.get("centralite_islam_musulmans"),
        )
        for category in CATEGORIES:
            if category.matches(*values):
                members[category.key].add(article_id)
    return members


def validate_extremes_model(
    contract: SentimentContract,
    model_id: str,
    base_ids: set[str],
    data_dir: Path = DATA_DIR,
    scores: Mapping[str, dict | None] | None = None,
) -> None:
    """One model's extremes file; with ``scores``, its category membership too."""
    name = f"iwac_extreme_analysis_{model_id}.json"
    payload = read_json(name, data_dir)
    require(payload.get("model") == model_id, f"extreme file/model mismatch for {model_id}")
    # Stamped since the exports went through staged publication; the frozen
    # v1 files predate the stamp, so it is checked where present.
    for key, expected in (
        ("schema_version", contract.schema_version),
        ("analysis_version", contract.analysis_version),
    ):
        require(
            key not in payload or payload[key] == expected,
            f"extreme {model_id} {key} {payload.get(key)!r} is not {expected!r}",
        )
    validate_source_block(payload, name)
    index = payload.get("articles_index", {})
    require(set(index).issubset(base_ids), f"extreme {model_id} index contains unknown articles")
    # The corpus keeps growing but a panel run is a discrete event, so a
    # denominator counting rows the panel never scored would silently
    # deflate every published percentage.
    statistics = payload.get("statistics", {})
    require(
        statistics.get("total_articles") == len(base_ids),
        f"extreme {model_id} counts {statistics.get('total_articles')} "
        f"articles against a base of {len(base_ids)}: the run was not scoped to the "
        "articles the panel processed",
    )
    analysis = payload.get("analysis", {})
    require(set(analysis) == EXTREME_CATEGORIES, f"extreme {model_id} category set is incomplete")
    referenced: set[str] = set()
    for category in CATEGORIES:
        references = analysis[category.key].get("article_ids", [])
        require(
            len(references) == len(set(references)),
            f"extreme {model_id}/{category.key} contains duplicate references",
        )
        require(
            set(references).issubset(index),
            f"extreme {model_id}/{category.key} references an unknown index row",
        )
        require(
            statistics.get(f"{category.stat_key}_count") == len(references),
            f"extreme {model_id}/{category.key} count "
            f"{statistics.get(f'{category.stat_key}_count')} is not its "
            f"{len(references)} references",
        )
        referenced.update(references)
    # The index exists to be referenced; a row nothing points at is dead weight
    # the browser denormalises for nothing, and a sign the lists were truncated.
    require(set(index) == referenced, f"extreme {model_id} index holds rows no category references")
    if scores is None:
        return
    recomputed = extreme_members(scores)
    for category in CATEGORIES:
        published = set(analysis[category.key].get("article_ids", []))
        missing = sorted(recomputed[category.key] - published, key=int)
        extra = sorted(published - recomputed[category.key], key=int)
        require(
            not missing and not extra,
            f"extreme {model_id}/{category.key} disagrees with iwac_sentiment_{model_id}.json: "
            f"{len(missing)} missing (e.g. {missing[:5]}), {len(extra)} extra (e.g. {extra[:5]})",
        )


def validate_extremes(
    contract: SentimentContract,
    base_ids: set[str],
    data_dir: Path = DATA_DIR,
    sentiments: Mapping[str, Mapping[str, dict | None]] | None = None,
) -> None:
    """Every model's extremes file; pass ``sentiments`` to recompute membership.

    An export validating a stage that holds only the extremes passes the
    published score maps, read with `read_scores` from the target.
    """
    check_category_labels(contract)
    for model_id in contract.model_names:
        validate_extremes_model(
            contract,
            model_id,
            base_ids,
            data_dir,
            None if sentiments is None else sentiments[model_id],
        )


def validate_places(base_ids: set[str], data_dir: Path = DATA_DIR) -> None:
    payload = read_json("iwac_places.json", data_dir)
    validate_source_block(payload, "iwac_places.json")
    place_ids = {place["id"] for place in payload.get("places", [])}
    require(len(place_ids) == len(payload.get("places", [])), "place IDs must be unique")
    for article_id, references in payload.get("articles", {}).items():
        require(article_id in base_ids, f"place edges contain unknown article {article_id}")
        require(
            set(references).issubset(place_ids), f"article {article_id} references an unknown place"
        )


def validate_keywords(base_ids: set[str], data_dir: Path = DATA_DIR) -> None:
    """Two duplicate-free vocabularies, and edges that stay inside them.

    A repeated index on one article would count that article twice, which is the
    defect the payload exists to rule out.
    """
    payload = read_json(KEYWORDS_FILENAME, data_dir)
    validate_source_block(payload, KEYWORDS_FILENAME)
    vocabularies = [payload.get("subjects"), payload.get("spatial")]
    for terms in vocabularies:
        require(isinstance(terms, list) and bool(terms), "a keyword vocabulary is empty")
        require(
            all(isinstance(term, str) and bool(term.strip()) for term in terms),
            "a keyword is not a non-empty string",
        )
        require(len(set(terms)) == len(terms), "keywords must be unique")
    edges = payload.get("articles")
    require(isinstance(edges, dict) and bool(edges), "the keyword file maps no article")
    used: list[set[int]] = [set(), set()]
    for article_id, lists in edges.items():
        require(article_id in base_ids, f"keyword edges contain unknown article {article_id}")
        require(
            isinstance(lists, list) and len(lists) == 2,
            f"article {article_id} must list its subjects and its places",
        )
        for kind, indexes in enumerate(lists):
            require(
                all(type(i) is int and 0 <= i < len(vocabularies[kind]) for i in indexes),
                f"article {article_id} references an unknown keyword",
            )
            require(len(set(indexes)) == len(indexes), f"article {article_id} repeats a keyword")
            used[kind].update(indexes)
    require(
        all(len(seen) == len(terms) for seen, terms in zip(used, vocabularies, strict=True)),
        "a keyword vocabulary lists a term no article carries",
    )


def validate_basemap_payload(payload: Any, name: str = BASEMAP_FILENAME) -> None:
    """A non-empty GeoJSON FeatureCollection of geometries the map can draw.

    An empty upstream response would otherwise publish ``{"features": []}``,
    a well-formed file under which the map paints no country at all.
    """
    require(isinstance(payload, dict), f"{name} must be an object")
    require(payload.get("type") == "FeatureCollection", f"{name} is not a FeatureCollection")
    features = payload.get("features")
    require(isinstance(features, list) and bool(features), f"{name} holds no features")
    for index, feature in enumerate(features):
        require(
            isinstance(feature, dict) and feature.get("type") == "Feature",
            f"{name} feature {index} is not a Feature",
        )
        geometry = feature.get("geometry")
        require(
            isinstance(geometry, dict)
            and isinstance(geometry.get("type"), str)
            and isinstance(geometry.get("coordinates"), list)
            and bool(geometry["coordinates"]),
            f"{name} feature {index} has no geometry",
        )


def validate_basemap(data_dir: Path = DATA_DIR) -> None:
    validate_basemap_payload(read_json(BASEMAP_FILENAME, data_dir))
