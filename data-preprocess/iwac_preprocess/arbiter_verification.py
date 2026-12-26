"""Rebuild the published panel-arbiter fingerprints from their real inputs.

The offline validator can say that a fingerprint is well formed and unique, not
that it is the hash of what the judge read: half of that input is the private
mirror's article text. With ``HF_TOKEN`` this module reads both repositories at
the revisions each file records, rebuilds every row's input under the recorded
prompt version and compares the digests (issue #260).

Where a durable cache is present, each published row must also be the row the
cache holds under that fingerprint, with the same provenance. Nothing here
calls a judge, writes a file or reports any article text.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .arbiter_lifecycle import (
    CACHE_FILENAME,
    CacheUnreadableError,
    load_cached_evaluations,
    load_recorded_provenance,
)
from .arbiter_run import (
    REQUIRED_BASE_COLUMNS,
    ArbiterRunError,
    load_panel_texts,
    panel_fingerprint,
)
from .arbiter_selection import attach_full_text, find_three_way_conflicts, project_to_panel
from .contract import CONTRACT_V2, SentimentContract
from .source import load_iwac_dataset_source, validate_columns

PUBLISHED_STEM = "iwac_arbiter_evaluations_v2"

# ``(revision, model ids) -> (records, revision read)`` and
# ``revision -> (article id -> text, revision read)``.
RecordLoader = Callable[[str, tuple[str, ...]], tuple[list[dict], str]]
TextLoader = Callable[[str], tuple[dict[str, str], str]]


@dataclass
class FileReport:
    """What the check found in one published file."""

    name: str
    rows: int = 0
    rebuilt: int = 0
    # None when there is no durable cache beside this checkout.
    cached: int | None = None
    violations: list[str] = field(default_factory=list)


def _judge_models(
    metadata: dict[str, Any], second: bool, contract: SentimentContract
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(frame, panel)``: the models a file selects over, and those its judge read."""
    if not second:
        panel = tuple(contract.arbiter_model_ids)
        return panel, panel
    return tuple(contract.model_names), tuple(contract.panel_for(metadata["arbiter_developer"]))


def _require_token() -> None:
    if not os.getenv("HF_TOKEN"):
        raise ArbiterRunError(
            "HF_TOKEN is required: the fingerprints hash the article text, which only the "
            "private mirror holds. The offline checks are validate_generated_data.py."
        )


def _compare_with_cache(
    report: FileReport, rows: list[dict], metadata: dict[str, Any], cache_path: Path
) -> None:
    """Hold each published row to the durable cache's copy, when there is one."""
    if not cache_path.exists():
        return
    durable, _ = load_cached_evaluations(cache_path)
    provenance = load_recorded_provenance(cache_path)
    held = {row["cache_fingerprint"]: row for row in durable}
    report.cached = 0
    for row in rows:
        key = row["cache_fingerprint"]
        if key not in held:
            continue  # published from another checkout; the next run imports it
        report.cached += 1
        where = f"article {row['article_id']}"
        if held[key] != row:
            report.violations.append(f"{where}: the durable cache holds a different verdict")
        recorded = provenance.get(key)
        if not recorded:
            report.violations.append(f"{where}: the durable cache records no provenance")
        else:
            for name in (
                "arbiter_model",
                "prompt_version",
                "source",
                "effort",
                "blind_permutation",
            ):
                if recorded.get(name) != metadata.get(name):
                    report.violations.append(
                        f"{where}: the durable cache records another {name.replace('_', ' ')}"
                    )


def verify_file(
    path: Path,
    cache_path: Path,
    load_records: RecordLoader,
    load_texts: TextLoader,
    contract: SentimentContract = CONTRACT_V2,
) -> FileReport:
    """Rebuild every fingerprint of one published panel-arbiter file."""
    rows, metadata = load_cached_evaluations(path)
    report = FileReport(path.name, rows=len(rows))
    if not rows:
        return report
    source = metadata.get("source") or {}
    revisions = {name: (source.get(name) or {}).get("revision") for name in ("scores", "text")}
    prompt_version = metadata.get("prompt_version")
    missing = [f"{name} revision" for name, value in revisions.items() if not value]
    missing += [
        label
        for label, value in (
            ("prompt version", prompt_version),
            ("arbiter model", metadata.get("arbiter_model")),
        )
        if not value
    ]
    if missing:
        report.violations.append(f"the file records no {', '.join(missing)}")
        return report

    second = path.stem != PUBLISHED_STEM
    frame_models, panel = _judge_models(metadata, second, contract)
    records, scores_read = load_records(str(revisions["scores"]), frame_models)
    texts, text_read = load_texts(str(revisions["text"]))
    if (scores_read, text_read) != (revisions["scores"], revisions["text"]):
        raise ArbiterRunError(
            f"{path.name} records {revisions['scores']}/{revisions['text']} but "
            f"{scores_read}/{text_read} was read"
        )

    # Only the rows on file are rebuilt; the default rule is the widest frame,
    # so every article a run could have selected is found under it.
    wanted = {str(row["article_id"]) for row in rows}
    selected = find_three_way_conflicts(
        [record for record in records if str(record.get("o:id")) in wanted],
        contract,
        model_ids=frame_models,
    )
    with_text, _ = attach_full_text(selected, texts)
    if second:
        with_text = [project_to_panel(article, panel, contract) for article in with_text]
    fingerprint = panel_fingerprint(
        contract, metadata["arbiter_model"], scores_read, text_read, str(prompt_version)
    )
    rebuilt = {str(article["o:id"]): fingerprint(article) for article in with_text}
    for row in rows:
        expected = rebuilt.get(str(row["article_id"]))
        if expected is None:
            report.violations.append(
                f"article {row['article_id']}: not eligible, or without text, at the "
                "recorded revisions"
            )
        elif expected != row["cache_fingerprint"]:
            report.violations.append(
                f"article {row['article_id']}: the recorded inputs hash to {expected[:12]}…, "
                f"the file says {row['cache_fingerprint'][:12]}…"
            )
        else:
            report.rebuilt += 1
    _compare_with_cache(report, rows, metadata, cache_path)
    return report


def load_historical_records(
    contract: SentimentContract,
    revision: str,
    model_ids: tuple[str, ...],
) -> tuple[list[dict], str]:
    """Load the public projection at a recorded revision without binding to today's base.

    Published rows are already checked against the current base offline; a
    historical revision predating ``--admit-new-articles`` lacks newer base ids
    and must still verify its own fingerprints.
    """
    source = load_iwac_dataset_source(contract, revision, model_ids=model_ids)
    validate_columns(source.data, REQUIRED_BASE_COLUMNS)
    return source.data.to_dict("records"), source.revision


def verify_published(
    data_dir: Path,
    staging_dir: Path,
    logger: logging.Logger,
    *,
    load_records: RecordLoader | None = None,
    load_texts: TextLoader | None = None,
    contract: SentimentContract = CONTRACT_V2,
) -> list[FileReport]:
    """Verify the published judge's file and every second judge's.

    Raises `ArbiterRunError` without ``HF_TOKEN``, before reading anything, and
    when a source cannot be loaded.
    """
    _require_token()
    records = load_records or (
        lambda revision, model_ids: load_historical_records(contract, revision, model_ids)
    )
    texts = load_texts or load_panel_texts
    paths = sorted(data_dir.glob(f"{PUBLISHED_STEM}*.json"))
    if not paths:
        raise ArbiterRunError(f"No panel-arbiter file found in {data_dir}")
    reports = []
    for path in paths:
        judge = path.stem.removeprefix(PUBLISHED_STEM).removeprefix("_")
        cache_path = staging_dir / (f"arbiter-v2-{judge}" if judge else "arbiter-v2")
        try:
            reports.append(verify_file(path, cache_path / CACHE_FILENAME, records, texts, contract))
        except (ArbiterRunError, CacheUnreadableError):
            raise
        except Exception as error:
            raise ArbiterRunError(f"Could not verify {path.name}: {error}") from error
    return reports


__all__ = ["FileReport", "load_historical_records", "verify_file", "verify_published"]
