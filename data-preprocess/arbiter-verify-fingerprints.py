"""Check the published v2 arbiter fingerprints against the inputs they hash.

Reads the scores and the private article text at the revisions each published
file records, rebuilds every row's input and compares the digests. It needs
HF_TOKEN (environment or root .env), makes no judge call and writes nothing.
The checks that need no token are in validate_generated_data.py.

Usage:
  python data-preprocess/arbiter-verify-fingerprints.py

Exit status: 0 when every fingerprint is rebuilt, 1 when one is not, 2 when the
check could not run (no token, or a source that will not load).
"""

import argparse
from pathlib import Path

from iwac_preprocess.arbiter_run import EXIT_INCOMPLETE, EXIT_OK, exit_code, load_env
from iwac_preprocess.arbiter_verification import verify_published
from shared import get_logger, get_staging_dir, get_webapp_data_dir

logger = get_logger("arbiter-verify-fingerprints")

SHOWN = 10


def run() -> int:
    load_env(__file__, logger)
    failed = False
    for report in verify_published(Path(get_webapp_data_dir()), Path(get_staging_dir()), logger):
        logger.info("%s: %d of %d fingerprints rebuilt", report.name, report.rebuilt, report.rows)
        if report.cached is None:
            logger.info("%s: no durable cache here to compare with", report.name)
        else:
            logger.info(
                "%s: %d of %d rows compared with the durable cache",
                report.name,
                report.cached,
                report.rows,
            )
        for violation in report.violations[:SHOWN]:
            logger.error("%s: %s", report.name, violation)
        if len(report.violations) > SHOWN:
            logger.error("%s: ... and %d more", report.name, len(report.violations) - SHOWN)
        failed = failed or bool(report.violations)
    return EXIT_INCOMPLETE if failed else EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.parse_args(argv)
    return exit_code(run, logger)


if __name__ == "__main__":
    raise SystemExit(main())
