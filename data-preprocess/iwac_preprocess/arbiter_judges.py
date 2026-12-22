"""Judge registry, prices, cost estimates and usage accounting for the panel arbiter.

The published panel arbiter is Claude Opus 5 (contract `arbiter.arbiterModel`).
A second judge must come from another developer so it can read Claude Haiku
5.5's analyses, and it recuses its own developer's member in turn
(`SentimentContract.recused_for`). This module holds what differs between
judges — model id, developer, provider and published prices — and the cost
estimates. Nothing here decides *what* a judge is shown.

What a run actually spent is `arbiter_usage`; the comparison of a second judge
with the published one is `published_comparison`. Both are re-exported here,
where they used to live.

Prices are notes, not quotes: they were read from the providers' pricing pages
on the date in `PRICES_CHECKED`, and `--dry-run` prints the rate it used.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .arbiter_prompt import BLIND_LABELS, create_arbiter_prompt, system_instruction
from .arbiter_usage import (
    CACHE_READ_MULTIPLIER,
    CACHE_WRITE_MULTIPLIER,
    OPUS_5_RATES,
    PROVIDER_ANTHROPIC,
    PROVIDER_GOOGLE,
    PROVIDER_OPENAI,
    USD_PER_MTOK_INPUT,
    USD_PER_MTOK_OUTPUT,
    ArbiterUsage,
    Rates,
)
from .contract import CONTRACT_V2, SentimentContract
from .published_comparison import compare_with_published, format_estimate, model_polarities

PRICES_CHECKED = date(2026, 12, 22)

# Measured on the published arbiter's tokenizer (1,463 tokens for the 3,540
# characters of the v2.2.0 French system instruction). Other tokenizers are
# likely to need fewer tokens for the same French prose, so applying it to
# another judge overstates the input side: conservative, never optimistic.
ESTIMATE_CHARS_PER_TOKEN = 2.42

# Output tokens per call, thinking included. `medium` is Claude Opus 5's
# measured figure on the published run (453,184 over 281 calls); nothing has
# been measured for any other rung or judge, so these are a reference, not a
# prediction — a pilot (`--limit 20`) records the real figure in
# `metadata.usage`. `usd_if_output_doubles` brackets the risk.
ESTIMATE_OUTPUT_TOKENS = {"low": 1100, "medium": 1613, "high": 2400, "xhigh": 3500, "max": 4800}

# Providers with a paid-call implementation for a second judge. Any other
# registered judge is priced by `--dry-run` and refused before a paid run loads
# anything.
PAID_PROVIDERS = frozenset({PROVIDER_GOOGLE})

TIER_STANDARD = "standard"
TIER_FLEX = "flex"


@dataclass(frozen=True)
class JudgeSpec:
    """One candidate judge. ``developer`` is a contract developer id."""

    id: str
    model: str
    display_name: str
    developer: str
    provider: str
    effort_levels: tuple[str, ...]
    default_effort: str
    # Service tier -> [(first day in force, rates)], oldest first.
    rates: Mapping[str, tuple[tuple[date, Rates], ...]] = field(default_factory=dict)
    pricing_source: str = ""

    def rates_on(self, day: date, tier: str = TIER_STANDARD) -> Rates:
        """The rates in force on ``day``; refuses a day before the first listed."""
        try:
            schedule = self.rates[tier]
        except KeyError:
            raise ValueError(
                f"{self.display_name} has no {tier!r} tier; expected one of {', '.join(self.rates)}"
            ) from None
        in_force = [rates for start, rates in schedule if start <= day]
        if not in_force:
            raise ValueError(f"No {self.display_name} {tier} rates are recorded for {day}")
        return in_force[-1]

    def next_rate_change(self, day: date, tier: str = TIER_STANDARD) -> tuple[date, Rates] | None:
        """The next scheduled change after ``day``, if the provider announced one."""
        later = [(start, rates) for start, rates in self.rates.get(tier, ()) if start > day]
        return later[0] if later else None


# Replaces Gemini 4 Argon, deprecated upstream. Google routes requests for the
# old id to this model since 15 December 2026, so keeping it registered would
# publish Carbon's verdicts under Argon's name.
GEMINI_4_CARBON = JudgeSpec(
    id="gemini-4-carbon",
    model="gemini-4-carbon",
    display_name="Gemini Carbon",
    developer="google",
    provider=PROVIDER_GOOGLE,
    # `thinking_level`; Google's default is medium.
    effort_levels=("low", "medium", "high"),
    default_effort="medium",
    # Explicit caching is not offered; implicit caching starts at 4,096 tokens.
    # From 12 January 2027 an implicit cache write costs 1.25x the input rate.
    # Every prompt is different, so a run gains nothing from those writes, and
    # the reported usage does not count them: the rate below assumes all input
    # is written, so estimates and `--max-usd` err high rather than low.
    rates={
        TIER_STANDARD: (
            (date(2026, 12, 1), Rates(input=4.00, output=20.00, cached_input=0.20)),
            (date(2027, 1, 12), Rates(input=5.00, output=20.00, cached_input=0.20)),
        ),
        TIER_FLEX: (
            (date(2026, 12, 1), Rates(input=2.00, output=10.00, cached_input=0.10)),
            (date(2027, 1, 12), Rates(input=2.50, output=10.00, cached_input=0.10)),
        ),
    },
    pricing_source="https://aistudio.google.com/docs/pricing",
)

GPT_6_ASTRA = JudgeSpec(
    id="gpt-6-astra",
    model="gpt-6-astra",
    display_name="GPT-6 Astra",
    developer="openai",
    provider=PROVIDER_OPENAI,
    effort_levels=("low", "medium", "high", "xhigh", "max"),
    default_effort="medium",
    rates={
        TIER_STANDARD: ((date(2026, 10, 1), Rates(input=10.00, output=50.00, cached_input=1.00)),),
    },
    pricing_source="https://developers.openai.com/api/docs/pricing",
)

GPT_6_1_SOL = JudgeSpec(
    id="gpt-6.1-sol",
    model="gpt-6.1-sol",
    display_name="GPT-6.1 Sol",
    developer="openai",
    provider=PROVIDER_OPENAI,
    effort_levels=("low", "medium", "high", "xhigh", "max"),
    default_effort="medium",
    rates={
        TIER_STANDARD: ((date(2026, 10, 1), Rates(input=2.00, output=10.00, cached_input=0.10)),),
    },
    pricing_source="https://developers.openai.com/api/docs/pricing",
)

JUDGES = {judge.id: judge for judge in (GEMINI_4_CARBON, GPT_6_ASTRA, GPT_6_1_SOL)}
DEFAULT_JUDGE = GEMINI_4_CARBON.id


def estimate_judge_cost(
    prompt_chars: list[int],
    *,
    prefix_chars: int,
    rates: Rates,
    effort: str,
) -> dict[str, Any]:
    """Estimate a second-judge run from the real prompt sizes.

    ``prompt_chars`` holds one entry per call (the user prompt); ``prefix_chars``
    is what every call repeats — the system instruction plus the response
    schema. No cache discount is assumed: the repeated prefix is below the
    4,096 tokens Gemini's implicit cache needs, and an estimate that relied on a
    discount the provider does not guarantee would read low.
    """
    calls = len(prompt_chars)
    input_tokens = (sum(prompt_chars) + calls * prefix_chars) / ESTIMATE_CHARS_PER_TOKEN
    per_call = ESTIMATE_OUTPUT_TOKENS.get(effort, ESTIMATE_OUTPUT_TOKENS["high"])
    output_tokens = calls * per_call
    input_usd = input_tokens / 1_000_000 * rates.input
    output_usd = output_tokens / 1_000_000 * rates.output
    return {
        "calls": calls,
        "input_tokens": round(input_tokens),
        "output_tokens": output_tokens,
        "assumed_output_tokens_per_call": per_call,
        "usd": round(input_usd + output_usd, 2),
        "usd_if_output_doubles": round(input_usd + 2 * output_usd, 2),
    }


def prefix_chars(prompt_version: str, schema: Mapping[str, Any]) -> int:
    """What every call repeats for a judge without prompt caching: instruction + schema."""
    return len(system_instruction(prompt_version)) + len(json.dumps(schema, ensure_ascii=False))


# ============================================================================
# The published judge: Claude Opus 5
# ============================================================================

# Measured at 3,565 tokens/call over the published run, against 1,463 for the
# v2.2.0 system instruction alone. The difference is the structured-output
# schema: the API renders `output_format` ahead of `system`, and a breakpoint
# on the system block caches everything before it too. The v2.3.0 instruction
# is longer, so this understates its cached prefix and the estimate's cached
# half; a pilot's `metadata.usage` gives the real figure.
CACHED_PREFIX_TOKENS = 3565


def estimate_opus_cost(prompt_chars: Sequence[int], *, effort: str) -> dict[str, Any]:
    """Estimate a Claude Opus 5 run from the real user-prompt sizes.

    The input side is measured (one entry per call); the output side is an
    assumption, printed beside the number so nobody reads the total as a quote.
    The cached prefix — schema plus system instruction — is billed once at the
    write rate and at a tenth of the base rate thereafter; back-to-back calls
    keep the entry warm (the published run wrote it once and read it 281 times).
    """
    calls = len(prompt_chars)
    fresh_tokens = sum(prompt_chars) / ESTIMATE_CHARS_PER_TOKEN
    cached_tokens = (
        CACHED_PREFIX_TOKENS * CACHE_WRITE_MULTIPLIER
        + max(calls - 1, 0) * CACHED_PREFIX_TOKENS * CACHE_READ_MULTIPLIER
        if calls
        else 0.0
    )
    billable_input = fresh_tokens + cached_tokens
    # What the same run would have cost with no breakpoint.
    uncached_input = fresh_tokens + calls * CACHED_PREFIX_TOKENS
    per_call = ESTIMATE_OUTPUT_TOKENS.get(effort, 3000)
    output_tokens = calls * per_call
    return {
        "calls": calls,
        "input_tokens": round(uncached_input),
        "billable_input_tokens": round(billable_input),
        "cache_saving_usd": round(
            (uncached_input - billable_input) / 1_000_000 * USD_PER_MTOK_INPUT, 2
        ),
        "output_tokens": output_tokens,
        "assumed_output_tokens_per_call": per_call,
        "usd": round(
            billable_input / 1_000_000 * USD_PER_MTOK_INPUT
            + output_tokens / 1_000_000 * USD_PER_MTOK_OUTPUT,
            2,
        ),
    }


def estimate_panel_cost(
    articles: Sequence[dict],
    permutation: dict[str, str],
    effort: str,
    contract: SentimentContract = CONTRACT_V2,
) -> dict[str, Any]:
    """`estimate_opus_cost` over the prompts the published judge would be sent."""
    return estimate_opus_cost(
        [len(create_arbiter_prompt(article, permutation, contract)) for article in articles],
        effort=effort,
    )


# ============================================================================
# Second judges: the panel each may read
# ============================================================================


def judge_panel(judge: JudgeSpec, contract: SentimentContract = CONTRACT_V2) -> list[str]:
    """The models ``judge`` reads: the generation minus its own developer's members."""
    panel = contract.panel_for(judge.developer)
    if len(panel) != len(BLIND_LABELS):
        # The prompt says "cinq analyses" and the schema accepts a-e: a judge
        # whose developer has no member (or two) needs a prompt version, not a
        # silently mislabelled run.
        raise ValueError(
            f"{judge.display_name} would read {len(panel)} models, but the prompt and the "
            f"schema present exactly {len(BLIND_LABELS)}"
        )
    return panel


__all__ = [
    "CACHED_PREFIX_TOKENS",
    "CACHE_READ_MULTIPLIER",
    "CACHE_WRITE_MULTIPLIER",
    "DEFAULT_JUDGE",
    "ESTIMATE_CHARS_PER_TOKEN",
    "ESTIMATE_OUTPUT_TOKENS",
    "GEMINI_4_CARBON",
    "GPT_6_1_SOL",
    "GPT_6_ASTRA",
    "JUDGES",
    "OPUS_5_RATES",
    "PAID_PROVIDERS",
    "PRICES_CHECKED",
    "PROVIDER_ANTHROPIC",
    "PROVIDER_GOOGLE",
    "PROVIDER_OPENAI",
    "TIER_FLEX",
    "TIER_STANDARD",
    "USD_PER_MTOK_INPUT",
    "USD_PER_MTOK_OUTPUT",
    "ArbiterUsage",
    "JudgeSpec",
    "Rates",
    "compare_with_published",
    "estimate_judge_cost",
    "estimate_opus_cost",
    "estimate_panel_cost",
    "format_estimate",
    "judge_panel",
    "model_polarities",
    "prefix_chars",
]
