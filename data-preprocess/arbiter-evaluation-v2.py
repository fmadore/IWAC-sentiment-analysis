"""
Panel arbiter evaluation for the generation-2 models — Claude Opus 5 as judge.

The v1 arbiter judges one *pair* of models at a time. Generation 2 ships a
panel run on the same corpus with the same prompt, so a pairwise arbiter would
ask overlapping questions about the same article and give verdicts that cannot
be combined. This script asks the question once: the arbiter sees the panel's
analyses at once, scores the article itself, and says which of them (if any)
it prefers per dimension.

What differs from `arbiter-evaluation.py`, and why:

* **Selection** is panel-wide rather than a pairwise gap: either the spread
  (max minus min across the arbiter's panel, per dimension) or a polarity
  valence flip, the two rules the contract's `arbiter.eligibility` declares.
  `--limit N` keeps the N widest disagreements *on the selected dimensions*,
  tie-broken by article id so a capped run is reproducible.
* **Article text comes from the private mirror.** This fixes a real v1 flaw:
  the public projection masks `OCR` per row via `OCR_is_public`, so a large
  share of v1-arbitrated articles were judged on an empty string. Only verdicts
  and justifications are published — no OCR is ever serialised here.
* **Blind assignment is a permutation, not a coin flip.** One global random
  permutation maps the panel's model ids onto the labels A-E; it is persisted
  in the output metadata and reused by every incremental run, so cached and new
  rows always mean the same thing.
* **The judge never reads its own developer's model.** Claude Haiku 5.5 joined
  the panel as its sixth member on 2026-10-22; the judge is Claude Opus 5. Blind
  labels hide a name, not a house style, so the contract's `arbiter.recusal`
  keeps Haiku out of everything this script does: selection, prompt, labels and
  fingerprints run over the other five, the panel the original run judged and
  the v2.3.0 re-run kept. The recused set is derived from the contract's `arbiter.developer`,
  not listed. Haiku's own dissents need a judge from another developer:
  `arbiter-evaluation-v2-second-judge.py`.
* **The prompt is versioned.** The original run (2026-09-04) was judged under
  prompt v2.2.0, a short scale reference that disagreed with the annotators'
  codebook on proper-name-only mentions. v2.3.0, the default, carries the
  codebook verbatim; the published 301 were re-judged under it on 2026-11-16.
  `--prompt-version v2.2.0` republishes the original verdicts from the durable
  cache; the shrink guard keeps a public file intact until a new selection is
  at least as large (see the README).
* **`--dry-run` prints the eligible/selected counts and a cost estimate and
  exits without making a single API call.** The paid run is deliberately gated.

The lock, revision choice, durable cache, shrink guard and paid loop are
`iwac_preprocess.arbiter_run`, shared with the second judge.

**Published run: `--rule valence`** — 301 articles under prompt v2.3.0, US$20.33
at effort medium over 301 paid calls. The file's `metadata.usage` is cumulative
over every run that fed the durable cache (US$37.94, 582 calls, the original
v2.2.0 run's US$17.61 over 281 calls included). Mistral Small is
the sole model across the valence line in 189 of the 301 (162 as the only
negative reader), so the per-model verdict tallies measure how often the
panel's dissenter was upheld, not the models' general quality. `--dry-run`
measures the real prompts and is the authoritative estimate.

`--rule`, `--dimensions` and `--threshold` can only ever tighten the contract's
arbiter frame, because `validate_arbiter_three_way` recomputes eligibility from
the contract with `is_arbiter_eligible` and requires the published ids to be a
subset of it. Left out, they resume what the published file records, like the
source revisions; asking for something else is refused without
`--allow-selection-change`, because the run would relabel that file.

Usage:
  python arbiter-evaluation-v2.py --dry-run                         # counts + cost, no spend
  python arbiter-evaluation-v2.py --max-usd 25 --yes                # re-judge, spend capped
  python arbiter-evaluation-v2.py --prompt-version v2.2.0 --prune-cache-only
  python arbiter-evaluation-v2.py --limit 20 --yes                  # pilot
  python arbiter-evaluation-v2.py --source-revision head --dry-run
  python arbiter-evaluation-v2.py --rule spread --dry-run           # price another frame

Requires ANTHROPIC_API_KEY for a paid run and HF_TOKEN for the private mirror.
Output: ma-visualisation-sentiments/static/data/iwac_arbiter_evaluations_v2.json
"""

import argparse
import json
import os
import random
from collections.abc import Sequence
from dataclasses import asdict
from functools import cache, partial
from pathlib import Path
from typing import Any

from iwac_preprocess.arbiter_judges import (
    PROVIDER_ANTHROPIC,
    USD_PER_MTOK_INPUT,
    USD_PER_MTOK_OUTPUT,
    ArbiterUsage,
    estimate_panel_cost,
)
from iwac_preprocess.arbiter_lifecycle import CACHE_FILENAME
from iwac_preprocess.arbiter_prompt import (
    DEFAULT_PROMPT_VERSION,
    create_arbiter_prompt,
    system_instruction,
)
from iwac_preprocess.arbiter_run import (
    OUTCOME_ERROR,
    OUTCOME_INVALID,
    OUTCOME_NO_TEXT,
    OUTCOME_OK,
    OUTCOME_REFUSED,
    OUTCOME_TRUNCATED,
    ArbiterRunError,
    EvaluationResult,
    PanelRun,
    add_run_arguments,
    exit_code,
    load_env,
    load_panel_records,
    load_panel_texts,
    load_run_scores,
    load_run_texts,
    panel_fingerprint,
    panel_metadata,
    plan_selection,
    positive_limit,
    publish_arbiter_file,
    run_locked,
)
from iwac_preprocess.arbiter_schema import ArbiterResponseV2, convert_response
from iwac_preprocess.arbiter_selection import (
    DEFAULT_RULE,
    DIMENSIONS,
    RULE_UNION,
    RULE_VALENCE,
    RULES,
    apply_limit,
    find_three_way_conflicts,
)
from pydantic import TypeAdapter, ValidationError
from shared import (
    CONTRACT_V2,
    get_logger,
    get_staging_dir,
    get_webapp_data_dir,
)
from validate_generated_data import validate_arbiter_envelope

logger = get_logger(__name__)

# ============================================================================
# Arbiter configuration
# ============================================================================

CONTRACT = CONTRACT_V2
ARBITER_MODEL = CONTRACT.arbiter["arbiterModel"]
# Thinking is on by default on Claude Opus 5, so max_tokens has to cover the
# reasoning as well as the JSON. A truncated response is a wasted paid call.
ARBITER_MAX_OUTPUT_TOKENS = 16000
# `effort` is the cost lever on Opus 5 — the model performs unusually well at
# the lower rungs, and the alternative (disabling thinking) is both worse and
# capped at `high`. Overridable per run with --effort.
ARBITER_DEFAULT_EFFORT = "medium"
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")

OUTPUT_FILENAME = "iwac_arbiter_evaluations_v2.json"
STAGING_DIRNAME = "arbiter-v2"
SDK_PACKAGE = "anthropic"

# The arbiter's panel, not the generation's: a recused model (one from the
# judge's own developer, see `arbiter.recusal` in the contract) is never shown
# to it, so it takes no label, no fingerprint slot and no part in selection.
MODEL_IDS = list(CONTRACT.arbiter_model_ids)


# ============================================================================
# Sources (script-level so tests can replace them)
# ============================================================================


def load_dataset_records(revision: str | None = None) -> tuple[list[dict], str]:
    """The public projection at ``revision``, scoped to the published base."""
    return load_panel_records(CONTRACT, revision, logger, model_ids=MODEL_IDS)


def load_article_texts(revision: str | None = None) -> tuple[dict[str, str], str]:
    """The private mirror's text at ``revision``."""
    return load_panel_texts(revision)


# ============================================================================
# Paid evaluation
# ============================================================================


def create_anthropic_client(api_key: str):
    """Import the paid-API dependency only for an evaluation run."""
    try:
        import anthropic
    except ImportError as error:
        raise RuntimeError("anthropic is required for arbiter API calls") from error
    # The SDK retries 429/5xx with backoff; article-level failures below are
    # deterministic and are deliberately not retried.
    return anthropic.Anthropic(api_key=api_key, max_retries=5)


@cache
def _response_format_schema() -> str:
    """The structured-output schema exactly as `messages.parse` would send it.

    `parse` builds it as ``transform_schema(TypeAdapter(output_format).json_schema())``
    and puts it under ``output_config.format``. Built here the same way so the
    wire request is byte-identical to the one the published run sent (a test
    compares the two bodies); kept as JSON text so every call gets a fresh copy.
    """
    from anthropic import transform_schema

    return json.dumps(transform_schema(TypeAdapter(ArbiterResponseV2).json_schema()))


def response_format() -> dict[str, Any]:
    """``output_config.format`` for the arbiter's verdict schema.

    Key order matches the SDK's ``JSONOutputFormatParam(schema=..., type=...)``,
    so the serialised body is byte-identical, not merely equal as JSON.
    """
    return {"schema": json.loads(_response_format_schema()), "type": "json_schema"}


def _response_text(response: Any) -> str:
    """The concatenated text blocks of a Messages API response (thinking excluded)."""
    blocks = getattr(response, "content", None) or []
    return "".join(
        str(getattr(block, "text", "") or "")
        for block in blocks
        if getattr(block, "type", None) == "text"
    )


def evaluate_with_arbiter(
    client: Any,
    article: dict,
    permutation: dict[str, str],
    *,
    effort: str = ARBITER_DEFAULT_EFFORT,
    usage: ArbiterUsage | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> EvaluationResult:
    """Send one article to Claude Opus 5 and return its structured verdict.

    No `temperature` and no `thinking` block: sampling parameters are rejected
    on Opus 5, and adaptive thinking is already on by default there. Depth is
    controlled with `output_config.effort` instead, which is also the cost lever.

    Nothing here retries. A schema violation, a refusal or a truncated response
    are all deterministic outcomes of this input — retrying spends money without
    making the contract more likely to hold. Transport failures are retried by
    the SDK before they ever reach this function.
    """
    article_id = str(article.get("o:id"))
    if not article.get("OCR"):
        logger.warning("No text available for article %s", article_id)
        return EvaluationResult(OUTCOME_NO_TEXT)

    request = {
        "model": ARBITER_MODEL,
        "max_tokens": ARBITER_MAX_OUTPUT_TOKENS,
        # Cached: the instruction is byte-identical on every call and above
        # Opus 5's 512-token minimum, so it is written once and read at a tenth
        # of the price after that. The article and the analyses differ every
        # time and cannot be cached at all.
        "system": [
            {
                "type": "text",
                "text": system_instruction(prompt_version),
                "cache_control": {"type": "ephemeral"},
            }
        ],
        "messages": [
            {"role": "user", "content": create_arbiter_prompt(article, permutation, CONTRACT)}
        ],
        # The schema `messages.parse` would derive from ArbiterResponseV2, sent
        # through `messages.create` instead: `parse` validates every text block
        # inside the SDK and raises before returning, so a refusal carrying
        # text or a truncation mid-JSON surfaced as "invalid" with no usage.
        "output_config": {"effort": effort, "format": response_format()},
    }

    try:
        response = client.messages.create(**request)
    except Exception as error:  # noqa: BLE001 - one bad article must not end the run
        logger.error("Arbiter call failed for article %s: %s", article_id, error)
        return EvaluationResult(OUTCOME_ERROR)

    # Recorded before any early return: a refused or truncated call is billed
    # like any other, and an accounting that skipped those would understate the
    # run exactly where it went wrong.
    if usage is not None:
        usage.add_anthropic(getattr(response, "usage", None))

    stop_reason = getattr(response, "stop_reason", None)
    if stop_reason == "refusal":
        category = getattr(getattr(response, "stop_details", None), "category", None)
        logger.warning("Arbiter declined article %s (category=%s)", article_id, category)
        return EvaluationResult(OUTCOME_REFUSED)
    if stop_reason == "max_tokens":
        logger.error(
            "Article %s hit max_tokens (%d); raise ARBITER_MAX_OUTPUT_TOKENS or lower --effort",
            article_id,
            ARBITER_MAX_OUTPUT_TOKENS,
        )
        return EvaluationResult(OUTCOME_TRUNCATED)

    # Validated only now, after the usage and the stop reason: the SDK's own
    # parse would have raised before either was visible.
    text = _response_text(response)
    if not text:
        logger.error("Empty structured response for article %s", article_id)
        return EvaluationResult(OUTCOME_INVALID)
    try:
        parsed = ArbiterResponseV2.model_validate_json(text)
    except ValidationError as error:
        logger.error("Invalid structured response for article %s: %s", article_id, error)
        return EvaluationResult(OUTCOME_INVALID)

    return EvaluationResult(OUTCOME_OK, convert_response(parsed, article_id, CONTRACT))


# ============================================================================
# Cache and output
# ============================================================================


NOTE = (
    "preferred/overall_winner name an anonymised analysis label; resolve "
    "them through blind_permutation."
)


def save_results(path: str | Path, evaluations: list[dict], metadata: dict) -> None:
    """Publish the file through the shared staged path, envelope checked first."""
    publish_arbiter_file(
        path,
        evaluations,
        metadata,
        staging=Path(get_staging_dir()),
        check=partial(validate_arbiter_envelope, CONTRACT),
    )


def limit_dimensions(rule: str, dimensions: Sequence[str]) -> tuple[str, ...]:
    """The dimensions ``--limit`` ranks on: the ones the rule selected on.

    The valence rule selects on polarity alone and ignores ``--dimensions``, so
    ranking its frame on all three would keep the widest subjectivity or
    centrality spreads rather than the widest reversals — the same ranking the
    second judge uses.
    """
    return ("polarity",) if rule == RULE_VALENCE else tuple(dimensions)


def report_estimate(estimate: dict, effort: str) -> None:
    logger.info("Estimated spend for %d call(s) at effort=%s:", estimate["calls"], effort)
    logger.info(
        "  input  ~%s tokens (measured prompts), ~%s billable after the cached "
        "system prefix — saves ~$%.2f",
        f"{estimate['input_tokens']:,}",
        f"{estimate['billable_input_tokens']:,}",
        estimate["cache_saving_usd"],
    )
    logger.info(
        "  output ~%s tokens (assumed %s per call, thinking included)",
        f"{estimate['output_tokens']:,}",
        f"{estimate['assumed_output_tokens_per_call']:,}",
    )
    logger.info(
        "  ~$%.2f at $%.2f/$%.2f per MTok — an estimate, not a quote",
        estimate["usd"],
        USD_PER_MTOK_INPUT,
        USD_PER_MTOK_OUTPUT,
    )


# ============================================================================
# Entry point
# ============================================================================


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="IWAC panel arbiter evaluation (generation 2)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python arbiter-evaluation-v2.py --dry-run
  python arbiter-evaluation-v2.py --max-usd 25 --yes                     # re-judge, capped
  python arbiter-evaluation-v2.py --prompt-version v2.2.0 --prune-cache-only
  python arbiter-evaluation-v2.py --limit 20 --yes                       # pilot
  python arbiter-evaluation-v2.py --rule spread --dimensions polarity --dry-run
""",
    )
    parser.add_argument(
        "--limit",
        type=positive_limit,
        default=None,
        help="Evaluate at most N articles, the widest disagreements first "
        "(ties broken by article id).",
    )
    parser.add_argument(
        "--rule",
        choices=RULES,
        default=None,
        help="Which of the contract's arbiter rules to select on (default: the one recorded in "
        f"the published file when resuming it, otherwise {DEFAULT_RULE}, the full contract "
        "frame). 'valence' keeps every article where one model reports a "
        "positive polarity and another a negative one — the published run, ~301 articles — "
        "and ignores --dimensions/--threshold, which narrow the spread rule only.",
    )
    parser.add_argument(
        "--dimensions",
        nargs="+",
        choices=DIMENSIONS,
        default=None,
        metavar="DIM",
        help="Which dimensions may trigger selection under the spread rule (default: the "
        "recorded ones when resuming a file, otherwise all three).",
    )
    parser.add_argument(
        "--threshold",
        type=int,
        default=None,
        help="Minimum spread on a triggering dimension (default: the recorded one when "
        "resuming a file, otherwise the contract's significant spread). Can only be raised, "
        "never lowered.",
    )
    parser.add_argument(
        "--allow-selection-change",
        action="store_true",
        help="Allow --rule, --dimensions or --threshold to differ from what the published file "
        "records. Without it such a run is refused, because it would relabel that file; "
        "--dry-run prices the change without the flag.",
    )
    parser.add_argument(
        "--effort",
        choices=EFFORT_LEVELS,
        default=ARBITER_DEFAULT_EFFORT,
        help=f"Reasoning effort on the arbiter model (default: {ARBITER_DEFAULT_EFFORT}). "
        "The primary cost lever; a populated cache binds the effort it was run at.",
    )
    add_run_arguments(parser)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Parse limits before source loading, cache reads, or filesystem mutation.
    args = parse_args(argv)
    return exit_code(partial(start, args), logger)


def start(args: argparse.Namespace) -> int:
    if args.dry_run:
        return run(args)
    return run_locked(
        Path(get_staging_dir()) / STAGING_DIRNAME, "panel arbiter", lambda: run(args), logger
    )


def run(args: argparse.Namespace) -> int:
    load_env(__file__, logger)
    logger.info(
        "IWAC panel arbiter — %s (effort=%s, prompt %s), contract %s",
        ARBITER_MODEL,
        args.effort,
        args.prompt_version,
        CONTRACT.analysis_version,
    )
    output_path = Path(get_webapp_data_dir()) / OUTPUT_FILENAME
    cache_path = Path(get_staging_dir()) / STAGING_DIRNAME / CACHE_FILENAME

    plan = plan_selection(
        rule=args.rule,
        dimensions=args.dimensions,
        threshold=args.threshold,
        published=output_path,
        cache=cache_path,
        contract=CONTRACT,
        dry_run=args.dry_run,
        allow_change=args.allow_selection_change,
    )
    logger.info("Selection: %s — %s", plan.describe(), plan.reason)
    source = load_run_scores(args, (output_path, cache_path), load_dataset_records, logger)
    records = source.records

    eligible = find_three_way_conflicts(
        records, dimensions=plan.dimensions, threshold=plan.threshold, rule=plan.rule
    )
    if plan.rule == RULE_VALENCE:
        logger.info(
            "%d of %d articles carry a polarity valence flip (--dimensions and --threshold "
            "do not apply to this rule)",
            len(eligible),
            len(records),
        )
    else:
        logger.info(
            "%d of %d articles qualify under --rule %s (spread >= %d on %s%s)",
            len(eligible),
            len(records),
            plan.rule,
            plan.threshold,
            " / ".join(plan.dimensions),
            ", or a polarity valence flip" if plan.rule == RULE_UNION else "",
        )

    text = load_run_texts(eligible, source.text_request, load_article_texts, logger)

    ranked_on = limit_dimensions(plan.rule, plan.dimensions)
    selected = apply_limit(text.articles, args.limit, ranked_on)
    if args.limit is not None:
        logger.info(
            "--limit %d kept the %d widest disagreements, ranked on %s",
            args.limit,
            len(selected),
            " / ".join(ranked_on),
        )

    selection = {
        "rule": CONTRACT.contract["discrepancy"]["threeWaySpread"]["rule"],
        # What this run actually selected on, which may be tighter than the
        # contract frame above. A reader of the published file needs both.
        "arbiter_rule": plan.rule,
        "contract_arbiter_rule": CONTRACT.arbiter_eligibility_rule,
        "dimensions": list(plan.dimensions),
        "threshold": plan.threshold,
        "contract_threshold": CONTRACT.significant_spread_threshold,
        "limit": args.limit,
        "eligible_articles": len(eligible),
        "selected_articles": len(selected),
        "valence_flips_selected": sum(1 for article in selected if article.get("valence_flip")),
    }

    def metadata(permutation: dict[str, str], counts: dict[str, int], usage: ArbiterUsage) -> dict:
        return panel_metadata(
            CONTRACT,
            arbiter_model=ARBITER_MODEL,
            panel=MODEL_IDS,
            permutation=permutation,
            note=NOTE,
            selection=selection,
            counts=counts,
            source_revision=source.revision,
            text_revision=text.revision,
            effort=args.effort,
            prompt_version=args.prompt_version,
            usage=usage,
        )

    panel_run = PanelRun.open(
        cache_path=cache_path,
        output_path=output_path,
        panel=MODEL_IDS,
        effort=args.effort,
        selected=selected,
        fingerprint=panel_fingerprint(
            CONTRACT, ARBITER_MODEL, source.revision, text.revision, args.prompt_version
        ),
        prompt_version=args.prompt_version,
        source={"scores": source.revision, "text": text.revision},
        save_results=lambda path, rows, meta: save_results(path, rows, meta),
        build_metadata=metadata,
        usage_provider=PROVIDER_ANTHROPIC,
        logger=logger,
        missing_text=len(text.missing),
        allow_shrink=args.allow_shrink,
        retry_failed=args.retry_failed,
        sdk_package=SDK_PACKAGE,
    )
    permutation = panel_run.permutation
    estimate = estimate_panel_cost(panel_run.remaining, permutation, args.effort, CONTRACT)

    if args.dry_run:
        logger.info(
            "Dry run: %d eligible, %d selected, %d cached, %d would be evaluated",
            len(eligible),
            len(selected),
            len(panel_run.evaluations),
            len(panel_run.remaining),
        )
        report_estimate(estimate, args.effort)
        for notice in panel_run.dry_run_notices(estimate["usd"]):
            logger.warning("%s", notice)
        logger.info("No API call was made and no file was written.")
        return 0

    def make_client():
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise ArbiterRunError("No API key found! Set ANTHROPIC_API_KEY, or use --dry-run.")
        try:
            return create_anthropic_client(api_key)
        except RuntimeError as error:
            raise ArbiterRunError(str(error)) from error

    def make_row(article: dict, analysis: Any, key: str) -> dict:
        return {
            "article_id": analysis.article_id,
            "cache_fingerprint": key,
            "spread": article["spread"],
            "arbiter": asdict(analysis),
        }

    return panel_run.finish(
        prune_only=args.prune_cache_only,
        assume_yes=args.yes,
        model=ARBITER_MODEL,
        estimate=estimate,
        report_estimate=lambda: report_estimate(estimate, args.effort),
        make_client=make_client,
        evaluate=lambda client, article: evaluate_with_arbiter(
            client,
            article,
            permutation,
            effort=args.effort,
            usage=panel_run.usage,
            prompt_version=args.prompt_version,
        ),
        make_row=make_row,
        desc="Panel arbiter",
        max_consecutive_errors=args.max_consecutive_errors,
        max_consecutive_failures=args.max_consecutive_failures,
        max_usd=args.max_usd,
    )


if __name__ == "__main__":
    # No fixed seed: the blind permutation must be genuinely random the first
    # time, and every later run reuses the one stored in the output file.
    random.seed()
    raise SystemExit(main())
