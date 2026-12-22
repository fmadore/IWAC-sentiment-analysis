"""Each generation's manifest: what it must list, and that every checksum holds."""

from __future__ import annotations

import hashlib
from pathlib import Path

from ..contract import SentimentContract
from ..serialization import manifest_filename
from ..source import BASE_FILENAME
from .core import DATA_DIR, read_json, require


def expected_manifest_files(contract: SentimentContract) -> list[str]:
    """What a generation's manifest must checksum: the base, scores and prose shards.

    Exactly what `stage_generation` writes for every generation, the frozen v1
    archive included (its published manifest lists the same set). The
    extremes, places, basemap and arbiters are published by other commands and
    carry no manifest entry.
    """
    names = [BASE_FILENAME]
    for model_id in contract.model_names:
        names.append(f"iwac_sentiment_{model_id}.json")
        names += [
            f"iwac_justifications_{model_id}_{shard:02d}.json"
            for shard in range(contract.justification_shards)
        ]
    return names


def validate_manifest(contract: SentimentContract, data_dir: Path = DATA_DIR) -> None:
    """The generation's manifest, which every published generation carries.

    A missing manifest is a violation, not a pass: both generations publish
    one (``stage_generation`` writes it before the stage is validated), and a
    manifest that lists nothing would otherwise vouch for nothing.
    """
    name = manifest_filename(contract.analysis_version)
    require((data_dir / name).is_file(), f"{name} is missing")
    manifest = read_json(name, data_dir)
    require(isinstance(manifest, dict), f"{name} must be an object")
    files = manifest.get("files")
    require(isinstance(files, dict), f"{name} has no file map")
    uncovered = [entry for entry in expected_manifest_files(contract) if entry not in files]
    require(
        not uncovered,
        f"{name} does not cover {len(uncovered)} of the generation's files (e.g. {uncovered[:5]})",
    )
    require(
        manifest.get("schema_version") == contract.schema_version,
        f"{name} schema version mismatch",
    )
    require(
        manifest.get("analysis_version") == contract.analysis_version,
        f"{name} analysis version mismatch",
    )
    for entry_name, expected in manifest.get("files", {}).items():
        file_path = data_dir / entry_name
        require(file_path.is_file(), f"{name} references missing {entry_name}")
        require(
            file_path.stat().st_size == expected["bytes"], f"{name} size mismatch for {entry_name}"
        )
        actual = hashlib.sha256(file_path.read_bytes()).hexdigest()
        require(actual == expected["sha256"], f"{name} checksum mismatch for {entry_name}")
