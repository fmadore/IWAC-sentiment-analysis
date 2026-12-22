"""A second judge set against the published arbiter, reported to the log.

The arithmetic is `judge_comparison`, which is pure; this module reads the
published file, picks the shared articles and formats the figures.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .contract import CONTRACT_V2, SentimentContract
from .judge_comparison import judge_agreement, own_developer_affinity, polarity_verdicts
from .source import build_model_sentiment

if TYPE_CHECKING:
    from .arbiter_judges import JudgeSpec


def model_polarities(
    records: list[dict], article_ids: set[str], contract: SentimentContract = CONTRACT_V2
) -> dict[str, dict[str, Any]]:
    """Every generation model's polarity on ``article_ids``, recused or not."""
    model_ids = list(contract.model_names)
    ratings: dict[str, dict[str, Any]] = {model_id: {} for model_id in model_ids}
    for item in records:
        article_id = str(item.get("o:id"))
        if article_id not in article_ids:
            continue
        for model_id in model_ids:
            ratings[model_id][article_id] = build_model_sentiment(item, model_id, contract).get(
                "polarite"
            )
    return ratings


def format_estimate(
    value: float | None,
    interval: Sequence[float] | None,
    *,
    percent: bool = False,
    signed: bool = False,
) -> str:
    """A point estimate and its bootstrap interval for the log, ``n/a`` when undefined."""
    if value is None:
        return "n/a"

    def show(number: float) -> str:
        if percent:
            return f"{100 * number:.1f}%"
        return f"{number:+.3f}" if signed else f"{number:.3f}"

    if interval is None:
        return f"{show(value)} [interval n/a]"
    low, high = interval
    return f"{show(value)} [{show(low)}, {show(high)}]"


def compare_with_published(
    records: list[dict],
    evaluations: list[dict],
    judge: JudgeSpec,
    published_path: Path,
    logger: logging.Logger,
    contract: SentimentContract = CONTRACT_V2,
) -> dict | None:
    """Judge agreement and own-developer affinity against the published arbiter.

    Logged, not published: the figures are only as good as the overlap, and the
    affinity estimate carries the exposure confound `judge_comparison` explains.
    """
    if not evaluations or not published_path.exists():
        return None
    published = json.loads(published_path.read_text(encoding="utf-8"))
    first = polarity_verdicts(published.get("evaluations", []))
    second = polarity_verdicts(evaluations)
    shared = set(first) & set(second)
    if not shared:
        logger.info("No article is judged by both arbiters yet; nothing to compare")
        return None
    agreement = judge_agreement(first, second, contract)
    published_name = contract.arbiter["arbiterModel"]
    affinity = own_developer_affinity(
        {
            published_name: (contract.arbiter_developer, first),
            judge.model: (judge.developer, second),
        },
        model_polarities(records, shared, contract),
        contract,
    )
    intervals = agreement["intervals"]
    confidence = round(100 * agreement["bootstrap"]["confidence"])
    logger.info(
        "Judge agreement on %d shared articles (%d%% article-bootstrap intervals, %d draws):",
        agreement["articles"],
        confidence,
        agreement["bootstrap"]["samples"],
    )
    logger.info(
        "  exact %d of %d: %s",
        agreement["exact"],
        agreement["articles"],
        format_estimate(agreement["exact_rate"], intervals["exact_rate"], percent=True),
    )
    logger.info(
        "  of %d comparable (both on the 1-5 scale): within one step %d, %s; same sign %d, %s",
        agreement["comparable"],
        agreement["within_one"],
        format_estimate(agreement["within_one_rate"], intervals["within_one_rate"], percent=True),
        agreement["same_sign"],
        format_estimate(agreement["same_sign_rate"], intervals["same_sign_rate"], percent=True),
    )
    logger.info(
        "  Cohen's kappa %s over all %d; quadratic-weighted kappa %s over the %d comparable",
        format_estimate(agreement["kappa"], intervals["kappa"]),
        agreement["articles"],
        format_estimate(agreement["weighted_kappa"], intervals["weighted_kappa"]),
        agreement["comparable"],
    )
    for name, entry in affinity["affinity"].items():
        logger.info(
            "  %s own-developer affinity (%s vs controls %s): %s",
            name,
            ", ".join(entry["own_models"]) or "none",
            ", ".join(affinity["controls"]),
            format_estimate(
                entry["difference_in_differences"],
                entry["intervals"]["difference_in_differences"],
                signed=True,
            ),
        )
    logger.info(
        "  Conservative by construction: each judge never read its own developer's "
        "model, while the other judge did."
    )
    return {"agreement": agreement, "affinity": affinity}
