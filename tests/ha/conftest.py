"""Fixtures voor tests tegen een echte Home Assistant-testinstantie.

Deze map gebruikt `pytest-homeassistant-custom-component` (alleen Linux/macOS,
zie tests/README.md). Is dat pakket niet geïnstalleerd, bijvoorbeeld op
Windows, dan worden deze tests overgeslagen en blijven de gewone tests in
tests/ gewoon werken.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from custom_components.marktplaats.const import (  # noqa: E402
    CONF_POSTCODE,
    CONF_QUERY,
    CONF_RADIUS_KM,
    CONF_SCAN_INTERVAL_MINUTES,
    CONF_TITLE_ONLY,
)

# De fixtures (hass, enable_custom_integrations, ...) komen automatisch mee via
# het pytest-plugin-entrypoint van pytest-homeassistant-custom-component.


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Laat HA de integratie uit custom_components/ laden."""
    return


def make_listing(item_id: str, **extra: Any) -> dict[str, Any]:
    """Een advertentie in de vorm die de zoek-API live teruggeeft."""
    listing: dict[str, Any] = {
        "itemId": item_id,
        "title": f"Advertentie {item_id}",
        "priceInfo": {"priceCents": 12500, "priceType": "FIXED"},
        "location": {"cityName": "Utrecht"},
        "imageUrls": [f"//images.marktplaats.com/{item_id}.jpg"],
        "searchType": "TokenMatch",
    }
    listing.update(extra)
    return listing


ENTRY_DATA: dict[str, Any] = {
    CONF_QUERY: "fiets",
    CONF_TITLE_ONLY: False,
    CONF_POSTCODE: "3511AA",
    CONF_RADIUS_KM: 25,
    CONF_SCAN_INTERVAL_MINUTES: 15,
}


@pytest.fixture
def mock_fetch() -> Generator[AsyncMock]:
    """Vervangt api.fetch_listings; standaard 2 advertenties."""
    with patch(
        "custom_components.marktplaats.api.fetch_listings",
        new_callable=AsyncMock,
        return_value=([make_listing("m1"), make_listing("m2")], 2),
    ) as mock:
        yield mock
