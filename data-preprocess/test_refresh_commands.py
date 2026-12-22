"""`main()` of data-fetch.py and refresh-all.py, on fake sources: no network.

The logic lives in the package and is tested there. What can still break here
is the wiring: a flag that never reaches it, a `--generation` that grows a
default, or a v2 run that publishes the base.
"""

from __future__ import annotations

import json

import pytest
from iwac_preprocess import BASE_FILENAME, CONTRACTS
from test_cli_helpers import load
from test_refresh import REVISION, FakeUpstream, base_ids, digests
from test_refresh import published as published  # the shared published set, articles 1-3
from validate_generated_data import ContractError


@pytest.fixture
def fetch(published, monkeypatch):
    """data-fetch.py over the published set; returns ``(run, target, upstream)``."""
    target, staging = published
    module = load("data-fetch.py", "iwac_data_fetch")
    upstream = FakeUpstream([1, 2, 3])
    monkeypatch.setattr(module, "load_iwac_records", upstream.sources().load_records)
    monkeypatch.setattr(module, "get_source_revision", lambda repository: REVISION)
    monkeypatch.setattr(module, "get_webapp_data_dir", lambda: str(target))
    monkeypatch.setattr(module, "get_staging_dir", lambda: str(staging))
    return module.main, target, upstream


@pytest.fixture
def refresh(published, monkeypatch):
    """refresh-all.py over the published set; returns ``(run, target, upstream)``."""
    target, staging = published
    module = load("refresh-all.py", "iwac_refresh_all")
    upstream = FakeUpstream([1, 2, 3])
    monkeypatch.setattr("iwac_preprocess.refresh.default_sources", upstream.sources)
    monkeypatch.setattr(module, "get_webapp_data_dir", lambda: str(target))
    monkeypatch.setattr(module, "get_staging_dir", lambda: str(staging))
    return module.main, target, upstream


def test_data_fetch_requires_a_generation(fetch, capsys):
    run, target, upstream = fetch
    before = digests(target)
    with pytest.raises(SystemExit) as error:
        run([])
    assert error.value.code == 2
    assert "--generation" in capsys.readouterr().err
    assert upstream.loads == [] and digests(target) == before


@pytest.mark.parametrize("generation", list(CONTRACTS))
def test_data_fetch_loads_the_generation_it_was_asked_for(fetch, generation):
    run, _, upstream = fetch
    run(["--generation", generation])
    assert upstream.loads == [generation]


def test_a_v2_fetch_never_writes_the_base_or_a_v1_file(fetch):
    run, target, upstream = fetch
    # Pretty-printed by hand: a rewrite of the same rows would change the bytes.
    base = target / BASE_FILENAME
    base.write_text(json.dumps(json.loads(base.read_text("utf-8")), indent=7), encoding="utf-8")
    scores = target / "iwac_sentiment_luna.json"
    scores.unlink()
    before = digests(target)
    upstream.ids.append(4)  # ingested upstream since: excluded, never added

    run(["--generation", "v2"])
    after = digests(target)
    assert scores.exists()
    assert base_ids(target) == [1, 2, 3]
    assert after[BASE_FILENAME] == before[BASE_FILENAME]
    for model_id in CONTRACTS["v1"].model_names:
        name = f"iwac_sentiment_{model_id}.json"
        assert after[name] == before[name]


def test_a_v2_fetch_fails_on_an_upstream_deletion_and_publishes_nothing(fetch):
    run, target, upstream = fetch
    before = digests(target)
    upstream.ids.remove(2)
    with pytest.raises((SystemExit, ContractError)):
        run(["--generation", "v2"])
    assert digests(target) == before


@pytest.mark.parametrize(
    ("flags", "expected"), [([], [1, 2, 3]), (["--admit-new-articles"], [1, 2, 3, 4])]
)
def test_a_v1_fetch_grows_the_base_only_with_the_flag(fetch, flags, expected):
    run, target, upstream = fetch
    upstream.ids.append(4)
    run(["--generation", "v1", *flags])
    assert base_ids(target) == expected


def test_refresh_all_leaves_v1_and_the_base_alone_by_default(refresh):
    run, target, upstream = refresh
    upstream.ids.append(4)
    run([])
    assert upstream.loads == ["v2"]
    assert base_ids(target) == [1, 2, 3]


@pytest.mark.parametrize(
    ("flags", "expected"),
    [
        (["--include-v1"], [1, 2, 3]),
        (["--include-v1", "--admit-new-articles"], [1, 2, 3, 4]),
    ],
)
def test_refresh_all_passes_its_corpus_flags_on(refresh, flags, expected):
    run, target, upstream = refresh
    upstream.ids.append(4)
    run(flags)
    assert upstream.loads == ["v1", "v2"]
    assert base_ids(target) == expected


def test_refresh_all_dry_run_loads_and_publishes_nothing(refresh):
    run, target, upstream = refresh
    before = digests(target)
    upstream.ids.append(4)
    run(["--include-v1", "--admit-new-articles", "--dry-run"])
    assert upstream.loads == ["v1", "v2"]
    assert digests(target) == before


def test_refresh_all_runs_the_full_validator(refresh):
    run, target, _ = refresh
    (target / "world-110m.geojson").write_text("{}", encoding="utf-8")  # no refresh rewrites it
    before = digests(target)
    with pytest.raises(ContractError, match="basemap"):
        run([])
    assert digests(target) == before
