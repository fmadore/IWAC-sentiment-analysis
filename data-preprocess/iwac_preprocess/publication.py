"""Stage and validate a generation before a recoverable flat-file promotion.

The deployment build refuses a pending journal. A killed publisher is recovered
on the next run; caught failures roll back immediately. Production serving uses
immutable release directories created from the validated build artifact.

Every writer of ``static/data/`` goes through here: ``data-fetch.py`` with its
whole generation, and the extreme-analysis, places, basemap and panel-arbiter
exports with their own files. They share one writer lock, so two exports can
never interleave a mixed set, and each validates what it staged before any byte
of the published set changes.

The lock and the stage live in a *staging directory* beside ``static/``, never
inside it. Everything under ``static/`` is copied verbatim into the Pages
artifact, so a lock file there was published with the site, and a stage left
behind by a killed run would have shipped a second copy of the generation.
The staging directory must sit on the same filesystem as the target so that
``os.replace`` stays an atomic rename.
"""

from __future__ import annotations

import errno
import json
import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .serialization import safe_save_json, save_json

JOURNAL = ".generation-pending.json"
BACKUP = ".generation-backup"
LOCK = ".iwac-generation.lock"
# Windows refuses a rename while another process (an indexer, an antivirus scan,
# a dev server watching static/) holds the destination open: a sharing
# violation that clears within moments. Retry briefly rather than roll back a
# whole validated generation over it.
REPLACE_ATTEMPTS = 5
REPLACE_BACKOFF_SECONDS = 0.2


def _replace_with_retry(
    source: Path, destination: Path, *, sleep: Callable[[float], None] = time.sleep
) -> None:
    """``os.replace`` with a short, bounded retry on ``PermissionError`` only."""
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS:
                raise
            sleep(REPLACE_BACKOFF_SECONDS * attempt)


def _safe_name(name: str) -> str:
    if Path(name).name != name or name in {".", ".."} or "/" in name or "\\" in name:
        raise ValueError(f"Unsafe publication filename: {name}")
    return name


def recover_publication(target: Path) -> None:
    target = target.resolve()
    journal = target / JOURNAL
    if not journal.exists():
        # A backup without a pending journal is pre-journal or post-commit
        # litter (e.g. a kill or sharing violation after unlinking the journal).
        _remove_backup(target)
        return
    state = json.loads(journal.read_text(encoding="utf-8"))
    backup = target / BACKUP
    for entry in state["files"]:
        name = _safe_name(entry["name"])
        if entry["existed"]:
            # Backups are complete before the journal is published. Restore
            # through a sibling temp file so a sharing violation on the target
            # is retried like any other promotion, never left half-copied.
            _restore_with_retry(backup / name, target / name)
        else:
            (target / name).unlink(missing_ok=True)
    journal.unlink()
    _remove_backup(target)


def _restore_with_retry(source: Path, destination: Path) -> None:
    temp = destination.with_name(f".{destination.name}.restore.tmp")
    try:
        shutil.copy2(source, temp)
        _replace_with_retry(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def _remove_backup(target: Path, *, sleep: Callable[[float], None] = time.sleep) -> None:
    backup = (target / BACKUP).resolve()
    if backup.parent != target.resolve() or backup.name != BACKUP:
        raise ValueError("Backup escaped publication directory")
    if not backup.exists():
        return
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            shutil.rmtree(backup)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS:
                raise
            sleep(REPLACE_BACKOFF_SECONDS * attempt)


def publish_generation(stage: Path, target: Path, names: list[str]) -> None:
    """Promote validated files with manifest last; callers hold the writer lock."""
    target = target.resolve()
    target.mkdir(parents=True, exist_ok=True)
    recover_publication(target)
    names = [_safe_name(name) for name in names]
    for name in names:
        if not (stage / name).is_file():
            raise ValueError(f"Staged file missing: {name}")
    _remove_backup(target)
    backup = target / BACKUP
    try:
        backup.mkdir()
        entries = []
        for name in names:
            existed = (target / name).is_file()
            if existed:
                shutil.copy2(target / name, backup / name)
            entries.append({"name": name, "existed": existed})
        save_json({"files": entries}, target / JOURNAL)
    except BaseException:
        # Nothing published has changed and no journal points at the backup,
        # so a partial backup is only litter for the deploy-path check.
        if not (target / JOURNAL).exists():
            _remove_backup(target)
        raise
    try:
        for name in names:
            _replace_with_retry(stage / name, target / name)
    except BaseException:
        recover_publication(target)
        raise
    # Once all replacements are durable enough for the normal file writer's
    # guarantees, removing the journal commits the set for the build.
    (target / JOURNAL).unlink()
    _remove_backup(target)


def _lock_windows(fd: int, *, blocking: bool) -> None:
    """Take the msvcrt lock with the semantics ``fcntl.flock`` has elsewhere.

    msvcrt reports contention as EACCES, and its blocking mode gives up after
    ten one-second attempts with EDEADLOCK, so a writer that must wait retries.
    """
    if sys.platform != "win32":  # also tells a type checker msvcrt exists below
        raise RuntimeError("msvcrt locking is Windows-only")
    import msvcrt

    while True:
        try:
            msvcrt.locking(fd, msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
            return
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EDEADLOCK):
                raise
            if not blocking:
                raise BlockingIOError(errno.EAGAIN, os.strerror(errno.EAGAIN)) from error


@contextmanager
def publication_lock(staging_dir: Path, *, blocking: bool = False) -> Iterator[None]:
    """Hold the exclusive writer lock; the OS releases it even if the run is killed.

    Non-blocking by default, so a second export fails at once rather than
    queueing behind a long one. The panel arbiter saves every few paid
    evaluations and must not lose them to a concurrent export, so it waits.
    A refused writer gets ``BlockingIOError`` on every platform.
    """
    staging_dir.mkdir(parents=True, exist_ok=True)
    path = staging_dir / LOCK
    with path.open("a+b") as lock:
        # Byte 0 need not exist: Windows locks past the end of a file. Never read
        # it first — Windows locks are mandatory, so a second writer reading the
        # held byte failed with PermissionError before it could be refused.
        lock.seek(0)
        if sys.platform == "win32":
            import msvcrt

            _lock_windows(lock.fileno(), blocking=blocking)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        try:
            yield
        finally:
            lock.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


@contextmanager
def staged_publication(
    target: Path, staging_dir: Path, *, blocking: bool = False
) -> Iterator[Path]:
    """Lock, recover any interrupted publication, and yield an empty stage.

    The stage is a fresh directory inside ``staging_dir`` and is removed on the
    way out, whether or not the caller published it. A cleanup failure is
    ignored: on Windows a scanner can still hold a staged file after a
    successful publish, and raising then would report a committed publication
    as failed. A leftover ``stage-*`` directory is inert and never deployed.
    """
    with publication_lock(staging_dir, blocking=blocking):
        recover_publication(target)
        with tempfile.TemporaryDirectory(
            prefix="stage-", dir=staging_dir, ignore_cleanup_errors=True
        ) as stage:
            yield Path(stage)


def publish_json_files(
    target: Path,
    staging_dir: Path,
    payloads: Mapping[str, Any],
    *,
    indent: int | None = 2,
    validate: Callable[[Path], None] | None = None,
    blocking: bool = False,
) -> None:
    """Write ``payloads`` to a stage, validate it, then promote them together.

    ``validate`` receives the stage directory holding only these files; it
    raises to abort, and the published set is left exactly as it was.
    """
    for name in payloads:
        _safe_name(name)  # refuse an unsafe name before taking the lock
    with staged_publication(target, staging_dir, blocking=blocking) as stage:
        publish_json_stage(stage, target, payloads, indent=indent, validate=validate)


def publish_json_stage(
    stage: Path,
    target: Path,
    payloads: Mapping[str, Any],
    *,
    indent: int | None = 2,
    validate: Callable[[Path], None] | None = None,
) -> None:
    """``publish_json_files`` for a caller already inside ``staged_publication``.

    An exporter that reads the published set (the base ids, the scores) must
    take the lock and recover first, then read, then publish from that stage:
    reading before the lock validates against files a concurrent writer or an
    interrupted publication may still change.
    """
    names = [_safe_name(name) for name in payloads]
    for name in names:
        safe_save_json(payloads[name], stage / name, indent=indent)
    if validate is not None:
        validate(stage)
    publish_generation(stage, target, names)
