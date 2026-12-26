"""The contract error, the shared readers, and the base and score-file checks."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from ..contract import SentimentContract
from ..shards import justification_shard
from ..source import BASE_FILENAME

ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = ROOT / "ma-visualisation-sentiments" / "static" / "data"
DATE_RE = re.compile(r"^\d{4}(?:-\d{2}(?:-\d{2})?)?(?:/\d{4}(?:-\d{2}(?:-\d{2})?)?)?$")
ALLOWED_BASE_FIELDS = frozenset(
    {
        "o:id",
        "o:title",
        "Newspaper",
        "Country",
        "dcterms:date",
        "hijri_year",
        "hijri_month",
        "hijri_day",
        "iiif_manifest",
    }
)
Sentiments = dict[str, dict[str, dict | None]]


class ContractError(AssertionError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def read_json(name: str, data_dir: Path = DATA_DIR) -> Any:
    return json.loads((data_dir / name).read_text(encoding="utf-8"))


def validate_source_block(payload: Mapping[str, Any], name: str) -> None:
    """The optional provenance block of a derived payload, checked where present.

    Files published before the block existed carry none and stay valid.
    """
    if "source" not in payload:
        return
    source = payload["source"]
    require(isinstance(source, dict), f"{name} source block must be an object")
    require(
        isinstance(source.get("repository"), str) and bool(source["repository"]),
        f"{name} source block names no repository",
    )
    revision = source.get("revision")
    require(
        revision is None or isinstance(revision, str) and bool(revision),
        f"{name} source revision must be a non-empty string or null",
    )
    if "generated" in source:
        try:
            generated = datetime.fromisoformat(source["generated"])
        except (TypeError, ValueError):
            raise ContractError(f"{name} source timestamp is not ISO 8601") from None
        require(generated.utcoffset() is not None, f"{name} source timestamp is not tz-aware")


def validate_base(data_dir: Path = DATA_DIR) -> set[str]:
    base = read_json(BASE_FILENAME, data_dir)
    require(
        isinstance(base, list) and bool(base), "iwac_articles_base.json must be a non-empty array"
    )
    ids: list[str] = []
    for index, row in enumerate(base):
        require(isinstance(row, dict), f"base row {index} must be an object")
        unexpected = sorted(set(row) - ALLOWED_BASE_FIELDS)
        require(
            not unexpected,
            f"base row {index} carries field(s) outside the public base schema: {unexpected}",
        )
        require(row.get("o:id") is not None, f"base row {index} has no o:id")
        article_id = str(row["o:id"])
        ids.append(article_id)
        date = row.get("dcterms:date")
        require(
            date is None or bool(DATE_RE.fullmatch(date)),
            f"article {article_id} has invalid date {date!r}",
        )
        month = row.get("hijri_month")
        require(
            month is None or type(month) is int and 1 <= month <= 12,
            f"article {article_id} has invalid hijri_month",
        )
    require(len(ids) == len(set(ids)), "base article IDs must be unique")
    return set(ids)


def read_scores(contract: SentimentContract, data_dir: Path = DATA_DIR) -> Sentiments:
    """Every model's score map, unvalidated; for checks that only need to read them."""
    return {
        model_id: read_json(f"iwac_sentiment_{model_id}.json", data_dir).get("sentiments") or {}
        for model_id in contract.model_names
    }


def validate_justification_rows(
    contract: SentimentContract, model_id: str, shard: int, rows: Mapping[str, Any]
) -> None:
    """Each prose row is null or an object of the contract's justification fields.

    The only structural guard against another field — the article OCR above
    all, which the public projection masks — leaking into a public shard: a
    row may carry nothing but ``contract.justification_suffixes``, each a
    string or null.
    """
    allowed = set(contract.justification_suffixes)
    for article_id, row in rows.items():
        if row is None:
            continue
        require(
            isinstance(row, dict),
            f"justification {model_id}/{shard} row {article_id} must be an object or null",
        )
        unexpected = sorted(set(row) - allowed)
        require(
            not unexpected,
            f"justification {model_id}/{shard} row {article_id} carries field(s) outside "
            f"the contract's justifications: {unexpected}",
        )
        malformed = sorted(
            field
            for field, value in row.items()
            if value is not None and not isinstance(value, str)
        )
        require(
            not malformed,
            f"justification {model_id}/{shard} row {article_id} has non-string prose in "
            f"{malformed}",
        )


def validate_core_model(
    contract: SentimentContract, model_id: str, id_set: set[str], data_dir: Path = DATA_DIR
) -> dict[str, dict | None]:
    """One model's score file and prose shards; returns its score map."""
    version = contract.analysis_version
    payload = read_json(f"iwac_sentiment_{model_id}.json", data_dir)
    require(payload.get("model") == model_id, f"sentiment file/model mismatch for {model_id}")
    require(
        payload.get("schema_version") == contract.schema_version,
        f"sentiment {model_id} schema does not match the {version} contract",
    )
    require(
        payload.get("analysis_version") == version,
        f"sentiment {model_id} is not {version}",
    )
    model_sentiments = payload.get("sentiments")
    require(isinstance(model_sentiments, dict), f"sentiment {model_id} has no map")
    require(set(model_sentiments) == id_set, f"sentiment/base ID coverage mismatch for {model_id}")
    allowed_score_fields = set(contract.score_suffixes)
    for article_id, analysis in model_sentiments.items():
        if analysis is None:
            continue
        require(
            isinstance(analysis, dict),
            f"sentiment {model_id}/{article_id} must be an object or null",
        )
        unexpected = sorted(set(analysis) - allowed_score_fields)
        require(
            not unexpected,
            f"sentiment {model_id}/{article_id} carries field(s) outside the contract's scores: "
            f"{unexpected}",
        )
        require(
            analysis.get("polarite") in contract.polarity_scores
            or analysis.get("polarite") is None,
            f"unknown polarity for {model_id}/{article_id}",
        )
        require(
            analysis.get("centralite_islam_musulmans") in contract.centrality_scores
            or analysis.get("centralite_islam_musulmans") is None,
            f"unknown centrality for {model_id}/{article_id}",
        )
        # Subjectivity is stored as the shared 1-5 rank in every
        # generation, whatever the upstream encoding was.
        score = analysis.get("subjectivite_score")
        require(
            score is None
            or type(score) is int
            and contract.subjectivity_minimum <= score <= contract.subjectivity_maximum,
            f"invalid subjectivity for {model_id}/{article_id}",
        )

    prose_ids: set[str] = set()
    shard_count = contract.justification_shards
    for shard in range(shard_count):
        prose = read_json(f"iwac_justifications_{model_id}_{shard:02d}.json", data_dir)
        require(
            prose.get("model") == model_id,
            f"justification file/model mismatch for {model_id}/{shard}",
        )
        require(
            prose.get("schema_version") == contract.schema_version
            and prose.get("analysis_version") == version,
            f"justification {model_id}/{shard} is not {version}",
        )
        require(
            prose.get("shard") == shard and prose.get("shard_count") == shard_count,
            f"justification shard metadata mismatch for {model_id}/{shard}",
        )
        rows = prose.get("justifications")
        require(isinstance(rows, dict), f"justification {model_id}/{shard} has no map")
        validate_justification_rows(contract, model_id, shard, rows)
        shard_ids = set(rows)
        require(prose_ids.isdisjoint(shard_ids), f"duplicate prose IDs across {model_id} shards")
        # The browser fetches exactly the shard `justificationShard` names; a
        # row anywhere else would read as "no justification" in the detail.
        misplaced = sorted(
            article_id
            for article_id in shard_ids
            if justification_shard(article_id, shard_count) != shard
        )
        require(
            not misplaced,
            f"justification {model_id}/{shard} holds {len(misplaced)} misplaced row(s) "
            f"(e.g. {misplaced[:5]})",
        )
        prose_ids.update(shard_ids)
    require(prose_ids == id_set, f"justification/base ID coverage mismatch for {model_id}")
    return model_sentiments


def validate_core(
    contract: SentimentContract, id_set: set[str], data_dir: Path = DATA_DIR
) -> Sentiments:
    return {
        model_id: validate_core_model(contract, model_id, id_set, data_dir)
        for model_id in contract.model_names
    }
