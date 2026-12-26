"""The token-gated fingerprint check, driven by fake loaders: no network, no token used."""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest
from iwac_preprocess.arbiter_lifecycle import CACHE_FILENAME
from iwac_preprocess.arbiter_run import ArbiterRunError
from iwac_preprocess.arbiter_verification import verify_published
from test_arbiter_evaluation_v2 import arbiter as opus
from test_arbiter_evaluation_v2 import paid_run
from test_arbiter_evaluation_v2 import stub_pipeline as opus_pipeline
from test_arbiter_second_judge import STUB_RECORDS, FakeClient, interaction, second, valid_json
from test_arbiter_second_judge import stub_pipeline as second_pipeline

__all__ = ["opus_pipeline", "second_pipeline"]

LOGGER = logging.getLogger("test-verification")
SECOND_TEXTS = {"1": "Texte un.", "2": "Texte deux.", "3": "Texte trois."}


@pytest.fixture
def token(monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "test-token")


@pytest.fixture
def opus_run(opus_pipeline, monkeypatch, token):
    """A two-verdict file published by the real script, and the loaders it read through."""
    paid_run(monkeypatch, [opus.OUTCOME_OK, opus.OUTCOME_OK])
    assert opus.main(["--yes"]) == 0
    records, _ = opus.load_dataset_records("rev-scores")
    texts, _ = opus.load_article_texts("rev-text")
    return opus_pipeline, records, texts


def verify(directory: Path, records, texts):
    return verify_published(
        directory,
        directory / ".staging",
        LOGGER,
        load_records=lambda revision, model_ids: (list(records), revision),
        load_texts=lambda revision: (dict(texts), revision),
    )


def cache_file(directory: Path) -> Path:
    return directory / ".staging" / "arbiter-v2" / CACHE_FILENAME


def rewrite(path: Path, change) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    change(payload)
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_the_published_fingerprints_are_rebuilt_from_their_inputs(opus_run):
    (report,) = verify(*opus_run)
    assert (report.rows, report.rebuilt, report.cached, report.violations) == (2, 2, 2, [])


def test_a_second_judge_is_rebuilt_over_its_own_panel(second_pipeline, monkeypatch, token):
    client = FakeClient(interaction(text=valid_json()))
    monkeypatch.setitem(second.CLIENT_FACTORIES, "google", lambda api_key: client)
    assert second.main(["--frame", "full", "--yes"]) == 0
    (report,) = verify(second_pipeline, STUB_RECORDS, SECOND_TEXTS)
    assert (report.rows, report.rebuilt, report.cached, report.violations) == (3, 3, 3, [])


def test_changed_text_is_reported_without_quoting_it(opus_run):
    directory, records, texts = opus_run
    (report,) = verify(directory, records, {**texts, "1": "Un autre texte."})
    (violation,) = report.violations
    assert violation.startswith("article 1: the recorded inputs hash to")
    assert "autre" not in violation
    assert report.rebuilt == 1


def test_an_article_the_revision_no_longer_holds_is_reported(opus_run):
    directory, records, texts = opus_run
    (report,) = verify(directory, records[1:], texts)
    assert report.violations == [
        "article 1: not eligible, or without text, at the recorded revisions"
    ]


def test_the_recorded_prompt_version_is_the_one_rebuilt(opus_run):
    directory, records, texts = opus_run
    rewrite(
        directory / opus.OUTPUT_FILENAME,
        lambda payload: payload["metadata"].update(prompt_version="v2.2.0"),
    )
    (report,) = verify(directory, records, texts)
    assert report.rebuilt == 0


def test_a_durable_row_that_differs_from_the_published_one_is_reported(opus_run):
    directory, records, texts = opus_run

    def change(payload):
        payload["evaluations"][0]["arbiter"]["overall_winner"] = "none"
        key = payload["evaluations"][1]["cache_fingerprint"]
        payload["provenance"][key]["prompt_version"] = "v2.2.0"

    rewrite(cache_file(directory), change)
    (report,) = verify(directory, records, texts)
    assert report.rebuilt == 2
    assert any("holds a different verdict" in line for line in report.violations)
    assert any("records another prompt version" in line for line in report.violations)


def test_missing_durable_provenance_is_reported(opus_run):
    directory, records, texts = opus_run

    def drop_provenance(payload):
        key = payload["evaluations"][0]["cache_fingerprint"]
        payload["provenance"].pop(key, None)

    rewrite(cache_file(directory), drop_provenance)
    (report,) = verify(directory, records, texts)
    assert report.rebuilt == 2
    assert any("records no provenance" in line for line in report.violations)


def test_historical_loader_does_not_depend_on_current_base(monkeypatch):
    import pandas as pd
    from iwac_preprocess import arbiter_verification, source

    rows = [
        {"o:id": 1, "title": "t", "newspaper": "n", "country": "c", "pub_date": "d"},
    ]
    monkeypatch.setattr(
        arbiter_verification,
        "load_iwac_dataset_source",
        lambda contract, revision, model_ids=None: source.SourceResult(
            pd.DataFrame(rows), "public", str(revision)
        ),
    )
    records, revision = arbiter_verification.load_historical_records(
        arbiter_verification.CONTRACT_V2, "rev-old", ("luna",)
    )
    assert [record["o:id"] for record in records] == [1]
    assert revision == "rev-old"


def test_no_durable_cache_is_not_a_failure(opus_run):
    directory, records, texts = opus_run
    cache_file(directory).unlink()
    (report,) = verify(directory, records, texts)
    assert report.cached is None and report.violations == []


def test_reading_another_revision_than_the_recorded_one_is_an_error(opus_run):
    directory, records, texts = opus_run
    with pytest.raises(ArbiterRunError, match="was read"):
        verify_published(
            directory,
            directory / ".staging",
            LOGGER,
            load_records=lambda revision, model_ids: (list(records), "head"),
            load_texts=lambda revision: (dict(texts), revision),
        )


# ---------------------------------------------------------------------------
# The command line
# ---------------------------------------------------------------------------


@pytest.fixture
def script(monkeypatch):
    path = Path(__file__).with_name("arbiter-verify-fingerprints.py")
    spec = importlib.util.spec_from_file_location("iwac_arbiter_verify", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "load_env", lambda *args: None)
    return module


def test_without_a_token_it_stops_before_loading_anything(script, monkeypatch, caplog):
    monkeypatch.delenv("HF_TOKEN", raising=False)
    assert script.main([]) == 2
    assert "HF_TOKEN is required" in caplog.text


def test_the_exit_status_follows_the_reports(script, opus_run, monkeypatch, caplog):
    directory, records, texts = opus_run
    monkeypatch.setattr(script, "get_webapp_data_dir", lambda: str(directory))
    monkeypatch.setattr(script, "get_staging_dir", lambda: str(directory / ".staging"))
    shown = dict(texts)
    monkeypatch.setattr(
        "iwac_preprocess.arbiter_verification.load_historical_records",
        lambda contract, revision, model_ids: (list(records), revision),
    )
    monkeypatch.setattr(
        "iwac_preprocess.arbiter_verification.load_panel_texts",
        lambda revision: (dict(shown), revision),
    )
    with caplog.at_level("INFO"):
        assert script.main([]) == 0
    assert "2 of 2 fingerprints rebuilt" in caplog.text
    shown["1"] = "Un autre texte."
    assert script.main([]) == 1
