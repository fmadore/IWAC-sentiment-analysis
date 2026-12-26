"""What an arbiter run actually spent: one accounting type for every provider.

Holds the rate card type, the provider ids and Claude Opus 5's published rates
beside `ArbiterUsage`, because the accounting is what needs them;
`arbiter_judges` builds its judge registry and estimates on top.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

PROVIDER_ANTHROPIC = "anthropic"
PROVIDER_GOOGLE = "google"
PROVIDER_OPENAI = "openai"


@dataclass(frozen=True)
class Rates:
    """USD per million tokens. Output includes thinking tokens."""

    input: float
    output: float
    cached_input: float
    # A prompt-cache write, where the provider bills it apart (Anthropic).
    cache_write: float = 0.0


# Published Claude Opus 5 rates. Cache reads are 0.1x the input rate, 5-minute
# writes 1.25x.
USD_PER_MTOK_INPUT = 5.0
USD_PER_MTOK_OUTPUT = 25.0
CACHE_WRITE_MULTIPLIER = 1.25
CACHE_READ_MULTIPLIER = 0.1
OPUS_5_RATES = Rates(
    input=USD_PER_MTOK_INPUT,
    output=USD_PER_MTOK_OUTPUT,
    cached_input=USD_PER_MTOK_INPUT * CACHE_READ_MULTIPLIER,
    cache_write=USD_PER_MTOK_INPUT * CACHE_WRITE_MULTIPLIER,
)

_TOKEN_FIELDS = {
    PROVIDER_ANTHROPIC: (
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    ),
    PROVIDER_GOOGLE: (
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "thought_tokens",
        "generated_tokens",
    ),
    # The Responses API's usage, under the counters `as_metadata` writes for a
    # non-Anthropic judge: ``input_tokens`` -> input_tokens,
    # ``input_tokens_details.cached_tokens`` -> cached_input_tokens,
    # ``output_tokens`` -> output_tokens, and
    # ``output_tokens_details.reasoning_tokens`` -> thought_tokens. OpenAI's
    # ``output_tokens`` already includes reasoning and is what is billed at the
    # output rate, so ``generated_tokens`` equals it.
    PROVIDER_OPENAI: (
        "input_tokens",
        "cached_input_tokens",
        "output_tokens",
        "thought_tokens",
        "generated_tokens",
    ),
}


def _anthropic_usd(
    fresh: int, output: int, cache_write: int, cache_read: int, rates: Rates
) -> float:
    return (
        fresh / 1_000_000 * rates.input
        + cache_write / 1_000_000 * rates.cache_write
        + cache_read / 1_000_000 * rates.cached_input
        + output / 1_000_000 * rates.output
    )


@dataclass
class ArbiterUsage:
    """What a run actually cost, accumulated across calls, for any provider.

    Without this the dry-run estimate could never be checked against reality:
    the published verdicts show only the JSON the model returned, and thinking
    tokens leave no trace in the file. ``cache_read_input_tokens`` is also the
    only proof that Anthropic's cached prefix is being read rather than
    silently re-billed. The published shape differs per provider (the Opus file
    records Anthropic's cache fields, a Gemini file Google's thinking fields),
    so ``provider`` selects which counters are serialised.

    Gemini's ``generated_tokens`` is what is billed at the output rate. Gemini
    reports thinking apart from the answer; where it also reports
    ``total_tokens``, the generated count is everything that is not input, which
    bills thinking once whether or not the two fields overlap.

    ``unmetered_calls`` counts billed calls whose usage the SDK did not expose;
    it appears in the metadata only when non-zero, so existing records keep
    their exact shape. The ``add_*`` methods count a missing or all-zero usage
    there, so call them for every call that was billed, and only those.
    """

    provider: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cached_input_tokens: int = 0
    thought_tokens: int = 0
    generated_tokens: int = 0
    usd: float = 0.0
    unmetered_calls: int = 0

    @classmethod
    def from_metadata(cls, stored: Any, provider: str) -> ArbiterUsage:
        """Resume the totals a previous run recorded; a run that spends nothing keeps them."""
        usage = cls(provider=provider)
        if not isinstance(stored, dict):
            return usage
        for name in ("calls", "unmetered_calls", *_TOKEN_FIELDS[provider]):
            value = stored.get(name, 0)
            setattr(usage, name, int(value) if isinstance(value, int | float) else 0)
        usd = stored.get("usd")
        if isinstance(usd, int | float):
            usage.usd = float(usd)
        elif provider == PROVIDER_ANTHROPIC:
            usage.usd = _anthropic_usd(
                usage.input_tokens,
                usage.output_tokens,
                usage.cache_creation_input_tokens,
                usage.cache_read_input_tokens,
                OPUS_5_RATES,
            )
        return usage

    def add_anthropic(self, usage: Any, rates: Rates = OPUS_5_RATES) -> None:
        """Record one billed Messages API call. ``usage`` is the SDK's object or a dict."""

        def count(name: str) -> int:
            value = usage.get(name) if isinstance(usage, dict) else getattr(usage, name, 0)
            return int(value or 0)

        fresh, output = count("input_tokens"), count("output_tokens")
        write, read = count("cache_creation_input_tokens"), count("cache_read_input_tokens")
        if not (fresh or output or write or read):
            self.add_unmetered()
            return
        self.calls += 1
        self.input_tokens += fresh
        self.output_tokens += output
        self.cache_creation_input_tokens += write
        self.cache_read_input_tokens += read
        self.usd += _anthropic_usd(fresh, output, write, read, rates)

    def add_gemini(self, usage: Any, rates: Rates, *, allow_unmetered: bool = True) -> None:
        """Record one billed Interactions API call, priced at the rates of the day."""

        def count(name: str) -> int:
            return int(getattr(usage, name, 0) or 0)

        total_input = count("total_input_tokens")
        cached = min(count("total_cached_tokens"), total_input)
        output = count("total_output_tokens")
        thought = count("total_thought_tokens")
        total = count("total_tokens")
        generated = total - total_input if total > total_input else output + thought
        if not (total_input or generated):
            if allow_unmetered:
                self.add_unmetered()
            return

        self.calls += 1
        self.input_tokens += total_input
        self.cached_input_tokens += cached
        self.output_tokens += output
        self.thought_tokens += thought
        self.generated_tokens += generated
        self.usd += (
            (total_input - cached) / 1_000_000 * rates.input
            + cached / 1_000_000 * rates.cached_input
            + generated / 1_000_000 * rates.output
        )

    def add_unmetered(self) -> None:
        """A billed call whose token counts the SDK did not expose."""
        self.unmetered_calls += 1

    def as_metadata(self) -> dict[str, Any]:
        """Serialisable totals in the provider's published shape, plus per-call averages."""
        if not self.calls and not self.unmetered_calls:
            return {}
        calls = max(self.calls, 1)
        record: dict[str, Any] = {"calls": self.calls}
        if self.provider == PROVIDER_ANTHROPIC:
            record.update(
                input_tokens=self.input_tokens,
                output_tokens=self.output_tokens,
                cache_creation_input_tokens=self.cache_creation_input_tokens,
                cache_read_input_tokens=self.cache_read_input_tokens,
                output_tokens_per_call=round(self.output_tokens / calls),
                input_tokens_per_call=round(self.input_tokens / calls),
                usd=round(self.usd, 2),
            )
        else:
            record.update(
                input_tokens=self.input_tokens,
                cached_input_tokens=self.cached_input_tokens,
                output_tokens=self.output_tokens,
                thought_tokens=self.thought_tokens,
                generated_tokens=self.generated_tokens,
                usd=round(self.usd, 2),
                generated_tokens_per_call=round(self.generated_tokens / calls),
                input_tokens_per_call=round(self.input_tokens / calls),
            )
        if self.unmetered_calls:
            record["unmetered_calls"] = self.unmetered_calls
        return record
