"""The shared lifecycle of a paid panel-arbiter run.

`arbiter-evaluation-v2.py` (the published Claude Opus 5 judge) and
`arbiter-evaluation-v2-second-judge.py` (a judge from another developer) differ
in what they select and which provider they call. Everything after that is the
same, and used to be copied between them until the copies drifted. It lives
here once:

* the session lock, `.env` loading and the mapping of a refused run to exit 2;
* the source reads (`load_run_scores`, `load_run_texts`), the fingerprint
  binding (`panel_fingerprint`), the published envelope (`panel_metadata`) and
  the staged public write (`publish_arbiter_file`);
* **which source revisions to read** (`plan_revisions`): a run resuming a
  populated file reads the revisions recorded in it unless another revision is
  explicitly requested, because the fingerprints hash them and upstream HEAD
  moves on. Reading HEAD by default made every "no-spend" republish match
  nothing and publish an empty file;
* the durable cache, blind permutation and reconciliation (`PanelRun`);
* the **shrink guard**: a publication never drops verdicts the public file
  already holds unless ``--allow-shrink`` is passed, and says how many would be
  lost and why (selection, source revision or prompt version);
* the paid loop: checkpoint-before-publish (every few billed calls, failures
  included), a negative cache for deterministic failures, two breakers (API
  errors in a row; truncated or invalid billed calls in a row), a non-zero exit
  when nothing in the run produced a verdict, and a public export that may fail
  mid-run without losing the durable checkpoint.

Nothing here calls a provider. Each script passes an ``evaluate`` callback and a
metadata builder.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Any

from tqdm import tqdm

from .arbiter_cache import three_way_cache_fingerprint
from .arbiter_lifecycle import (
    CacheUnreadableError,
    PanelCache,
    load_cached_evaluations,
    load_recorded_failures,
    resolve_blind_permutation,
)
from .arbiter_prompt import ARBITER_MAX_INPUT_CHARS, DEFAULT_PROMPT_VERSION, PROMPT_VERSIONS
from .arbiter_selection import (
    DEFAULT_RULE,
    DIMENSIONS,
    RULES,
    SelectionError,
    attach_full_text,
    check_text_coverage,
    resolve_threshold,
)
from .arbiter_usage import ArbiterUsage
from .contract import SentimentContract
from .publication import publication_lock, publish_json_files
from .source import (
    HF_FULL_REPO_ID,
    HF_REPO_ID,
    SourceScopeError,
    get_base_article_ids,
    load_iwac_dataset_source,
    load_iwac_full_text_source,
    restrict_to_base_articles,
    validate_columns,
)

# Why an article produced no verdict. `refused` is the model declining the
# task; every other non-ok outcome is a failure of the call or the response.
OUTCOME_OK = "ok"
OUTCOME_REFUSED = "refused"
OUTCOME_TRUNCATED = "truncated"
OUTCOME_INVALID = "invalid"
OUTCOME_ERROR = "error"
OUTCOME_NO_TEXT = "no_text"
# Deterministic outcomes of a billed call: re-asking the same input spends
# money without making a different answer likely, so they are remembered by
# fingerprint and skipped until `--retry-failed`. Transport errors are not.
NEGATIVE_OUTCOMES = frozenset({OUTCOME_REFUSED, OUTCOME_INVALID, OUTCOME_TRUNCATED})
# The billed outcomes that point at the run rather than the article: an output
# ceiling too low for the effort, or a schema the judge keeps missing, repeats
# on every call. A refusal is the model declining one article and is not here.
SYSTEMATIC_FAILURES = frozenset({OUTCOME_INVALID, OUTCOME_TRUNCATED})

EXIT_OK = 0
EXIT_INCOMPLETE = 1
EXIT_REFUSED = 2

DEFAULT_SAVE_INTERVAL = 10
DEFAULT_MAX_CONSECUTIVE_ERRORS = 5
DEFAULT_MAX_CONSECUTIVE_FAILURES = 5

# `--source-revision head` asks for upstream HEAD explicitly.
HEAD = "head"
HF_HEAD_REVISION = "main"
SCORES_REVISION_ENV = "IWAC_HF_REVISION"
TEXT_REVISION_ENV = "IWAC_HF_FULL_REVISION"

# Dataset columns the selection pass depends on.
REQUIRED_BASE_COLUMNS = ["o:id", "title", "newspaper", "country", "pub_date"]


class ArbiterRunError(RuntimeError):
    """A run the arbiter refuses to start; the scripts turn it into exit code 2."""


class RevisionError(ArbiterRunError):
    """A paid verdict cannot be fingerprinted against an unknown source revision."""


@dataclass(frozen=True)
class EvaluationResult:
    """One article's verdict, or the reason there is none."""

    outcome: str
    analysis: Any = None


# ============================================================================
# Session plumbing
# ============================================================================


def load_env(script_file: str | Path, logger: logging.Logger) -> None:
    """Load the repository's `.env` (API keys, HF token) if there is one."""
    env_path = Path(script_file).resolve().parent.parent / ".env"
    if env_path.exists():
        from dotenv import load_dotenv

        load_dotenv(env_path)
        logger.info("Loaded environment variables from %s", env_path)


def run_locked(staging: Path, label: str, run: Callable[[], int], logger: logging.Logger) -> int:
    """Run a whole arbiter session under its dedicated lock.

    Serializes sessions, not just public writes: two sessions must never price
    the same missing rows or overwrite each other's cache.
    """
    try:
        with publication_lock(staging):
            return run()
    except BlockingIOError as error:
        logger.error("Another %s run holds the cache lock: %s", label, error)
        return EXIT_REFUSED


def exit_code(run: Callable[[], int], logger: logging.Logger) -> int:
    """``run()``'s exit code, or 2 with a one-line reason when it refuses to start."""
    try:
        return run()
    except (ArbiterRunError, CacheUnreadableError, SelectionError, SourceScopeError) as error:
        logger.error("%s", error)
        return EXIT_REFUSED


def installed_version(package: str) -> str | None:
    try:
        return importlib_metadata.version(package)
    except importlib_metadata.PackageNotFoundError:
        return None


# ============================================================================
# Command line
# ============================================================================


def positive_limit(value: str) -> int:
    try:
        limit = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("--limit must be a positive integer") from error
    if limit <= 0:
        raise argparse.ArgumentTypeError("--limit must be a positive integer")
    return limit


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a positive integer") from error
    if number <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def positive_usd(value: str) -> float:
    try:
        amount = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a positive amount in US dollars") from error
    if not math.isfinite(amount) or amount <= 0:
        raise argparse.ArgumentTypeError("expected a positive amount in US dollars")
    return amount


def add_run_arguments(parser: argparse.ArgumentParser) -> None:
    """The lifecycle flags every panel-arbiter script shares."""
    parser.add_argument(
        "--prompt-version",
        choices=PROMPT_VERSIONS,
        default=DEFAULT_PROMPT_VERSION,
        help=f"Arbiter system instruction to send (default: {DEFAULT_PROMPT_VERSION}, the "
        "contract's). The version is hashed into every fingerprint: pass the published "
        "file's version to republish or extend its verdicts.",
    )
    parser.add_argument(
        "--source-revision",
        default=None,
        metavar="head|SHA",
        help="Public-projection revision to read. Default: the revision recorded in the "
        "published file when resuming it, upstream HEAD otherwise. 'head' moves both "
        "repositories to HEAD (unless --text-revision says otherwise).",
    )
    parser.add_argument(
        "--text-revision",
        default=None,
        metavar="head|SHA",
        help="Private-mirror revision to read. Same default as --source-revision.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print counts and a cost estimate, then exit without any API call or file write.",
    )
    parser.add_argument(
        "--prune-cache-only",
        action="store_true",
        help="Republish the selected cached evaluations without paid calls; the durable "
        "cache retains every evaluation.",
    )
    parser.add_argument(
        "--allow-shrink",
        action="store_true",
        help="Allow the public file to hold fewer evaluations than it does now (a narrower "
        "selection, another revision or prompt). Without it the public file is left as "
        "it is and the run says what would be lost.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Re-attempt articles whose earlier paid call was refused, invalid or truncated "
        "(by default they are remembered and not billed again).",
    )
    parser.add_argument(
        "--max-consecutive-errors",
        type=positive_int,
        default=DEFAULT_MAX_CONSECUTIVE_ERRORS,
        metavar="K",
        help="Stop the paid loop, after checkpointing, once K API calls in a row fail "
        f"(default: {DEFAULT_MAX_CONSECUTIVE_ERRORS}).",
    )
    parser.add_argument(
        "--max-consecutive-failures",
        type=positive_int,
        default=DEFAULT_MAX_CONSECUTIVE_FAILURES,
        metavar="K",
        help="Stop the paid loop, after checkpointing, once K billed calls in a row come back "
        "truncated or invalid — a systematic fault (output ceiling, schema) that would "
        "otherwise be paid for on every remaining article. Refusals neither count nor reset "
        f"the streak; a verdict resets it (default: {DEFAULT_MAX_CONSECUTIVE_FAILURES}).",
    )
    parser.add_argument(
        "--max-usd",
        type=positive_usd,
        default=None,
        metavar="USD",
        help="Stop the paid loop, after checkpointing, before starting another call once this "
        "run has spent USD. Measured from the usage the API reports, so the last call can "
        "end above the cap; earlier runs' spend is not counted (default: no cap).",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Skip the interactive confirmation prompt (for non-interactive runs).",
    )


def confirm_api_calls(calls: int, model: str, assume_yes: bool, logger: logging.Logger) -> bool:
    """Ask before spending. Returns False when declined or non-interactive."""
    if assume_yes:
        logger.info("--yes given: proceeding with %d API calls", calls)
        return True
    print(f"\nWARNING: this will make {calls} paid API calls to {model}")
    try:
        response = input("Do you want to proceed? (yes/no): ").strip().lower()
    except EOFError:
        logger.error("No input available (non-interactive run?). Use --yes to skip the prompt.")
        return False
    return response in ("yes", "y")


# ============================================================================
# Source revisions
# ============================================================================


@dataclass(frozen=True)
class RevisionRequest:
    """What to ask Hugging Face for, per repository, and why.

    ``None`` means "no preference": `load_source` then reads upstream HEAD.
    """

    scores: str | None
    text: str | None
    scores_reason: str
    text_reason: str


def _source_revisions(metadata: Mapping[str, Any]) -> tuple[str | None, str | None]:
    source = metadata.get("source") or {}
    scores = (source.get("scores") or {}).get("revision")
    text = (source.get("text") or {}).get("revision")
    return (scores or None, text or None)


def recorded_run(*paths: Path) -> tuple[dict[str, Any], Path | None]:
    """The metadata of the first populated arbiter file of ``paths``: what a run resumes.

    A file is populated when it holds saved verdicts **or** remembered paid
    failures. A durable cache whose only history is billed truncations, invalid
    answers or refusals still records the revisions those calls read; ignoring
    them would plan upstream HEAD, give the failed articles new input
    fingerprints and bill them again without ``--retry-failed``. This is the
    same rule `PanelCache.load` applies to the effort and blind assignment.

    Order is precedence: the first populated file wins, and the callers pass the
    public file before the durable cache. The public file never carries
    failures, so it wins only with verdicts. If it holds verdicts at one
    revision while the cache holds only failures at another (a publication
    imported from elsewhere; a checkpoint copies the published verdicts into the
    cache, so the cache would not be failures-only otherwise), the published
    revisions win: resuming them keeps every published verdict matching its
    fingerprint, so a republish spends nothing. The cached failures then do not
    match and would be attempted again; the dry run's call count shows them,
    and ``--source-revision`` / ``--text-revision`` with the cache's SHAs
    resume those instead.

    Read strictly: an unreadable file raises `CacheUnreadableError` rather than
    being taken for a first run.
    """
    for path in paths:
        rows, metadata = load_cached_evaluations(path)
        if rows or load_recorded_failures(path):
            return metadata, path
    return {}, None


def recorded_revisions(*paths: Path) -> tuple[tuple[str | None, str | None], Path | None]:
    """The source revisions recorded in the file `recorded_run` resumes."""
    metadata, path = recorded_run(*paths)
    return _source_revisions(metadata), path


def plan_revisions(
    *,
    source_flag: str | None,
    text_flag: str | None,
    recorded: tuple[str | None, str | None],
    recorded_in: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> RevisionRequest:
    """Decide which revision of each repository a run reads.

    Precedence: the command-line flag, then the environment variable, then (for
    the text repository) ``--source-revision head``, then the revision recorded
    in the populated file being resumed, then upstream HEAD. Resuming at the
    recorded revision is what keeps a no-spend republish matching its own
    fingerprints after HEAD moves; moving is a deliberate flag.
    """
    environ = os.environ if environ is None else environ
    where = f"recorded in {recorded_in.name}" if recorded_in else "recorded"

    def pick(
        flag: str | None, env_name: str, recorded_value: str | None, head: bool
    ) -> tuple[str | None, str]:
        if flag:
            return (HF_HEAD_REVISION if flag == HEAD else flag), f"requested ({flag})"
        if environ.get(env_name):
            return environ[env_name], f"{env_name}={environ[env_name]}"
        if head:
            return HF_HEAD_REVISION, "--source-revision head"
        if recorded_value:
            return recorded_value, f"{where} (resuming it; pass --source-revision head to move)"
        return None, "upstream HEAD (no populated arbiter file to resume)"

    scores, scores_reason = pick(source_flag, SCORES_REVISION_ENV, recorded[0], False)
    text, text_reason = pick(text_flag, TEXT_REVISION_ENV, recorded[1], source_flag == HEAD)
    return RevisionRequest(scores, text, scores_reason, text_reason)


def require_revision(value: str | None, repository: str) -> str:
    """Refuse to fingerprint paid work against an unknown revision."""
    if not value or not isinstance(value, str):
        raise RevisionError(
            f"No immutable revision is known for {repository}. A verdict fingerprinted "
            "against None could never be matched again; refusing to continue."
        )
    return value


# ============================================================================
# Selection
# ============================================================================


@dataclass(frozen=True)
class SelectionPlan:
    """Which disagreements a run selects, and where that choice came from."""

    rule: str
    dimensions: tuple[str, ...]
    threshold: int
    reason: str

    def describe(self) -> str:
        return f"--rule {self.rule} --dimensions {' '.join(self.dimensions)} --threshold {self.threshold}"


def _recorded_selection(
    metadata: Mapping[str, Any], path: Path, contract: SentimentContract
) -> SelectionPlan | None:
    """The selection an arbiter file records; None for one that predates the record."""
    selection = metadata.get("selection")
    if not isinstance(selection, Mapping) or "arbiter_rule" not in selection:
        return None
    rule = selection["arbiter_rule"]
    dimensions = selection.get("dimensions", DIMENSIONS)
    if (
        rule not in RULES
        or not isinstance(dimensions, list | tuple)
        or not dimensions
        or not set(dimensions) <= set(DIMENSIONS)
    ):
        raise ArbiterRunError(
            f"{path.name} records a selection this script does not know "
            f"(rule {rule!r}, dimensions {dimensions!r}); it cannot be resumed."
        )
    return SelectionPlan(
        rule,
        tuple(dimensions),
        resolve_threshold(selection.get("threshold"), contract),
        f"recorded in {path.name} (resuming it)",
    )


def plan_selection(
    *,
    rule: str | None,
    dimensions: Sequence[str] | None,
    threshold: int | None,
    published: Path,
    cache: Path,
    contract: SentimentContract,
    dry_run: bool = False,
    allow_change: bool = False,
) -> SelectionPlan:
    """Decide what a run selects on: the flags, then the file it resumes, then the default.

    Without this a plain ``--prune-cache-only`` selected on the contract's whole
    frame and rewrote the published 301-article valence run as an incomplete
    run of 2,270. So a flag left out keeps the recorded value, by the same
    precedence as the source revisions (`recorded_run`).

    A flag that asks for something else than the *published* file records is
    refused unless ``allow_change``: the run would publish verdicts selected
    under one rule as the result of another. A dry run only reads, so it is
    allowed and is how to price such a change. When the rule itself changes,
    the dimensions and threshold left out return to their defaults instead of
    inheriting settings that narrowed another rule.
    """
    metadata, path = recorded_run(published, cache)
    recorded = _recorded_selection(metadata, path, contract) if path else None
    base = recorded if recorded and rule in (None, recorded.rule) else None
    chosen = tuple(dimensions) if dimensions else (base.dimensions if base else DIMENSIONS)
    if base and set(chosen) == set(base.dimensions):
        chosen = base.dimensions  # the same choice in another order is not a change
    plan = SelectionPlan(
        rule or (base.rule if base else DEFAULT_RULE),
        chosen,
        base.threshold if base and threshold is None else resolve_threshold(threshold, contract),
        "requested" if rule or dimensions or threshold is not None else "the default",
    )
    if recorded is None:
        return plan
    if (plan.rule, plan.dimensions, plan.threshold) == (
        recorded.rule,
        recorded.dimensions,
        recorded.threshold,
    ):
        return recorded
    if path == published and not dry_run and not allow_change:
        raise ArbiterRunError(
            f"{published.name} was selected with {recorded.describe()}; this run asks for "
            f"{plan.describe()} and would publish under that label. Leave the selection flags "
            "out to resume the published run, price the change with --dry-run, or pass "
            "--allow-selection-change to replace it."
        )
    return plan


# ============================================================================
# Sources
# ============================================================================


def load_panel_records(
    contract: SentimentContract,
    revision: str | None,
    logger: logging.Logger,
    *,
    base_ids: set[str] | None = None,
    model_ids: Sequence[str] | None = None,
) -> tuple[list[dict], str]:
    """The public projection at ``revision``, scoped to the published article base.

    The live corpus has grown past the panel run (articles only Haiku rated),
    and the validator recomputes the arbiter frame over the published base, so
    the selection is held to the same base.

    ``model_ids`` is the set of models the run reads; only their columns must
    exist. The Opus arbiter passes its panel, so the revisions recorded in the
    published file, which predate Haiku's columns, still load. ``None`` requires
    the whole generation.
    """
    result = load_iwac_dataset_source(contract, revision, model_ids)
    validate_columns(result.data, REQUIRED_BASE_COLUMNS)
    logger.info(
        "Loaded %d articles from %s at %s", len(result.data), result.repository, result.revision
    )
    records = result.data.to_dict("records")
    ids = get_base_article_ids() if base_ids is None else base_ids
    return restrict_to_base_articles(records, ids, logger), result.revision


def load_panel_texts(revision: str | None) -> tuple[dict[str, str], str]:
    """The private mirror's unmasked text at ``revision``, and that revision."""
    source = load_iwac_full_text_source(revision)
    return source.texts, source.revision


@dataclass(frozen=True)
class RunScores:
    """The selection's input: the scoped records and the revisions a run reads."""

    records: list[dict]
    revision: str
    # What to ask the private mirror for, decided with the scores revision.
    text_request: str | None


def load_run_scores(
    args: argparse.Namespace,
    paths: Sequence[Path],
    load_records: Callable[[str | None], tuple[list[dict], str]],
    logger: logging.Logger,
) -> RunScores:
    """Plan both source revisions, then read the scores.

    ``paths`` are the arbiter files a run may resume, the public one first (see
    `recorded_revisions`).
    """
    recorded, recorded_in = recorded_revisions(*paths)
    request = plan_revisions(
        source_flag=args.source_revision,
        text_flag=args.text_revision,
        recorded=recorded,
        recorded_in=recorded_in,
    )
    logger.info("Scores revision: %s — %s", request.scores or "HEAD", request.scores_reason)
    logger.info("Text revision: %s — %s", request.text or "HEAD", request.text_reason)
    try:
        records, revision = load_records(request.scores)
    except Exception as error:
        raise ArbiterRunError(f"Failed to load dataset: {error}") from error
    return RunScores(records, revision, request.text)


@dataclass(frozen=True)
class RunTexts:
    """The framed articles joined to the private mirror's text."""

    articles: list[dict]
    missing: list[str]
    texts: dict[str, str]
    revision: str


def load_run_texts(
    framed: list[dict],
    request: str | None,
    load_texts: Callable[[str | None], tuple[dict[str, str], str]],
    logger: logging.Logger,
) -> RunTexts:
    """Join the private text onto ``framed``; a broken join is an error, a gap a warning."""
    try:
        texts, revision = load_texts(request)
    except Exception as error:
        raise ArbiterRunError(
            f"Failed to load article text from the private mirror: {error}"
        ) from error
    with_text, missing = attach_full_text(framed, texts)
    check_text_coverage(missing, len(framed))
    if missing:
        logger.warning(
            "%d framed article(s) have no text even in %s and were skipped (e.g. %s)",
            len(missing),
            HF_FULL_REPO_ID,
            ", ".join(missing[:5]),
        )
    return RunTexts(with_text, missing, texts, revision)


# ============================================================================
# Fingerprint, envelope and public write
# ============================================================================


def panel_fingerprint(
    contract: SentimentContract,
    arbiter_model: str,
    source_revision: str,
    text_revision: str,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> Callable[[dict], str]:
    """The v2 hasher bound to one judge, one prompt and both source revisions.

    Same function and key set for every judge: the judge's model and panel are
    inside the digest, so two judges' fingerprints can never collide.
    """
    return partial(
        three_way_cache_fingerprint,
        arbiter_model=arbiter_model,
        source_revision=require_revision(source_revision, HF_REPO_ID),
        text_revision=require_revision(text_revision, HF_FULL_REPO_ID),
        max_input_chars=ARBITER_MAX_INPUT_CHARS,
        contract=contract,
        prompt_version=prompt_version,
    )


def panel_metadata(
    contract: SentimentContract,
    *,
    arbiter_model: str,
    panel: Sequence[str],
    permutation: Mapping[str, str],
    note: str,
    selection: Mapping[str, Any],
    counts: Mapping[str, int],
    source_revision: str,
    text_revision: str,
    effort: str,
    prompt_version: str,
    usage: ArbiterUsage | None = None,
    judge: Mapping[str, Any] | None = None,
) -> dict:
    """The self-documenting envelope of a panel arbiter file (``generated`` is the runner's).

    ``judge`` holds what only a second judge records (its name, developer,
    provider, recusal). The key order is the published file's: a test rebuilds
    that file's envelope through here and compares the serialised text.
    """
    return {
        # Cumulative over every run that contributed to the file: seeded from
        # the published record, so a resumed run adds to it and a run that
        # makes no call leaves it as it was.
        "usage": usage.as_metadata() if usage else {},
        "arbiter_model": arbiter_model,
        **(judge or {}),
        "mode": contract.arbiter["mode"],
        "effort": effort,
        "blind_evaluation": True,
        "models": list(panel),
        "model_names": {model_id: contract.model_names[model_id] for model_id in panel},
        # label -> model id. Verdicts are stored under the labels; this is the
        # only place that resolves them back to a model.
        "blind_permutation": dict(permutation),
        "note": note,
        "selection": dict(selection),
        "total_articles": counts["total"],
        "successful_evaluations": counts["successful"],
        "failed_evaluations": counts["failed"],
        "refused_evaluations": counts.get("refused", 0),
        "articles_without_text": counts.get("missing_text", 0),
        "contract_schema_version": contract.schema_version,
        "analysis_version": contract.analysis_version,
        "cache_schema_version": contract.arbiter["cacheSchemaVersion"],
        "prompt_version": prompt_version,
        # Two repositories, two revisions: scores from the public projection,
        # article text from the private mirror.
        "source": {
            "scores": {"repository": HF_REPO_ID, "revision": source_revision},
            "text": {"repository": HF_FULL_REPO_ID, "revision": text_revision},
        },
        "legacy_cache_adopted": 0,
    }


def publish_arbiter_file(
    path: str | Path,
    evaluations: list[dict],
    metadata: dict,
    *,
    staging: Path,
    check: Callable[[dict], None],
) -> None:
    """Publish one arbiter file through the shared staged path, ``check``ed first.

    Waits for the writer lock rather than failing: a concurrent export must not
    cost a run the paid verdicts it is about to save.
    """
    output = Path(path)
    publish_json_files(
        output.parent,
        staging,
        {output.name: {"metadata": metadata, "evaluations": evaluations}},
        validate=lambda stage: check(json.loads((stage / output.name).read_text(encoding="utf-8"))),
        blocking=True,
    )


# ============================================================================
# The run
# ============================================================================


# ``(blind permutation, counts, usage) -> metadata``; ``generated`` is added later.
MetadataBuilder = Callable[[dict[str, str], dict[str, int], ArbiterUsage], dict]


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass
class PanelRun:
    """One arbiter session over a fixed selection: cache, publication, paid loop.

    Build it with `PanelRun.open`. ``evaluations`` holds the verdicts matching
    the selection (cached first, then new ones); ``remaining`` what still needs
    a call.
    """

    cache: PanelCache
    output_path: Path
    permutation: dict[str, str]
    fingerprint: Callable[[dict], str]
    selected: list[dict]
    prompt_version: str
    source: dict[str, str]
    save_results: Callable[[Path, list[dict], dict], None]
    build_metadata: MetadataBuilder
    usage: ArbiterUsage
    logger: logging.Logger
    missing_text: int = 0
    allow_shrink: bool = False
    sdk_package: str | None = None
    evaluations: list[dict] = field(default_factory=list)
    remaining: list[dict] = field(default_factory=list)
    skipped_failures: int = 0
    _error_keys: set[str] = field(default_factory=set)
    _fingerprints: dict[str, str] = field(default_factory=dict)
    _public_rows: list[dict] = field(default_factory=list)
    _public_metadata: dict = field(default_factory=dict)
    _calls_at_start: int = 0
    _shrink_reported: bool = False

    @classmethod
    def open(
        cls,
        *,
        cache_path: Path,
        output_path: Path,
        panel: list[str],
        effort: str,
        selected: list[dict],
        fingerprint: Callable[[dict], str],
        prompt_version: str,
        source: dict[str, str],
        save_results: Callable[[Path, list[dict], dict], None],
        build_metadata: MetadataBuilder,
        usage_provider: str,
        logger: logging.Logger,
        missing_text: int = 0,
        allow_shrink: bool = False,
        retry_failed: bool = False,
        sdk_package: str | None = None,
    ) -> PanelRun:
        """Load the caches and split the selection into cached, skipped and remaining.

        Raises `CacheUnreadableError` when either file cannot be interpreted, a
        populated cache has no valid blind permutation, or the effort differs.
        """
        cache = PanelCache.load(cache_path, output_path, panel, effort)
        permutation = resolve_blind_permutation(
            cache.metadata, panel, populated=bool(cache.evaluations or cache.failures)
        )
        usage = ArbiterUsage.from_metadata(cache.metadata.get("usage"), usage_provider)
        run = cls(
            cache=cache,
            output_path=output_path,
            permutation=permutation,
            fingerprint=fingerprint,
            selected=list(selected),
            prompt_version=prompt_version,
            source=dict(source),
            save_results=save_results,
            build_metadata=build_metadata,
            usage=usage,
            logger=logger,
            missing_text=missing_text,
            allow_shrink=allow_shrink,
            sdk_package=sdk_package,
            _public_rows=list(cache.published_evaluations),
            _public_metadata=dict(cache.published_metadata),
            _calls_at_start=usage.calls + usage.unmetered_calls,
        )
        for article in run.selected:
            article_id = str(article.get("o:id"))
            key = fingerprint(article)
            run._fingerprints[article_id] = key
            cached = cache.evaluations.get(key)
            if cached is not None:
                run.evaluations.append(cached)
            elif key in cache.failures and not retry_failed:
                run.skipped_failures += 1
            else:
                run.remaining.append(article)
        # A selection holding exactly the published verdicts keeps the public
        # file's order (the order they were judged in), so republishing them is
        # a no-op that keeps ``generated``. Any other selection is ordered by
        # the selection, which is what lets a narrowed file expand back.
        published_keys = [str(published.get("cache_fingerprint")) for published in run._public_rows]
        if sorted(published_keys) == sorted(
            str(cached.get("cache_fingerprint")) for cached in run.evaluations
        ):
            position = {key: index for index, key in enumerate(published_keys)}
            run.evaluations.sort(key=lambda cached: position[str(cached["cache_fingerprint"])])
        if cache.evaluations:
            logger.info(
                "Cache: %d evaluations match this selection; %d retained in durable history",
                len(run.evaluations),
                len(cache.evaluations),
            )
        if run.skipped_failures:
            logger.info(
                "%d selected article(s) failed deterministically on an earlier paid call and "
                "are not billed again (--retry-failed re-attempts them)",
                run.skipped_failures,
            )
        logger.info(
            "Blind assignment: %s",
            ", ".join(f"{label.upper()}={model_id}" for label, model_id in permutation.items()),
        )
        return run

    # -- bookkeeping ---------------------------------------------------------

    @property
    def errors(self) -> int:
        return len(self._error_keys)

    @property
    def evaluated_ids(self) -> set[str]:
        return {str(row["article_id"]) for row in self.evaluations}

    def cached_ids(self, articles: Sequence[dict], *, include_failures: bool = False) -> set[str]:
        """Which of ``articles`` already have a verdict (or remembered failure) in cache."""
        failures = self.cache.failures if include_failures else ()
        return {
            str(article.get("o:id"))
            for article in articles
            if (key := self.fingerprint(article)) in self.cache.evaluations or key in failures
        }

    def counts(self) -> dict[str, int]:
        """Published counts, derived from the durable record so a no-call run keeps them."""
        refused = failed = 0
        for key in set(self._fingerprints.values()):
            if key in self.cache.evaluations:
                continue
            if key in self._error_keys:
                failed += 1
                continue
            failure = self.cache.failures.get(key)
            if failure is None:
                continue
            if failure.get("outcome") == OUTCOME_REFUSED:
                refused += 1
            else:
                failed += 1
        return {
            "total": len(self.selected),
            "successful": len(self.evaluations),
            "failed": failed,
            "refused": refused,
            "missing_text": self.missing_text,
        }

    def _sdk_versions(self) -> dict[str, list[str]]:
        recorded = self.cache.metadata.get("sdk_versions")
        versions = {
            str(package): [str(v) for v in values]
            for package, values in (recorded.items() if isinstance(recorded, dict) else [])
            if isinstance(values, list)
        }
        called = self.usage.calls + self.usage.unmetered_calls > self._calls_at_start
        if called and self.sdk_package:
            version = installed_version(self.sdk_package)
            if version and version not in versions.setdefault(self.sdk_package, []):
                versions[self.sdk_package].append(version)
        return {package: values for package, values in versions.items() if values}

    def metadata(self) -> dict:
        """The envelope for the current state; ``generated`` survives a no-op."""
        body = self.build_metadata(self.permutation, self.counts(), self.usage)
        sdk_versions = self._sdk_versions()
        if sdk_versions:
            body["sdk_versions"] = sdk_versions
        previous = self._public_metadata
        unchanged = (
            bool(previous)
            and self._public_rows == self.evaluations
            and {k: v for k, v in previous.items() if k != "generated"} == body
        )
        stamp = previous.get("generated") if unchanged else _now()
        return {"generated": stamp, **body}

    # -- the shrink guard ----------------------------------------------------

    def _loss_reasons(self) -> list[str]:
        new_ids = self.evaluated_ids
        selected_ids = {str(article.get("o:id")) for article in self.selected}
        gone = [str(row.get("article_id")) for row in self._public_rows]
        gone = [article_id for article_id in gone if article_id not in new_ids]
        outside = sum(1 for article_id in gone if article_id not in selected_ids)
        inside = len(gone) - outside
        reasons = []
        if outside:
            reasons.append(f"{outside} are outside this run's selection (rule, frame or --limit)")
        if inside:
            why = []
            published_prompt = self._public_metadata.get("prompt_version")
            if published_prompt and published_prompt != self.prompt_version:
                why.append(
                    f"they were judged under prompt {published_prompt} and this run uses "
                    f"{self.prompt_version} (pass --prompt-version {published_prompt} to "
                    "republish them)"
                )
            scores, text = _source_revisions(self._public_metadata)
            if (scores, text) != (self.source.get("scores"), self.source.get("text")):
                why.append(
                    f"they were fingerprinted against source revisions {scores}/{text} and this "
                    f"run reads {self.source.get('scores')}/{self.source.get('text')}"
                )
            if not why:
                why.append("their inputs changed (analyses, text, model or effort)")
            reasons.append(f"{inside} are selected but unmatched: " + "; ".join(why))
        return reasons

    def shrink_refusal(self) -> str | None:
        """Why publishing now would drop published verdicts, or None if it would not."""
        held = len(self._public_rows)
        if self.allow_shrink or len(self.evaluations) >= held:
            return None
        return (
            f"Refusing to replace {self.output_path.name}: it holds {held} evaluations and this "
            f"run has {len(self.evaluations)}, so {held - len(self.evaluations)} would be lost — "
            + "; ".join(self._loss_reasons())
            + ". The durable cache keeps every paid verdict; pass --allow-shrink to replace "
            "the public file anyway."
        )

    def transition_notice(self, calls: int, usd: float) -> str | None:
        """What a default run under a newer prompt would do to the published verdicts."""
        published_prompt = self._public_metadata.get("prompt_version")
        if not self._public_rows or not published_prompt or published_prompt == self.prompt_version:
            return None
        return (
            f"{len(self._public_rows)} published verdicts were judged under prompt "
            f"{published_prompt}; re-judging under {self.prompt_version} needs {calls} call(s) "
            f"(~${usd:.2f}); pass --yes to proceed. The public file keeps the {published_prompt} "
            f"verdicts until the {self.prompt_version} selection holds at least as many "
            "(or pass --allow-shrink)."
        )

    def revision_notice(self) -> str | None:
        """Paid verdicts this run would buy again only because it reads other revisions.

        The revisions are in every fingerprint, so after a move (`--source-revision
        head`, an environment pin) nothing matches and the run looks like new work.
        Names the revisions that would resume each group, for the same prompt only:
        another prompt is `transition_notice`'s business.
        """
        pending = {str(article.get("o:id")) for article in self.remaining}
        current = (self.source.get("scores"), self.source.get("text"))
        held: dict[tuple[str, str], set[str]] = {}
        for key, evaluation in self.cache.evaluations.items():
            article_id = str(evaluation.get("article_id"))
            provenance = self.cache.provenance.get(key, {})
            scores, text = _source_revisions(provenance)
            if (
                article_id in pending
                and scores
                and text
                and (scores, text) != current
                and provenance.get("prompt_version") == self.prompt_version
            ):
                held.setdefault((scores, text), set()).add(article_id)
        if not held:
            return None
        groups = sorted(held.items(), key=lambda group: (-len(group[1]), group[0]))
        return (
            f"{len(set().union(*held.values()))} of the {len(pending)} article(s) left to "
            f"evaluate already have a paid {self.prompt_version} verdict, judged at other source "
            f"revisions than this run's ({current[0]}/{current[1]}). To reuse them without a "
            "paid call, resume at: "
            + "; ".join(
                f"--source-revision {scores} --text-revision {text} ({len(ids)} verdict(s))"
                for (scores, text), ids in groups
            )
        )

    def dry_run_notices(self, usd: float) -> list[str]:
        """The warnings a paid run would log before calling or publishing.

        The paid path gets the transition and revision notices from `finish` and
        the shrink refusal from `publish` when nothing remains; a dry run must say the same
        without doing either.
        """
        notices = [
            notice
            for notice in (
                self.transition_notice(len(self.remaining), usd),
                self.revision_notice(),
            )
            if notice
        ]
        refusal = self.shrink_refusal()
        if refusal and not self.remaining:
            notices.append(refusal)
        return notices

    # -- publication ---------------------------------------------------------

    def checkpoint(self) -> dict:
        """Durable first: paid work is saved before any public export can fail."""
        metadata = self.metadata()
        self.cache.checkpoint(self.evaluations, metadata)
        return metadata

    def export(self, metadata: dict, *, final: bool) -> bool:
        """Write the public file unless that would shrink it; True if it is current.

        Raises whatever the public write raises; the caller decides whether that
        ends the run.
        """
        refusal = self.shrink_refusal()
        if refusal:
            if final:
                self.logger.error("%s", refusal)
            elif not self._shrink_reported:
                self.logger.info(
                    "Public file left as it is until this run holds at least %d evaluations "
                    "(it holds %d); verdicts are checkpointed in the durable cache meanwhile",
                    len(self._public_rows),
                    len(self.evaluations),
                )
                self._shrink_reported = True
            return False
        if self._public_metadata and metadata.get("generated") == self._public_metadata.get(
            "generated"
        ):
            self.logger.info("%s is already current; not rewritten", self.output_path.name)
            return True
        self.save_results(self.output_path, self.evaluations, metadata)
        self._public_rows = list(self.evaluations)
        self._public_metadata = dict(metadata)
        return True

    def publish(self) -> int:
        """Checkpoint, then export once; the exit code of a run that makes no call."""
        metadata = self.checkpoint()
        return EXIT_OK if self.export(metadata, final=True) else EXIT_INCOMPLETE

    # -- the paid loop -------------------------------------------------------

    def evaluate_remaining(
        self,
        evaluate: Callable[[dict], EvaluationResult],
        make_row: Callable[[dict, Any, str], dict],
        *,
        desc: str,
        save_interval: int = DEFAULT_SAVE_INTERVAL,
        max_consecutive_errors: int = DEFAULT_MAX_CONSECUTIVE_ERRORS,
        max_consecutive_failures: int = DEFAULT_MAX_CONSECUTIVE_FAILURES,
        max_usd: float | None = None,
        estimated_call_usd: float = 0.0,
    ) -> int:
        """Evaluate every remaining article; checkpoint and publish on the way and at the end.

        * A refused, invalid or truncated outcome is recorded in the durable
          negative cache and not billed again by a later run.
        * ``max_consecutive_errors`` API errors in a row stop the loop: an
          outage or a revoked key should not walk the whole frame.
        * ``max_consecutive_failures`` billed calls in a row that came back
          truncated or invalid stop it too: an output ceiling too low for the
          effort, or a schema the judge keeps missing, would otherwise be paid
          for on every remaining article. A refusal is neutral — it neither
          counts (the model declining one article says nothing about the run)
          nor resets the streak (a frame dense with sensitive articles must not
          let refusals interleaved with truncations hide a broken ceiling). A
          verdict resets it.
        * ``max_usd`` stops it before the next call once *this run's* measured
          spend reaches the cap. A billed call that reported no usage counts at
          ``estimated_call_usd``: as zero, a provider that stops metering would
          switch the cap off.
        * The durable cache is checkpointed every ``save_interval`` *billed*
          calls (verdicts and negative outcomes alike), so a hard kill loses at
          most that many calls' failure memory and usage, even in a run that
          produces no verdict at all.
        * A failed intermediate public export is logged and the loop goes on —
          the durable checkpoint before it already holds the verdicts. A failed
          final export makes the run exit non-zero.
        * Ctrl-C or a crash still checkpoints every verdict already paid for.

        Returns `EXIT_INCOMPLETE` when a breaker tripped, the final export
        failed, or the articles evaluated produced no verdict and at least one
        failure (truncated, invalid, API error, no text). Refusals alone are a
        complete run: the model declined, and the declines are remembered.
        """
        successful = billed = failed = consecutive = consecutive_failures = 0
        aborted = False
        exported = False
        usd_before, unmetered_before = self.usage.usd, self.usage.unmetered_calls
        try:
            for done, article in enumerate(tqdm(self.remaining, desc=desc)):
                unmetered = self.usage.unmetered_calls - unmetered_before
                spent = self.usage.usd - usd_before + unmetered * estimated_call_usd
                if max_usd is not None and spent >= max_usd - 1e-9:  # float rounding is not a call
                    self.logger.error(
                        "This run has spent ~$%.2f%s; stopping after a checkpoint with %d "
                        "article(s) not evaluated (--max-usd %g). Rerun to resume: cached "
                        "verdicts are not billed again.",
                        spent,
                        f" ({unmetered} unmetered call(s) counted at the estimate)"
                        if unmetered
                        else "",
                        len(self.remaining) - done,
                        max_usd,
                    )
                    aborted = True
                    break
                article_id = str(article.get("o:id"))
                key = self._fingerprints[article_id]
                result = evaluate(article)
                if result.analysis is None:
                    if result.outcome in NEGATIVE_OUTCOMES:
                        # A billed answer: the API is reachable, whatever it said.
                        consecutive = 0
                        billed += 1
                        self.cache.record_failure(
                            key,
                            {
                                "article_id": article_id,
                                "outcome": result.outcome,
                                "recorded": _now(),
                                "prompt_version": self.prompt_version,
                            },
                        )
                        if result.outcome in SYSTEMATIC_FAILURES:
                            failed += 1
                            consecutive_failures += 1
                            if consecutive_failures >= max_consecutive_failures:
                                self.logger.error(
                                    "%d billed calls in a row came back truncated or invalid "
                                    "(last: %s on article %s); stopping after a checkpoint "
                                    "(--max-consecutive-failures %d). This is systematic, not "
                                    "per-article: check the output ceiling against --effort, or "
                                    "the response schema. The failed calls are remembered and "
                                    "not billed again; once the cause is fixed, rerun with "
                                    "--retry-failed to re-attempt them and resume the rest.",
                                    consecutive_failures,
                                    result.outcome,
                                    article_id,
                                    max_consecutive_failures,
                                )
                                aborted = True
                                break
                        if billed % save_interval == 0:
                            self._checkpoint_mid_run()
                    else:
                        self._error_keys.add(key)
                        failed += 1
                        consecutive += result.outcome == OUTCOME_ERROR
                        if consecutive >= max_consecutive_errors:
                            self.logger.error(
                                "%d API calls in a row failed; stopping after a checkpoint "
                                "(--max-consecutive-errors %d). Rerun to resume.",
                                consecutive,
                                max_consecutive_errors,
                            )
                            aborted = True
                            break
                    continue
                consecutive = consecutive_failures = 0
                self._error_keys.discard(key)
                self.cache.clear_failure(key)
                self.evaluations.append(make_row(article, result.analysis, key))
                successful += 1
                billed += 1
                if billed % save_interval == 0:
                    self._checkpoint_mid_run()
        finally:
            # Durable first, and loudly: if this fails nothing else matters.
            metadata = self.checkpoint()
            try:
                exported = self.export(metadata, final=True)
            except Exception as error:  # noqa: BLE001 - surfaced as the exit code
                self.logger.error(
                    "Final public export failed (%s); the durable cache holds %d evaluations. "
                    "Rerun (no paid call is needed for them) to publish.",
                    error,
                    len(self.evaluations),
                )
        counts = self.counts()
        self.logger.info(
            "Complete: %d newly evaluated, %d from cache, %d failed, %d refused; ~$%.2f "
            "recorded in all",
            successful,
            len(self.evaluations) - successful,
            counts["failed"],
            counts["refused"],
            self.usage.as_metadata().get("usd", 0.0),
        )
        if not successful and failed:
            self.logger.error(
                "No article in this run produced a verdict (%d failed); exiting non-zero",
                failed,
            )
            return EXIT_INCOMPLETE
        return EXIT_INCOMPLETE if aborted or not exported else EXIT_OK

    def _checkpoint_mid_run(self) -> None:
        """Checkpoint the durable cache, then try the public export without ending the run."""
        metadata = self.checkpoint()
        try:
            if self.export(metadata, final=False):
                self.logger.info("Saved %d evaluations", len(self.evaluations))
        except Exception as error:  # noqa: BLE001 - the checkpoint holds the work
            self.logger.error(
                "Public export failed mid-run (%s); the durable checkpoint holds "
                "%d evaluations, continuing",
                error,
                len(self.evaluations),
            )

    def finish(
        self,
        *,
        prune_only: bool,
        assume_yes: bool,
        model: str,
        estimate: Mapping[str, Any],
        report_estimate: Callable[[], None],
        make_client: Callable[[], Any],
        evaluate: Callable[[Any, dict], EvaluationResult],
        make_row: Callable[[dict, Any, str], dict],
        desc: str,
        max_consecutive_errors: int = DEFAULT_MAX_CONSECUTIVE_ERRORS,
        max_consecutive_failures: int = DEFAULT_MAX_CONSECUTIVE_FAILURES,
        save_interval: int = DEFAULT_SAVE_INTERVAL,
        max_usd: float | None = None,
    ) -> int:
        """Everything after selection for a non-dry run.

        ``make_client`` raises `ArbiterRunError` when no key is configured.
        """
        if not self.remaining:
            code = self.publish()
            self.logger.info(
                "All %d selected articles are evaluated or remembered as failed; %s",
                len(self.selected),
                "republished the selection" if code == EXIT_OK else "public file unchanged",
            )
            return code
        moved = self.revision_notice()
        if moved:
            self.logger.warning("%s", moved)
        if prune_only:
            code = self.publish()
            self.logger.info(
                "Prune-only mode left %d articles pending evaluation", len(self.remaining)
            )
            return code
        notice = self.transition_notice(len(self.remaining), float(estimate.get("usd", 0.0)))
        if notice:
            self.logger.warning("%s", notice)
        client = make_client()
        report_estimate()
        if not confirm_api_calls(len(self.remaining), model, assume_yes, self.logger):
            self.logger.info("Aborted.")
            return EXIT_OK
        return self.evaluate_remaining(
            lambda article: evaluate(client, article),
            make_row,
            desc=desc,
            save_interval=save_interval,
            max_consecutive_errors=max_consecutive_errors,
            max_consecutive_failures=max_consecutive_failures,
            max_usd=max_usd,
            estimated_call_usd=float(estimate.get("usd", 0.0)) / len(self.remaining),
        )


__all__ = [
    "DEFAULT_MAX_CONSECUTIVE_ERRORS",
    "DEFAULT_MAX_CONSECUTIVE_FAILURES",
    "DEFAULT_SAVE_INTERVAL",
    "EXIT_INCOMPLETE",
    "EXIT_OK",
    "EXIT_REFUSED",
    "HEAD",
    "NEGATIVE_OUTCOMES",
    "OUTCOME_ERROR",
    "OUTCOME_INVALID",
    "OUTCOME_NO_TEXT",
    "OUTCOME_OK",
    "OUTCOME_REFUSED",
    "OUTCOME_TRUNCATED",
    "REQUIRED_BASE_COLUMNS",
    "SYSTEMATIC_FAILURES",
    "ArbiterRunError",
    "CacheUnreadableError",
    "EvaluationResult",
    "MetadataBuilder",
    "PanelRun",
    "RevisionError",
    "RevisionRequest",
    "RunScores",
    "RunTexts",
    "SelectionPlan",
    "add_run_arguments",
    "confirm_api_calls",
    "exit_code",
    "load_env",
    "load_panel_records",
    "load_panel_texts",
    "load_run_scores",
    "load_run_texts",
    "panel_fingerprint",
    "panel_metadata",
    "plan_revisions",
    "plan_selection",
    "positive_int",
    "positive_limit",
    "positive_usd",
    "publish_arbiter_file",
    "recorded_revisions",
    "recorded_run",
    "require_revision",
    "run_locked",
]
