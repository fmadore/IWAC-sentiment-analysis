"""The shared arbiter runner: revisions, shrink guard, paid loop, hygiene.

No network and no provider: the runner is driven with fake sources, a fake
publisher and scripted evaluation outcomes.
"""

from __future__ import annotations

import json
import random
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from iwac_preprocess import CONTRACT_V2, arbiter_run, source
from iwac_preprocess.arbiter_lifecycle import CACHE_FILENAME, CacheUnreadableError
from iwac_preprocess.arbiter_prompt import BLIND_LABELS, display_order
from iwac_preprocess.arbiter_run import (
    HEAD,
    OUTCOME_ERROR,
    OUTCOME_INVALID,
    OUTCOME_OK,
    OUTCOME_REFUSED,
    OUTCOME_TRUNCATED,
    EvaluationResult,
    PanelRun,
    RevisionError,
    panel_metadata,
    plan_revisions,
    plan_selection,
    recorded_revisions,
    require_revision,
)
from iwac_preprocess.arbiter_schema import convert_response
from iwac_preprocess.arbiter_selection import (
    DEFAULT_RULE,
    DIMENSIONS,
    TextJoinError,
    ThresholdError,
    check_text_coverage,
    resolve_threshold,
)
from iwac_preprocess.arbiter_usage import PROVIDER_ANTHROPIC, ArbiterUsage
from test_arbiter_evaluation_v2 import arbiter as opus
from test_arbiter_evaluation_v2 import valid_response

PANEL = list(CONTRACT_V2.arbiter_model_ids)
PUBLISHED = (
    Path(__file__).resolve().parents[1]
    / "ma-visualisation-sentiments"
    / "static"
    / "data"
    / "iwac_arbiter_evaluations_v2.json"
)

# ---------------------------------------------------------------------------
# Revisions
# ---------------------------------------------------------------------------


def test_resuming_reads_the_recorded_revisions():
    request = plan_revisions(
        source_flag=None, text_flag=None, recorded=("sha-s", "sha-t"), environ={}
    )
    assert (request.scores, request.text) == ("sha-s", "sha-t")
    assert "resuming" in request.scores_reason


def test_a_first_run_reads_head():
    request = plan_revisions(source_flag=None, text_flag=None, recorded=(None, None), environ={})
    assert (request.scores, request.text) == (None, None)


def test_head_moves_both_repositories_unless_text_is_pinned():
    request = plan_revisions(
        source_flag=HEAD, text_flag=None, recorded=("sha-s", "sha-t"), environ={}
    )
    assert (request.scores, request.text) == ("main", "main")
    pinned = plan_revisions(
        source_flag=HEAD, text_flag="sha-x", recorded=("sha-s", "sha-t"), environ={}
    )
    assert (pinned.scores, pinned.text) == ("main", "sha-x")


def test_a_sha_flag_moves_only_its_repository():
    request = plan_revisions(
        source_flag="sha-new", text_flag=None, recorded=("sha-s", "sha-t"), environ={}
    )
    assert (request.scores, request.text) == ("sha-new", "sha-t")


def test_the_environment_beats_the_recorded_revision_and_the_flag_beats_both():
    environ = {"IWAC_HF_REVISION": "env-s", "IWAC_HF_FULL_REVISION": "env-t"}
    request = plan_revisions(
        source_flag=None, text_flag=None, recorded=("sha-s", "sha-t"), environ=environ
    )
    assert (request.scores, request.text) == ("env-s", "env-t")
    flagged = plan_revisions(
        source_flag="flag-s", text_flag=None, recorded=("sha-s", "sha-t"), environ=environ
    )
    assert flagged.scores == "flag-s"


def test_recorded_revisions_come_from_the_first_populated_file(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"metadata": {}, "evaluations": []}), encoding="utf-8")
    full = tmp_path / "full.json"
    full.write_text(
        json.dumps(
            {
                "metadata": {"source": {"scores": {"revision": "a"}, "text": {"revision": "b"}}},
                "evaluations": [{"article_id": "1", "cache_fingerprint": "f"}],
            }
        ),
        encoding="utf-8",
    )
    assert recorded_revisions(empty, full, tmp_path / "absent.json") == (("a", "b"), full)
    assert recorded_revisions(empty) == ((None, None), None)


@pytest.mark.parametrize("value", [None, ""])
def test_a_paid_run_refuses_an_unknown_revision(value):
    with pytest.raises(RevisionError, match="refusing"):
        require_revision(value, "repo")
    assert require_revision("sha", "repo") == "sha"


def test_the_published_file_records_revisions_a_resume_can_read():
    (scores, text), where = recorded_revisions(PUBLISHED)
    assert where == PUBLISHED
    assert scores == "943f303b91ba9eb0adbf52126432e6316ddc0ef9"
    assert text == "5d67ae620b2368fb010f397ad9ac492cf484d8e0"


def test_the_shared_envelope_rebuilds_the_published_metadata_byte_for_byte():
    """Key order included: a reordered envelope would rewrite the published file."""
    published = json.loads(PUBLISHED.read_text(encoding="utf-8"))["metadata"]
    source_revision = published["source"]["scores"]["revision"]
    text_revision = published["source"]["text"]["revision"]
    rebuilt = panel_metadata(
        CONTRACT_V2,
        arbiter_model=published["arbiter_model"],
        panel=PANEL,
        permutation=published["blind_permutation"],
        note=opus.NOTE,
        selection=published["selection"],
        counts={
            "total": published["total_articles"],
            "successful": published["successful_evaluations"],
            "failed": published["failed_evaluations"],
            "refused": published["refused_evaluations"],
            "missing_text": published["articles_without_text"],
        },
        source_revision=source_revision,
        text_revision=text_revision,
        effort=published["effort"],
        prompt_version=published["prompt_version"],
        usage=ArbiterUsage.from_metadata(published["usage"], PROVIDER_ANTHROPIC),
    )
    rebuilt = {"generated": published["generated"], **rebuilt}
    if "sdk_versions" in published:
        rebuilt["sdk_versions"] = published["sdk_versions"]
    assert json.dumps(rebuilt, ensure_ascii=False) == json.dumps(published, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Selection planning
# ---------------------------------------------------------------------------


def selection_file(path: Path, **selection) -> Path:
    path.write_text(
        json.dumps(
            {
                "metadata": {"selection": selection},
                "evaluations": [{"article_id": "1", "cache_fingerprint": "f"}],
            }
        )
    )
    return path


def plan(published: Path, tmp_path: Path, **flags):
    options = {"rule": None, "dimensions": None, "threshold": None, **flags}
    return plan_selection(
        published=published, cache=tmp_path / "cache.json", contract=CONTRACT_V2, **options
    )


def test_with_nothing_published_the_documented_default_holds(tmp_path):
    chosen = plan(tmp_path / "absent.json", tmp_path)
    assert (chosen.rule, chosen.dimensions) == (DEFAULT_RULE, DIMENSIONS)
    assert chosen.threshold == CONTRACT_V2.significant_spread_threshold


def test_the_published_run_resumes_as_the_valence_run(tmp_path):
    chosen = plan(PUBLISHED, tmp_path)
    assert (chosen.rule, chosen.dimensions, chosen.threshold) == ("valence", DIMENSIONS, 3)


def test_changing_the_rule_drops_the_settings_that_narrowed_the_old_one(tmp_path):
    path = selection_file(
        tmp_path / "out.json", arbiter_rule="spread", dimensions=["polarity"], threshold=4
    )
    resumed = plan(path, tmp_path)
    assert (resumed.rule, resumed.dimensions, resumed.threshold) == ("spread", ("polarity",), 4)
    changed = plan(path, tmp_path, rule=DEFAULT_RULE, dry_run=True)
    assert (changed.rule, changed.dimensions, changed.threshold) == (DEFAULT_RULE, DIMENSIONS, 3)


def test_an_unknown_recorded_rule_is_an_error_and_an_absent_one_the_default(tmp_path):
    with pytest.raises(arbiter_run.ArbiterRunError, match="cannot be resumed"):
        plan(selection_file(tmp_path / "odd.json", arbiter_rule="coin-flip"), tmp_path)
    assert plan(selection_file(tmp_path / "old.json"), tmp_path).rule == DEFAULT_RULE


# ---------------------------------------------------------------------------
# PanelRun, driven directly
# ---------------------------------------------------------------------------


def articles(*ids: int) -> list[dict]:
    return [{"o:id": article_id, "spread": {"total_spread": 3}} for article_id in ids]


def open_run(tmp_path: Path, selected: list[dict], **overrides) -> tuple[PanelRun, list]:
    saved: list = []

    def save(path, rows, metadata):
        saved.append((list(rows), dict(metadata)))
        Path(path).write_text(
            json.dumps({"metadata": metadata, "evaluations": rows}), encoding="utf-8"
        )

    options = {
        "cache_path": tmp_path / "staging" / CACHE_FILENAME,
        "output_path": tmp_path / "out.json",
        "panel": PANEL,
        "effort": "medium",
        "selected": selected,
        "fingerprint": lambda article: f"fp-{article['o:id']}",
        "prompt_version": "v2.3.0",
        "source": {"scores": "s", "text": "t"},
        "save_results": save,
        "build_metadata": lambda permutation, counts, usage: {
            "effort": "medium",
            "blind_permutation": permutation,
            "prompt_version": "v2.3.0",
            "source": {"scores": {"revision": "s"}, "text": {"revision": "t"}},
            "successful_evaluations": counts["successful"],
            "failed_evaluations": counts["failed"],
            "refused_evaluations": counts["refused"],
            "usage": usage.as_metadata(),
        },
        "usage_provider": PROVIDER_ANTHROPIC,
        "logger": arbiter_run.logging.getLogger("test-runner"),
        **overrides,
    }
    return PanelRun.open(**options), saved


def row(article, analysis, key):
    return {"article_id": str(article["o:id"]), "cache_fingerprint": key, "arbiter": {}}


def ok(article):
    return EvaluationResult(OUTCOME_OK, SimpleNamespace(article_id=str(article["o:id"])))


def test_a_failed_intermediate_export_does_not_stop_the_loop(tmp_path, caplog):
    run, _ = open_run(tmp_path, articles(1, 2, 3))
    calls = []

    def flaky(path, rows, metadata):
        calls.append(len(rows))
        if len(calls) == 1:
            raise OSError("disk briefly full")
        Path(path).write_text(json.dumps({"metadata": metadata, "evaluations": rows}))

    run.save_results = flaky
    with caplog.at_level("INFO"):
        code = run.evaluate_remaining(ok, row, desc="t", save_interval=1)
    assert code == 0
    # First export failed, the loop went on, the later ones landed.
    assert calls[0] == 1 and calls[-1] == 3
    assert "Public export failed mid-run" in caplog.text
    durable = json.loads((tmp_path / "staging" / CACHE_FILENAME).read_text())
    assert len(durable["evaluations"]) == 3


def test_a_failed_final_export_exits_non_zero_with_the_work_durable(tmp_path):
    run, _ = open_run(tmp_path, articles(1))

    def broken(path, rows, metadata):
        raise OSError("no")

    run.save_results = broken
    assert run.evaluate_remaining(ok, row, desc="t") == 1
    assert len(json.loads((tmp_path / "staging" / CACHE_FILENAME).read_text())["evaluations"]) == 1


def test_the_breaker_counts_only_consecutive_errors(tmp_path):
    outcomes = iter([OUTCOME_ERROR, OUTCOME_OK, OUTCOME_ERROR, OUTCOME_ERROR, OUTCOME_OK])

    def scripted(article):
        outcome = next(outcomes)
        return ok(article) if outcome == OUTCOME_OK else EvaluationResult(outcome)

    run, _ = open_run(tmp_path, articles(1, 2, 3, 4, 5))
    assert run.evaluate_remaining(scripted, row, desc="t", max_consecutive_errors=2) == 1
    # Stopped at the second error in a row; the fifth article was never sent.
    assert len(run.evaluations) == 1
    assert run.counts()["failed"] == 3


def scripted_outcomes(*outcomes: str):
    """An ``evaluate`` callback returning ``outcomes`` in order, recording each call."""
    sequence = iter(outcomes)
    sent: list[int] = []

    def evaluate(article):
        sent.append(article["o:id"])
        outcome = next(sequence)
        return ok(article) if outcome == OUTCOME_OK else EvaluationResult(outcome)

    return evaluate, sent


def test_the_failure_breaker_trips_on_consecutive_truncations(tmp_path, caplog):
    evaluate, sent = scripted_outcomes(*[OUTCOME_TRUNCATED] * 3, OUTCOME_OK)
    run, _ = open_run(tmp_path, articles(1, 2, 3, 4))
    with caplog.at_level("ERROR"):
        code = run.evaluate_remaining(evaluate, row, desc="t", max_consecutive_failures=3)
    assert code == arbiter_run.EXIT_INCOMPLETE
    # Stopped on the third truncation; the fourth article was never billed.
    assert sent == [1, 2, 3]
    assert "--max-consecutive-failures 3" in caplog.text
    assert "--retry-failed" in caplog.text
    # The failures are durable, so a plain rerun does not bill them again.
    again, _ = open_run(tmp_path, articles(1, 2, 3, 4))
    assert [article["o:id"] for article in again.remaining] == [4]
    assert again.skipped_failures == 3


def test_invalid_and_truncated_calls_share_one_streak(tmp_path):
    evaluate, sent = scripted_outcomes(OUTCOME_INVALID, OUTCOME_TRUNCATED, OUTCOME_OK)
    run, _ = open_run(tmp_path, articles(1, 2, 3))
    assert run.evaluate_remaining(evaluate, row, desc="t", max_consecutive_failures=2) == 1
    assert sent == [1, 2]


def test_the_failure_breaker_never_trips_on_refusals(tmp_path):
    evaluate, sent = scripted_outcomes(*[OUTCOME_REFUSED] * 6, OUTCOME_OK)
    run, _ = open_run(tmp_path, articles(*range(1, 8)))
    assert run.evaluate_remaining(evaluate, row, desc="t", max_consecutive_failures=2) == 0
    assert len(sent) == 7
    assert run.counts()["refused"] == 6


def test_a_refusal_does_not_mask_a_truncation_streak(tmp_path):
    """Neutral, not a reset: refusals interleaved with truncations still trip it."""
    evaluate, sent = scripted_outcomes(
        OUTCOME_TRUNCATED, OUTCOME_REFUSED, OUTCOME_TRUNCATED, OUTCOME_REFUSED, OUTCOME_OK
    )
    run, _ = open_run(tmp_path, articles(1, 2, 3, 4, 5))
    assert run.evaluate_remaining(evaluate, row, desc="t", max_consecutive_failures=2) == 1
    assert sent == [1, 2, 3]


def test_a_verdict_resets_the_failure_streak(tmp_path):
    evaluate, sent = scripted_outcomes(
        OUTCOME_TRUNCATED, OUTCOME_TRUNCATED, OUTCOME_OK, OUTCOME_TRUNCATED, OUTCOME_TRUNCATED
    )
    run, _ = open_run(tmp_path, articles(1, 2, 3, 4, 5))
    assert run.evaluate_remaining(evaluate, row, desc="t", max_consecutive_failures=3) == 0
    assert len(sent) == 5
    assert len(run.evaluations) == 1


def test_api_errors_neither_count_towards_nor_reset_the_failure_streak(tmp_path):
    evaluate, sent = scripted_outcomes(
        OUTCOME_TRUNCATED, OUTCOME_ERROR, OUTCOME_TRUNCATED, OUTCOME_OK
    )
    run, _ = open_run(tmp_path, articles(1, 2, 3, 4))
    code = run.evaluate_remaining(
        evaluate, row, desc="t", max_consecutive_failures=2, max_consecutive_errors=5
    )
    assert code == 1
    assert sent == [1, 2, 3]


def test_the_checkpoint_cadence_counts_billed_calls_not_verdicts(tmp_path, monkeypatch):
    """A run producing no verdict still checkpoints its failure memory and usage."""
    evaluate, _ = scripted_outcomes(
        OUTCOME_TRUNCATED,
        OUTCOME_REFUSED,
        OUTCOME_ERROR,  # not billed: does not advance the cadence
        OUTCOME_INVALID,
        OUTCOME_REFUSED,
        OUTCOME_REFUSED,
        OUTCOME_OK,
    )
    run, _ = open_run(tmp_path, articles(*range(1, 8)))
    durable = []
    original = run.cache.checkpoint

    def spy(evaluations, metadata):
        durable.append((len(run.cache.failures), metadata["failed_evaluations"]))
        original(evaluations, metadata)

    monkeypatch.setattr(run.cache, "checkpoint", spy)
    run.evaluate_remaining(evaluate, row, desc="t", save_interval=2, max_consecutive_failures=9)
    # Billed calls 2 (T, R), 4 (I, R) and 6 (R, OK) checkpoint mid-run, then
    # the final one. The old cadence (every 2 verdicts) checkpointed only there.
    assert [failures for failures, _ in durable] == [2, 4, 5, 5]
    # The metadata written mid-run already counts the failures (T, E, I).
    assert [failed for _, failed in durable] == [1, 3, 3, 3]


def test_a_mid_run_checkpoint_survives_a_hard_kill_in_an_all_failure_run(tmp_path):
    """Before, only verdicts advanced the cadence: an all-failure run saved nothing
    until its `finally`, which a hard kill never reaches."""

    class HardKill(BaseException):
        pass

    sequence = iter([OUTCOME_TRUNCATED, OUTCOME_INVALID])
    killed = []

    def evaluate(article):
        outcome = next(sequence, None)
        if outcome is None:
            killed.append(True)
            raise HardKill
        return EvaluationResult(outcome)

    run, _ = open_run(tmp_path, articles(1, 2, 3))
    # A hard kill never reaches the `finally`: any checkpoint after it is lost.
    original = run.cache.checkpoint

    def until_killed(evaluations, metadata):
        if not killed:
            original(evaluations, metadata)

    run.cache.checkpoint = until_killed  # type: ignore[method-assign]
    with pytest.raises(HardKill):
        run.evaluate_remaining(evaluate, row, desc="t", save_interval=2)
    durable = json.loads((tmp_path / "staging" / CACHE_FILENAME).read_text())
    assert sorted(durable["failures"]) == ["fp-1", "fp-2"]


def test_a_run_with_no_verdict_and_a_failure_exits_incomplete(tmp_path):
    evaluate, _ = scripted_outcomes(OUTCOME_REFUSED, OUTCOME_INVALID)
    run, _ = open_run(tmp_path, articles(1, 2))
    assert run.evaluate_remaining(evaluate, row, desc="t") == arbiter_run.EXIT_INCOMPLETE


def test_a_run_of_refusals_alone_exits_ok(tmp_path):
    evaluate, _ = scripted_outcomes(OUTCOME_REFUSED, OUTCOME_REFUSED)
    run, _ = open_run(tmp_path, articles(1, 2))
    assert run.evaluate_remaining(evaluate, row, desc="t") == arbiter_run.EXIT_OK


def test_the_failure_flag_is_threaded_through_finish(tmp_path):
    evaluate, sent = scripted_outcomes(OUTCOME_TRUNCATED, OUTCOME_OK)
    run, _ = open_run(tmp_path, articles(1, 2))
    code = run.finish(
        prune_only=False,
        assume_yes=True,
        model="judge",
        estimate={"usd": 0.0},
        report_estimate=lambda: None,
        make_client=lambda: object(),
        evaluate=lambda client, article: evaluate(article),
        make_row=row,
        desc="t",
        max_consecutive_failures=1,
    )
    assert code == arbiter_run.EXIT_INCOMPLETE
    assert sent == [1]


def test_the_spend_cap_stops_before_the_next_call(tmp_path, caplog):
    run, _ = open_run(tmp_path, articles(1, 2, 3, 4))
    run.usage.usd = 500.0  # what earlier runs spent does not count

    def evaluate(article):
        run.usage.usd += 0.4
        return ok(article)

    code = run.evaluate_remaining(evaluate, row, desc="t", max_usd=0.8)
    assert code == arbiter_run.EXIT_INCOMPLETE
    assert len(run.evaluations) == 2
    assert "2 article(s) not evaluated" in caplog.text
    assert len(json.loads((tmp_path / "staging" / CACHE_FILENAME).read_text())["evaluations"]) == 2


def test_reaching_the_cap_on_the_last_article_is_a_complete_run(tmp_path):
    run, _ = open_run(tmp_path, articles(1, 2))

    def evaluate(article):
        run.usage.usd += 0.4
        return ok(article)

    assert run.evaluate_remaining(evaluate, row, desc="t", max_usd=0.8) == 0


def test_unmetered_calls_count_towards_the_cap_at_the_estimate(tmp_path, caplog):
    run, _ = open_run(tmp_path, articles(1, 2, 3))

    def evaluate(article):
        run.usage.add_unmetered()
        return ok(article)

    code = run.evaluate_remaining(evaluate, row, desc="t", max_usd=1.0, estimated_call_usd=0.5)
    assert code == 1
    assert len(run.evaluations) == 2
    assert "2 unmetered call(s) counted at the estimate" in caplog.text


def test_a_refusal_is_remembered_and_counted_apart(tmp_path):
    run, _ = open_run(tmp_path, articles(1, 2))
    outcomes = iter([EvaluationResult(OUTCOME_REFUSED), None])
    run.evaluate_remaining(lambda a: next(outcomes) or ok(a), row, desc="t")
    assert run.counts() == {
        "total": 2,
        "successful": 1,
        "failed": 0,
        "refused": 1,
        "missing_text": 0,
    }
    again, _ = open_run(tmp_path, articles(1, 2))
    assert again.remaining == [] and again.skipped_failures == 1
    assert again.counts()["refused"] == 1
    retry, _ = open_run(tmp_path, articles(1, 2), retry_failed=True)
    assert [article["o:id"] for article in retry.remaining] == [1]


def test_retrying_a_cached_failure_that_errors_does_not_double_count(tmp_path):
    first, _ = open_run(tmp_path, articles(1, 2))
    first.evaluate_remaining(scripted_outcomes(OUTCOME_INVALID, OUTCOME_OK)[0], row, desc="t")
    retry, _ = open_run(tmp_path, articles(1, 2), retry_failed=True)
    retry.evaluate_remaining(lambda a: EvaluationResult(OUTCOME_ERROR), row, desc="t")
    assert retry.counts() == {
        "total": 2,
        "successful": 1,
        "failed": 1,
        "refused": 0,
        "missing_text": 0,
    }


def test_cached_ids_can_exclude_remembered_failures(tmp_path):
    first, _ = open_run(tmp_path, articles(1, 2))
    first.evaluate_remaining(scripted_outcomes(OUTCOME_REFUSED, OUTCOME_OK)[0], row, desc="t")
    again, _ = open_run(tmp_path, articles(1, 2))
    assert again.cached_ids(articles(1, 2)) == {"2"}
    assert again.cached_ids(articles(1, 2), include_failures=True) == {"1", "2"}


def all_failure_cache(tmp_path: Path) -> Path:
    """A durable cache whose only paid history is two billed truncations."""
    evaluate, _ = scripted_outcomes(OUTCOME_TRUNCATED, OUTCOME_TRUNCATED)
    run, _ = open_run(tmp_path, articles(1, 2))
    run.usage.add_anthropic({"input_tokens": 10, "output_tokens": 5})
    assert run.evaluate_remaining(evaluate, row, desc="t") == arbiter_run.EXIT_INCOMPLETE
    path = tmp_path / "staging" / CACHE_FILENAME
    durable = json.loads(path.read_text())
    assert durable["evaluations"] == [] and sorted(durable["failures"]) == ["fp-1", "fp-2"]
    return path


def test_a_cache_of_failures_alone_still_binds_its_effort(tmp_path):
    """Otherwise a resume at another effort skips the old failures as already
    tried and pools their usage with the new effort's."""
    all_failure_cache(tmp_path)
    with pytest.raises(CacheUnreadableError, match="effort='medium', not 'high'"):
        open_run(tmp_path, articles(1, 2), effort="high")
    again, _ = open_run(tmp_path, articles(1, 2))
    assert again.skipped_failures == 2


def test_a_cache_of_failures_alone_still_needs_its_blind_permutation(tmp_path):
    path = all_failure_cache(tmp_path)
    durable = json.loads(path.read_text())
    del durable["metadata"]["blind_permutation"]
    path.write_text(json.dumps(durable))
    with pytest.raises(CacheUnreadableError, match="blind_permutation"):
        open_run(tmp_path, articles(1, 2))


def test_a_cache_of_failures_alone_must_agree_with_the_published_assignment(tmp_path):
    all_failure_cache(tmp_path)
    published = json.loads((tmp_path / "out.json").read_text())
    labels = list(BLIND_LABELS)
    original = published["metadata"]["blind_permutation"]
    published["metadata"]["blind_permutation"] = {
        label: original[labels[(index + 1) % len(labels)]] for index, label in enumerate(labels)
    }
    published["evaluations"] = [
        {"article_id": "9", "cache_fingerprint": "fp-9", "arbiter": {}},
    ]
    (tmp_path / "out.json").write_text(json.dumps(published))
    with pytest.raises(CacheUnreadableError, match="disagree"):
        open_run(tmp_path, articles(1, 2))


def test_a_cache_of_failures_alone_resumes_its_recorded_revisions(tmp_path):
    """Upstream has moved since the failures were billed. Planning HEAD would
    give both articles new fingerprints and bill them again unasked (#248)."""
    path = all_failure_cache(tmp_path)
    output = tmp_path / "out.json"
    assert json.loads(output.read_text())["evaluations"] == []

    recorded, where = recorded_revisions(output, path)
    assert (recorded, where) == (("s", "t"), path)
    request = plan_revisions(
        source_flag=None, text_flag=None, recorded=recorded, recorded_in=where, environ={}
    )
    assert (request.scores, request.text) == ("s", "t")
    assert CACHE_FILENAME in request.scores_reason

    def fingerprint_at(revision):
        # The input fingerprint covers the source revision: the cache's own
        # revision reproduces its keys, any other one does not.
        return lambda article: f"fp-{article['o:id']}" + ("" if revision == "s" else f"@{revision}")

    resumed, _ = open_run(tmp_path, articles(1, 2), fingerprint=fingerprint_at(request.scores))
    assert resumed.remaining == [] and resumed.skipped_failures == 2
    retry, _ = open_run(
        tmp_path, articles(1, 2), fingerprint=fingerprint_at(request.scores), retry_failed=True
    )
    assert [article["o:id"] for article in retry.remaining] == [1, 2]

    # Moving off the recorded revision stays possible, and deliberate.
    moved = plan_revisions(
        source_flag=HEAD, text_flag=None, recorded=recorded, recorded_in=where, environ={}
    )
    rebased, _ = open_run(tmp_path, articles(1, 2), fingerprint=fingerprint_at(moved.scores))
    assert [article["o:id"] for article in rebased.remaining] == [1, 2]


def test_published_verdicts_outrank_a_cache_of_failures_alone(tmp_path):
    """The public file is passed first: resuming its revisions keeps every
    published verdict on its fingerprint, so a republish spends nothing."""
    path = all_failure_cache(tmp_path)
    published = tmp_path / "out.json"
    payload = json.loads(published.read_text())
    payload["metadata"]["source"] = {"scores": {"revision": "a"}, "text": {"revision": "b"}}
    payload["evaluations"] = [{"article_id": "9", "cache_fingerprint": "fp-9", "arbiter": {}}]
    published.write_text(json.dumps(payload))
    assert recorded_revisions(published, path) == (("a", "b"), published)
    assert recorded_revisions(path, published) == (("s", "t"), path)


def test_an_unreadable_failure_record_is_not_taken_for_a_first_run(tmp_path):
    path = all_failure_cache(tmp_path)
    durable = json.loads(path.read_text())
    durable["failures"]["fp-1"] = {"article_id": "1"}
    path.write_text(json.dumps(durable))
    with pytest.raises(CacheUnreadableError, match="unreadable failure record"):
        recorded_revisions(tmp_path / "out.json", path)


def test_dry_run_notices_name_a_prompt_transition(tmp_path):
    run, _ = open_run(tmp_path, articles(1))
    run.evaluate_remaining(ok, row, desc="t")
    published = json.loads((tmp_path / "out.json").read_text())
    published["metadata"]["prompt_version"] = "v2.2.0"
    (tmp_path / "out.json").write_text(json.dumps(published))

    again, _ = open_run(tmp_path, articles(1, 2))
    (notice,) = again.dry_run_notices(1.5)
    assert "judged under prompt v2.2.0" in notice
    assert "needs 1 call(s) (~$1.50)" in notice


def test_dry_run_notices_carry_the_shrink_refusal_a_publish_would_log(tmp_path):
    run, _ = open_run(tmp_path, articles(1, 2))
    run.evaluate_remaining(ok, row, desc="t")

    narrowed, _ = open_run(tmp_path, articles(1))
    (refusal,) = narrowed.dry_run_notices(0.0)
    assert refusal.startswith("Refusing to replace out.json: it holds 2 evaluations")
    assert refusal == narrowed.shrink_refusal()
    allowed, _ = open_run(tmp_path, articles(1), allow_shrink=True)
    assert allowed.dry_run_notices(0.0) == []
    # With calls still to make the paid run would go on, not refuse yet.
    pending, _ = open_run(tmp_path, articles(1, 3))
    assert pending.shrink_refusal() is not None
    assert pending.dry_run_notices(0.0) == []


def test_a_no_op_republish_keeps_generated_and_does_not_rewrite(tmp_path):
    run, saved = open_run(tmp_path, articles(1))
    run.evaluate_remaining(ok, row, desc="t")
    first = json.loads((tmp_path / "out.json").read_text())
    stamp = datetime.fromisoformat(first["metadata"]["generated"])
    assert stamp.tzinfo is not None  # UTC-aware for new writes

    again, saved_again = open_run(tmp_path, articles(1))
    assert again.publish() == 0
    assert saved_again == []
    assert json.loads((tmp_path / "out.json").read_text()) == first


def test_a_republish_keeps_the_published_order_not_the_selection_order(tmp_path):
    # The published v2 file lists verdicts in judging order, not by id; a
    # --prune-cache-only republish must leave it byte-identical.
    run, _ = open_run(tmp_path, articles(3, 1, 2))
    run.evaluate_remaining(ok, row, desc="t")
    first = (tmp_path / "out.json").read_text()

    again, saved_again = open_run(tmp_path, articles(1, 2, 3))
    assert [r["article_id"] for r in again.evaluations] == ["3", "1", "2"]
    assert again.publish() == 0
    assert saved_again == []
    assert (tmp_path / "out.json").read_text() == first

    wider, saved_wider = open_run(tmp_path, articles(4, 1, 2, 3))
    wider.evaluate_remaining(ok, row, desc="t")
    # Extending the published set keeps its rows in place; the new verdict follows.
    assert [r["article_id"] for r in saved_wider[-1][0]] == ["3", "1", "2", "4"]


def test_the_sdk_version_is_recorded_only_by_a_run_that_spent(tmp_path, monkeypatch):
    monkeypatch.setattr(arbiter_run, "installed_version", lambda package: "9.9.9")
    run, _ = open_run(tmp_path, articles(1), sdk_package="anthropic")
    assert "sdk_versions" not in run.metadata()
    run.usage.add_anthropic({"input_tokens": 10, "output_tokens": 5})
    assert run.metadata()["sdk_versions"] == {"anthropic": ["9.9.9"]}


def test_an_unmetered_call_is_counted_without_changing_the_published_shape():
    usage = ArbiterUsage(PROVIDER_ANTHROPIC)
    usage.add_unmetered()
    assert usage.as_metadata()["unmetered_calls"] == 1
    assert (
        "unmetered_calls"
        not in ArbiterUsage.from_metadata(
            {"calls": 1, "input_tokens": 1, "output_tokens": 1, "usd": 0.0}, PROVIDER_ANTHROPIC
        ).as_metadata()
    )


# ---------------------------------------------------------------------------
# Library hygiene
# ---------------------------------------------------------------------------


def test_a_text_join_miss_above_the_tolerance_is_an_error():
    check_text_coverage(["1"], 2)  # one article may genuinely be empty
    check_text_coverage(["1", "2", "3"], 301)
    with pytest.raises(TextJoinError, match="no text in the private mirror"):
        check_text_coverage([str(i) for i in range(10)], 301)


def test_selection_errors_are_domain_exceptions_not_exits():
    with pytest.raises(ThresholdError) as error:
        resolve_threshold(1)
    assert not isinstance(error.value, SystemExit)


def test_source_scope_errors_are_catchable_and_still_exit_legacy_scripts(tmp_path):
    with pytest.raises(ValueError, match="iwac_articles_base.json is missing"):
        source.get_base_article_ids(str(tmp_path))
    assert issubclass(source.SourceScopeError, SystemExit)


def test_loaders_return_their_revision_with_the_data(monkeypatch):
    import pandas as pd

    monkeypatch.setattr(
        source,
        "load_source",
        lambda *args, **kwargs: source.SourceResult(
            data=pd.DataFrame(
                {"o:id": [1, 2], "OCR": ["texte", None]},
            ),
            repository=kwargs.get("repo_id", "public"),
            revision=f"sha-of-{kwargs.get('revision')}",
        ),
    )
    monkeypatch.setenv("HF_TOKEN", "test")
    text = source.load_iwac_full_text_source("abc")
    assert text.revision == "sha-of-abc"
    assert text.texts == {"1": "texte"}


def test_records_are_scoped_to_the_published_base(monkeypatch):
    import pandas as pd

    rows = [
        {"o:id": 1, "title": "t", "newspaper": "n", "country": "c", "pub_date": "d"},
        {"o:id": 2, "title": "t", "newspaper": "n", "country": "c", "pub_date": "d"},
    ]
    monkeypatch.setattr(
        arbiter_run,
        "load_iwac_dataset_source",
        lambda contract, revision, model_ids=None: source.SourceResult(
            pd.DataFrame(rows), "public", "sha"
        ),
    )
    records, revision = arbiter_run.load_panel_records(
        CONTRACT_V2, None, arbiter_run.logging.getLogger("t"), base_ids={"1"}
    )
    assert [record["o:id"] for record in records] == [1]
    assert revision == "sha"


def test_the_arbiter_panel_reaches_the_column_check(monkeypatch):
    """The Opus arbiter must resume a revision older than the member it recuses."""
    import pandas as pd

    seen = {}

    def fake_source(contract, revision, model_ids=None):
        seen["model_ids"] = model_ids
        return source.SourceResult(pd.DataFrame([], columns=["o:id"]), "public", "sha")

    monkeypatch.setattr(arbiter_run, "load_iwac_dataset_source", fake_source)
    monkeypatch.setattr(arbiter_run, "validate_columns", lambda df, columns: None)
    panel = list(CONTRACT_V2.arbiter_model_ids)
    arbiter_run.load_panel_records(
        CONTRACT_V2, "abc", arbiter_run.logging.getLogger("t"), base_ids=set(), model_ids=panel
    )
    assert seen["model_ids"] == panel
    assert "haiku" not in panel


# ---------------------------------------------------------------------------
# Presentation order and timestamps
# ---------------------------------------------------------------------------


def test_two_presentation_orders_are_pinned_literally():
    """The published run's orders; a change here re-orders every future prompt."""
    assert display_order("2285") == ["c", "e", "b", "a", "d"]
    assert display_order("4242") == ["a", "b", "d", "e", "c"]


def test_the_explicit_shuffle_is_the_one_cpython_performed():
    ids = [row["article_id"] for row in json.loads(PUBLISHED.read_text("utf-8"))["evaluations"]]
    for article_id in ids:
        expected = list(BLIND_LABELS)
        random.Random(str(article_id)).shuffle(expected)
        assert display_order(article_id) == expected


def test_new_verdicts_carry_a_utc_timestamp():
    analysis = convert_response(valid_response(), "1")
    assert datetime.fromisoformat(analysis.timestamp).tzinfo is not None
