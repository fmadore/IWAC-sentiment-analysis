"""Offline integrity checks for every checked-in browser data asset.

Both published generations are validated. The shared article base, places and
basemap are checked once, then each generation's score, justification,
extreme-analysis, arbiter and manifest files are checked against their own
contract.

Every check takes the directory it reads as ``data_dir``, defaulting to the
checked-in data. The exports call the same checks on their staging directory
before promoting anything, so a file the repository would reject never reaches
``static/data/``.

``collect_violations`` runs every check and returns every failure rather than
stopping at the first, which is what the test suite and the command line
report; the individual ``validate_*`` functions still raise on their first
failure, which is what an export wants before it promotes anything.

``core`` holds the error type, the readers and the base and score-file checks;
``derived`` the extremes, places and basemap; ``arbiter`` every arbiter file;
``manifest`` the checksums; ``collect`` the run over all of them. Import from
``validate_generated_data`` or from here; the submodules are where it lives.
"""

from ..source import BASE_FILENAME
from .arbiter import (
    ARBITER_BLIND_LABELS,
    ARBITER_V2_FILENAME,
    PANEL_ARBITER_MODES,
    SECOND_JUDGE_PATTERN,
    panel_frame,
    validate_arbiter,
    validate_arbiter_envelope,
    validate_arbiter_rows,
    validate_arbiter_three_way,
    validate_arbiter_verdicts,
    validate_second_judge_envelope,
    validate_second_judge_rows,
    validate_second_judges,
)
from .collect import collect_violations, validate_all
from .core import (
    DATA_DIR,
    DATE_RE,
    ContractError,
    Sentiments,
    read_json,
    read_scores,
    require,
    validate_base,
    validate_core,
    validate_core_model,
    validate_justification_rows,
    validate_source_block,
)
from .derived import (
    BASEMAP_FILENAME,
    EXTREME_CATEGORIES,
    extreme_members,
    validate_basemap,
    validate_basemap_payload,
    validate_extremes,
    validate_extremes_model,
    validate_keywords,
    validate_places,
)
from .manifest import expected_manifest_files, validate_manifest

__all__ = [
    "ARBITER_BLIND_LABELS",
    "ARBITER_V2_FILENAME",
    "BASEMAP_FILENAME",
    "BASE_FILENAME",
    "DATA_DIR",
    "DATE_RE",
    "EXTREME_CATEGORIES",
    "PANEL_ARBITER_MODES",
    "SECOND_JUDGE_PATTERN",
    "ContractError",
    "Sentiments",
    "collect_violations",
    "expected_manifest_files",
    "extreme_members",
    "panel_frame",
    "read_json",
    "read_scores",
    "require",
    "validate_all",
    "validate_arbiter",
    "validate_arbiter_envelope",
    "validate_arbiter_rows",
    "validate_arbiter_three_way",
    "validate_arbiter_verdicts",
    "validate_base",
    "validate_basemap",
    "validate_basemap_payload",
    "validate_core",
    "validate_core_model",
    "validate_extremes",
    "validate_extremes_model",
    "validate_justification_rows",
    "validate_manifest",
    "validate_keywords",
    "validate_places",
    "validate_second_judge_envelope",
    "validate_second_judge_rows",
    "validate_second_judges",
    "validate_source_block",
]
