"""Coordinator- en sensortests tegen een echte HA-testinstantie."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Event, HomeAssistant, ServiceCall
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.marktplaats import api
from custom_components.marktplaats.const import DOMAIN, EVENT_NEW_LISTING

from .conftest import ENTRY_DATA, make_listing

SENSOR = "sensor.fiets_advertenties"


async def _setup(hass: HomeAssistant, data: dict[str, Any] | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=data or ENTRY_DATA, title="fiets")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _poll(hass: HomeAssistant) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done()


async def test_first_poll_is_baseline_then_new_listing_fires_event_and_notify(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    hass.config.language = "nl"
    events: list[Event] = []
    hass.bus.async_listen(EVENT_NEW_LISTING, events.append)
    calls: list[ServiceCall] = async_mock_service(hass, "notify", "mobile_app_test")

    entry = await _setup(hass, {**ENTRY_DATA, "notify_service": "mobile_app_test"})
    assert entry.state is ConfigEntryState.LOADED
    assert events == []  # nulmeting: geen meldingen voor bestaande advertenties

    state = hass.states.get(SENSOR) or hass.states.get("sensor.fiets_listings")
    assert state is not None
    assert state.state == "2"
    assert state.attributes["state_class"] == "measurement"

    mock_fetch.return_value = (
        [make_listing("m3", priceInfo={"priceCents": 0, "priceType": "FAST_BID"})]
        + [make_listing("m1"), make_listing("m2")],
        3,
    )
    await _poll(hass)

    assert [e.data["item_id"] for e in events] == ["m3"]
    assert events[0].data["price_cents"] is None  # geen "€ 0,00" bij bieden
    assert len(calls) == 1
    assert "0,00" not in calls[0].data["message"]
    assert calls[0].data["data"]["image"].startswith("https://")

    # Een volgende poll zonder nieuwe advertenties houdt de laatste in het attribuut.
    await _poll(hass)
    state = hass.states.get(state.entity_id)
    assert state is not None
    assert state.attributes["new_listings_last_poll"] == 0
    assert [i["url"] for i in state.attributes["latest_new_listings"]] == [
        "https://link.marktplaats.nl/m3"
    ]


async def test_api_error_marks_entity_unavailable(
    hass: HomeAssistant, mock_fetch: AsyncMock
) -> None:
    await _setup(hass)
    entity_id = next(iter(hass.states.async_entity_ids("sensor")))

    mock_fetch.side_effect = api.MarktplaatsApiError("captcha")
    await _poll(hass)

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "unavailable"


async def test_setup_retries_when_api_fails(hass: HomeAssistant, mock_fetch: AsyncMock) -> None:
    mock_fetch.side_effect = api.MarktplaatsApiError("timeout")

    entry = await _setup(hass)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass: HomeAssistant, mock_fetch: AsyncMock) -> None:
    entry = await _setup(hass)

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
