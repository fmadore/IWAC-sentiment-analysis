"""
Export the subject and place keywords of every published article.

Writes a single ``iwac_keywords.json``: two vocabularies and an edge list from
article id to the indexes of its subjects and of its places. The webapp joins
it to the scores it already holds, for the Extremes view and the sentiment by
subject view of every current model.

WHY ONE FILE AND NOT ONE PER MODEL: a keyword describes the article, not a
rating. The per-model extremes files repeated the same titles, dates and
keywords for each model of the panel, 46 MB for six models; this file is under
1 MB and serves any number of them.

WHAT A KEYWORD MEANS: ``dcterms:subject`` and ``dcterms:spatial`` are
item-level tags from a controlled vocabulary, chosen by the collection's
cataloguers. An article tagged *Hadj* mentions the pilgrimage; the tag says
nothing about how, and a rating applies to the whole article.

The payload records the Hugging Face revision it was computed from. Set
``IWAC_HF_REVISION`` to rebuild it from the revision the scores were published
from. ``refresh-all.py`` runs this export together with the data fetch, which
is the preferred path after a corpus change.
"""

import os
from pathlib import Path

from iwac_preprocess.keywords import KEYWORDS_FILENAME, build_keywords_payload
from iwac_preprocess.publication import publish_json_stage, staged_publication
from iwac_preprocess.serialization import provenance_block
from iwac_preprocess.source import load_iwac_metadata_records
from shared import (
    HF_REPO_ID,
    get_base_article_ids,
    get_logger,
    get_source_revision,
    get_staging_dir,
    get_webapp_data_dir,
    restrict_to_base_articles,
)
from validate_generated_data import validate_keywords

logger = get_logger(__name__)
KEYWORD_COLUMNS = ("o:id", "subject", "spatial")


def main() -> None:
    """Collect every published article's keywords and write the shared payload."""
    records = load_iwac_metadata_records(KEYWORD_COLUMNS)
    output_dir = get_webapp_data_dir()
    # Locked and recovered before the base is read, so the scoping and the
    # validation see the set this run publishes against.
    with staged_publication(Path(output_dir), Path(get_staging_dir())) as stage:
        base_ids = get_base_article_ids(output_dir)
        articles = restrict_to_base_articles(records, base_ids, logger)
        payload = build_keywords_payload(
            articles, provenance_block(HF_REPO_ID, get_source_revision(HF_REPO_ID))
        )
        logger.info("Saving keywords to: %s", os.path.join(output_dir, KEYWORDS_FILENAME))
        publish_json_stage(
            stage,
            Path(output_dir),
            {KEYWORDS_FILENAME: payload},
            indent=None,
            validate=lambda staged: validate_keywords(base_ids, data_dir=staged),
        )
    logger.info(
        "Saved %d subjects and %d places over %d of %d articles",
        len(payload["subjects"]),
        len(payload["spatial"]),
        len(payload["articles"]),
        len(articles),
    )


if __name__ == "__main__":
    main()
