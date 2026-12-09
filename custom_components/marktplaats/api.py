"""Asynchrone client voor de (onofficiële) Marktplaats zoek-API.

Async client for the (unofficial) Marktplaats search API.
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import aiohttp

from .const import (
    API_URL,
    CONDITIONS,
    NOMINATIM_URL,
    NOMINATIM_USER_AGENT,
    REQUEST_HEADERS,
    REQUEST_TIMEOUT,
    SEARCH_TYPE_SIMILAR,
)


class MarktplaatsApiError(Exception):
    """Raised when the Marktplaats search request fails."""


class MarktplaatsBackoffError(MarktplaatsApiError):
    """Marktplaats vraagt ons (tijdelijk) minder vaak te zoeken.

    Raised on HTTP 429 (te veel verzoeken) and 5xx (storing aan hun kant).
    `retry_after` is the server's Retry-After in seconds, or None if absent.
    """

    def __init__(self, status: int, retry_after: float | None) -> None:
        self.status = status
        self.retry_after = retry_after
        if status == HTTP_TOO_MANY_REQUESTS:
            reason = "Marktplaats meldt te veel verzoeken (HTTP 429)"
        else:
            reason = f"Storing bij Marktplaats (HTTP {status})"
        super().__init__(reason)


class PostcodeResolutionError(Exception):
    """Raised when a Home Assistant location cannot be resolved to a postcode."""


HTTP_TOO_MANY_REQUESTS = 429


def is_backoff_status(status: int) -> bool:
    """429 en 5xx: niet meteen opnieuw proberen, maar even wachten."""
    return status == HTTP_TOO_MANY_REQUESTS or 500 <= status <= 599


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Zet een Retry-After-header om naar seconden (None als die ontbreekt/ongeldig is).

    De header mag volgens RFC 9110 een aantal seconden zijn ("120") of een
    HTTP-datum ("Wed, 02 Dec 2026 12:00:00 GMT"). Een datum in het verleden
    geeft 0.
    """
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        moment = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if moment.tzinfo is None:
        # Een HTTP-datum is altijd GMT; zonder tijdzone dus UTC aannemen.
        moment = moment.replace(tzinfo=UTC)
    return max((moment - (now or datetime.now(UTC))).total_seconds(), 0.0)


def _price_to_cents(price: float | None) -> str:
    # round(), niet int(): floats zoals 19.99 * 100 == 1998.9999999999998
    # zouden anders 1 cent afgekapt worden (empirisch gevonden bug in de
    # PoC-versie van dit script - zie poc/search.py).
    return "null" if price is None else str(round(price * 100))


def build_search_params(
    query: str,
    postcode: str,
    radius_km: int,
    *,
    limit: int,
    title_only: bool = False,
    min_price: float | None = None,
    max_price: float | None = None,
    condition: str | None = None,
    l1_category_id: int | None = None,
    l2_category_id: int | None = None,
) -> dict[str, Any]:
    """Bouwt de querystring-parameters voor een Marktplaats-zoekopdracht.

    `title_only=True` beperkt de zoekterm tot alleen de advertentietitel;
    standaard (False) matcht Marktplaats zowel de titel als de advertentietekst
    (searchInTitleAndDescription - dezelfde optie als de "Ook in advertentietekst
    zoeken"-checkbox op marktplaats.nl zelf).
    """
    params: dict[str, Any] = {
        "limit": str(limit),
        "offset": "0",
        "query": query,
        "searchInTitleAndDescription": "false" if title_only else "true",
        "viewOptions": "list-view",
        "distanceMeters": str(radius_km * 1000),
        "postcode": postcode,
        "sortBy": "SORT_INDEX",  # op datum, nieuwste eerst
        "sortOrder": "DECREASING",
    }

    if min_price is not None or max_price is not None:
        params["attributeRanges[]"] = (
            f"PriceCents:{_price_to_cents(min_price)}:{_price_to_cents(max_price)}"
        )

    if condition is not None:
        if condition not in CONDITIONS:
            msg = f"Onbekende conditie '{condition}'. Kies uit: {', '.join(CONDITIONS)}."
            raise ValueError(msg)
        params["attributesById[]"] = [str(CONDITIONS[condition])]

    if l1_category_id is not None:
        params["l1CategoryId"] = str(l1_category_id)
    if l2_category_id is not None:
        params["l2CategoryId"] = str(l2_category_id)

    return params


async def fetch_listings(
    session: aiohttp.ClientSession,
    query: str,
    postcode: str,
    radius_km: int,
    *,
    limit: int,
    title_only: bool = False,
    min_price: float | None = None,
    max_price: float | None = None,
    condition: str | None = None,
    l1_category_id: int | None = None,
    l2_category_id: int | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Haalt actuele advertenties op die aan de zoekopdracht voldoen.

    Let op: Marktplaats' zoek-API filtert alleen daadwerkelijk op afstand als
    een postcode wordt meegegeven; lat/lon-parameters worden genegeerd (dit is
    empirisch geverifieerd tijdens de PoC-fase). `postcode` is dus verplicht.

    Geeft `(listings, total_result_count)` terug. `listings` bevat maximaal
    `limit` items (de nieuwste eerst), maar `total_result_count` is het
    werkelijke totaal aantal treffers - empirisch geverifieerd dat dit veld
    onafhankelijk is van `limit`. Let op: de API geeft nooit meer dan 30
    advertenties per keer terug, ook niet bij een hogere `limit` (live
    geverifieerd 2026-12-02 met limit=50 en 100). Gebruik dus `total_result_count` voor een getoond
    "aantal advertenties", niet `len(listings)`, anders wordt dat bij een
    brede zoekterm ernstig te laag weergegeven (afgekapt op `limit`).
    """
    params = build_search_params(
        query,
        postcode,
        radius_km,
        limit=limit,
        title_only=title_only,
        min_price=min_price,
        max_price=max_price,
        condition=condition,
        l1_category_id=l1_category_id,
        l2_category_id=l2_category_id,
    )
    try:
        async with session.get(
            API_URL, params=params, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT
        ) as response:
            if is_backoff_status(response.status):
                # Eerst afvangen, vóór raise_for_status: dan weet de coordinator
                # dat hij moet afremmen, en hoe lang (Retry-After).
                raise MarktplaatsBackoffError(
                    response.status, parse_retry_after(response.headers.get("Retry-After"))
                )
            response.raise_for_status()
            body = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError) as err:
        # TimeoutError: geen antwoord binnen REQUEST_TIMEOUT seconden.
        msg = f"Kon geen verbinding maken met Marktplaats: {err!r}"
        raise MarktplaatsApiError(msg) from err
    except ValueError as err:
        # Geen geldige JSON: meestal een HTML-pagina, zoals een captcha- of
        # blokkadepagina van Marktplaats (live geverifieerd: dit geeft een
        # json.JSONDecodeError, een subklasse van ValueError).
        msg = "Marktplaats gaf geen geldig antwoord (mogelijk een captcha of blokkade)"
        raise MarktplaatsApiError(msg) from err

    return parse_search_response(body)


def parse_search_response(body: Any) -> tuple[list[dict[str, Any]], int]:
    """Haalt de echte treffers en het totaal uit een zoek-API-antwoord.

    Marktplaats vult een zoekopdracht met weinig of geen treffers aan met
    "lijkt op"-advertenties (`searchType: "kNN"`) die niet aan de zoekterm
    voldoen, en telt die ook mee in `totalResultCount` (live geverifieerd
    2026-12-02: "gazelle chamonix c7" gaf 6x TokenMatch + 4x kNN, totaal 10).
    Die worden hier weggefilterd, anders levert een onzin-zoekterm toch
    "nieuwe advertentie"-meldingen op.
    """
    if not isinstance(body, dict):
        msg = "Onverwacht antwoord van Marktplaats (geen JSON-object)"
        raise MarktplaatsApiError(msg)

    raw_listings = body.get("listings") or []
    if not isinstance(raw_listings, list):
        msg = "Onverwacht antwoord van Marktplaats ('listings' is geen lijst)"
        raise MarktplaatsApiError(msg)

    listings = [
        item
        for item in raw_listings
        if isinstance(item, dict) and item.get("searchType") != SEARCH_TYPE_SIMILAR
    ]
    if len(listings) < len(raw_listings):
        # Marktplaats vult pas aan met kNN als de echte treffers op zijn; die
        # staan dus allemaal al in deze pagina (we vragen altijd offset 0).
        return listings, len(listings)

    total = body.get("totalResultCount")
    if not isinstance(total, int):
        total = len(listings)
    return listings, total


async def resolve_postcode_from_latlon(
    session: aiohttp.ClientSession, latitude: float, longitude: float
) -> str:
    """Zet HA-coordinaten om naar een postcode via OpenStreetMap Nominatim."""
    try:
        async with session.get(
            NOMINATIM_URL,
            params={
                "lat": latitude,
                "lon": longitude,
                "format": "json",
                "addressdetails": 1,
            },
            headers={"User-Agent": NOMINATIM_USER_AGENT},
            timeout=REQUEST_TIMEOUT,
        ) as response:
            response.raise_for_status()
            body = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        msg = f"Kon de thuislocatie niet omzetten naar een postcode: {err!r}"
        raise PostcodeResolutionError(msg) from err

    address = body.get("address") if isinstance(body, dict) else None
    postcode = address.get("postcode") if isinstance(address, dict) else None
    if not isinstance(postcode, str) or not postcode:
        msg = (
            f"Geen postcode gevonden voor coordinaten ({latitude}, {longitude}). "
            "Vul handmatig een postcode in."
        )
        raise PostcodeResolutionError(msg)
    return postcode.replace(" ", "")
