"""Offline integrity checks for every checked-in browser data asset.

The command line and the stable import name of ``iwac_preprocess.validation``,
where the checks live. Run it to validate ``static/data``; the exports import
the same checks and run them on their stage before promoting anything.
"""

from iwac_preprocess import CONTRACTS, validation
from iwac_preprocess.validation import *  # noqa: F403 - `validation.__all__` is the public list

__all__ = validation.__all__


if __name__ == "__main__":
    validation.validate_all()
    print("Generated data contract: OK (" + ", ".join(CONTRACTS) + ")")
