"""Run every check on a data directory and report every failure."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from ..contract import CONTRACTS
from ..extremes import EXTREMES_GENERATIONS, check_category_labels
from .arbiter import (
    PANEL_ARBITER_MODES,
    validate_arbiter,
    validate_arbiter_three_way,
    validate_second_judges,
)
from .core import (
    DATA_DIR,
    ContractError,
    Sentiments,
    require,
    validate_base,
    validate_core_model,
)
from .derived import validate_basemap, validate_extremes_model, validate_keywords, validate_places
from .manifest import validate_manifest


def _attempt(violations: list[str], label: str, check: Callable[[], Any]) -> Any:
    """Run one check, recording its failure instead of raising; ``None`` on failure."""
    try:
        return check()
    except ContractError as error:
        violations.append(f"{label}: {error}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        # A missing or malformed file is a violation to report beside the
        # others, not a reason to hide them.
        violations.append(f"{label}: {type(error).__name__}: {error}")
    return None


def collect_violations(data_dir: Path = DATA_DIR) -> list[str]:
    """Run every check on ``data_dir`` and return every failure, in order.

    Checks are split per model where the files are per model, so one bad file
    never hides another's problem. A check that needs a failed input (the
    arbiter needs every score file) is skipped and the skip is reported.
    """
    violations: list[str] = []
    base_ids: set[str] | None = _attempt(violations, "base", partial(validate_base, data_dir))
    # Needs nothing else, so a failed base never hides it.
    _attempt(violations, "basemap", partial(validate_basemap, data_dir))
    if base_ids is None:
        return violations
    _attempt(violations, "places", partial(validate_places, base_ids, data_dir))
    _attempt(violations, "keywords", partial(validate_keywords, base_ids, data_dir))
    for contract in CONTRACTS.values():
        version = contract.analysis_version
        sentiments: Sentiments = {}
        for model_id in contract.model_names:
            scores = _attempt(
                violations,
                f"{version}/core/{model_id}",
                partial(validate_core_model, contract, model_id, base_ids, data_dir),
            )
            if scores is not None:
                sentiments[model_id] = scores
        _attempt(violations, f"{version}/extremes", partial(check_category_labels, contract))
        for model_id in contract.model_names:
            if version not in EXTREMES_GENERATIONS:
                continue
            _attempt(
                violations,
                f"{version}/extremes/{model_id}",
                partial(
                    validate_extremes_model,
                    contract,
                    model_id,
                    base_ids,
                    data_dir,
                    sentiments.get(model_id),
                ),
            )
        checks: list[tuple[str, Callable[[], Any]]] = []
        if set(sentiments) != set(contract.model_names):
            violations.append(f"{version}/arbiter: skipped, a score file failed validation")
        elif contract.arbiter.get("mode") in PANEL_ARBITER_MODES:
            checks += [
                (
                    "arbiter",
                    partial(validate_arbiter_three_way, contract, base_ids, sentiments, data_dir),
                ),
                (
                    "second-judges",
                    partial(validate_second_judges, contract, base_ids, sentiments, data_dir),
                ),
            ]
        else:
            checks.append(
                ("arbiter", partial(validate_arbiter, contract, base_ids, sentiments, data_dir))
            )
        checks.append(("manifest", partial(validate_manifest, contract, data_dir)))
        for name, check in checks:
            _attempt(violations, f"{version}/{name}", check)
    return violations


def validate_all(data_dir: Path = DATA_DIR) -> None:
    """Raise one ``ContractError`` listing every violation in ``data_dir``."""
    violations = collect_violations(data_dir)
    require(
        not violations,
        f"{len(violations)} generated-data violation(s):\n" + "\n".join(violations),
    )
