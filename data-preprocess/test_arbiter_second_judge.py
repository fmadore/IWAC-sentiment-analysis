"""Contract tests for the second panel arbiter, without API calls.

Mirrors `test_arbiter_evaluation_v2.py` for a judge from another developer:
which articles the six-model frame selects, which the judge is shown, that it
never reads its own developer's model, that the Gemini request is structured
and unsampled, that a bad response is not retried, that the dry run prices both
frames without reaching a client, and that the published envelope is the one
the validator expects. The judge-comparison arithmetic is checked here too.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from iwac_preprocess import (
    CONTRACT_V2,
    arbiter_prompt,
    arbiter_schema,
    calculate_three_way_spread,
    three_way_cache_fingerprint,
)
from iwac_preprocess.arbiter_judges import (
    GEMINI_4_CARBON,
    JUDGES,
    PAID_PROVIDERS,
    PROVIDER_GOOGLE,
    PROVIDER_OPENAI,
    TIER_FLEX,
    ArbiterUsage,
    Rates,
    estimate_judge_cost,
    format_estimate,
    judge_panel,
)
from iwac_preprocess.arbiter_run import panel_fingerprint
from iwac_preprocess.arbiter_selection import (
    FLIP_NEGATIVE,
    FLIP_POSITIVE,
    FrameSummary,
    classify_frame,
    find_three_way_conflicts,
    flip_dissenters,
    project_to_panel,
)
from iwac_preprocess.judge_comparison import (
    judge_agreement,
    own_developer_affinity,
    polarity_verdicts,
)
from validate_generated_data import (
    ContractError,
    validate_second_judge_envelope,
    validate_second_judges,
)


def load_module(filename: str, name: str):
    path = Path(__file__).with_name(filename)
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


second = load_module("arbiter-evaluation-v2-second-judge.py", "iwac_arbiter_second_judge")
JUDGE = GEMINI_4_CARBON
FRAME = list(CONTRACT_V2.model_names)
PANEL = judge_panel(JUDGE)
PERMUTATION = dict(zip(arbiter_prompt.BLIND_LABELS, PANEL, strict=True))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def record(article_id: int, polarities: dict[str, str | None]) -> dict:
    """One Hugging Face row; every model not named reads `Neutre`."""
    row: dict = {
        "o:id": article_id,
        "title": f"Article {article_id}",
        "newspaper": "Le Journal",
        "country": "Bénin",
        "pub_date": "2020-01-01",
    }
    for model_id in FRAME:
        polarity = polarities.get(model_id, "Neutre")
        row[CONTRACT_V2.sentiment_column(model_id, "polarite")] = polarity
        row[CONTRACT_V2.sentiment_column(model_id, "subjectivite_score")] = "Mixte"
        row[CONTRACT_V2.sentiment_column(model_id, "centralite_islam_musulmans")] = (
            "Central" if polarity else None
        )
        for suffix in CONTRACT_V2.justification_suffixes:
            row[CONTRACT_V2.sentiment_column(model_id, suffix)] = f"MARK-{model_id} {suffix}"
    return row


# Haiku alone on the negative side: the published panel sees no flip.
HAIKU_ONLY = {"haiku": "Négatif", "luna": "Positif"}
# Mistral Small against Luna: the published panel already flips.
PUBLISHED_FLIP = {"mistral-small": "Négatif", "luna": "Positif"}
# Gemma alone on the positive side: a Google judge cannot see this flip.
GEMMA_ONLY = {"gemma": "Positif", "deepseek": "Négatif", "qwen": "Négatif"}


def frame_rows(records: list[dict]) -> list[dict]:
    return find_three_way_conflicts(records, CONTRACT_V2, rule=second.RULE_VALENCE, model_ids=FRAME)


# ---------------------------------------------------------------------------
# Recusal: the judge never reads its own developer's model
# ---------------------------------------------------------------------------


def test_the_judge_reads_the_generation_minus_its_own_developer():
    assert PANEL == ["luna", "mistral-small", "deepseek", "qwen", "haiku"]
    assert "gemma" not in PANEL


@pytest.mark.parametrize("judge", list(JUDGES.values()), ids=list(JUDGES))
def test_every_registered_judge_recuses_exactly_its_own_developer(judge):
    panel = judge_panel(judge)
    recused = CONTRACT_V2.recused_for(judge.developer)
    assert recused and set(recused).isdisjoint(panel)
    assert all(CONTRACT_V2.model_developers[model_id] == judge.developer for model_id in recused)
    assert len(panel) == len(arbiter_prompt.BLIND_LABELS)
    # A second judge is from another developer than the published one.
    assert judge.developer != CONTRACT_V2.arbiter_developer


def test_a_judge_whose_panel_does_not_fill_the_labels_is_refused():
    """A developer with no member would read six models under five labels."""
    contract = json.loads(json.dumps(CONTRACT_V2.contract))
    contract["developers"]["xai"] = {"displayName": "xAI"}
    widened = type(CONTRACT_V2)(contract, "v2")
    stranger = SimpleNamespace(developer="xai", display_name="Grok")
    with pytest.raises(ValueError, match="present exactly 5"):
        judge_panel(stranger, widened)


def test_the_second_judge_reuses_the_published_prompt_and_schema():
    """Shared, not copied: the two judges' verdicts must compare field by field."""
    opus = load_module("arbiter-evaluation-v2.py", "iwac_arbiter_evaluation_v2_for_second")
    assert second.system_instruction is arbiter_prompt.system_instruction
    assert opus.system_instruction is arbiter_prompt.system_instruction
    assert second.create_arbiter_prompt is arbiter_prompt.create_arbiter_prompt
    assert second.ArbiterResponseV2 is arbiter_schema.ArbiterResponseV2
    assert opus.ArbiterResponseV2 is arbiter_schema.ArbiterResponseV2
    assert opus.convert_response is arbiter_schema.convert_response


# ---------------------------------------------------------------------------
# Selection: the frame is the generation's, the panel is the judge's
# ---------------------------------------------------------------------------


def test_the_published_selection_still_ignores_a_flip_only_haiku_creates():
    """Default model set: the published arbiter's panel, exactly as before."""
    records = [record(1, HAIKU_ONLY), record(2, PUBLISHED_FLIP)]
    published = find_three_way_conflicts(records, CONTRACT_V2, rule=second.RULE_VALENCE)
    assert [str(row["o:id"]) for row in published] == ["2"]
    assert set(published[0]["analyses"]) == set(CONTRACT_V2.arbiter_model_ids)


def test_the_six_model_frame_splits_off_the_flips_only_the_recused_member_creates():
    records = [
        record(1, HAIKU_ONLY),
        record(2, PUBLISHED_FLIP),
        record(3, {"haiku": "Positif", "luna": "Négatif"}),
        record(4, {}),  # no flip anywhere
    ]
    rows, recused_only, summary = classify_frame(frame_rows(records))
    assert [str(row["o:id"]) for row in rows] == ["1", "2", "3"]
    assert [str(row["o:id"]) for row in recused_only] == ["1", "3"]
    assert summary == FrameSummary(
        frame=3,
        in_published_frame=1,
        recused_only=2,
        recused_only_sole_negative=1,
        recused_only_sole_positive=1,
    )
    assert rows[0]["flip_dissenters"] == {"haiku": FLIP_NEGATIVE, "luna": FLIP_POSITIVE}


def test_a_row_the_recused_member_did_not_rate_is_outside_the_frame():
    """Haiku's 47-article gap: a missing rating is non-comparable, never a flip."""
    records = [record(1, {**PUBLISHED_FLIP, "haiku": None})]
    assert frame_rows(records) == []


def rated(polarity: str | None, centrality: str | None = "Central") -> dict:
    return {"polarite": polarity, "centralite_islam_musulmans": centrality}


def test_flip_dissenters_names_the_sole_reader_on_each_side():
    analyses = {"luna": rated("Positif"), "haiku": rated("Négatif"), "qwen": rated("Neutre")}
    assert flip_dissenters(analyses, CONTRACT_V2) == {
        "luna": FLIP_POSITIVE,
        "haiku": FLIP_NEGATIVE,
    }
    crowded = {**analyses, "gemma": rated("Positif"), "deepseek": rated("Négatif")}
    assert flip_dissenters(crowded, CONTRACT_V2) == {}
    calm = {"luna": rated("Positif"), "qwen": rated("Neutre")}
    assert flip_dissenters(calm, CONTRACT_V2) == {}
    # The comparability gate is the flip rule's own: no centrality, no flip.
    uncomparable = {**analyses, "qwen": rated("Neutre", None)}
    assert flip_dissenters(uncomparable, CONTRACT_V2) == {}


def test_projection_shows_the_judge_its_panel_and_rehashes_what_it_read():
    (row,) = frame_rows([record(1, GEMMA_ONLY)])
    projected = project_to_panel(row, PANEL, CONTRACT_V2)
    assert list(projected["analyses"]) == PANEL
    assert projected["valence_flip"] is True
    # Gemma was the only positive reader: the Google judge cannot see the flip.
    assert projected["panel_valence_flip"] is False
    assert projected["frame_spread"] == row["spread"]
    assert projected["spread"]["polarity_spread"] == 1
    assert row["spread"]["polarity_spread"] == 2


def test_projection_refuses_a_panel_model_outside_the_frame():
    (row,) = frame_rows([record(1, PUBLISHED_FLIP)])
    narrow = {**row, "analyses": {k: v for k, v in row["analyses"].items() if k != "haiku"}}
    with pytest.raises(ValueError, match="outside the selection frame"):
        project_to_panel(narrow, PANEL, CONTRACT_V2)


def test_the_prompt_never_shows_the_recused_member_or_any_model_name():
    (row,) = frame_rows([record(1, HAIKU_ONLY)])
    article = {**project_to_panel(row, PANEL, CONTRACT_V2), "OCR": "Texte."}
    prompt = second.create_arbiter_prompt(article, PERMUTATION, CONTRACT_V2)
    # Justification markers come from the HF row, so the recused member's own
    # prose is what would leak.
    assert "MARK-gemma" not in prompt
    for model_id in PANEL:
        assert f"MARK-{model_id}" in prompt
    for name in CONTRACT_V2.model_names.values():
        assert name not in prompt


# ---------------------------------------------------------------------------
# Fingerprints
# ---------------------------------------------------------------------------


def fingerprint_options(model: str) -> dict:
    return {
        "arbiter_model": model,
        "source_revision": "rev",
        "text_revision": "text",
        "max_input_chars": 15_000,
        "contract": CONTRACT_V2,
    }


def test_a_second_judge_fingerprint_never_collides_with_a_published_one():
    (row,) = frame_rows([record(1, PUBLISHED_FLIP)])
    article = {**project_to_panel(row, PANEL, CONTRACT_V2), "OCR": "Texte.", "o:title": "T"}
    ours = panel_fingerprint(CONTRACT_V2, JUDGE.model, "rev", "text")(article)
    assert ours == three_way_cache_fingerprint(article, **fingerprint_options(JUDGE.model))
    assert ours != three_way_cache_fingerprint(article, **fingerprint_options("claude-opus-5"))


def test_the_rows_selected_by_the_frame_do_not_move_the_fingerprint():
    """Bookkeeping keys stay out of the digest, as `valence_flip` always has."""
    (row,) = frame_rows([record(1, PUBLISHED_FLIP)])
    article = {**project_to_panel(row, PANEL, CONTRACT_V2), "OCR": "Texte."}
    bare = {key: article[key] for key in ("o:id", "o:title", "OCR", "analyses", "spread")}
    hasher = panel_fingerprint(CONTRACT_V2, JUDGE.model, "rev", "text")
    assert hasher(article) == hasher(bare)


# ---------------------------------------------------------------------------
# The Gemini request
# ---------------------------------------------------------------------------


def valid_json() -> str:
    labels = arbiter_prompt.BLIND_LABELS
    return arbiter_schema.ArbiterResponseV2.model_validate(
        {
            "polarity": {
                "arbiter_score": "Négatif",
                "justification": "j",
                "preferred": labels[-1],
                "verdict_explanation": "v",
            },
            "subjectivity": {
                "arbiter_score": "Plutôt subjectif",
                "justification": "j",
                "preferred": "multiple",
                "verdict_explanation": "v",
            },
            "centrality": {
                "arbiter_score": "Central",
                "justification": "j",
                "preferred": "none",
                "verdict_explanation": "v",
            },
            "overall_winner": labels[0],
            "overall_explanation": "o",
            "confidence_level": "medium",
        }
    ).model_dump_json()


def usage(**overrides):
    values = {
        "total_input_tokens": 7000,
        "total_cached_tokens": 0,
        "total_output_tokens": 900,
        "total_thought_tokens": 700,
        "total_tokens": 8600,
    }
    return SimpleNamespace(**{**values, **overrides})


def interaction(status="completed", text=None, **usage_overrides):
    return SimpleNamespace(
        status=status, output_text=text, usage=usage(**usage_overrides), errors=None
    )


class FakeClient:
    """Records every request; replays one canned interaction (or raises it)."""

    def __init__(self, response):
        self.calls: list[dict] = []
        self.response = response
        self.interactions = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def judged_article() -> dict:
    (row,) = frame_rows([record(7, HAIKU_ONLY)])
    return {**project_to_panel(row, PANEL, CONTRACT_V2), "OCR": "Texte intégral."}


def evaluate(client, **kwargs):
    return second.evaluate_with_gemini(
        client,
        judged_article(),
        PERMUTATION,
        judge=JUDGE,
        effort="medium",
        rates=JUDGE.rates_on(date(2026, 12, 22)),
        **kwargs,
    )


def test_the_request_is_structured_unsampled_and_not_stored():
    client = FakeClient(interaction(text=valid_json()))
    evaluate(client)
    (sent,) = client.calls
    assert sent["model"] == "gemini-4-carbon"
    assert sent["system_instruction"] == arbiter_prompt.SYSTEM_INSTRUCTION
    assert sent["generation_config"] == {
        "thinking_level": "medium",
        "max_output_tokens": second.JUDGE_MAX_OUTPUT_TOKENS,
    }
    assert sent["response_format"]["schema"] == second.RESPONSE_SCHEMA
    assert sent["response_format"]["mime_type"] == "application/json"
    # The private mirror's text must not be retained by the provider.
    assert sent["store"] is False
    assert not {"temperature", "top_p", "top_k"} & (set(sent) | set(sent["generation_config"]))


def test_the_schema_sent_is_flat_and_offers_exactly_the_blind_labels():
    encoded = json.dumps(second.RESPONSE_SCHEMA)
    assert "$ref" not in encoded and "$defs" not in encoded
    preferred = second.RESPONSE_SCHEMA["properties"]["polarity"]["properties"]["preferred"]
    assert preferred["enum"] == [*arbiter_prompt.BLIND_LABELS, "multiple", "none"]


def test_a_valid_response_is_stored_with_subjectivity_as_the_shared_rank():
    result = evaluate(FakeClient(interaction(text=valid_json())))
    assert result.outcome == second.OUTCOME_OK
    assert result.analysis.subjectivity.score == "4"
    assert result.analysis.polarity.score == "Négatif"


def test_a_truncated_interaction_is_a_failure_and_still_billed():
    spent = ArbiterUsage(PROVIDER_GOOGLE)
    result = evaluate(FakeClient(interaction(status="incomplete")), usage=spent)
    assert result.outcome == second.OUTCOME_TRUNCATED
    assert spent.calls == 1 and spent.usd > 0


@pytest.mark.parametrize(
    ("response", "outcome"),
    [
        (interaction(status="failed"), "error"),
        (RuntimeError("network"), "error"),
        (interaction(text="{not json"), "invalid"),
        (interaction(text=""), "invalid"),
        (interaction(status="requires_continuation", text='{"polarity"'), "truncated"),
    ],
    ids=["failed", "raised", "invalid-json", "no-text", "cut-off"],
)
def test_a_bad_response_is_classified_and_never_retried(response, outcome):
    client = FakeClient(response)
    assert evaluate(client).outcome == outcome
    assert len(client.calls) == 1


def blocked(**fields):
    return SimpleNamespace(**{**vars(interaction(text="")), **fields})


@pytest.mark.parametrize(
    "response",
    [
        blocked(errors=[SimpleNamespace(code="content_blocked", message="Blocked: SAFETY")]),
        blocked(steps=[SimpleNamespace(error=SimpleNamespace(code=7, message="RECITATION"))]),
        SimpleNamespace(
            status="failed",
            output_text=None,
            usage=None,
            errors=[SimpleNamespace(code="content_blocked", message="Blocked: SAFETY")],
        ),
    ],
    ids=["interaction-error", "step-error", "failed-status-safety-block"],
)
def test_an_empty_answer_is_a_refusal_only_with_a_block_reason(response):
    assert evaluate(FakeClient(response)).outcome == second.OUTCOME_REFUSED
    unexplained = blocked(errors=[SimpleNamespace(code="internal", message="try again")])
    assert evaluate(FakeClient(unexplained)).outcome == second.OUTCOME_INVALID


@pytest.mark.parametrize(
    ("response", "unmetered"),
    [
        (SimpleNamespace(status="completed", output_text=valid_json(), usage=None), 1),
        (SimpleNamespace(status="incomplete", output_text=None, usage=None), 1),
        (SimpleNamespace(status="completed", output_text="", usage=SimpleNamespace()), 1),
        (SimpleNamespace(status="failed", output_text=None, usage=None), 0),
        (SimpleNamespace(status="failed", output_text=None, usage=SimpleNamespace()), 0),
        (RuntimeError("network"), 0),
    ],
    ids=["verdict", "truncated", "zero-counts", "failed", "failed-zero-usage", "raised"],
)
def test_a_billed_answer_without_usage_is_counted_as_unmetered(response, unmetered):
    spent = ArbiterUsage(PROVIDER_GOOGLE)
    evaluate(FakeClient(response), usage=spent)
    assert (spent.calls, spent.unmetered_calls) == (0, unmetered)


# -- the real SDK over a mock transport ---------------------------------------


def sdk_reply(status: str, text: str | None, **extra) -> dict:
    content = [{"type": "text", "text": text}] if text else []
    return {
        "id": "interaction-1",
        "object": "interaction",
        "model": "gemini-4-carbon",
        "status": status,
        "steps": [{"type": "model_output", "content": content}],
        "usage": {
            "total_input_tokens": 7000,
            "total_output_tokens": 900,
            "total_thought_tokens": 700,
            "total_tokens": 8600,
        },
        **extra,
    }


def sdk_client(replies: list[dict], sent: list[dict]):
    """google-genai itself, answering from ``replies`` without a socket."""
    import httpx2
    from google import genai
    from google.genai import types

    answers = iter(replies)

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json=next(answers))

    transport = httpx2.Client(transport=httpx2.MockTransport(handler))
    return genai.Client(api_key="k", http_options=types.HttpOptions(httpx_client=transport))


@pytest.mark.filterwarnings("ignore")  # the SDK warns once about the cut-off answer
def test_the_real_sdk_sends_one_request_for_a_cut_off_answer():
    """By default the SDK would resume it: more paid requests behind one call."""
    sent: list[dict] = []
    replies = [
        sdk_reply("requires_continuation", '{"polarity"', continuation_token="t1"),
        sdk_reply("completed", valid_json()),
    ]
    spent = ArbiterUsage(PROVIDER_GOOGLE)
    result = evaluate(sdk_client(replies, sent), usage=spent)
    assert result.outcome == second.OUTCOME_TRUNCATED
    assert len(sent) == 1
    assert (spent.calls, spent.input_tokens, spent.generated_tokens) == (1, 7000, 1600)


def test_the_real_sdk_returns_a_verdict_and_keeps_the_client_flag_off_the_wire():
    sent: list[dict] = []
    spent = ArbiterUsage(PROVIDER_GOOGLE)
    client = sdk_client([sdk_reply("completed", valid_json())], sent)
    assert evaluate(client, usage=spent).outcome == second.OUTCOME_OK
    (body,) = sent
    assert body["store"] is False
    assert "automatic_continuation" not in json.dumps(body)
    assert spent.calls == 1


def test_the_real_sdk_reports_an_empty_completed_answer_as_invalid():
    client = sdk_client([sdk_reply("completed", None)], [])
    assert evaluate(client).outcome == second.OUTCOME_INVALID


def test_an_interrupted_continuation_still_records_what_it_cost():
    from google.genai.errors import ContinuationInterruptedError

    error = ContinuationInterruptedError.__new__(ContinuationInterruptedError)
    error.partial_interaction = interaction(status="requires_continuation")
    spent = ArbiterUsage(PROVIDER_GOOGLE)
    assert evaluate(FakeClient(error), usage=spent).outcome == second.OUTCOME_ERROR
    assert spent.calls == 1 and spent.usd > 0


def test_an_article_without_text_is_never_sent():
    client = FakeClient(interaction(text=valid_json()))
    result = second.evaluate_with_gemini(
        client,
        {**judged_article(), "OCR": ""},
        PERMUTATION,
        judge=JUDGE,
        effort="medium",
    )
    assert result.outcome == second.OUTCOME_NO_TEXT
    assert client.calls == []


# ---------------------------------------------------------------------------
# Prices, estimate and usage
# ---------------------------------------------------------------------------


def test_the_rates_follow_the_announced_schedule():
    assert JUDGE.rates_on(date(2027, 1, 11)) == Rates(4.00, 20.00, 0.20)
    assert JUDGE.rates_on(date(2027, 1, 12)) == Rates(5.00, 20.00, 0.20)
    assert JUDGE.rates_on(date(2026, 12, 22), TIER_FLEX).output == 10.00
    assert JUDGE.next_rate_change(date(2026, 12, 22))[0] == date(2027, 1, 12)
    assert JUDGE.next_rate_change(date(2027, 1, 12)) is None
    with pytest.raises(ValueError, match="no 'priority' tier"):
        JUDGE.rates_on(date(2026, 12, 22), "priority")
    with pytest.raises(ValueError, match="No Gemini Carbon standard rates"):
        JUDGE.rates_on(date(2026, 11, 30))


def test_a_retired_model_id_is_not_selectable():
    """Google serves Carbon under Argon's old id, which would mislabel the verdicts."""
    assert "gemini-4-argon" not in JUDGES
    with pytest.raises(SystemExit):
        second.main(["--judge", "gemini-4-argon", "--dry-run"])


def test_only_judges_with_an_adapter_can_spend():
    assert set(second.EVALUATORS) == set(PAID_PROVIDERS) == set(second.CLIENT_FACTORIES)
    assert JUDGES["gemini-4-carbon"].provider in PAID_PROVIDERS
    assert JUDGES["gpt-6-astra"].provider not in PAID_PROVIDERS


def test_the_estimate_counts_every_call_and_brackets_the_output():
    rates = Rates(input=2.0, output=10.0, cached_input=0.1)
    estimate = estimate_judge_cost([2420, 2420], prefix_chars=2420, rates=rates, effort="medium")
    assert estimate["calls"] == 2
    assert estimate["input_tokens"] == 4000
    assert estimate["output_tokens"] == 2 * 1613
    assert estimate["usd_if_output_doubles"] > estimate["usd"] > 0
    empty = estimate_judge_cost([], prefix_chars=2420, rates=rates, effort="medium")
    assert empty["calls"] == 0 and empty["usd"] == 0


def test_usage_bills_thinking_once_whether_or_not_it_is_reported_apart():
    rates = Rates(input=1.0, output=1.0, cached_input=0.0)
    with_total, without_total = ArbiterUsage(PROVIDER_GOOGLE), ArbiterUsage(PROVIDER_GOOGLE)
    with_total.add_gemini(usage(), rates)
    without_total.add_gemini(usage(total_tokens=None), rates)
    assert with_total.generated_tokens == without_total.generated_tokens == 1600
    cached = ArbiterUsage(PROVIDER_GOOGLE)
    cached.add_gemini(usage(total_cached_tokens=5000), Rates(1.0, 0.0, 0.0))
    assert cached.usd == pytest.approx(2000 / 1_000_000)


def test_usage_resumes_from_the_recorded_metadata():
    spent = ArbiterUsage(PROVIDER_GOOGLE)
    spent.add_gemini(usage(), JUDGE.rates_on(date(2026, 12, 22)))
    resumed = ArbiterUsage.from_metadata(spent.as_metadata(), PROVIDER_GOOGLE)
    assert resumed.calls == 1
    assert resumed.usd == pytest.approx(round(spent.usd, 2))
    assert resumed.as_metadata() == spent.as_metadata()
    assert ArbiterUsage.from_metadata(None, PROVIDER_GOOGLE).calls == 0
    assert ArbiterUsage(PROVIDER_GOOGLE).as_metadata() == {}


def test_every_registered_judge_can_resume_its_recorded_usage():
    """`from_metadata` keyed only Anthropic and Google, so an OpenAI judge raised KeyError."""
    for judge in JUDGES.values():
        assert ArbiterUsage.from_metadata({}, judge.provider).calls == 0


def test_openai_usage_resumes_under_the_counters_it_is_published_with():
    stored = {
        "calls": 2,
        "input_tokens": 9000,  # Responses API usage.input_tokens
        "cached_input_tokens": 4000,  # input_tokens_details.cached_tokens
        "output_tokens": 1500,  # usage.output_tokens, reasoning included
        "thought_tokens": 900,  # output_tokens_details.reasoning_tokens
        "generated_tokens": 1500,
        "usd": 0.04,
    }
    resumed = ArbiterUsage.from_metadata(stored, PROVIDER_OPENAI)
    assert (resumed.calls, resumed.input_tokens, resumed.cached_input_tokens) == (2, 9000, 4000)
    assert (resumed.output_tokens, resumed.thought_tokens, resumed.generated_tokens) == (
        1500,
        900,
        1500,
    )
    assert resumed.usd == pytest.approx(0.04)
    assert {key: resumed.as_metadata()[key] for key in stored} == stored


# ---------------------------------------------------------------------------
# Judge comparison
# ---------------------------------------------------------------------------


def test_judge_agreement_counts_exact_within_one_and_sign():
    first = {"1": "Positif", "2": "Négatif", "3": "Neutre", "4": "Non applicable"}
    second_judge = {
        "1": "Positif",
        "2": "Très négatif",
        "3": "Positif",
        "4": "Non applicable",
        "9": "Neutre",
    }
    agreement = judge_agreement(first, second_judge, CONTRACT_V2)
    assert agreement["articles"] == 4
    assert agreement["exact"] == 2
    assert agreement["comparable"] == 3
    assert agreement["within_one"] == 3
    assert agreement["same_sign"] == 2


def test_format_estimate_shows_the_point_and_its_interval():
    assert format_estimate(0.5, [0.25, 0.75], percent=True) == "50.0% [25.0%, 75.0%]"
    assert format_estimate(0.4123, [0.1, 0.7]) == "0.412 [0.100, 0.700]"
    assert format_estimate(-0.05, [-0.2, 0.1], signed=True) == "-0.050 [-0.200, +0.100]"
    assert format_estimate(0.3, None) == "0.300 [interval n/a]"
    assert format_estimate(None, None) == "n/a"


def test_polarity_verdicts_read_the_published_shape():
    rows = [{"article_id": 5, "arbiter": {"polarity": {"score": "Neutre"}}}, {"article_id": 6}]
    assert polarity_verdicts(rows) == {"5": "Neutre"}


def test_own_developer_affinity_differences_away_general_agreement():
    """Google's judge matches Gemma more than Opus does; both match controls alike."""
    ids = [str(index) for index in range(10)]
    verdict = dict.fromkeys(ids, "Positif")
    ratings = {model_id: dict.fromkeys(ids, "Positif") for model_id in FRAME}
    # Gemma reads half the articles as negative, and only the Google judge agrees.
    for article_id in ids[:5]:
        ratings["gemma"][article_id] = "Négatif"
    google = {**verdict, **dict.fromkeys(ids[:5], "Négatif")}
    # Haiku likewise splits, and only Opus agrees — the symmetric affinity.
    for article_id in ids[5:]:
        ratings["haiku"][article_id] = "Négatif"
    opus = {**verdict, **dict.fromkeys(ids[5:], "Négatif")}
    result = own_developer_affinity(
        {"claude-opus-5": ("anthropic", opus), "gemini-4-carbon": ("google", google)},
        ratings,
        CONTRACT_V2,
    )
    assert result["articles"] == 10
    assert result["controls"] == ["luna", "mistral-small", "deepseek", "qwen"]
    google_affinity = result["affinity"]["gemini-4-carbon"]
    assert google_affinity["own_models"] == ["gemma"]
    # Own gap +1.0 (Gemma matched on 10 of 10 against 0 of 10); both judges
    # match the controls on five articles each, so the control gap cancels.
    assert google_affinity["control_gap"] == pytest.approx(0.0)
    assert google_affinity["difference_in_differences"] == pytest.approx(1.0)
    assert result["affinity"]["claude-opus-5"]["difference_in_differences"] == pytest.approx(1.0)


def test_affinity_needs_two_judges_from_two_developers():
    with pytest.raises(ValueError, match="exactly two"):
        own_developer_affinity({"a": ("google", {})}, {}, CONTRACT_V2)
    with pytest.raises(ValueError, match="one developer"):
        own_developer_affinity({"a": ("google", {}), "b": ("google", {})}, {}, CONTRACT_V2)


# ---------------------------------------------------------------------------
# main(): dry run, refusals and the published envelope
# ---------------------------------------------------------------------------


STUB_RECORDS = [
    record(1, HAIKU_ONLY),
    record(2, PUBLISHED_FLIP),
    record(3, GEMMA_ONLY),
    record(4, {}),  # not framed
]


@pytest.fixture
def stub_pipeline(monkeypatch, tmp_path):
    monkeypatch.setattr(
        second,
        "load_dataset_records",
        lambda revision=None: (list(STUB_RECORDS), revision or "rev-scores"),
    )
    monkeypatch.setattr(
        second,
        "load_article_texts",
        lambda revision=None: (
            {"1": "Texte un.", "2": "Texte deux.", "3": "Texte trois."},
            revision or "rev-text",
        ),
    )
    monkeypatch.setattr(second, "get_webapp_data_dir", lambda: str(tmp_path))
    monkeypatch.setattr(second, "get_staging_dir", lambda: str(tmp_path / ".staging"))

    def refuse_client(api_key):
        raise AssertionError("no client may be constructed without an explicit paid run")

    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", refuse_client)
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    return tmp_path


def output_of(tmp_path: Path) -> dict:
    return json.loads(
        (tmp_path / second.output_filename(JUDGE)).read_text(encoding="utf-8"),
    )


def test_dry_run_reports_the_frame_and_prices_both_frames(stub_pipeline, caplog):
    with caplog.at_level("INFO"):
        assert second.main(["--dry-run"]) == 0
    assert not (stub_pipeline / second.output_filename(JUDGE)).exists()
    assert not (stub_pipeline / ".staging").exists()
    text = caplog.text
    assert "3 six-model valence flips; 2 also flip over the published arbiter's panel" in text
    assert "1 exist only because of haiku (1 as the sole negative reader, 0 as the sole" in text
    assert "sees no flip on 1 of the 3 selected articles" in text
    assert "(a) --frame recused: 1 call(s)" in text
    assert "(b) --frame full: 3 call(s)" in text
    assert "No API call was made" in text


def test_dry_run_frame_estimates_skip_remembered_failures_unless_retrying(
    stub_pipeline, monkeypatch, caplog
):
    client = FakeClient(
        SimpleNamespace(
            status="failed",
            output_text=None,
            usage=None,
            errors=[SimpleNamespace(code="content_blocked", message="Blocked: SAFETY")],
        )
    )
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "recused", "--yes"]) == 0

    caplog.clear()
    with caplog.at_level("INFO"):
        assert second.main(["--frame", "recused", "--dry-run"]) == 0
    assert "0 would be evaluated" in caplog.text
    assert "(a) --frame recused: 0 call(s)" in caplog.text
    assert "(b) --frame full: 2 call(s)" in caplog.text

    caplog.clear()
    with caplog.at_level("INFO"):
        assert second.main(["--frame", "recused", "--dry-run", "--retry-failed"]) == 0
    assert "1 would be evaluated" in caplog.text
    assert "(a) --frame recused: 1 call(s)" in caplog.text
    assert "(b) --frame full: 3 call(s)" in caplog.text


def test_dry_run_prices_a_judge_that_cannot_spend_yet(stub_pipeline, caplog):
    with caplog.at_level("INFO"):
        assert second.main(["--dry-run", "--judge", "gpt-6.1-sol"]) == 0
    assert "recuses luna" in caplog.text


def test_a_judge_without_an_adapter_is_refused_before_anything_loads(stub_pipeline, monkeypatch):
    def no_loading(*args, **kwargs):
        raise AssertionError("refused runs must not load the corpus")

    monkeypatch.setattr(second, "load_dataset_records", no_loading)
    assert second.main(["--judge", "gpt-6-astra", "--yes"]) == 2


@pytest.mark.parametrize(
    "argv", [["--effort", "max"], ["--service-tier", "priority"]], ids=["effort", "tier"]
)
def test_an_unsupported_setting_is_refused_before_spending(stub_pipeline, argv):
    assert second.main(["--dry-run", *argv]) == 2


def test_prune_cache_only_publishes_the_envelope_the_validator_expects(stub_pipeline):
    assert second.main(["--prune-cache-only"]) == 0
    payload = output_of(stub_pipeline)
    metadata = payload["metadata"]
    assert payload["evaluations"] == []
    assert metadata["arbiter_model"] == "gemini-4-carbon"
    assert metadata["arbiter_developer"] == "google"
    assert metadata["models"] == PANEL
    assert metadata["recused_models"] == ["gemma"]
    assert metadata["published_arbiter"]["recused_models"] == ["haiku"]
    assert metadata["mode"] == CONTRACT_V2.arbiter["mode"]
    assert metadata["prompt_version"] == CONTRACT_V2.arbiter["promptVersion"]
    assert metadata["selection"]["frame"] == "full"
    assert metadata["selection"]["frame_models"] == FRAME
    assert metadata["selection"]["recused_only_articles"] == 1
    assert sorted(metadata["blind_permutation"].values()) == sorted(PANEL)
    validate_second_judge_envelope(CONTRACT_V2, payload)
    assert "Texte un." not in json.dumps(payload, ensure_ascii=False)


def test_a_paid_run_saves_each_verdict_with_its_frame_bookkeeping(stub_pipeline, monkeypatch):
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "recused", "--yes"]) == 0

    assert len(client.calls) == 1
    payload = output_of(stub_pipeline)
    (row,) = payload["evaluations"]
    assert row["article_id"] == "1"
    assert row["flip_dissenters"] == {"haiku": FLIP_NEGATIVE, "luna": FLIP_POSITIVE}
    assert row["panel_valence_flip"] is True
    assert payload["metadata"]["usage"]["calls"] == 1
    validate_second_judge_envelope(CONTRACT_V2, payload)

    # The durable cache answers a rerun without another call.
    assert second.main(["--frame", "recused", "--yes"]) == 0
    assert len(client.calls) == 1


def test_systematic_truncation_trips_the_failure_breaker(stub_pipeline, monkeypatch, caplog):
    """The second judge shares the paid loop, so it gets the same protection."""
    client = FakeClient(interaction(status="incomplete"))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    with caplog.at_level("ERROR"):
        code = second.main(["--frame", "full", "--yes", "--max-consecutive-failures", "2"])
    assert code == 1
    # Three articles framed; the breaker stopped the run after two billed truncations.
    assert len(client.calls) == 2
    assert "--max-consecutive-failures 2" in caplog.text
    assert output_of(stub_pipeline)["metadata"]["usage"]["calls"] == 2


def test_systematically_empty_answers_trip_the_failure_breaker(stub_pipeline, monkeypatch):
    """They used to count as refusals: every article billed, and an exit of 0."""
    client = FakeClient(interaction(text=""))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "full", "--yes", "--max-consecutive-failures", "2"]) == 1
    assert len(client.calls) == 2


def test_a_rerun_after_failures_alone_resumes_their_revisions(stub_pipeline, monkeypatch, caplog):
    """The second judge plans revisions through the shared helper (#248): a
    durable cache holding only billed truncations keeps its revisions after
    upstream moves, so nothing is billed again without --retry-failed."""
    client = FakeClient(interaction(status="incomplete"))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "recused", "--yes"]) == 1
    assert len(client.calls) == 1
    assert output_of(stub_pipeline)["evaluations"] == []

    # Upstream HEAD moves on both repositories.
    monkeypatch.setattr(
        second,
        "load_dataset_records",
        lambda revision=None: (list(STUB_RECORDS), revision or "rev-scores-moved"),
    )
    monkeypatch.setattr(
        second,
        "load_article_texts",
        lambda revision=None: (
            {"1": "Texte un.", "2": "Texte deux.", "3": "Texte trois."},
            revision or "rev-text-moved",
        ),
    )
    with caplog.at_level("INFO"):
        assert second.main(["--frame", "recused", "--yes"]) == 0
    assert len(client.calls) == 1
    assert f"rev-scores — recorded in {second.CACHE_FILENAME}" in caplog.text

    assert second.main(["--frame", "recused", "--yes", "--retry-failed"]) == 1
    assert len(client.calls) == 2


@pytest.mark.parametrize(("limit", "hidden"), [(2, 0), (3, 1)])
def test_the_hidden_flip_count_describes_the_selection_not_the_frame(stub_pipeline, limit, hidden):
    """Gemma's row ranks last on the judge's polarity spread, so --limit 2 drops it."""
    assert second.main(["--prune-cache-only", "--limit", str(limit)]) == 0
    selection = output_of(stub_pipeline)["metadata"]["selection"]
    assert selection["framed_articles"] == 3
    assert selection["selected_articles"] == limit
    assert selection["panel_flip_hidden"] == hidden
    assert second.panel_flip_hidden([{"panel_valence_flip": False}]) == 1


def test_the_dry_run_warns_of_a_prompt_transition(stub_pipeline, monkeypatch, caplog):
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "recused", "--yes"]) == 0
    path = stub_pipeline / second.output_filename(JUDGE)
    published = json.loads(path.read_text(encoding="utf-8"))
    published["metadata"]["prompt_version"] = "v2.2.0"
    path.write_text(json.dumps(published), encoding="utf-8")
    with caplog.at_level("WARNING"):
        assert second.main(["--frame", "full", "--dry-run"]) == 0
    assert "1 published verdicts were judged under prompt v2.2.0" in caplog.text
    assert "needs 2 call(s)" in caplog.text
    assert len(client.calls) == 1


def test_the_dry_run_warns_that_publishing_would_shrink(stub_pipeline, monkeypatch, caplog):
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "full", "--yes"]) == 0
    with caplog.at_level("WARNING"):
        assert second.main(["--frame", "recused", "--dry-run"]) == 0
    assert "it holds 3 evaluations and this run has 1, so 2 would be lost" in caplog.text
    assert len(client.calls) == 3


def test_a_rerun_with_another_effort_is_refused_rather_than_relabelled(stub_pipeline, monkeypatch):
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "recused", "--yes"]) == 0
    assert second.main(["--frame", "recused", "--effort", "high", "--yes"]) == 2


def test_the_comparison_runs_against_the_published_arbiter(stub_pipeline, monkeypatch, caplog):
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    published = {
        "metadata": {},
        "evaluations": [
            {"article_id": "2", "arbiter": {"polarity": {"score": "Négatif"}}},
            {"article_id": "3", "arbiter": {"polarity": {"score": "Positif"}}},
        ],
    }
    (stub_pipeline / second.ARBITER_V2_FILENAME).write_text(json.dumps(published), encoding="utf-8")
    with caplog.at_level("INFO"):
        assert second.main(["--yes"]) == 0
    text = caplog.text
    assert "Judge agreement on 2 shared articles (95% article-bootstrap intervals" in text
    assert "exact 1 of 2: 50.0% [" in text
    # The κ statistics and their intervals were computed and then discarded.
    assert "Cohen's kappa " in text and "quadratic-weighted kappa " in text
    assert "over the 2 comparable" in text
    assert "own-developer affinity" in text


# ---------------------------------------------------------------------------
# The validator
# ---------------------------------------------------------------------------


def published_verdict(article_id: str) -> dict:
    response = arbiter_schema.ArbiterResponseV2.model_validate_json(valid_json())
    return asdict(arbiter_schema.convert_response(response, article_id))


def envelope(**metadata_overrides) -> dict:
    metadata = {
        "arbiter_developer": "google",
        "recused_models": ["gemma"],
        "models": PANEL,
        "blind_permutation": PERMUTATION,
        "contract_schema_version": CONTRACT_V2.schema_version,
        "analysis_version": "v2",
        "mode": CONTRACT_V2.arbiter["mode"],
        "cache_schema_version": CONTRACT_V2.arbiter["cacheSchemaVersion"],
        "prompt_version": CONTRACT_V2.arbiter["promptVersion"],
        "successful_evaluations": 1,
    }
    return {
        "metadata": {**metadata, **metadata_overrides},
        "evaluations": [
            {
                "article_id": "2",
                "cache_fingerprint": "f" * 64,
                "arbiter": published_verdict("2"),
            }
        ],
    }


def test_the_validator_accepts_a_well_formed_second_judge():
    validate_second_judge_envelope(CONTRACT_V2, envelope())


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"arbiter_developer": "gogle"}, "unregistered developer"),
        ({"recused_models": []}, "own developer's recusal"),
        (
            {
                "models": ["luna", "mistral-small", "deepseek", "gemma", "haiku"],
                "blind_permutation": dict(
                    zip(
                        arbiter_prompt.BLIND_LABELS,
                        ["luna", "mistral-small", "deepseek", "gemma", "haiku"],
                        strict=True,
                    )
                ),
            },
            "arbiter panel",
        ),
    ],
    ids=["typo", "no-recusal", "reads-its-own-model"],
)
def test_the_validator_rejects_a_judge_that_could_have_read_its_own_model(overrides, message):
    with pytest.raises(ContractError, match=message):
        validate_second_judge_envelope(CONTRACT_V2, envelope(**overrides))


def test_the_validator_holds_a_second_judge_to_the_published_verdict_shape():
    payload = envelope()
    payload["evaluations"][0]["arbiter"]["polarity"]["score"] = "Positive"
    with pytest.raises(ContractError, match="off the contract's scale"):
        validate_second_judge_envelope(CONTRACT_V2, payload)


def stub_sentiments() -> tuple[dict, set[str]]:
    """The score maps the published files would hold for ``STUB_RECORDS``."""
    from iwac_preprocess import build_model_sentiment

    sentiments = {
        model_id: {
            str(row["o:id"]): build_model_sentiment(row, model_id, CONTRACT_V2)
            for row in STUB_RECORDS
        }
        for model_id in FRAME
    }
    return sentiments, {str(row["o:id"]) for row in STUB_RECORDS}


def judged_file(stub_pipeline, monkeypatch, frame: str = "full") -> dict:
    """What a paid run over the stub corpus publishes, through the real script."""
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", frame, "--yes"]) == 0
    return output_of(stub_pipeline)


def rewrite(directory: Path, payload: dict) -> None:
    (directory / second.output_filename(JUDGE)).write_text(json.dumps(payload), encoding="utf-8")


@pytest.mark.parametrize("frame", ["full", "recused"])
def test_the_validator_accepts_what_the_script_publishes(stub_pipeline, monkeypatch, frame):
    """Rows, spreads and selection, recomputed from the scores, agree with the run."""
    payload = judged_file(stub_pipeline, monkeypatch, frame)
    assert payload["evaluations"]
    sentiments, base_ids = stub_sentiments()
    validate_second_judges(CONTRACT_V2, base_ids, sentiments, stub_pipeline)


def test_the_validator_recomputes_the_frame_over_the_whole_generation(stub_pipeline, monkeypatch):
    """Article 1's flip exists only because of Haiku, so only a six-model frame admits it."""
    payload = judged_file(stub_pipeline, monkeypatch)
    sentiments, base_ids = stub_sentiments()
    assert "1" in {row["article_id"] for row in payload["evaluations"]}
    row = payload["evaluations"][0]
    verdict = {**row["arbiter"], "article_id": "4"}
    payload["evaluations"].append(
        {**row, "article_id": "4", "arbiter": verdict, "cache_fingerprint": "4" * 64}
    )
    payload["metadata"]["successful_evaluations"] += 1
    rewrite(stub_pipeline, payload)
    with pytest.raises(ContractError, match="stale/non-eligible"):
        validate_second_judges(CONTRACT_V2, base_ids, sentiments, stub_pipeline)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        # The Opus panel's spread, not the judge's: what validate_arbiter_rows checks.
        ("spread", None),
        ("frame_spread", None),
        ("panel_valence_flip", None),
        ("flip_dissenters", {"luna": "positive"}),
    ],
)
def test_the_validator_rejects_a_row_context_the_scores_do_not_give(
    stub_pipeline, monkeypatch, field, value
):
    payload = judged_file(stub_pipeline, monkeypatch)
    sentiments, base_ids = stub_sentiments()
    row = payload["evaluations"][0]
    if field == "spread":
        published_panel = list(CONTRACT_V2.arbiter_model_ids)
        value = calculate_three_way_spread(
            [sentiments[m][row["article_id"]] for m in published_panel], CONTRACT_V2
        )
        assert value != row["spread"]
    elif field == "panel_valence_flip":
        value = not row["panel_valence_flip"]
    elif field == "frame_spread":
        value = row["spread"] if row["spread"] != row["frame_spread"] else None
    row[field] = value
    rewrite(stub_pipeline, payload)
    with pytest.raises(ContractError, match="row context"):
        validate_second_judges(CONTRACT_V2, base_ids, sentiments, stub_pipeline)


def test_the_validator_rejects_a_row_without_its_context(stub_pipeline, monkeypatch):
    payload = judged_file(stub_pipeline, monkeypatch)
    sentiments, base_ids = stub_sentiments()
    del payload["evaluations"][0]["flip_dissenters"]
    rewrite(stub_pipeline, payload)
    with pytest.raises(ContractError, match="row context"):
        validate_second_judges(CONTRACT_V2, base_ids, sentiments, stub_pipeline)


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (None, "records no selection"),
        ({"arbiter_rule": "majority"}, "unknown rule"),
        ({"frame": "partial"}, "unknown frame"),
        ({"frame_models": PANEL}, "whole generation"),
        ({"frame_articles": 2}, "frame_articles"),
        ({"frame_in_published_arbiter": 3}, "frame_in_published_arbiter"),
        ({"recused_only_articles": 0}, "recused_only_articles"),
        ({"recused_only_sole_negative": 9}, "recused_only_sole_negative"),
        ({"recused_only_sole_positive": 9}, "recused_only_sole_positive"),
        ({"panel_flip_hidden": 9}, "panel_flip_hidden"),
        ({"framed_articles": 1}, "framed_articles"),
        ({"selected_articles": 4}, "selected articles"),
        ({"threshold": 1}, "looser than the contract"),
    ],
    ids=[
        "missing",
        "rule",
        "frame",
        "frame-models",
        "frame-size",
        "in-published",
        "recused-only",
        "sole-negative",
        "sole-positive",
        "hidden",
        "framed",
        "selected",
        "threshold",
    ],
)
def test_the_validator_rejects_a_selection_the_scores_do_not_give(
    stub_pipeline, monkeypatch, overrides, message
):
    payload = judged_file(stub_pipeline, monkeypatch)
    sentiments, base_ids = stub_sentiments()
    if overrides is None:
        del payload["metadata"]["selection"]
    else:
        payload["metadata"]["selection"].update(overrides)
    rewrite(stub_pipeline, payload)
    with pytest.raises(ContractError, match=message):
        validate_second_judges(CONTRACT_V2, base_ids, sentiments, stub_pipeline)


def test_a_recused_frame_may_not_publish_a_flip_the_published_panel_sees(
    stub_pipeline, monkeypatch
):
    """Relabelling a full run as `recused` leaves rows the recused frame never selects."""
    payload = judged_file(stub_pipeline, monkeypatch, "full")
    sentiments, base_ids = stub_sentiments()
    selection = payload["metadata"]["selection"]
    selection.update(frame="recused", framed_articles=selection["recused_only_articles"])
    selection.pop("selected_articles")
    rewrite(stub_pipeline, payload)
    with pytest.raises(ContractError, match="'recused' frame"):
        validate_second_judges(CONTRACT_V2, base_ids, sentiments, stub_pipeline)


# --- The frame a run resumes -----------------------------------------------


def frame_args(*flags: str):
    return second.parse_args(["--yes", *flags])


def recorded_file(path, frame):
    path.write_text(
        json.dumps(
            {
                "metadata": {"selection": {"frame": frame}},
                "evaluations": [{"article_id": "1", "cache_fingerprint": "f"}],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_the_frame_is_resumed_from_the_published_file(tmp_path):
    published = recorded_file(tmp_path / "published.json", "recused")
    cache = tmp_path / "cache.json"
    assert second.plan_frame(frame_args(), published, cache) == "recused"
    assert second.plan_frame(frame_args("--frame", "recused"), published, cache) == "recused"


def test_without_a_file_to_resume_the_frame_is_the_flag_or_the_default(tmp_path):
    missing = (tmp_path / "published.json", tmp_path / "cache.json")
    assert second.plan_frame(frame_args(), *missing) == second.DEFAULT_FRAME
    assert second.plan_frame(frame_args("--frame", "recused"), *missing) == "recused"


def test_another_frame_is_refused_unless_it_is_asked_for(tmp_path):
    published = recorded_file(tmp_path / "published.json", "recused")
    cache = tmp_path / "cache.json"
    with pytest.raises(second.ArbiterRunError, match="--allow-selection-change"):
        second.plan_frame(frame_args("--frame", "full"), published, cache)
    for extra in ("--dry-run", "--allow-selection-change"):
        assert second.plan_frame(frame_args("--frame", "full", extra), published, cache) == "full"
