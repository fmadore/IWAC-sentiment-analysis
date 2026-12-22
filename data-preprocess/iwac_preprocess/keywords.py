"""Pure construction of the keyword payload: two vocabularies plus an edge list.

``keywords-export.py`` is the CLI around these functions; everything here is
importable and tested without the network.

One file serves every model of the current generation. Subjects and places
describe the article, not a rating, so the per-model extremes files repeated
the same titles, dates and keywords six times over; the webapp joins this edge
list to the scores it already holds.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from .source import safe_int_convert, split_pipe_field

KEYWORDS_FILENAME = "iwac_keywords.json"

SUBJECT_COLUMN = "subject"
SPATIAL_COLUMN = "spatial"


def article_keywords(value: Any) -> list[str]:
    """The distinct keywords of one ``|``-separated field, in source order.

    A record can list a keyword twice (one tag per authority, both labelled
    ``Ahmadiyya``); an article mentions it once. Nothing is dropped for being
    short: the authority vocabulary is controlled, and ``Pô`` is a town.
    """
    return list(dict.fromkeys(split_pipe_field(value)))


def _vocabulary(counts: Counter[str]) -> list[str]:
    """Most frequent first, ties by label.

    Frequent terms get the short indexes, which is what keeps the edge list
    small, and the order does not depend on upstream row order.
    """
    return sorted(counts, key=lambda term: (-counts[term], term))


def build_keywords_payload(
    records: Iterable[Mapping[str, Any]],
    source: Mapping[str, str | None] | None = None,
) -> dict:
    """The published ``iwac_keywords.json`` shape.

    ``articles`` maps an article id to ``[subject indexes, spatial indexes]``.
    An article with neither carries no edge, so a client must treat a missing
    id as "no keyword" rather than as an unknown article.
    """
    subjects: dict[int, list[str]] = {}
    spatial: dict[int, list[str]] = {}
    for record in records:
        article_id = safe_int_convert(record.get("o:id"))
        if article_id is None:
            continue
        subjects[article_id] = article_keywords(record.get(SUBJECT_COLUMN))
        spatial[article_id] = article_keywords(record.get(SPATIAL_COLUMN))

    subject_terms = _vocabulary(Counter(term for terms in subjects.values() for term in terms))
    spatial_terms = _vocabulary(Counter(term for terms in spatial.values() for term in terms))
    subject_index = {term: index for index, term in enumerate(subject_terms)}
    spatial_index = {term: index for index, term in enumerate(spatial_terms)}
    return {
        **({"source": dict(source)} if source is not None else {}),
        "subjects": subject_terms,
        "spatial": spatial_terms,
        "articles": {
            str(article_id): [
                [subject_index[term] for term in subjects[article_id]],
                [spatial_index[term] for term in spatial[article_id]],
            ]
            for article_id in sorted(subjects)
            if subjects[article_id] or spatial[article_id]
        },
    }
