"""Tests voor de pure helperlogica in coordinator.py (geen hass nodig)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from custom_components.marktplaats.coordinator import (
    MarktplaatsData,
    _build_notify_payload,
    _first_image_url,
    _format_price,
    compute_backoff,
    price_cents_or_none,
)


def test_first_image_url_adds_https_to_protocol_relative_url() -> None:
    item = {"imageUrls": ["//images.marktplaats.com/foo.jpg"]}

    assert _first_image_url(item) == "https://images.marktplaats.com/foo.jpg"


def test_first_image_url_leaves_absolute_url_untouched() -> None:
    item = {"imageUrls": ["https://images.marktplaats.com/foo.jpg"]}

    assert _first_image_url(item) == "https://images.marktplaats.com/foo.jpg"


def test_first_image_url_returns_none_when_no_pictures() -> None:
    assert _first_image_url({}) is None
    assert _first_image_url({"imageUrls": []}) is None


def test_marktplaats_data_defaults_to_empty_lists() -> None:
    data = MarktplaatsData(total_count=0)

    assert data.new_listings == []
    assert data.all_listings == []


def test_format_price_converts_cents_with_dutch_decimal_comma() -> None:
    item = {"priceInfo": {"priceCents": 1999}}

    assert _format_price(item) == "€ 19,99"


def test_format_price_returns_none_without_price_cents() -> None:
    # priceType (bv. "ON_REQUEST") is nooit empirisch geverifieerd als vaste
    # enum-lijst, dus geen prijs is beter dan een geraden label.
    assert _format_price({"priceInfo": {"priceType": "ON_REQUEST"}}) is None
    assert _format_price({}) is None


def test_build_notify_payload_includes_title_price_location_and_url() -> None:
    item = {
        "itemId": "m123",
        "title": "Vintage fiets",
        "priceInfo": {"priceCents": 15000},
        "location": {"cityName": "Utrecht"},
        "imageUrls": ["//images.marktplaats.com/foo.jpg"],
    }

    payload = _build_notify_payload(item)

    assert payload["title"] == "Vintage fiets"
    assert "€ 150,00" in payload["message"]
    assert "Utrecht" in payload["message"]
    assert "https://link.marktplaats.nl/m123" in payload["message"]
    assert payload["data"] == {
        "url": "https://link.marktplaats.nl/m123",
        "clickAction": "https://link.marktplaats.nl/m123",
        "image": "https://images.marktplaats.com/foo.jpg",
    }


def test_build_notify_payload_omits_image_without_picture_but_keeps_url() -> None:
    item = {"itemId": "m456", "title": "Bureau", "priceInfo": {}, "location": {}}

    payload = _build_notify_payload(item)

    assert payload["data"] == {
        "url": "https://link.marktplaats.nl/m456",
        "clickAction": "https://link.marktplaats.nl/m456",
    }
    assert payload["message"] == "https://link.marktplaats.nl/m456"


@pytest.mark.parametrize(
    "price_info",
    [
        {"priceCents": 0, "priceType": "SEE_DESCRIPTION"},
        {"priceCents": 0, "priceType": "FAST_BID"},
        {},
    ],
)
def test_price_without_real_amount_is_none(price_info: dict[str, object]) -> None:
    # Live geverifieerd: bij "Zie omschrijving" en "Bieden" stuurt de API
    # priceCents 0 mee. Dat mag nooit als "€ 0,00" in een melding komen.
    item = {"priceInfo": price_info}

    assert price_cents_or_none(item) is None
    assert _format_price(item) is None


NORMAL = timedelta(minutes=15)


@pytest.mark.parametrize(
    ("failures", "minutes"),
    [(1, 30), (2, 60), (3, 120), (4, 240), (5, 240), (100, 240)],
)
def test_compute_backoff_exponential_with_cap(failures: int, minutes: int) -> None:
    assert compute_backoff(NORMAL, failures, None) == timedelta(minutes=minutes)


def test_compute_backoff_follows_retry_after() -> None:
    assert compute_backoff(NORMAL, 1, 3600) == timedelta(hours=1)


def test_compute_backoff_retry_after_never_faster_than_normal_interval() -> None:
    # Retry-After van 10 seconden: toch niet vaker dan het minimuminterval.
    assert compute_backoff(NORMAL, 1, 10) == NORMAL


def test_compute_backoff_retry_after_is_capped() -> None:
    assert compute_backoff(NORMAL, 1, 7 * 24 * 3600) == timedelta(hours=24)


def test_compute_backoff_cap_never_below_long_normal_interval() -> None:
    # Iemand met een interval van 8 uur wordt door de cap niet sneller.
    eight_hours = timedelta(hours=8)
    assert compute_backoff(eight_hours, 3, None) == eight_hours
