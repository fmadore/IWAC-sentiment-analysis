"""The arbiter files: v1 pairwise, the published v2 panel judge, and second judges."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import fields
from pathlib import Path
from typing import Any

from ..arbiter_prompt import BLIND_LABELS
from ..arbiter_schema import (
    CONFIDENCE_LEVELS,
    TIE_VALUES,
    ArbiterAnalysisV2,
    ArbiterScoreV2,
    published_scores,
)
from ..arbiter_selection import (
    DIMENSIONS,
    FLIP_NEGATIVE,
    FLIP_POSITIVE,
    FRAME_RECUSED,
    FRAMES,
    RULES,
    flip_dissenters,
    qualifies,
)
from ..contract import SentimentContract
from ..discrepancy import (
    calculate_discrepancies,
    calculate_three_way_spread,
    has_polarity_valence_flip,
    is_arbiter_eligible,
)
from ..source import get_models_from_pair
from .core import DATA_DIR, ContractError, read_json, require

ARBITER_V2_FILENAME = "iwac_arbiter_evaluations_v2.json"
# A second v2 judge from another developer publishes beside the first, one file
# per judge (`arbiter-evaluation-v2-second-judge.py`).
SECOND_JUDGE_PATTERN = "iwac_arbiter_evaluations_v2_*.json"
# Arbiter modes that judge the whole panel in one call and publish a single
# file. "three-way" is the name the mode carried while the panel had three
# models; it is still accepted so an older contract or file validates.
PANEL_ARBITER_MODES = {"panel", "three-way"}
# The canonical anonymised label sequence: the prompt module's, which the browser's
# ARBITER_BLIND_LABELS is held to by `test_arbiter_evaluation_v2.py`. A panel of N
# models is presented as the first N labels.
ARBITER_BLIND_LABELS = BLIND_LABELS
# What `_digest` writes: a SHA-256 in lowercase hexadecimal.
FINGERPRINT_RE = re.compile(r"[0-9a-f]{64}")
_ANALYSIS_KEYS = frozenset(field.name for field in fields(ArbiterAnalysisV2))
_SCORE_KEYS = frozenset(field.name for field in fields(ArbiterScoreV2))
# Distinguishes a key a row lacks from one stored as null.
_MISSING = object()


def validate_arbiter(
    contract: SentimentContract,
    base_ids: set[str],
    sentiments: Mapping[str, Mapping[str, dict | None]],
    data_dir: Path = DATA_DIR,
) -> None:
    """Validate the v1 pairwise arbiter files."""
    for pair in contract.model_pairs:
        model_a, model_b = get_models_from_pair(pair)
        eligible: set[str] = set()
        for article_id in base_ids:
            discrepancies = calculate_discrepancies(
                sentiments[model_a].get(article_id) or {},
                sentiments[model_b].get(article_id) or {},
                contract,
            )
            if discrepancies and discrepancies["has_significant_conflict"]:
                eligible.add(article_id)

        payload = read_json(f"iwac_arbiter_evaluations_{pair}.json", data_dir)
        metadata = payload.get("metadata", {})
        evaluations = payload.get("evaluations", [])
        evaluation_ids = [str(row.get("article_id")) for row in evaluations]
        require(metadata.get("pair") == pair, f"arbiter file/pair mismatch for {pair}")
        require(
            metadata.get("contract_schema_version") == contract.schema_version
            and metadata.get("analysis_version") == contract.analysis_version,
            f"arbiter {pair} is not bound to the {contract.analysis_version} contract",
        )
        require(
            len(evaluation_ids) == len(set(evaluation_ids)),
            f"arbiter {pair} contains duplicate IDs",
        )
        require(
            set(evaluation_ids).issubset(eligible),
            f"arbiter {pair} contains stale/non-eligible IDs",
        )
        require(
            set(evaluation_ids).issubset(base_ids), f"arbiter {pair} contains unknown article IDs"
        )
        require(
            metadata.get("successful_evaluations") == len(evaluations),
            f"arbiter {pair} metadata count is stale",
        )
        if metadata.get("cache_schema_version"):
            require(
                all(row.get("cache_fingerprint") for row in evaluations),
                f"arbiter {pair} cache-v2 row lacks a fingerprint",
            )
        # The discrepancy stored beside each verdict is what the view shows as
        # the reason the article was judged; it must still be the scores'.
        stale = [
            str(row.get("article_id"))
            for row in evaluations
            if "discrepancies" in row
            and row["discrepancies"]
            != calculate_discrepancies(
                sentiments[model_a].get(str(row.get("article_id"))) or {},
                sentiments[model_b].get(str(row.get("article_id"))) or {},
                contract,
            )
        ]
        require(
            not stale,
            f"arbiter {pair} stores {len(stale)} discrepancy record(s) the scores no longer "
            f"give (e.g. {stale[:5]})",
        )


def validate_arbiter_envelope(
    contract: SentimentContract, payload: dict, model_ids: list[str] | None = None
) -> None:
    """Check a panel arbiter file's self-consistency, without the score files.

    Everything that can be judged from the file and the contract alone: the
    contract binding, the model list, the blind permutation, duplicates, the
    stored count, the fingerprints' format and each verdict's published shape. The export runs this on its stage before
    every save; `validate_arbiter_three_way` adds the eligibility frame, which
    needs the published scores.

    The model list is the arbiter's panel — the published judge's unless
    ``model_ids`` names another judge's: a model the contract recuses must never
    appear in the file, which a bijection over the unrecused models already
    guarantees.
    """
    model_ids = list(contract.arbiter_model_ids if model_ids is None else model_ids)
    metadata = payload.get("metadata", {})
    evaluations = payload.get("evaluations", [])
    evaluation_ids = [str(row.get("article_id")) for row in evaluations]

    require(
        metadata.get("contract_schema_version") == contract.schema_version
        and metadata.get("analysis_version") == contract.analysis_version,
        f"panel arbiter is not bound to the {contract.analysis_version} contract",
    )
    require(
        metadata.get("mode") == contract.arbiter.get("mode"),
        "panel arbiter metadata mode does not match the contract's",
    )
    require(
        metadata.get("cache_schema_version") == contract.arbiter.get("cacheSchemaVersion"),
        "panel arbiter cache_schema_version does not match the contract's",
    )
    accepted_prompts = contract.arbiter.get("acceptedPromptVersions") or [
        contract.arbiter.get("promptVersion")
    ]
    require(
        metadata.get("prompt_version") in accepted_prompts,
        f"panel arbiter prompt_version {metadata.get('prompt_version')!r} is not accepted by the contract",
    )
    require(
        list(metadata.get("models", [])) == model_ids,
        "panel arbiter metadata does not list the contract's arbiter panel",
    )
    # One anonymised label per model, taken from the canonical sequence: the
    # published verdicts name a label, and only this mapping resolves it.
    require(
        len(model_ids) <= len(ARBITER_BLIND_LABELS),
        f"the {contract.analysis_version} panel has more models than there are blind labels",
    )
    expected_labels = set(ARBITER_BLIND_LABELS[: len(model_ids)])
    permutation = metadata.get("blind_permutation", {})
    require(
        set(permutation) == expected_labels,
        f"panel arbiter blind permutation must use the labels {sorted(expected_labels)}",
    )
    require(
        sorted(permutation.values()) == sorted(model_ids),
        "panel arbiter blind permutation must be a bijection over the models",
    )
    require(
        len(evaluation_ids) == len(set(evaluation_ids)),
        "panel arbiter contains duplicate IDs",
    )
    require(
        metadata.get("successful_evaluations") == len(evaluations),
        "panel arbiter metadata count is stale",
    )
    validate_arbiter_verdicts(contract, evaluations, permutation)


def _verdict_problems(
    row: Mapping[str, Any], scores: Mapping[str, frozenset[str]], preferences: set[str]
) -> Iterator[str]:
    """What is wrong with one row's ``arbiter`` block, against the published shape."""
    verdict = row.get("arbiter")
    if not isinstance(verdict, Mapping) or set(verdict) != _ANALYSIS_KEYS:
        yield "arbiter block does not have the published verdict's fields"
        return
    if verdict["article_id"] != row.get("article_id"):
        yield f"verdict is for article {verdict['article_id']!r}"
    if verdict["overall_winner"] not in preferences:
        yield f"overall_winner {verdict['overall_winner']!r} is not a blind label or a tie"
    if verdict["confidence_level"] not in CONFIDENCE_LEVELS:
        yield f"unknown confidence_level {verdict['confidence_level']!r}"
    if not all(isinstance(verdict[key], str) for key in ("overall_explanation", "timestamp")):
        yield "overall_explanation or timestamp is not text"
    for dimension, allowed in scores.items():
        entry = verdict[dimension]
        if not isinstance(entry, Mapping) or set(entry) != _SCORE_KEYS:
            yield f"{dimension} does not have the published score's fields"
            continue
        if entry["score"] not in allowed:
            yield f"{dimension} score {entry['score']!r} is off the contract's scale"
        if entry["preferred"] not in preferences:
            yield f"{dimension} preferred {entry['preferred']!r} is not a blind label or a tie"
        if not all(isinstance(entry[key], str) for key in ("justification", "verdict_explanation")):
            yield f"{dimension} justification or explanation is not text"


def validate_arbiter_verdicts(
    contract: SentimentContract,
    evaluations: Iterable[Mapping[str, Any]],
    permutation: Mapping[str, str],
) -> None:
    """Each row's fingerprint format and verdict, as published (not as answered).

    A published verdict is `ArbiterAnalysisV2`: ``score`` where the judge's
    response says ``arbiter_score``, and subjectivity as the 1-5 rank, so it
    does not validate as `ArbiterResponseV2`. Preferences must resolve through
    ``permutation`` or be one of the tie values.

    This checks what the file says, offline. That a fingerprint is the hash of
    the inputs the judge read needs the private text: `arbiter_verification`.
    """
    rows = list(evaluations)
    fingerprints = [row.get("cache_fingerprint") for row in rows]
    malformed = [
        str(row.get("article_id"))
        for row, value in zip(rows, fingerprints, strict=True)
        if not isinstance(value, str) or not FINGERPRINT_RE.fullmatch(value)
    ]
    require(
        not malformed,
        f"panel arbiter has {len(malformed)} cache_fingerprint(s) that are not 64 lowercase "
        f"hexadecimal characters (e.g. articles {malformed[:5]})",
    )
    require(
        len(set(fingerprints)) == len(fingerprints),
        "panel arbiter repeats a cache_fingerprint across rows",
    )
    scores = published_scores(contract)
    preferences = {*permutation, *TIE_VALUES}
    problems = [
        f"article {row.get('article_id')}: {problem}"
        for row in rows
        for problem in _verdict_problems(row, scores, preferences)
    ]
    require(
        not problems,
        f"panel arbiter has {len(problems)} verdict problem(s): " + "; ".join(problems[:5]),
    )


def panel_frame(
    contract: SentimentContract,
    model_ids: Iterable[str],
    article_ids: Iterable[str],
    sentiments: Mapping[str, Mapping[str, dict | None]],
    selection: Mapping[str, Any] | None = None,
) -> set[str]:
    """The articles a panel arbiter may publish: the contract's frame, or a run's.

    Without ``selection`` this is the contract's arbiter eligibility, the
    widest frame any run may publish from. With a run's recorded
    ``metadata.selection`` it is the narrower frame that run selected from,
    recomputed under its own rule, dimensions and threshold.
    """
    model_ids = list(model_ids)
    frame: set[str] = set()
    for article_id in article_ids:
        analyses = [sentiments[model_id].get(article_id) or {} for model_id in model_ids]
        if selection is None:
            if is_arbiter_eligible(analyses, contract):
                frame.add(article_id)
            continue
        spread = calculate_three_way_spread(analyses, contract)
        if spread and qualifies(
            spread,
            selection["dimensions"],
            selection["threshold"],
            rule=selection["arbiter_rule"],
            valence_flip=has_polarity_valence_flip(analyses, contract),
        ):
            frame.add(article_id)
    return frame


def validate_arbiter_rows(
    contract: SentimentContract,
    payload: Mapping[str, Any],
    base_ids: set[str],
    sentiments: Mapping[str, Mapping[str, dict | None]],
    model_ids: list[str] | None = None,
) -> None:
    """Each published verdict's stored context, recomputed from the score files.

    The ``spread`` beside a verdict is what the view shows as the reason the
    article was judged, and it is hashed into the cache fingerprint, so it must
    still be the spread the scores give over the judge's panel. Each row must
    also qualify under the rule the run recorded in ``metadata.selection`` (a
    file recorded before that block existed is held to the contract frame
    only), and the recorded frame size must still be the frame the scores give.
    """
    model_ids = list(contract.arbiter_model_ids if model_ids is None else model_ids)
    evaluations = payload.get("evaluations", [])
    selection = (payload.get("metadata") or {}).get("selection")
    if not isinstance(selection, dict) or "arbiter_rule" not in selection:
        selection = None
    else:
        require(
            selection["arbiter_rule"] in RULES,
            f"panel arbiter records unknown rule {selection['arbiter_rule']!r}",
        )
        require(
            selection.get("threshold", 0) >= (contract.significant_spread_threshold or 0),
            "panel arbiter records a threshold looser than the contract's",
        )

    stale: list[str] = []
    for row in evaluations:
        article_id = str(row.get("article_id"))
        analyses = [sentiments[model_id].get(article_id) or {} for model_id in model_ids]
        if row.get("spread") != calculate_three_way_spread(analyses, contract):
            stale.append(article_id)
    require(
        not stale,
        f"panel arbiter stores {len(stale)} spread record(s) the scores no longer give "
        f"(e.g. {stale[:5]})",
    )

    if selection is None:
        return
    frame = panel_frame(contract, model_ids, base_ids, sentiments, selection)
    outside = sorted(
        (
            str(row.get("article_id"))
            for row in evaluations
            if str(row.get("article_id")) not in frame
        ),
        key=int,
    )
    require(
        not outside,
        f"panel arbiter publishes {len(outside)} verdict(s) its recorded "
        f"{selection['arbiter_rule']!r} rule does not select (e.g. {outside[:5]})",
    )
    if "eligible_articles" in selection:
        require(
            selection["eligible_articles"] == len(frame),
            f"panel arbiter records a frame of {selection['eligible_articles']} articles; "
            f"the scores now give {len(frame)} under its rule",
        )


def validate_arbiter_three_way(
    contract: SentimentContract,
    base_ids: set[str],
    sentiments: Mapping[str, Mapping[str, dict | None]],
    data_dir: Path = DATA_DIR,
) -> None:
    """Validate the v2 panel arbiter file, which is optional until it runs."""
    if not (data_dir / ARBITER_V2_FILENAME).exists():
        return

    payload = read_json(ARBITER_V2_FILENAME, data_dir)
    validate_arbiter_envelope(contract, payload)

    # Recomputed over the arbiter's panel only: a recused model never moves an
    # article into the frame or out of it.
    # The frame is the contract's *arbiter* eligibility, not the dashboard's
    # significant-spread rule: a valence flip two ranks wide is worth paying to
    # arbitrate without being worth flagging as a significant discrepancy. A run
    # may narrow this with --rule/--dimensions; nothing may widen it.
    eligible = panel_frame(contract, contract.arbiter_model_ids, base_ids, sentiments)
    evaluation_ids = {str(row.get("article_id")) for row in payload.get("evaluations", [])}
    require(
        evaluation_ids.issubset(eligible),
        "panel arbiter contains stale/non-eligible IDs",
    )
    validate_arbiter_rows(contract, payload, base_ids, sentiments)


def validate_second_judge_envelope(contract: SentimentContract, payload: dict) -> None:
    """Check a second judge's file: its panel is its *own* developer's recusal.

    The judge's developer is read from the file and must be registered; the
    model list must then be exactly `panel_for(developer)` and the recorded
    recusal exactly `recused_for(developer)`. A judge whose file listed its own
    developer's member would be the unrecused reading this whole design exists
    to prevent.
    """
    metadata = payload.get("metadata", {})
    developer = metadata.get("arbiter_developer")
    require(
        developer in contract.developers,
        f"second judge names unregistered developer {developer!r}",
    )
    require(
        developer != contract.arbiter_developer,
        f"second judge must come from another developer than {contract.arbiter_developer!r}",
    )
    require(
        list(metadata.get("recused_models", [])) == list(contract.recused_for(developer)),
        f"second judge from {developer} does not record its own developer's recusal",
    )
    validate_arbiter_envelope(contract, payload, contract.panel_for(developer))


def validate_second_judges(
    contract: SentimentContract,
    base_ids: set[str],
    sentiments: Mapping[str, Mapping[str, dict | None]],
    data_dir: Path = DATA_DIR,
) -> None:
    """Validate every second-judge file, each optional until it runs.

    A second judge's frame is the whole generation's, not its own panel's: it
    exists to hear the flips the published arbiter's recused member creates. So
    eligibility is recomputed over every model of the generation.
    """
    model_ids = list(contract.model_names)
    eligible: set[str] | None = None
    for path in sorted(data_dir.glob(SECOND_JUDGE_PATTERN)):
        payload = read_json(path.name, data_dir)
        validate_second_judge_envelope(contract, payload)
        if eligible is None:
            eligible = panel_frame(contract, model_ids, base_ids, sentiments)
        evaluation_ids = {str(row.get("article_id")) for row in payload.get("evaluations", [])}
        require(
            evaluation_ids.issubset(eligible),
            f"{path.name} contains stale/non-eligible IDs",
        )
        validate_second_judge_rows(contract, payload, base_ids, sentiments, path.name)


def validate_second_judge_rows(
    contract: SentimentContract,
    payload: Mapping[str, Any],
    base_ids: set[str],
    sentiments: Mapping[str, Mapping[str, dict | None]],
    name: str = "second judge",
) -> None:
    """A second judge's verdict context and recorded selection, from the scores.

    `validate_arbiter_rows` cannot serve unchanged: it reads the published
    judge's panel, while a second judge selects over the whole generation and
    projects each row onto its *own* panel (`project_to_panel`). So each row's
    ``spread`` and ``panel_valence_flip`` are recomputed over
    ``panel_for(developer)``, and its ``frame_spread`` and ``flip_dissenters``
    over every model of the generation. ``metadata.selection`` is required —
    every second-judge file has recorded one — and its rule, frame and counts
    must still be the ones the scores give.
    """
    metadata = payload.get("metadata") or {}
    frame_models = list(contract.model_names)
    panel = contract.panel_for(metadata.get("arbiter_developer"))
    published_panel = list(contract.arbiter_model_ids)
    evaluations = payload.get("evaluations", [])

    def ratings(article_id: str, model_ids: Iterable[str]) -> list[dict]:
        return [sentiments[model_id].get(article_id) or {} for model_id in model_ids]

    stale: list[str] = []
    for row in evaluations:
        article_id = str(row.get("article_id"))
        own, frame = ratings(article_id, panel), ratings(article_id, frame_models)
        expected = {
            "spread": calculate_three_way_spread(own, contract),
            "frame_spread": calculate_three_way_spread(frame, contract),
            "panel_valence_flip": has_polarity_valence_flip(own, contract),
            "flip_dissenters": flip_dissenters(
                dict(zip(frame_models, frame, strict=True)), contract
            ),
        }
        if any(row.get(key, _MISSING) != value for key, value in expected.items()):
            stale.append(article_id)
    require(
        not stale,
        f"{name} stores {len(stale)} row context(s) (spread, frame_spread, "
        f"panel_valence_flip, flip_dissenters) the scores no longer give (e.g. {stale[:5]})",
    )

    selection = metadata.get("selection")
    if not isinstance(selection, dict):
        raise ContractError(f"{name} records no selection")
    rule = selection.get("arbiter_rule")
    require(rule in RULES, f"{name} records unknown rule {rule!r}")
    require(
        selection.get("frame") in FRAMES,
        f"{name} records unknown frame {selection.get('frame')!r}",
    )
    require(
        list(selection.get("frame_models", [])) == frame_models,
        f"{name} does not record the whole generation as its frame models",
    )
    threshold = selection.get("threshold", contract.significant_spread_threshold or 0)
    require(
        threshold >= (contract.significant_spread_threshold or 0),
        f"{name} records a threshold looser than the contract's",
    )
    framed_ids = panel_frame(
        contract,
        frame_models,
        base_ids,
        sentiments,
        {
            "arbiter_rule": rule,
            "dimensions": selection.get("dimensions", list(DIMENSIONS)),
            "threshold": threshold,
        },
    )
    recused_only = {
        article_id
        for article_id in framed_ids
        if not has_polarity_valence_flip(ratings(article_id, published_panel), contract)
    }
    framed = recused_only if selection["frame"] == FRAME_RECUSED else framed_ids
    # Which side the published judge's recused model stands on, where it alone
    # makes the reversal: the dashboard prints both counts.
    recused_sides = [
        {
            flip_dissenters(
                dict(zip(frame_models, ratings(article_id, frame_models), strict=True)), contract
            ).get(model_id)
            for model_id in contract.arbiter_recused_ids
        }
        for article_id in recused_only
    ]
    outside = sorted(
        (
            str(row.get("article_id"))
            for row in evaluations
            if str(row.get("article_id")) not in framed
        ),
        key=int,
    )
    require(
        not outside,
        f"{name} publishes {len(outside)} verdict(s) its recorded {selection['frame']!r} "
        f"frame under the {rule!r} rule does not select (e.g. {outside[:5]})",
    )
    for key, actual in (
        ("frame_articles", len(framed_ids)),
        ("frame_in_published_arbiter", len(framed_ids) - len(recused_only)),
        ("recused_only_articles", len(recused_only)),
        ("recused_only_sole_negative", sum(FLIP_NEGATIVE in sides for sides in recused_sides)),
        ("recused_only_sole_positive", sum(FLIP_POSITIVE in sides for sides in recused_sides)),
        ("framed_articles", len(framed)),
    ):
        if key in selection:
            require(
                selection[key] == actual,
                f"{name} records {key} = {selection[key]!r}; the scores now give {actual}",
            )
    if "selected_articles" in selection:
        require(
            len(evaluations) <= selection["selected_articles"] <= len(framed),
            f"{name} records {selection['selected_articles']!r} selected articles for "
            f"{len(evaluations)} verdict(s) out of a frame of {len(framed)}",
        )
    if "panel_flip_hidden" in selection:
        # Counted over the selection, which holds the verdicts plus any article
        # the run got no usable answer for.
        hidden = sum(not row.get("panel_valence_flip") for row in evaluations)
        unanswered = selection.get("selected_articles", len(evaluations)) - len(evaluations)
        require(
            hidden <= selection["panel_flip_hidden"] <= hidden + unanswered,
            f"{name} records panel_flip_hidden = {selection['panel_flip_hidden']!r}; its verdicts "
            f"give {hidden}, with {unanswered} article(s) unanswered",
        )
