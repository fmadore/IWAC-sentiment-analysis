import json
import threading
from pathlib import Path

import pytest
from iwac_preprocess import publication


def test_failed_promotion_restores_previous_release(tmp_path, monkeypatch):
    target, stage = tmp_path / "data", tmp_path / "stage"
    target.mkdir()
    stage.mkdir()
    (target / "scores.json").write_text("old")
    (stage / "scores.json").write_text("new")
    (stage / "manifest.json").write_text("new manifest")
    replace = publication.os.replace

    def fail_manifest(src, dst):
        if Path(src).name == "manifest.json":
            raise OSError("interrupted")
        return replace(src, dst)

    monkeypatch.setattr(publication.os, "replace", fail_manifest)
    with pytest.raises(OSError):
        publication.publish_generation(stage, target, ["scores.json", "manifest.json"])
    assert (target / "scores.json").read_text() == "old"
    assert not (target / "manifest.json").exists()
    assert not (target / publication.JOURNAL).exists()


def test_promotes_complete_set_with_manifest_last(tmp_path):
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    for name in ["scores.json", "manifest.json"]:
        (stage / name).write_text(name)
    publication.publish_generation(stage, target, ["scores.json", "manifest.json"])
    assert (target / "scores.json").read_text() == "scores.json"
    assert not (target / publication.JOURNAL).exists()


def test_next_run_recovers_an_uncaught_process_interruption(tmp_path):
    # State left on disk by a killed process after the first replacement.
    target = tmp_path / "data"
    backup = target / publication.BACKUP
    backup.mkdir(parents=True)
    (backup / "scores.json").write_text("old scores")
    (target / "scores.json").write_text("new scores")
    (target / "new-shard.json").write_text("partial new shard")
    (target / publication.JOURNAL).write_text(
        json.dumps(
            {
                "files": [
                    {"name": "scores.json", "existed": True},
                    {"name": "new-shard.json", "existed": False},
                ]
            }
        )
    )
    publication.recover_publication(target)
    assert (target / "scores.json").read_text() == "old scores"
    assert not (target / "new-shard.json").exists()
    assert not backup.exists()
    publication.recover_publication(target)  # Recovery is idempotent.


def test_a_rejected_stage_leaves_the_published_set_untouched(tmp_path):
    target, staging = tmp_path / "data", tmp_path / "staging"
    target.mkdir()
    (target / "places.json").write_text("published")

    def reject(stage):
        assert json.loads((stage / "places.json").read_text()) == {"new": True}
        raise ValueError("invalid payload")

    with pytest.raises(ValueError):
        publication.publish_json_files(
            target, staging, {"places.json": {"new": True}}, validate=reject
        )
    assert (target / "places.json").read_text() == "published"
    assert not (target / publication.JOURNAL).exists()
    # The stage is cleaned up; only the lock remains in the staging directory.
    assert [path.name for path in staging.iterdir()] == [publication.LOCK]


def test_published_files_land_in_the_target_and_nothing_else_does(tmp_path):
    target, staging = tmp_path / "data", tmp_path / "staging"
    publication.publish_json_files(target, staging, {"a.json": [1], "b.json": [2]}, indent=None)
    assert sorted(path.name for path in target.iterdir()) == ["a.json", "b.json"]
    assert (target / "a.json").read_text() == "[1]"
    assert not (target / publication.LOCK).exists()


def test_a_second_writer_is_refused_while_the_lock_is_held(tmp_path):
    staging = tmp_path / "staging"
    with publication.publication_lock(staging):
        with pytest.raises(BlockingIOError):
            with publication.publication_lock(staging):
                pass
    # Released on exit: the next writer proceeds.
    with publication.publication_lock(staging):
        pass


def test_a_blocking_writer_waits_for_the_lock_instead_of_failing(tmp_path):
    staging = tmp_path / "staging"
    acquired = threading.Event()

    def wait_for_lock():
        with publication.publication_lock(staging, blocking=True):
            acquired.set()

    with publication.publication_lock(staging):
        waiter = threading.Thread(target=wait_for_lock)
        waiter.start()
        assert not acquired.wait(0.5)
    # msvcrt retries once a second, so allow for more than one attempt.
    waiter.join(timeout=15)
    assert acquired.is_set()


def test_an_unsafe_payload_name_is_refused_before_anything_is_written(tmp_path):
    with pytest.raises(ValueError):
        publication.publish_json_files(tmp_path / "data", tmp_path / "staging", {"../x.json": 1})
    assert not (tmp_path / "x.json").exists()


def test_a_transient_sharing_violation_is_retried(tmp_path, monkeypatch):
    """Windows refuses a rename while a scanner holds the file; that clears."""
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    (stage / "scores.json").write_text("new")
    replace = publication.os.replace
    failures = {"left": 2}

    def flaky(src, dst):
        if Path(dst).name == "scores.json" and failures["left"]:
            failures["left"] -= 1
            raise PermissionError("sharing violation")
        return replace(src, dst)

    monkeypatch.setattr(publication.os, "replace", flaky)
    monkeypatch.setattr(publication.time, "sleep", lambda seconds: None)
    publication.publish_generation(stage, target, ["scores.json"])
    assert (target / "scores.json").read_text() == "new"
    assert failures["left"] == 0


def test_a_persistent_sharing_violation_rolls_back_after_bounded_retries(tmp_path, monkeypatch):
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    target.mkdir()
    (target / "scores.json").write_text("old")
    (stage / "scores.json").write_text("new")
    attempts = []
    replace = publication.os.replace

    def always_locked(src, dst):
        # Only the promotion is locked; the rollback's own replace succeeds.
        if Path(dst).name != "scores.json" or Path(src).parent != stage:
            return replace(src, dst)
        attempts.append(src)
        raise PermissionError("sharing violation")

    monkeypatch.setattr(publication.os, "replace", always_locked)
    monkeypatch.setattr(publication.time, "sleep", lambda seconds: None)
    with pytest.raises(PermissionError):
        publication.publish_generation(stage, target, ["scores.json"])
    assert len(attempts) == publication.REPLACE_ATTEMPTS
    assert (target / "scores.json").read_text() == "old"
    assert not (target / publication.JOURNAL).exists()


def test_a_stage_cleanup_failure_does_not_fail_a_committed_publication(tmp_path):
    """A handle still open in the stage (a scanner, on Windows) blocks its removal.

    On Windows this really makes the cleanup fail; elsewhere it passes trivially.
    Either way the publication itself has committed and must report success.
    """
    target, staging = tmp_path / "data", tmp_path / "staging"
    held = []

    def hold_a_file_open(stage):
        held.append((stage / "held.txt").open("w"))

    try:
        publication.publish_json_files(
            target, staging, {"a.json": [1]}, indent=None, validate=hold_a_file_open
        )
    finally:
        for handle in held:
            handle.close()
    assert (target / "a.json").read_text() == "[1]"
    assert not (target / publication.JOURNAL).exists()


def test_a_missing_staged_file_fails_before_any_backup_exists(tmp_path):
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    target.mkdir()
    (target / "scores.json").write_text("old")
    (stage / "scores.json").write_text("new")
    with pytest.raises(ValueError, match="Staged file missing"):
        publication.publish_generation(stage, target, ["scores.json", "manifest.json"])
    assert sorted(path.name for path in target.iterdir()) == ["scores.json"]
    assert (target / "scores.json").read_text() == "old"


def test_a_failed_backup_is_cleaned_up_before_the_journal_exists(tmp_path, monkeypatch):
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    target.mkdir()
    for name in ["a.json", "b.json"]:
        (target / name).write_text("old")
        (stage / name).write_text("new")
    copy2 = publication.shutil.copy2

    def fail_second_backup(src, dst):
        if Path(src).name == "b.json":
            raise OSError("disk full")
        return copy2(src, dst)

    monkeypatch.setattr(publication.shutil, "copy2", fail_second_backup)
    with pytest.raises(OSError, match="disk full"):
        publication.publish_generation(stage, target, ["a.json", "b.json"])
    assert sorted(path.name for path in target.iterdir()) == ["a.json", "b.json"]
    assert all((target / name).read_text() == "old" for name in ["a.json", "b.json"])


def test_rollback_retries_a_transient_sharing_violation(tmp_path, monkeypatch):
    """The restore goes through a temp file and the same bounded retry."""
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    target.mkdir()
    (target / "scores.json").write_text("old")
    (stage / "scores.json").write_text("new")
    (stage / "manifest.json").write_text("new manifest")
    replace = publication.os.replace
    restore_failures = {"left": 2}

    def flaky(src, dst):
        if Path(dst).name == "manifest.json":
            raise OSError("interrupted")
        if Path(src).name.endswith(".restore.tmp") and restore_failures["left"]:
            restore_failures["left"] -= 1
            raise PermissionError("sharing violation")
        return replace(src, dst)

    monkeypatch.setattr(publication.os, "replace", flaky)
    monkeypatch.setattr(publication.time, "sleep", lambda seconds: None)
    with pytest.raises(OSError, match="interrupted"):
        publication.publish_generation(stage, target, ["scores.json", "manifest.json"])
    assert restore_failures["left"] == 0
    assert (target / "scores.json").read_text() == "old"
    assert sorted(path.name for path in target.iterdir()) == ["scores.json"]


def test_post_commit_backup_cleanup_retries_transient_sharing_violation(tmp_path, monkeypatch):
    stage, target = tmp_path / "stage", tmp_path / "data"
    stage.mkdir()
    target.mkdir()
    (target / "scores.json").write_text("old")
    (stage / "scores.json").write_text("new")
    rmtree = publication.shutil.rmtree
    failures = {"left": 2}

    def flaky_rmtree(path, *args, **kwargs):
        if Path(path).name == publication.BACKUP and failures["left"]:
            failures["left"] -= 1
            raise PermissionError("sharing violation")
        return rmtree(path, *args, **kwargs)

    monkeypatch.setattr(publication.shutil, "rmtree", flaky_rmtree)
    monkeypatch.setattr(publication.time, "sleep", lambda seconds: None)
    publication.publish_generation(stage, target, ["scores.json"])
    assert failures["left"] == 0
    assert (target / "scores.json").read_text() == "new"
    assert sorted(path.name for path in target.iterdir()) == ["scores.json"]


def test_recover_publication_cleans_orphaned_backup_without_journal(tmp_path):
    target = tmp_path / "data"
    backup = target / publication.BACKUP
    backup.mkdir(parents=True)
    (target / "scores.json").write_text("new")
    (backup / "scores.json").write_text("old")
    publication.recover_publication(target)
    assert (target / "scores.json").read_text() == "new"
    assert not backup.exists()
