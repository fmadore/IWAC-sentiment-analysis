"""Pure construction of the map payload: a place registry plus an edge list.

``places-export.py`` is the CLI around these functions; everything here is
importable and tested without the network.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from .source import (
    INDEX_TYPE_PLACE,
    get_logger,
    parse_coordinates,
    safe_int_convert,
    safe_str,
    split_pipe_field,
    validate_columns,
)

_logger = get_logger(__name__)

# Coordinates are rounded before export: five decimals is ~1 m, far beyond what
# a city-level authority record means, and trimming the tail is a third of the
# file size.
COORD_PRECISION = 4

# The articles subset carries each spatial tag's authority id, pipe-separated
# and aligned position by position with ``spatial``. Resolving through the id
# is the only unambiguous join: a label can be one record's title and another
# record's alias (Gourma, 126862, has no coordinates; Province du Gourma,
# 125974, lists "Gourma" as an alias), so a label lookup attaches an
# ungeocoded authority to someone else's coordinates.
SPATIAL_LABELS_COLUMN = "spatial"
SPATIAL_IDS_COLUMN = "spatial_ids"


def build_place_lookup(index_df: pd.DataFrame) -> tuple[dict[str, int], dict[int, dict]]:
    """Map every place label (and alias) to its authority id.

    The label map serves only the fallback for source rows without
    ``spatial_ids``; the id path joins on the record registry instead.

    Returns:
        (label -> place id, place id -> place record).
        Canonical ``Titre`` values win over ``Titre alternatif`` aliases, so a
        title that doubles as another record's alias still resolves to itself.
    """
    validate_columns(index_df, ["o:id", "Type", "Titre", "Coordonnées"])
    places = index_df[index_df["Type"] == INDEX_TYPE_PLACE]
    _logger.info("Index rows of type %r: %d", INDEX_TYPE_PLACE, len(places))

    records: dict[int, dict] = {}
    by_title: dict[str, int] = {}
    aliases: dict[str, int] = {}
    skipped = 0

    for row in places.to_dict("records"):
        place_id = safe_int_convert(row.get("o:id"))
        title = safe_str(row.get("Titre"))
        coords = parse_coordinates(row.get("Coordonnées"))
        if place_id is None or not title or coords is None:
            skipped += 1
            continue

        lat, lng = coords
        records[place_id] = {
            "id": place_id,
            "title": title,
            "lat": round(lat, COORD_PRECISION),
            "lng": round(lng, COORD_PRECISION),
        }
        by_title[title] = place_id
        for alias in split_pipe_field(row.get("Titre alternatif")):
            aliases.setdefault(alias, place_id)

    _logger.info("Places with usable coordinates: %d (skipped %d)", len(records), skipped)

    # Canonical titles take precedence over aliases.
    lookup = {**aliases, **by_title}
    return lookup, records


@dataclass
class PlaceEdges:
    """Article -> place edges, plus the tallies the CLI reports.

    ``unresolved`` counts tags that reach no geocoded place: by label on the
    fallback path, as ``"label (id)"`` on the id path (or the bare id when the
    row's labels do not line up with its ids). ``label_fallback`` counts the
    articles resolved by label because their source row carried no
    ``spatial_ids`` column at all.
    """

    edges: dict[str, list[int]] = field(default_factory=dict)
    mentions: Counter = field(default_factory=Counter)
    unresolved: Counter = field(default_factory=Counter)
    label_fallback: int = 0


def _resolve_by_id(
    item: Mapping[str, Any], geocoded: Mapping[int, Any]
) -> tuple[list[int], list[str]]:
    """Place ids for the row's authority ids, and the tags that resolve to none.

    An authority without coordinates is simply absent from ``geocoded`` and so
    stays unmapped, whatever other record happens to share its label.
    """
    ids = split_pipe_field(item.get(SPATIAL_IDS_COLUMN))
    labels = split_pipe_field(item.get(SPATIAL_LABELS_COLUMN))
    aligned = len(labels) == len(ids)
    resolved: list[int] = []
    unresolved: list[str] = []
    for position, raw_id in enumerate(ids):
        place_id = safe_int_convert(raw_id)
        if place_id is not None and place_id in geocoded:
            resolved.append(place_id)
        else:
            unresolved.append(f"{labels[position]} ({raw_id})" if aligned else raw_id)
    return resolved, unresolved


def _resolve_by_label(
    item: Mapping[str, Any], lookup: Mapping[str, int]
) -> tuple[list[int], list[str]]:
    """Fallback for source schemas without ``spatial_ids``: title, then alias."""
    resolved: list[int] = []
    unresolved: list[str] = []
    for label in split_pipe_field(item.get(SPATIAL_LABELS_COLUMN)):
        place_id = lookup.get(label)
        if place_id is None:
            unresolved.append(label)
        else:
            resolved.append(place_id)
    return resolved, unresolved


def build_place_edges(
    records: Iterable[dict], lookup: Mapping[str, int], place_records: Mapping[int, Any]
) -> PlaceEdges:
    """Resolve each article's spatial tags to geocoded place ids.

    A row carrying the ``spatial_ids`` column is joined on authority id
    against ``place_records``; ``lookup`` (labels and aliases) is used only for
    rows from a source schema that lacks the column. An article can tag a
    place twice (a title and its alias); each place is counted once per
    article. Articles with no resolvable place carry no edge at all.
    """
    result = PlaceEdges()
    for item in records:
        article_id = safe_int_convert(item.get("o:id"))
        if article_id is None:
            continue

        if SPATIAL_IDS_COLUMN in item:
            resolved, unresolved = _resolve_by_id(item, place_records)
        else:
            resolved, unresolved = _resolve_by_label(item, lookup)
            if resolved:
                result.label_fallback += 1
        result.unresolved.update(unresolved)

        place_ids = list(dict.fromkeys(resolved))
        result.mentions.update(place_ids)
        if place_ids:
            result.edges[str(article_id)] = place_ids
    return result


def build_places_payload(
    place_records: dict[int, dict],
    edges: PlaceEdges,
    source: Mapping[str, str | None] | None = None,
) -> dict:
    """The published ``iwac_places.json`` shape.

    Only places something actually points at are shipped — the registry is
    otherwise ~20 dead entries the client would filter out on every render.
    Edges are ordered by numeric article id rather than upstream row order, so
    a reshuffled source parquet writes the same bytes. ``source`` is the
    optional provenance block (``serialization.provenance_block``); files
    written before it existed carry none.
    """
    cited = [record for pid, record in place_records.items() if edges.mentions[pid] > 0]
    return {
        **({"source": dict(source)} if source is not None else {}),
        "places": sorted(cited, key=lambda place: place["id"]),
        "articles": {
            article_id: edges.edges[article_id] for article_id in sorted(edges.edges, key=int)
        },
    }
