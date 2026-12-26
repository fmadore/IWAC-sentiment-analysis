"""
Export the geography behind the sentiment map.

Writes a single ``iwac_places.json`` carrying two things:

  * ``places``   — the place registry: every ``index`` authority record of type
                   ``Lieux`` that has usable coordinates AND is actually cited
                   by at least one article.
  * ``articles`` — article id -> list of place ids, the edge list the webapp
                   aggregates over.

WHY AN EDGE LIST AND NOT PRE-AGGREGATED MEANS: the map has to answer to the
same country/newspaper/date filters as every other view. Shipping per-place
sentiment averages would freeze one particular filter state; shipping the
edges lets the client recompute them for whatever the user has selected. The
whole file is ~1/50th of one model's sentiment payload, so the flexibility is
free.

WHAT A POINT MEANS: ``dcterms:spatial`` is item-level tagging — a place the
article mentions, not the place the article is "about". Articles average
~3.8 places each, so one article feeds several points and the counts sum to
far more than the corpus size. The webapp must label these as *articles
mentioning X*; anything stronger is a claim the data does not support.

HOW A TAG BECOMES A PLACE: by authority id (``spatial_ids``), never by label
when the id is available. A tag whose authority has no coordinates stays off
the map and is reported as unresolved, even when another geocoded record lists
its label as an alias.

The payload records the Hugging Face revision it was computed from under an
optional ``source`` block. ``refresh-all.py`` runs this export together with
the data fetch, which is the preferred path after a corpus change.
"""

import os
from pathlib import Path

from iwac_preprocess.places import (
    SPATIAL_IDS_COLUMN,
    build_place_edges,
    build_place_lookup,
    build_places_payload,
)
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
    load_iwac_index,
    restrict_to_base_articles,
)
from validate_generated_data import validate_places

logger = get_logger(__name__)
OUTPUT_FILENAME = "iwac_places.json"
PLACE_COLUMNS = ("o:id", "spatial", SPATIAL_IDS_COLUMN)


def main() -> None:
    """Join articles to geocoded places and write the webapp's map payload."""
    logger.info("Loading config: places")

    lookup, place_records = build_place_lookup(load_iwac_index())

    records = load_iwac_metadata_records(PLACE_COLUMNS)
    output_dir = get_webapp_data_dir()
    # Locked and recovered before the base is read, so the scoping and the
    # validation see the set this run publishes against.
    with staged_publication(Path(output_dir), Path(get_staging_dir())) as stage:
        base_ids = get_base_article_ids(output_dir)
        # Scope to the articles the panel processed. The live corpus keeps growing,
        # and `validate_places` rejects an edge for any article outside the base, so
        # an unscoped run would write a file the repo's own tests refuse.
        articles = restrict_to_base_articles(records, base_ids, logger)
        logger.info("Resolving spatial tags for %d articles...", len(articles))

        edges = build_place_edges(articles, lookup, place_records)
        payload = build_places_payload(
            place_records, edges, provenance_block(HF_REPO_ID, get_source_revision(HF_REPO_ID))
        )

        logger.info(
            "Mappable articles: %d / %d (%.1f%%)",
            len(edges.edges),
            len(articles),
            100 * len(edges.edges) / max(len(articles), 1),
        )
        logger.info(
            "Cited places: %d   article-place pairs: %d",
            len(payload["places"]),
            sum(edges.mentions.values()),
        )
        logger.info(
            "Unresolved spatial labels: %d distinct, %d mentions",
            len(edges.unresolved),
            sum(edges.unresolved.values()),
        )
        for label, count in edges.unresolved.most_common(10):
            logger.info("  unresolved: %-40s %d", label[:40], count)
        if edges.label_fallback:
            logger.warning(
                "%d articles resolved by label: their source rows carry no %s column, "
                "so a tag can borrow another authority's alias",
                edges.label_fallback,
                SPATIAL_IDS_COLUMN,
            )

        logger.info("Saving place map data to: %s", os.path.join(output_dir, OUTPUT_FILENAME))
        publish_json_stage(
            stage,
            Path(output_dir),
            {OUTPUT_FILENAME: payload},
            indent=None,
            validate=lambda staged: validate_places(base_ids, data_dir=staged),
        )
    logger.info("Saved %d places and %d article edges", len(payload["places"]), len(edges.edges))


if __name__ == "__main__":
    main()
